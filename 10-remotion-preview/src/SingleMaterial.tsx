import type {ReactElement} from 'react';
import type {VideoProps} from '@remotion/media';
import {Freeze, useVideoConfig} from 'remotion';
import {EditableText} from './EditableText';
import './CoverFont';
import {font} from './coverLayouts';
import {fullLengthCopyLayouts, type FullLengthCopyLayout} from './FullLengthCopyLayouts';

export const SingleMaterial: React.FC<{
  readonly children: ReactElement<VideoProps>;
  readonly holdFrames: number;
}> = ({children, holdFrames}) => {
  const {fps} = useVideoConfig();
  if (holdFrames <= 0) return children;
  const {from = 0, durationInFrames = 1} = children.props;
  const endFrame = (from + durationInFrames) * fps / 30;

  return (
    <Freeze frame={endFrame - 1} active={(frame) => frame >= endFrame}>
      {children}
    </Freeze>
  );
};

export const FullLengthCopy: React.FC<{
  readonly children: string;
  readonly number: string;
  readonly top: number;
  readonly layout?: FullLengthCopyLayout;
}> = ({children, number, top, layout}) => {
  const {durationInFrames} = useVideoConfig();
  const lines = children.split('\n');
  const lineWidth = Math.max(1, ...lines.map(line => [...line].length));
  const selectedLayout = layout ? fullLengthCopyLayouts[layout] : undefined;
  const styledLayout = selectedLayout?.lines.length === lines.length ? selectedLayout : undefined;

  return (
    <>
      <div style={{
        position: 'absolute', top: 278, right: 80, color: '#fffdf2',
        backgroundColor: '#151714d9', padding: '7px 14px', borderRadius: 5,
        fontFamily: font, fontSize: 34, fontWeight: 900, lineHeight: 1.1,
      }}>{number}</div>
      <EditableText name="整段文案" from={0} durationInFrames={durationInFrames} style={styledLayout ? {
        position: 'absolute', top: styledLayout.top, left: 94, right: 94,
        display: 'flex', flexDirection: 'column', alignItems: 'center', gap: styledLayout.gap,
        fontFamily: font, fontWeight: 900, lineHeight: 1.19,
      } : {
        position: 'absolute', left: 80, top, maxWidth: 920,
        color: '#fffdf2', backgroundColor: '#141713c9', borderRadius: 14,
        padding: '30px 34px', boxSizing: 'border-box',
        fontFamily: font, fontSize: Math.min(56, Math.floor(850 / lineWidth)),
        fontWeight: 900, lineHeight: 1.42, whiteSpace: 'pre-wrap',
      }}>
        {styledLayout ? styledLayout.lines.map((line, index) => (
          <span key={index} style={{
            display: 'block', whiteSpace: 'nowrap',
            fontSize: Math.min(line.size, 805 / Math.max(1, [...lines[index]].length)),
            alignSelf: line.align,
            marginTop: line.spaceBefore,
            transform: line.angle ? `rotate(${line.angle}deg)` : undefined,
            ...line.textStyle,
          }}>{lines[index]}</span>
        )) : children}
      </EditableText>
    </>
  );
};
