"""Shared batch configuration and timing rules. No generation on import."""
import hashlib
import json
import math
import re
from datetime import datetime
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def scene_key(group):
    """Classification cards for different pools can represent the same scene."""
    return group.get('family_id') or group['key']


def material_usage(member, occupied):
    intervals = occupied.get(member['path'].casefold(), [])
    return len(intervals), sum(end - start for start, end in intervals)


def scene_usage(group, occupied):
    return sum(material_usage(member, occupied)[0] for member in group['members'])


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@dataclass
class Batch:
    config: Path

    def __post_init__(self):
        self.config = self.config.resolve()
        self.data = load(self.config)
        self.out = self.config.parent
        self.audio_dir = self.out / self.data.get('audio_dir', '.')
        self.delivery_dir = self.out / self.data.get('delivery_dir', '.')
        self.plan_path = self.out / self.data.get('plans', '制作计划.json')
        self.edit_path = self.out / self.data.get('edit_plan', '剪辑计划.json')
        self.scripts_path = self.out / self.data.get('scripts', '文案.json')
        self.choices_path = self.out / self.data.get('choices', '导演选镜初案.json')
        self.sequence_digits = self.data.get('sequence_digits', 3)
        if self.sequence_digits not in (2, 3):
            raise ValueError('sequence_digits 必须为 2 或 3')
        self.rules = load(ROOT / 'batch_rules.json')

    def basename(self, sequence, title):
        date=self.data.get('date',self.out.name.split('-',1)[0])
        if not re.fullmatch(r'\d{6}',str(date)):raise ValueError('批次日期必须为YYMMDD')
        datetime.strptime(str(date),'%y%m%d')
        number = int(sequence)
        if number < 1:
            raise ValueError('批次序号必须大于零')
        title=re.sub(r'[<>:"/\\|?*\x00-\x1f]','-',str(title)).strip(' .')
        if not title:raise ValueError('文件主题不能为空')
        return f'{date}-{number:0{self.sequence_digits}d}-{title}'


def transcript_path(batch, plan):
    name=plan.get('basename')
    return batch.audio_dir/((name+'.words.json') if name else plan['project']+'-逐字时间戳.json')


def write_srt(path, captions, fps=30):
    def stamp(frame):
        ms=round(frame*1000/fps)
        return f'{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}'
    Path(path).write_text('\n\n'.join(f'{i}\n{stamp(c["from"])} --> {stamp(c["from"]+c["duration"])}\n{c["text"]}' for i,c in enumerate(captions,1))+'\n',encoding='utf-8')


def project_number(project):
    match = re.fullmatch(r'LongmenTrial(\d+)', project)
    if not match:
        raise ValueError('非法项目编号：' + project)
    return int(match[1])


def choices_for(choices, project):
    number = project_number(project)
    for key in (project, str(number), f'{number:02d}', f'{number:03d}'):
        if key in choices:
            return choices[key]
    raise ValueError('未配置选镜：' + project)


def shot_windows(start, end, preferred_count, speech_frames, rules, opening=False):
    """Picture cuts have their own duration limits; captions can span cuts."""
    minimum = rules['opening_min_frames'] if opening else rules['ordinary_min_frames']
    maximum = rules['ordinary_max_frames']
    span = end - start
    if span <= 0:
        raise ValueError('镜头窗口必须有正时长')
    count = max(math.ceil(span / maximum), min(max(1, preferred_count), max(1, span // minimum)))
    cuts = [start]
    for index in range(1, count):
        remaining = count - index
        lower = max(cuts[-1] + minimum, end - remaining * maximum)
        upper = min(cuts[-1] + maximum, end - remaining * minimum)
        if lower > upper:
            raise ValueError('镜头时长规则冲突')
        ideal = start + rules['opening_first_frames'] if opening and index == 1 else start + span * index / count
        options = [frame for frame in speech_frames if lower <= frame <= upper]
        cut = min(options, key=lambda frame: abs(frame - ideal)) if options else max(lower, min(upper, round(ideal)))
        cuts.append(cut)
    cuts.append(end)
    return cuts


def cache_matches_audio(cache_path, master, fingerprints):
    return Path(cache_path).exists() and fingerprints.get(str(Path(cache_path).name)) == sha(master)


def picture_beats(rows, choices, total, rules):
    """Fold tiny spoken lines into adjacent picture beats; subtitle cues stay intact."""
    if len(rows)!=len(choices):raise ValueError('选镜语意段数量与文案不一致')
    boundaries=[0]+[round((a['end']+z['start'])/2*30) for a,z in zip(rows,rows[1:])]+[total]
    beats=[]
    for i,(row,ids) in enumerate(zip(rows,choices)):
        a,z=boundaries[i:i+2]
        previous_too_short=beats and beats[-1]['end']-beats[-1]['start']<(rules['opening_min_frames'] if len(beats)==1 else rules['ordinary_min_frames'])
        if beats and (z-a<rules['ordinary_min_frames'] or previous_too_short):
            beats[-1]['end']=z
            beats[-1]['row']['text']+=' '+row['text']
            beats[-1]['ids']=list(dict.fromkeys(beats[-1]['ids']+list(ids)))
        else:beats.append({'start':a,'end':z,'row':dict(row),'ids':list(ids)})
    return beats
