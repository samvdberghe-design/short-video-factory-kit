import {useEffect, useState} from 'react';
import {watchStaticFile} from '@remotion/studio';
import {getRemotionEnvironment, useDelayRender, useVideoConfig} from 'remotion';
import {EditableText} from './EditableText';

type Captions = {
  fps: number;
  cues: {text: string; from: number; duration: number}[];
};

export const spokenSubtitleFontSize = 66;

const style: React.CSSProperties = {
  paintOrder: 'stroke fill', WebkitTextStroke: '8px #000000',
  position: 'absolute', left: 60, top: 1176, width: 960,
  fontFamily: 'Microsoft YaHei', fontSize: 54, fontWeight: 900,
  color: '#ffffff', lineHeight: 1.25, textShadow: '0px 2px 0px #000000',
  whiteSpace: 'pre', textAlign: 'center',
};

export const LiveSubtitles: React.FC<{src: string; fontSize?: number}> = ({src, fontSize}) => {
  const {fps} = useVideoConfig();
  const {delayRender, continueRender, cancelRender} = useDelayRender();
  const [captions, setCaptions] = useState<Captions | null>(null);
  const {isStudio, isRendering} = getRemotionEnvironment();

  useEffect(() => {
    let request: AbortController | undefined;
    const handle = isRendering ? delayRender('读取已冻结的字幕') : null;
    const load = async () => {
      request?.abort();
      const controller = new AbortController();
      request = controller;
      try {
        const response = await fetch(src, {cache: 'no-store', signal: controller.signal});
        if (!response.ok) throw new Error(`字幕读取失败 (${response.status})`);
        const payload: Captions = await response.json();
        if (controller.signal.aborted) return;
        setCaptions(payload);
        if (handle !== null) continueRender(handle);
      } catch (error) {
        if (controller.signal.aborted) return;
        if (isRendering) cancelRender(error);
        else console.error(error);
      }
    };
    const watcher = isStudio ? watchStaticFile(src, (file) => { if (file) void load(); }) : null;
    void load();
    return () => {
      watcher?.cancel();
      request?.abort();
      if (handle !== null) continueRender(handle);
    };
  }, [src, isStudio, isRendering, delayRender, continueRender, cancelRender]);

  if (!captions) return null;
  const scale = fps / captions.fps;
  return captions.cues.map(cue => (
    <EditableText key={cue.from}
      name={cue.text} from={Math.round(cue.from * scale)}
      durationInFrames={Math.round((cue.from + cue.duration) * scale) - Math.round(cue.from * scale)}
      premountFor={fps} style={fontSize === undefined ? style : {
        ...style, fontSize, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere',
      }}>
      {cue.text}
    </EditableText>
  ));
};
