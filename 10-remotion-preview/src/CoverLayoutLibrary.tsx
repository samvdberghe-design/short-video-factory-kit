import {AbsoluteFill, Composition, Folder, Sequence, Track, useVideoConfig} from 'remotion';
import {CoverArtwork} from './OpeningCover';
import {coverLayouts, font, getCoverLayout, type CoverLayoutId} from './coverLayouts';

const CoverLayoutPreview: React.FC<{layoutId: CoverLayoutId}> = ({layoutId}) => {
  const {label, reference, example} = getCoverLayout(layoutId);

  return (
    <AbsoluteFill style={{background: 'linear-gradient(150deg, #415b5d, #29353c 49%, #24242c)'}}>
      <div style={{position: 'absolute', top: 240, bottom: 240, left: 0, right: 0, borderBlock: '2px dashed #ffffff70'}}/>
      <CoverArtwork title={example?.title ?? '低电量人'} layoutId={layoutId} lead={example?.lead} details={example?.details}/>
      <div style={{
        position: 'absolute', left: 74, right: 74, bottom: 78, fontFamily: font,
        color: '#fffdf5', fontSize: 42, lineHeight: 1.45,
      }}>
        <div>{layoutId} · {label}</div>
        <div style={{color: '#cfdae0', fontSize: 28}}>{reference} · 中央 3:4 安全区</div>
      </div>
    </AbsoluteFill>
  );
};

const FRAMES_PER_LAYOUT = 90;

const CoverLayoutTimeline: React.FC<{name: string; layoutIds: readonly CoverLayoutId[]}> = ({name, layoutIds}) => {
  const {fps} = useVideoConfig();

  return (
    <Track name={name}>
      {layoutIds.map((id, index) => (
        <Sequence
          key={id}
          name={`${id} ${getCoverLayout(id).label}`}
          from={index * FRAMES_PER_LAYOUT}
          durationInFrames={FRAMES_PER_LAYOUT}
          premountFor={fps}
        >
          <CoverLayoutPreview layoutId={id}/>
        </Sequence>
      ))}
    </Track>
  );
};

const groups = [
  {id: 'CoverLayoutLibrary', name: '原有版式', layouts: coverLayouts.slice(0, 12)},
  {id: 'CoverLayoutFirstTier', name: '第一梯队', layouts: coverLayouts.slice(12, 17)},
  {id: 'CoverLayoutSecondTier', name: '第二梯队', layouts: coverLayouts.slice(17)},
];

export const CoverLayoutLibrary = () => (
  <Folder name="封面版式库">
    {groups.map(({id, name, layouts}) => (
      <Composition
        key={id}
        id={id}
        component={CoverLayoutTimeline}
        durationInFrames={layouts.length * FRAMES_PER_LAYOUT}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{name, layoutIds: layouts.map((layout) => layout.id)}}
      />
    ))}
  </Folder>
);
