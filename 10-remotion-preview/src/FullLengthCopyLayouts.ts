import type {CSSProperties} from 'react';

type Alignment = 'flex-start' | 'center' | 'flex-end';
type CopyLine = {
  size: number;
  textStyle: CSSProperties;
  align?: Alignment;
  spaceBefore?: number;
  angle?: number;
};
type CopyLayout = {
  top: number;
  gap: number;
  lines: readonly CopyLine[];
};

const outline = (fill: string, edge: string, thickness: number, shadow = '#121419'): CSSProperties => ({
  color: fill,
  WebkitTextStroke: `${thickness}px ${edge}`,
  paintOrder: 'stroke fill',
  filter: `drop-shadow(0 5px 0 ${shadow}) drop-shadow(0 6px 8px #0008)`,
});

const tag = (fill: string, background: string, radius = 8): CSSProperties => ({
  color: fill, backgroundColor: background, borderRadius: radius,
  padding: '8px 23px 12px', boxShadow: '0 8px 0 #14162275',
});

const line = (size: number, textStyle: CSSProperties, align?: Alignment, spaceBefore?: number, angle?: number): CopyLine =>
  ({size, textStyle, align, spaceBefore, angle});

const comic = outline('#fff065', '#af231b', 19, '#4f1818');
const white = outline('#fff9ef', '#1c1922', 13);
const pink = outline('#fff3f8', '#e63e86', 15, '#742242');

export const fullLengthCopyLayouts = {
  comic: {top: 440, gap: 34, lines: [
    line(152, comic, 'center', 0, -6), line(105, comic, 'center', 0, 2),
    line(110, comic, 'center', 0, -2), line(132, comic, 'center', 12, 3),
  ]},
  roseStickers: {top: 545, gap: 16, lines: [
    line(89, tag('#8b244f', '#ffe4ef', 18), 'flex-start', 0, -7),
    line(100, pink, 'center', 28, 2), line(116, tag('#fff1f9', '#cf2f74', 14), 'center', 0, -3),
    line(110, pink, 'flex-end', 30, 3),
  ]},
  blackWhite: {top: 455, gap: 17, lines: [
    line(162, white, 'flex-start'), line(92, white, 'flex-start', 18),
    line(103, white, 'flex-start'), line(123, outline('#ffea59', '#22202b', 12), 'flex-start', 22),
  ]},
  amenities: {top: 456, gap: 24, lines: [
    line(131, outline('#ffe85d', '#1a2022', 14), 'flex-start'),
    line(93, outline('#d6f8ff', '#17364b', 12), 'flex-start', 25),
    line(93, outline('#d6f8ff', '#17364b', 12), 'flex-start'),
    line(93, outline('#eaffac', '#2d431c', 12), 'flex-start'),
  ]},
  redLabels: {top: 480, gap: 10, lines: [
    line(125, outline('#ffe158', '#241720', 13), 'flex-start'),
    line(91, tag('#fff8ec', '#bf2541'), 'flex-start', 22),
    line(91, tag('#fff8ec', '#bf2541'), 'flex-start'),
    line(108, tag('#fff8ec', '#bf2541'), 'flex-start'),
  ]},
  topBottom: {top: 365, gap: 14, lines: [
    line(136, outline('#ffe77d', '#22191a', 14), 'center', 0, -3),
    line(91, white), line(91, white),
    line(131, pink, 'center', 225, 1),
  ]},
  checkerStickers: {top: 560, gap: 14, lines: [
    line(130, outline('#ffc838', '#286fa8', 12), 'center', 0, 3),
    line(95, tag('#fff8fe', '#c12b77'), 'center', 48, -3),
    line(111, tag('#fffaf1', '#4741a8'), 'center', 0, 4),
    line(104, white, 'center', 62),
  ]},
  mintOffset: {top: 495, gap: 20, lines: [
    line(127, tag('#11392e', '#b3f9d7', 42), 'flex-end', 0, 5),
    line(99, outline('#ebfff6', '#205948', 12), 'flex-start', 16),
    line(106, outline('#b4f9dc', '#205948', 12), 'flex-end'),
    line(116, white, 'center', 28),
  ]},
  creamPink: {top: 535, gap: 12, lines: [
    line(80, tag('#77354f', '#fff0d6', 32), 'center', 0, -4),
    line(99, outline('#fff2db', '#e75a73', 11, '#743548'), 'center', 51),
    line(122, outline('#ff99ba', '#65264e', 14, '#462038'), 'center', 0, -4),
    line(113, outline('#fff2db', '#e75a73', 11, '#743548'), 'center', 44),
  ]},
  blueBanner: {top: 415, gap: 21, lines: [
    line(155, tag('#fffef5', '#213b79', 5), 'center'),
    line(101, outline('#ffe689', '#2a2042', 12), 'flex-start', 40),
    line(105, outline('#ffe689', '#2a2042', 12), 'flex-start'),
    line(124, tag('#133761', '#b1e3ff', 10), 'flex-end', 74, -3),
  ]},
} satisfies Record<string, CopyLayout>;

export type FullLengthCopyLayout = keyof typeof fullLengthCopyLayouts;
