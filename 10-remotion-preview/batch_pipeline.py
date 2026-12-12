"""One batch pipeline. Configurable inputs; stage execution is explicit."""
import argparse,difflib,hashlib,json,math,os,re,shutil,sys,urllib.request,urllib.error,uuid,wave
from pathlib import Path
from pipeline_core import Batch,ROOT,load,save,sha,choices_for,project_number,shot_windows,cache_matches_audio,transcript_path,write_srt,picture_beats,scene_key,scene_usage
import review_bridge as b
from asset_storage import ensure_media_reference
from external_inputs import import_inputs
from music_bed import prepare_music_bed
from opening_preferences import OpeningPreferences, load_preferences
from subtitle_core import read_srt,validate,build_cues,write_cues,frame_captions,caption_positions
from live_subtitles import publish
BASE=ROOT.parent

def voice(batch):
    if batch.data.get('input_mode','external')=='external':raise ValueError('外部配音模式：请使用 import 阶段，不生成新配音')
    OUT=batch.audio_dir
    OUT.mkdir(parents=True,exist_ok=True)
    existing={item['project']:item for item in load(batch.plan_path)} if batch.plan_path.exists() else {}
    sys.path.insert(0,str(BASE/'12-配音'))
    from make_two_voiceovers import generate,direction,reference_hash
    SCRIPTS=load(batch.scripts_path)
    plans=[]
    for sequence,(num,title,lines) in enumerate(SCRIPTS,1):
     project='LongmenTrial'+str(num).zfill(2);project_number(project);text=''.join(x.rstrip('。！？')+'。' for x in lines);fields={'text':text,'language':'Chinese','engine':'voxcpm2','instruct':direction,'num_step':'10','guidance_scale':'2.0','seed':'2137','stream':'false','postprocess_output':'false'}
     basename=batch.basename(sequence,title);master=OUT/(basename+'.wav')
     old=existing.get(project,{})
     reusable=old.get('request')==fields and old.get('reference_sha256')==reference_hash and Path(old.get('master','')).is_file() and sha(old['master'])==old.get('master_sha256')
     if reusable:ensure_media_reference(old['master'],master)
     plan={'project':project,'file':old.get('file',project+'.tsx'),'title':title,'basename':basename,'sequence':sequence,'lines':lines,'full_text':text,'master':str(master),'request':fields,'reference_sha256':reference_hash,'_reuse_voice':reusable};plans.append(plan)
     (batch.scripts_path.parent/(basename+'.txt')).write_text('\n'.join(lines)+'\n',encoding='utf-8')
    save(batch.plan_path,plans)
    for plan in plans:
     master=Path(plan['master']);print('VOICE_START',plan['project'],flush=True)
     if not plan.pop('_reuse_voice',False):
      audio=generate(plan['request']);temp=master.with_suffix('.wav.tmp');temp.write_bytes(audio);temp.replace(master)
     with wave.open(str(master),'rb') as w:plan['duration']=w.getnframes()/w.getframerate();plan['sample_rate']=w.getframerate()
     plan['master_sha256']=hashlib.sha256(master.read_bytes()).hexdigest();save(batch.plan_path,plans);print('VOICE_DONE',plan['project'],round(plan['duration'],2),flush=True)
    return plans

def asr(batch):
    out=batch.audio_dir
    plans=load(batch.plan_path)
    if any('duration' not in plan for plan in plans):raise ValueError('先完成整段配音，再生成时间戳')
    fingerprint_file=out/'配音时间戳来源.json'
    fingerprints=load(fingerprint_file) if fingerprint_file.exists() else {}
    for p in plans:
     if p.get('input_mode')=='external':continue
     dest=transcript_path(batch,p)
     if cache_matches_audio(dest,p['master'],fingerprints):continue
     boundary='asr-'+uuid.uuid4().hex;parts=[]
     for k,v in {'model':'faster-whisper','language':'zh','response_format':'verbose_json','timestamp_granularities[]':'word'}.items():parts.append(('--'+boundary+'\r\nContent-Disposition: form-data; name="'+k+'"\r\n\r\n'+v+'\r\n').encode())
     parts.extend([('--'+boundary+'\r\nContent-Disposition: form-data; name="file"; filename="narration.wav"\r\nContent-Type: audio/wav\r\n\r\n').encode(),Path(p['master']).read_bytes(),('\r\n--'+boundary+'--\r\n').encode()])
     print('ASR_START',p['project'],flush=True);req=urllib.request.Request('http://127.0.0.1:3900/v1/audio/transcriptions',data=b''.join(parts),headers={'Content-Type':'multipart/form-data; boundary='+boundary})
     try:
      with urllib.request.urlopen(req,timeout=300)as r:d=json.load(r)
     except urllib.error.HTTPError as e:raise RuntimeError(e.read().decode()[:1000])
     save(dest,d);fingerprints[dest.name]=sha(p['master']);save(fingerprint_file,fingerprints);print('ASR_DONE',p['project'],flush=True)

