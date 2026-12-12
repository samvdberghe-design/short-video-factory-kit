"""Compatibility CLI for the shared subtitle module. Existing SRT stays unchanged."""
import argparse
from pathlib import Path
from pipeline_core import load,sha,cache_matches_audio
from subtitle_core import read_srt,validate,build_cues,write_cues

def main():
    parser=argparse.ArgumentParser();parser.add_argument('audio_dir');parser.add_argument('numbers',nargs='*');args=parser.parse_args()
    folder=Path(args.audio_dir);plans=load(folder/'制作计划.json');report=[]
    for p in plans:
        if args.numbers and str(p.get('number',p.get('sequence'))) not in args.numbers:continue
        target=folder/(p['basename']+'.srt')
        if target.exists():
            cues=read_srt(target);validate(cues,p['lines'],p['duration']);report.append(p['basename']+'：保留已有SRT');continue
        if p.get('input_mode')=='external':raise ValueError('外部SRT缺失，不自动重建')
        words=folder/(p['basename']+'.words.json');fingerprints=load(folder/'配音时间戳来源.json')
        if not cache_matches_audio(words,p['master'],fingerprints):raise ValueError('配音与时间戳不匹配')
        cues=build_cues(p,load(words));write_cues(target,cues);report.append(p['basename']+'：已生成')
    work=folder/'_工作文件';work.mkdir(exist_ok=True);(work/'_srt_preview.txt').write_text('\n'.join(report),encoding='utf-8')
    print('\n'.join(report));return 0

if __name__=='__main__':raise SystemExit(main())
