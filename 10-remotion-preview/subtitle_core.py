"""Shared caption segmentation, timing, SRT parsing and validation."""
import re,difflib,math
from pathlib import Path
from pipeline_core import load,ROOT

KEEP = "？！?!“”‘’《》"
STRIP = "，。；,.;"
SPACE_SEP = "，；,;、"


def is_vis(ch):
    return bool(re.match(r"[\u4e00-\u9fffA-Za-z0-9]", ch))


def build_vis(full_text):
    """vis: [char]; sep_before[i]: 该字前原本有可作分屏的标点。"""
    vis, sep_before = [], []
    pending = ""
    for ch in full_text:
        if is_vis(ch):
            vis.append(ch)
            sep_before.append(any(c in SPACE_SEP for c in pending))
            pending = ""
        else:
            pending += ch
    if vis:
        sep_before[0] = False
    return vis, sep_before


def char_times(rec, vis):
    heard = []
    for w in rec["words"]:
        chars = "".join(c for c in w["word"] if is_vis(c))
        n = len(chars)
        for i, ch in enumerate(chars):
            s = w["start"] + (w["end"] - w["start"]) * i / n
            e = w["start"] + (w["end"] - w["start"]) * (i + 1) / n
            heard.append((ch, s, e))
    sm = difflib.SequenceMatcher(None, "".join(vis), "".join(h[0] for h in heard), autojunk=False)
    pos = {}
    for kind, a, z, c, d in sm.get_opcodes():
        if kind == "equal":
            for i in range(z - a):
                pos[a + i] = heard[c + i][1:]
        elif kind == "replace":
            se, sh = z - a, d - c
            for i in range(se):
                j = c + min(sh - 1, int(i * sh / se))
                pos[a + i] = heard[j][1:]
        elif kind == "delete":
            t = heard[max(0, c - 1)][2] if heard else 0.0
            for i in range(a, z):
                pos[a + i] = (t, t)
    return pos, sm.ratio()


def clause_ranges(line, base):
    """按标点切块，返回 [(a,b)] 全篇可视索引区间。"""
    out, cur_start, idx = [], base, base
    for ch in line:
        if is_vis(ch):
            idx += 1
        elif ch in STRIP or ch in '？！?!：:':
            if idx > cur_start:
                out.append((cur_start, idx))
                cur_start = idx
    if idx > cur_start:
        out.append((cur_start, idx))
    return out, idx


BAD_AFTER = set("的了着地得和与及或很太更最在把让给对从向于为就都也还又才刚已是有没不怎整个一这那他她它吗呢吧啊")
GOOD_BEFORE = set("我你他她它这那就还也又再要想能会把让给对从在和但可都才刚已很太更最不没")


def find_cut(pos, vis, a, b, n):
    """在 a..b 内找短语边界切点：优先真实停顿，其次可作短语起点的字前，避开虚词后。"""
    target = a + n / 2
    best, best_score = None, -1e9
    for p in range(a + 3, b - 2):
        prev_ch = vis[p - 1]
        next_ch = vis[p]
        if prev_ch in BAD_AFTER:
            continue
        gap = pos[p][0] - pos[p - 1][1]
        if gap < 0.12 and next_ch not in GOOD_BEFORE:
            continue
        score = min(gap, 0.4) * 8
        if next_ch in GOOD_BEFORE:
            score += 1.0
        score -= abs(p - target) * 0.35
        if score > best_score:
            best, best_score = p, score
    return best


def split_block(pos, vis, a, b, cap=14):
    """仅超长块才切：短语边界优先，找不到合适切点则保持整块。"""
    n = b - a
    if n <= cap:
        return [(a, b)]
    p = find_cut(pos, vis, a, b, n)
    if p is None:
        return [(a, b)]
    return split_block(pos, vis, a, p, cap) + split_block(pos, vis, p, b, cap)


def display(vis, sep_before, a, b):
    s = vis[a]
    for i in range(a + 1, b):
        s += (" " if sep_before[i] else "") + vis[i]
    return s.strip()