def reserved_for_opening(group, minimum_score):
    score = (group.get('ranking') or {}).get('score')
    return score is not None and score >= minimum_score


def order_shot_groups(candidates, groups, occupied, opening, preferences=None):
    ordered = sorted(candidates, key=lambda ident: scene_usage(groups[ident], occupied))
    if opening and preferences:
        ordered = preferences.ordered(ordered, groups)
    if opening:
        def opening_priority(ident):
            ranking = groups[ident].get('ranking') or {}
            score = ranking.get('score')
            return score if ranking.get('manual') and score is not None else -1

        ordered.sort(key=opening_priority, reverse=True)
    return ordered


def choose_shot(ids, groups, fallback_ids, frames, occupied, used, opening, reserve_score, preferences):
    def allowed(ident):
        return scene_key(groups[ident]) not in used and not (
            reserve_score is not None and reserved_for_opening(groups[ident], reserve_score)
        )

    # Keep the entire directed shortlist until we know which groups can fill this slot.
    available = {
        ident: clip for ident in ids if ident in groups and allowed(ident)
        if (clip := b.available_clip(groups[ident], frames, occupied)) is not None
    }
    if available:
        selected = order_shot_groups(available, groups, occupied, opening, preferences)[0]
        return selected, available[selected]

    # The library fallback can be large. Probe in order and stop at the first usable window.
    fallback = (ident for ident in fallback_ids if ident not in ids and allowed(ident))
    for ident in order_shot_groups(fallback, groups, occupied, opening, preferences):
        clip = b.available_clip(groups[ident], frames, occupied)
        if clip is not None:
            return ident, clip
    return None


