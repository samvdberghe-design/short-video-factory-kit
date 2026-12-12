import {Sequence, useVideoConfig} from 'remotion';
import {font, getCoverLayout, type CoverLayoutId} from './coverLayouts';
import './CoverFont';

const leadByTitle: Readonly<Record<string, string>> = {
  低精力人: '先泡为敬',
  低电量人: '泡汤回血',
  淡人: '先放空一下',
  INFJ: '找个小院泡汤',
  去班味: '把班味泡掉',
  i人: '安安静静泡个汤',
  爱你老己: '给自己泡个汤',
  周末不赶场: '就待在温泉里',
  多住一晚: '泡够再走',
  温泉搭子: '一起泡汤',
  嘴硬的人: '身体先说舒服',
  多泡一天: '今天还想泡',
};

const defaultLayouts: readonly CoverLayoutId[] = [
  'C02', 'C08', 'C04', 'C09', 'C03', 'C05', 'C06', 'C01', 'C07', 'C10',
  'C04', 'C10', 'C02', 'C05', 'C09', 'C08', 'C03', 'C07', 'C06', 'C01',
];

export const CoverArtwork: React.FC<{
  readonly title: string;
  readonly layoutId: CoverLayoutId;
  readonly lookupNumber?: string;
  readonly lead?: string;
  readonly details?: readonly string[];
}> = ({title, layoutId, lookupNumber, lead, details}) => {
  const lines = getCoverLayout(layoutId).lines(title, lead ?? leadByTitle[title] ?? '一起泡个汤', details);

  return (
    <div style={{position: 'absolute', left: 0, top: '50%', width: '100%', aspectRatio: '3 / 4', maxHeight: '100%', transform: 'translateY(-50%)'}}>
      {lookupNumber && (
        <div style={{
          position: 'absolute', top: 28, right: 32, padding: '5px 12px',
          borderRadius: 8, background: '#171412cc', color: '#fffdf2',
          fontFamily: font, fontWeight: 900, fontSize: 34, lineHeight: 1.12,
          letterSpacing: 1,
        }}>{lookupNumber}</div>
      )}
      {lines.map(({text, style}) => (
        <div
          key={style.top}
          style={{
            position: 'absolute',
            fontFamily: font,
            fontWeight: 900,
            lineHeight: 1.16,
            paintOrder: 'stroke fill',
            whiteSpace: 'pre-line',
            ...style,
          }}
        >
          {text}
        </div>
      ))}
    </div>
  );
};

export const OpeningCover: React.FC<{
  readonly title: string;
  readonly sequence: number;
  readonly layoutId?: CoverLayoutId;
  readonly productionName?: string;
  readonly lead?: string;
  readonly details?: readonly string[];
}> = ({title, sequence, layoutId, productionName, lead, details}) => {
  const {fps} = useVideoConfig();
  const selected = layoutId ?? defaultLayouts[(sequence - 1) % defaultLayouts.length] ?? 'C01';
  const match = productionName?.match(/^\d{4}(\d{2})-(\d{3,})-/);
  const lookupNumber = match ? match[1] + match[2] : undefined;

  return (
    <Sequence name="封面" from={0} durationInFrames={Math.round(5 * fps / 30)} premountFor={fps}>
      <CoverArtwork title={title} layoutId={selected} lookupNumber={lookupNumber} lead={lead} details={details}/>
    </Sequence>
  );
};