def ts(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def norm(text):
    return ''.join(re.findall(r'[\u4e00-\u9fffA-Za-z0-9]',text))


def read_srt(path):
    text=Path(path).read_text(encoding='utf-8-sig').replace('\r\n','\n').strip()
    cues=[]
    def seconds(value):
        h,m,s,ms=map(int,re.split('[:,.]',value))
        if m>=60 or s>=60:raise ValueError('SRT时间格式无效')
        return h*3600+m*60+s+ms/1000
    for block in re.split(r'\n\s*\n',text):
        lines=block.splitlines()
        if len(lines)<3 or not lines[0].strip().isdigit():raise ValueError('SRT块格式无效')
        match=re.fullmatch(r'\s*(\d{2,}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(\d{2,}:\d{2}:\d{2}[,.]\d{3})\s*',lines[1])
        if not match:raise ValueError('SRT时间轴格式无效')
        cues.append({'start':seconds(match[1]),'end':seconds(match[2]),'text':'\n'.join(lines[2:]).strip()})
    return cues


def validate(cues, lines, duration):
    errors=[];warnings=[]
    if not cues:errors.append('字幕为空')
    if norm(display_price(''.join(c['text'] for c in cues)))!=norm(display_price(''.join(lines))):errors.append('字幕文字与已审文案不一致')
    for i,c in enumerate(cues):
        if not math.isfinite(c['start']) or not math.isfinite(c['end']) or c['start']<0 or c['end']<=c['start'] or c['end']>duration+0.002:errors.append(f'第{i+1}屏时间越界或无效')
        if i and c['start']<cues[i-1]['end']-0.000001:errors.append(f'第{i+1}屏与上一屏重叠')
        if re.search(r'[，。；,;]|(?<!\d)\.|\.(?!\d)',c['text']):errors.append(f'第{i+1}屏包含应移除的显示标点')
        if c['text'].rstrip().endswith('、'):errors.append(f'第{i+1}屏末尾有顿号')
        if re.search(r'[?!？！]{2,}',c['text']):errors.append(f'第{i+1}屏标点堆叠')
        if c['end']-c['start']<0.55:warnings.append(f'第{i+1}屏较短')
        if len(norm(c['text']))>14:warnings.append(f'第{i+1}屏偏长，需看实际画面宽度')
    if errors:raise ValueError('；'.join(errors))
    return warnings


PRICE_MAP={"一百六十八":"168","二百九十九":"299","三百三十六":"336"}


def display_price(s):
    for k,v in PRICE_MAP.items():s=s.replace(k,v)
    return s


def display_text(text,a,b):
    result=[];index=0
    for ch in text:
        if is_vis(ch):
            if a<=index<b:result.append(ch)
            index+=1
        elif ch in '“‘《':
            if a<=index<b:result.append(ch)
        elif a<index<=b:
            if ch in '？！?!：:”’》':result.append(ch)
            elif ch in SPACE_SEP and index<b:result.append(' ')
    return re.sub(r' +',' ',''.join(result)).strip()


def build_cues(plan, rec):
    rules=load(ROOT/'batch_rules.json')['subtitles']
    text=plan.get('full_text') or ''.join(plan['lines']);vis,_=build_vis(text)
    positions,ratio=char_times(rec,vis)
    if ratio<0.94 or len(positions)!=len(vis):raise ValueError('配音识别与文案不匹配，停止生成字幕')
    blocks=[];offset=0
    for line in plan['lines']:
        ranges,offset=clause_ranges(line,offset);i=0
        while i<len(ranges):
            a,b=ranges[i]
            if b-a<=3 and i+1<len(ranges) and ranges[i+1][1]-a<=7:b=ranges[i+1][1];i+=1
            blocks.extend(split_block(positions,vis,a,b,rules['preferred_chars']));i+=1
    cues=[]
    for a,b in blocks:
        start=max(0,positions[a][0]-rules['lead_seconds'])
        label=display_price(display_text(text,a,b).rstrip('、'))
        cues.append({'text':label,'start':start,'end':min(plan['duration'],max(positions[b-1][1]+rules['tail_seconds'],start+rules['min_seconds']))})
    for i,c in enumerate(cues[:-1]):c['end']=min(c['end'],cues[i+1]['start']-rules['gap_seconds'])
    validate(cues,plan['lines'],plan['duration'])
    return cues


def write_cues(path,cues):
    Path(path).write_text('\n\n'.join(f'{i}\n{ts(c["start"])} --> {ts(c["end"])}\n{c["text"]}' for i,c in enumerate(cues,1))+'\n',encoding='utf-8')


OPENING_CAPTION_FREE_FRAMES = 5


def clip_cues_at_opening(cues, fps=30):
    """Round the opening cutoff up to an SRT millisecond."""
    cutoff=math.ceil(1000*OPENING_CAPTION_FREE_FRAMES/fps)/1000
    return [{**cue,'start':max(cue['start'],cutoff)} for cue in cues if cue['end']>cutoff]


def frame_captions(cues,fps=30):
    result=[]
    for c in cues:
        start=round(c['start']*fps);end=round(c['end']*fps)
        if end<=OPENING_CAPTION_FREE_FRAMES:
            continue
        if end<=start:raise ValueError('字幕短于一个工程帧')
        start=max(start,OPENING_CAPTION_FREE_FRAMES)
        result.append({'text':c['text'],'from':start,'duration':end-start})
    return result


def caption_positions(cues):
    """Approximate picture beat anchors inside cues, never word recognition timestamps."""
    positions={};offset=0
    for c in cues:
        n=len(norm(c['text']))
        for i in range(n):positions[offset+i]=(c['start']+(c['end']-c['start'])*i/n,c['start']+(c['end']-c['start'])*(i+1)/n)
        offset+=n
    return positions