def plan(batch, projects=None, selection_mode=None, release_projects=(), persist=True):
    mode = selection_mode or batch.data.get('selection_mode', 'score')
    if mode not in ('score', 'preference'):
        raise ValueError('selection_mode 须为 score 或 preference')
    reserve_score = batch.rules['opening_reserve_score']
    plans = load(batch.plan_path)
    if projects:
        plans = [item for item in plans if item['project'] in projects]
        if len(plans) != len(set(projects)):
            raise ValueError('指定项目不在配音计划中')
    choices = load(batch.choices_path)
    cached = {group['id']: group for group in load(ROOT / 'director-state.json')['groups']}
    state = b.request('/api/state')
    groups = {
        ident: group for group in state['groups']
        for ident in [group['id']] + group.get('original_ids', [])
    }
    occupied = b.live_usage_intervals(ignore_projects=release_projects)
    preferences = OpeningPreferences(load_preferences(ROOT), state['groups']) if mode == 'preference' else None
    by_category = {}
    for group in state['groups']:
        category = (group.get('ranking') or {}).get('scene_type')
        by_category.setdefault(category, []).append(group['id'])

    for item in plans:
        project = item['project']
        if sha(item['master']) != item['master_sha256']:
            raise ValueError('原声已变化，请重新导入：' + project)
        subtitle = Path(item.get('subtitle_path', batch.audio_dir / (item['basename'] + '.srt')))
        if subtitle.exists():
            cues = read_srt(subtitle)
        else:
            if item.get('input_mode') == 'external':
                raise ValueError('外部SRT缺失，请补齐后重新导入')
            fingerprints = load(batch.audio_dir / '配音时间戳来源.json')
            transcript = transcript_path(batch, item)
            if not cache_matches_audio(transcript, item['master'], fingerprints):
                raise ValueError('时间戳与原声不匹配，请先运行asr')
            cues = build_cues(item, load(transcript))
            write_cues(subtitle, cues)
        validate(cues, item['lines'], item['duration'])
        positions = caption_positions(cues)
        rows = []
        offset = 0
        for text in item['lines']:
            length = len(re.findall(r'[\u4e00-\u9fffA-Za-z0-9]', text))
            rows.append({
                'text': text.rstrip('。'), 'start': positions[offset][0],
                'end': positions[offset + length - 1][1], 'offset': offset, 'length': length,
            })
            offset += length
        total = math.ceil(item['duration'] * 30) + batch.rules['tail_frames']
        clips = []
        used = set()
        speech_frames = [round(t[0] * 30) for t in positions.values()]
        beats = picture_beats(rows, choices_for(choices, project), total, batch.rules)
        for i, beat in enumerate(beats):
            opening = i == 0
            cuts = shot_windows(
                beat['start'], beat['end'], len(beat['ids']), speech_frames, batch.rules, opening=opening,
            )
            ids = list(dict.fromkeys(
                groups[ident]['id'] if ident in groups else ident for ident in beat['ids']
            ))
            if opening and preferences:
                scenes = {
                    (groups[ident].get('ranking') or {}).get('scene_type')
                    for ident in ids if ident in groups
                }
                ids.extend(
                    group['id'] for group in state['groups']
                    if group['id'] not in ids and preferences.promotions[group['key']] > 0
                    and (group.get('ranking') or {}).get('scene_type') in scenes
                    and any(b.eligible_video(member) for member in group['members'])
                )
            if not ids:
                raise ValueError('请为该语意段配置候选场景')

            for j, (start, end) in enumerate(zip(cuts, cuts[1:])):
                anchor = ids[min(j, len(ids) - 1)]
                anchor_group = groups.get(anchor) or cached.get(anchor) or {}
                category = (anchor_group.get('ranking') or {}).get('scene_type', '双人私汤氛围')
                duration = end - start
                found = choose_shot(
                    ids, groups, by_category.get(category, ()), duration, occupied, used,
                    opening, reserve_score if start * 2 >= total else None, preferences,
                )
                if found is None:
                    raise ValueError(f'{project} 第 {len(clips) + 1} 镜缺少符合语义和时长的素材，请补充导演选镜')
                ident, (member, trim, _) = found
                group = groups[ident]
                family = scene_key(group)
                used.add(family)
                occupied.setdefault(member['path'].casefold(), []).append((trim / 30, (trim + duration) / 30))
                clips.append({
                    'group': ident, 'group_key': group['key'], 'family_id': family, 'path': member['path'],
                    'trim': trim, 'from': start, 'duration': duration,
                    'scene': (group.get('ranking') or {}).get('scene_type', ''),
                    'beat': i + 1, 'narration': beat['row']['text'],
                })

        assert len(used) == len(clips)
        assert all(clip['duration'] >= 21 for clip in clips)
        item.update(
            total_frames=total, clips=clips, captions=frame_captions(cues), subtitle_path=str(subtitle),
            subtitle_sha256=sha(subtitle), selection_mode=mode,
        )
        print(project, len(clips), 'shots', round(total / 30, 2), 'sec', flush=True)
    if persist:
        previous = load(batch.edit_path) if batch.edit_path.exists() else []
        selected = {item['project'] for item in plans}
        combined = [item for item in previous if item['project'] not in selected] + plans
        save(batch.edit_path, sorted(combined, key=lambda item: project_number(item['project'])))
    return plans


def picture_nodes(plan,meta):
    nodes=[]
    for i,c in enumerate(plan['clips'],1):
        asset='assets/batch-'+hashlib.sha256(c['path'].casefold().encode()).hexdigest()[:18]+'.mp4'
        ensure_media_reference(c['path'],ROOT/'public'/asset)
        meta['asset_sources'][asset]=c['path']
        name=f'{i:02d} · {c["group"]} · {c["scene"]}'
        nodes.append(f'<Video name={{{json.dumps(name,ensure_ascii=False)}}} src={{staticFile("{asset}")}} from={{{c["from"]}}} durationInFrames={{{c["duration"]}}} trimBefore={{{c["trim"]}}} premountFor={{30}} muted style={{{{width:"100%",height:"100%",objectFit:"cover"}}}} />')
    return '\n'.join(nodes)


