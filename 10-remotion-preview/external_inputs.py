"""Import approved scripts plus existing audio/SRT without TTS, ASR or media copies."""
import wave
from pathlib import Path
from pipeline_core import load,save,sha
from subtitle_core import read_srt,validate


def import_inputs(batch):
    previous={p['project']:p for p in load(batch.plan_path)} if batch.plan_path.exists() else {}
    plans=[]
    for sequence,(number,title,lines) in enumerate(load(batch.scripts_path),1):
        base=batch.basename(sequence,title);project=f'LongmenTrial{number:02d}'
        choices=[p for ext in ('.wav','.mp3','.m4a','.flac') if (p:=batch.audio_dir/(base+ext)).is_file()]
        if len(choices)!=1:raise ValueError(base+'：需要唯一同名音频（WAV/MP3/M4A/FLAC）')
        master=choices[0]
        if master.suffix=='.wav':
            with wave.open(str(master),'rb') as stream:duration=stream.getnframes()/stream.getframerate();rate=stream.getframerate()
        else:
            import review_bridge
            duration=review_bridge.duration(str(master));rate=None
        srt=batch.audio_dir/(base+'.srt');cues=read_srt(srt)
        warnings=validate(cues,lines,duration)
        old=previous.get(project,{})
        plans.append({**old,'project':project,'file':project+'.tsx','title':title,'basename':base,'sequence':sequence,
                      'lines':lines,'full_text':'\n'.join(lines),'master':str(master),'master_sha256':sha(master),
                      'duration':duration,'sample_rate':rate,'input_mode':'external','subtitle_path':str(srt),
                      'subtitle_sha256':sha(srt),'subtitle_warnings':warnings})
    # All items must pass before replacing metadata. Original audio and SRT are never written.
    save(batch.plan_path,plans)
    return plans
