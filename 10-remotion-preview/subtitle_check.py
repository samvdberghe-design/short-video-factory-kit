"""Validate through the same subtitle rules used by import and editing."""
import sys
from pathlib import Path
from pipeline_core import load
from subtitle_core import read_srt,validate

def main():
    folder=Path(sys.argv[1]);report=[];failures=0
    for p in load(folder/'制作计划.json'):
        try:
            cues=read_srt(folder/(p['basename']+'.srt'));warnings=validate(cues,p['lines'],p['duration'])
            report.append(p['basename']+'：通过'+('；'+'；'.join(warnings) if warnings else ''))
        except (ValueError,OSError) as error:failures+=1;report.append(p['basename']+'：失败 '+str(error))
    work=folder/'_工作文件';work.mkdir(exist_ok=True);(work/'_srt_check.txt').write_text('\n'.join(report),encoding='utf-8')
    print('\n'.join(report));return 1 if failures else 0

if __name__=='__main__':raise SystemExit(main())