def reedit(batch,projects,selection_mode=None):
    if not projects:raise ValueError('重剪须指定工程')
    fingerprints={name:sha(ROOT/'src'/(name+'.tsx')) for name in projects}
    previous=load(batch.edit_path)
    metadata={p['project']:p for p in previous}
    planned=plan(batch,projects,selection_mode,release_projects=projects,persist=False)
    plans=[{**metadata.get(p['project'],{}),**p} for p in planned]
    result=apply_reedit(plans,fingerprints)
    selected={p['project'] for p in plans}
    save(batch.edit_path,sorted([p for p in previous if p['project'] not in selected]+plans,key=lambda p:project_number(p['project'])))
    return result


def apply_reedit(plans,fingerprints):
    meta={'asset_sources':{}}
    artifacts=[{'project':p['project'],'before_hash':fingerprints[p['project']],
                'picture_nodes':picture_nodes(p,meta),'clip_paths':[c['path'] for c in p['clips']]}
               for p in plans]
    history=api('/history')
    return api('/pipeline/reedit',{'artifacts':artifacts,'asset_sources':meta['asset_sources']},history['token'])


def attach(batch, projects=None):
    plans=load(batch.edit_path)
    if projects:
        plans=[p for p in plans if p['project'] in projects]
        if len(plans)!=len(set(projects)):raise ValueError('指定项目尚无剪辑计划')
    # Check every target before linking assets; existing timelines are never overwritten.
    for p in plans:
        project_number(p['project'])
        if p['file']!=p['project']+'.tsx':raise ValueError('项目文件名与编号不一致')
        if (ROOT/'src'/p['file']).exists():raise ValueError('时间线已存在，保留人工修改：'+p['project'])
    public=ROOT/'public/assets'
    meta={'asset_sources':{}}
    artifacts=[]
    for p in plans:
        nodes=[picture_nodes(p,meta)]
        subtitle_path = Path(p.get('subtitle_path') or batch.audio_dir / (p['basename'] + '.srt'))
        subtitle_asset = f'subtitles/{p["project"]}.json'
        publish(ROOT/'public'/subtitle_asset, subtitle_path, p['total_frames'], 30)
        captions = f'<LiveSubtitles src={{staticFile("{subtitle_asset}")}} fontSize={{spokenSubtitleFontSize}} />'
        cover = (batch.data.get('cover_map') or {}).get(str(p['sequence']), {})
        cover_props = ''.join(
            f' {prop}={{{json.dumps(cover[prop], ensure_ascii=False)}}}'
            for prop in ('layoutId', 'lead', 'details') if prop in cover
        )
        cover_title = json.dumps(cover.get('title', p['title']), ensure_ascii=False)
        accents = (batch.data.get('picture_accents') or {}).get(str(p['sequence']), [])
        accent_import = 'import {PictureAccents} from "./PictureAccents";\n' if accents else ''
        accent_node = f'<PictureAccents cues={{{json.dumps(accents, ensure_ascii=False)}}} />\n' if accents else ''
        voice=p['basename']+Path(p['master']).suffix
        ensure_media_reference(p['master'],public/voice)
        music_name=p['basename']+'.music.wav'
        music_master=batch.audio_dir/music_name
        music_reference=public/music_name
        linked=music_master.exists() and music_reference.exists() and os.path.samefile(music_master,music_reference)
        prepare_music_bed(batch,p)
        if linked and not os.path.samefile(music_master,music_reference):
            music_reference.unlink()
        ensure_media_reference(music_master,music_reference)
        source=accent_import+'import {AbsoluteFill,Track,staticFile} from "remotion";\nimport {Video,Audio} from "@remotion/media";\nimport {LiveSubtitles,spokenSubtitleFontSize} from "./LiveSubtitles";\nimport {OpeningCover} from "./OpeningCover";\nimport {ReviewFrameReporter} from "./MaterialReview";\nexport const '+p['project']+':React.FC=()=> (\n<AbsoluteFill style={{backgroundColor:"#161b20"}}>\n<ReviewFrameReporter/>\n<Track name="画面镜头">\n'+'\n'.join(nodes)+'\n</Track>\n'+accent_node+'<Track name="字幕">\n<OpeningCover title={'+cover_title+'} sequence={'+str(p["sequence"])+'} productionName={'+json.dumps(p["basename"],ensure_ascii=False)+'}'+cover_props+'/>\n'+captions+'\n</Track>\n<Track name="口播配音">\n<Audio name="完整原声 · 剪辑基准" src={staticFile("assets/'+voice+'")} from={0} durationInFrames={'+str(math.ceil(p['duration']*30))+'} premountFor={30} volume={1}/>\n</Track>\n<Track name="原创配乐">\n<Audio name="背景配乐" src={staticFile("assets/'+music_name+'")} from={0} durationInFrames={'+str(p['total_frames'])+'} premountFor={30} volume={1}/>\n</Track>\n</AbsoluteFill>\n);\n'
        artifacts.append({'project':p['project'],'duration':p['total_frames'],'source':source,'basename':p['basename'],'title':p['title'],'delivery_dir':str(batch.delivery_dir),'subtitle_path':str(subtitle_path),'clip_paths':[c['path'] for c in p['clips']]})

    previous=load(batch.edit_path);selected={p['project'] for p in plans}
    save(batch.edit_path,sorted([p for p in previous if p['project'] not in selected]+plans,key=lambda p:project_number(p['project'])))
    history=api('/history')
    result=api('/pipeline/attach',{'artifacts':artifacts,'asset_sources':meta['asset_sources']},history['token'])
    save(batch.out/'工程'/'已接入时间线.json',result)
    return result


