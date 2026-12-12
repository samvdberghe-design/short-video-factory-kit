"""Split long picture shots without touching captions or audio; bridge transaction owns undo."""
import hashlib,json,math
from pathlib import Path
from pipeline_core import load, scene_key
from asset_storage import ensure_media_reference
from subtitle_core import read_srt


def shorten_shots(bridge,payload):
    b=bridge;rules=load(b.ROOT/'batch_rules.json');maximum=rules['ordinary_max_frames'];minimum=rules['ordinary_min_frames']
    projects=payload['projects'];state=b.request('/api/state');meta=b.mapping();occupied=b.live_usage_intervals()
    groups={m['path'].casefold():g for g in state['groups'] for m in g['members']}
    eligible=[]
    for g in state['groups']:
        members=[m for m in g['members'] if m['effective']=='A' and m['human'] and not m['source_changed'] and not m['cg_suspicion'] and (m.get('aspect')or{}).get('aspect_bucket')=='9:16' and not b.is_discarded(m['path'])]
        if members:eligible.append((g,members))
    def original(asset):
        return meta.get('asset_sources',{}).get(asset) or next((p for p,n in meta.get('assets',{}).items() if 'assets/'+n==asset),None)
    edits=[];report=[];previous=getattr(b.CURRENT_PROJECT,'source',None)
    try:
        for project in projects:
            path=b.PROJECTS[project];b.CURRENT_PROJECT.source=path;timeline=b.inspect();source=path.read_bytes().decode('utf-8')
            utf16=source.encode('utf-16-le');position=lambda n:len(utf16[:n*2].decode('utf-16-le'))
            used={scene_key(groups[p.casefold()]) for c in timeline['clips'] if (p:=original(c['src'])) and p.casefold() in groups}
            source_edits=[];serial=0
            # Existing SRT only proposes picture cuts; its text and timing are never changed.
            entry=meta.get('production_names',{}).get(project,{});cue_frames=[]
            if entry:
                srt=Path(entry['delivery_dir']).parent/'02-配音'/(entry['basename']+'.srt')
                if srt.exists():cue_frames=[round(c['start']*30) for c in read_srt(srt)]
            for clip in timeline['clips']:
                count=math.ceil(clip['duration']/maximum);cuts=[clip['from']]
                for i in range(1,count):
                    low=cuts[-1]+minimum;high=clip['from']+clip['duration']-(count-i)*minimum
                    ideal=clip['from']+round(clip['duration']*i/count)
                    candidates=[x for x in cue_frames if low<=x<=high]
                    cut=min(candidates,key=lambda x:abs(x-ideal)) if candidates else max(low,min(high,ideal))
                    cuts.append(cut)
                cuts.append(clip['from']+clip['duration'])
                oldpath=original(clip['src']);oldgroup=groups.get((oldpath or '').casefold(),{});category=(oldgroup.get('ranking')or{}).get('scene_type')
                nodes=[]
                for index,(start,end) in enumerate(zip(cuts,cuts[1:])):
                    serial+=1;changes={'from':str(start),'durationInFrames':str(end-start)}
                    name=clip['name'];asset=clip['src'];trim=clip['trim']
                    if index:
                        found=None
                        ordered=sorted(eligible,key=lambda gm:((gm[0].get('ranking')or{}).get('scene_type')==category,(gm[0].get('ranking')or{}).get('score',0)),reverse=True)
                        # First split in the pilot: tea/legs scene is a suitable contrasting detail.
                        if project=='LongmenTrial21' and clip['from']==62:
                            ordered.sort(key=lambda gm:gm[0]['id']!='F0255-01')
                        for g,members in ordered:
                            if scene_key(g) in used:continue
                            for m in members:
                                for a,z in b.unused_windows(m['path'],occupied):
                                    t=math.ceil(a*30-1e-7)
                                    if (t+end-start)/30<=z+1e-6:found=(g,m,t);break
                                if found:break
                            if found:break
                        if not found:raise ValueError('没有足够的未用实拍感素材：'+project)
                        g,m,trim=found;used.add(scene_key(g));occupied.setdefault(m['path'].casefold(),[]).append((trim/30,(trim+end-start)/30))
                        asset='assets/pacing-'+hashlib.sha256(m['path'].casefold().encode()).hexdigest()[:18]+'.mp4'
                        ensure_media_reference(m['path'],b.ROOT/'public'/asset);meta.setdefault('asset_sources',{})[asset]=m['path']
                        name=f"{g['id']} · {(g.get('ranking')or{}).get('scene_type','补充画面')}"
                        report.append({'project':project,'original_from':clip['from'],'cut':start,'new_group':g['id'],'source':m['path'],'trim':trim})
                        changes.update(src='staticFile('+json.dumps(asset,ensure_ascii=False)+')',trimBefore=str(trim))
                        if 'playbackRate' in clip['attrs']:changes['playbackRate']='1'
                    tail=name.split(' · ',1)[-1] if name[:2].isdigit() else name
                    changes['name']=json.dumps(f'{serial:02d} · {tail}',ensure_ascii=False)
                    node=source[position(clip['start']):position(clip['end'])];base=position(clip['start']);local=[]
                    for key,value in changes.items():
                        attr=clip['attrs'][key];local.append((position(attr['start'])-base,position(attr['end'])-base,key+'={'+value+'}'))
                    for a,z,value in sorted(local,reverse=True):node=node[:a]+value+node[z:]
                    nodes.append(node)
                source_edits.append((position(clip['start']),position(clip['end']),'\n'.join(nodes)))
            for a,z,value in reversed(source_edits):source=source[:a]+value+source[z:]
            edits.append((path,timeline['hash'],source))
        if b.request('/api/state')['revision']!=state['revision']:raise ValueError('分类刚发生变化，请重新执行')
        for path,expected,_ in edits:
            if hashlib.sha256(path.read_bytes()).hexdigest()!=expected:raise ValueError('时间线已更新，未覆盖人工修改')
        b.MAPPING.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
        for path,_,source in edits:path.write_text(source,encoding='utf-8')
        return {'split_shots':len(report),'projects':projects,'changes':report}
    finally:
        if previous is None:
            if hasattr(b.CURRENT_PROJECT,'source'):del b.CURRENT_PROJECT.source
        else:b.CURRENT_PROJECT.source=previous
