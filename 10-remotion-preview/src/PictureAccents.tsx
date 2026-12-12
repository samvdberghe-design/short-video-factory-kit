import {Track, useVideoConfig} from 'remotion';
import {EditableText} from './EditableText';
import {font} from './coverLayouts';
import './CoverFont';

type Cue = {text: string; start: number; end: number; color: string};

export const PictureAccents: React.FC<{cues: readonly Cue[]}> = ({cues}) => {
  const {durationInFrames, fps} = useVideoConfig();

  return (
    <Track name="画面花字">
      {cues.map(({text, start, end, color}) => {
        const from = Math.max(Math.round(5 * fps / 30), Math.round(start * durationInFrames));
        const to = Math.min(durationInFrames, Math.round(end * durationInFrames));
        return (
          <EditableText key={start} name={text.replace(/\n/g, ' ')}
            from={from} durationInFrames={to - from}
            style={{
              position: 'absolute', top: 360, left: 72, right: 72,
              fontFamily: font, fontSize: 58, fontWeight: 900, color,
              WebkitTextStroke: '8px #1d2330', paintOrder: 'stroke fill',
              textAlign: 'center', whiteSpace: 'pre-line', lineHeight: 1.2,
            }}>
            {text}
          </EditableText>
        );
      })}
    </Track>
  );
};