def api(path,payload=None,token=None):
    headers={'Content-Type':'application/json'}
    if token:headers['X-Studio-Token']=token
    request=urllib.request.Request('http://127.0.0.1:9155'+path,data=json.dumps(payload).encode() if payload is not None else None,headers=headers)
    try:
        with urllib.request.urlopen(request,timeout=120)as response:return json.load(response)
    except urllib.error.HTTPError as error:raise ValueError(json.load(error).get('error',str(error)))

def status(batch):
    plans=load(batch.plan_path) if batch.plan_path.exists() else []
    return {'batch':str(batch.config),'projects':len(load(batch.scripts_path)),
            'complete_voices':sum('duration'in p and Path(p['master']).exists()for p in plans),
            'word_timestamps':sum(transcript_path(batch,p).exists()for p in plans),
            'subtitles':sum((batch.audio_dir/(p['basename']+'.srt')).exists()for p in plans if p.get('basename')),
            'input_mode':batch.data.get('input_mode','external'),
            'edit_plan':batch.edit_path.exists(),
            'existing_timelines':sum((ROOT/'src'/p['file']).exists()for p in plans)}

def run(config,stage='status',projects=None,selection_mode=None):
    config=Path(config)
    if config.is_dir():config=config/'批次配置.json'
    batch=Batch(config)
    if batch.rules['fps']!=30:raise ValueError('当前工程统一使用30fps')
    if stage=='status':return status(batch)
    if batch.data.get('locked'):raise ValueError('此批次已完成并锁定；新制作请建立新日期和新编号的批次')
    if stage=='reedit':
        reedit(batch,projects,selection_mode)
        return status(batch)
    external=batch.data.get('input_mode','external')=='external'
    steps={'import':[import_inputs],'voice':[voice],'asr':[asr],'plan':[plan],'attach':[attach],'finish':([import_inputs,plan] if external else [asr,plan]),'all':([import_inputs,plan,attach] if external else [voice,asr,plan,attach])}
    for function in steps[stage]:
        if function is plan:function(batch,projects,selection_mode)
        elif function is attach:function(batch,projects)
        else:function(batch)
    return status(batch)

def legacy_main(batch_name,stage):
    raise SystemExit('旧批次已归档，历史入口停用。请使用 batch_pipeline.py 和制片厂内的新批次配置；已完成批次无需重新生成。')

def main():
    parser=argparse.ArgumentParser(description='共用批量剪辑程序；默认只显示状态，不生成或覆盖时间线')
    parser.add_argument('batch',help='批次配置文件或批次目录')
    parser.add_argument('--stage',choices=['status','import','voice','asr','plan','attach','reedit','finish','all'],default='status')
    parser.add_argument('--projects',nargs='+',help='仅处理指定工程编号，如LongmenTrial21；不复制批次程序或文案')
    parser.add_argument('--selection-mode',choices=['score','preference'],help='开头优先人工评分，可加用手动换镜偏好')
    args=parser.parse_args()
    print(json.dumps(run(args.batch,args.stage,args.projects,args.selection_mode),ensure_ascii=False))

if __name__=='__main__':main()
