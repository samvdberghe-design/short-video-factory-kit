import type {CSSProperties} from 'react';

export const font = 'Alibaba PuHuiTi Cover';
const warmWhite = '#fffdf2';
const pink = '#ff9bc5';
const blue = '#8fddff';
const gold = '#ffe995';
const ink = '#241619';

const outline = (color: string, stroke: string, shadow = ink, width = 12): CSSProperties => ({
  color,
  WebkitTextStroke: `${width}px ${stroke}`,
  textShadow: `0 6px 0 ${shadow}, 0 10px 16px #0009`,
});

const whiteText = outline(warmWhite, ink);
const pinkText = outline(pink, '#fff6fa', '#8c2f59');
const blueText = outline(blue, gold, '#184d76');
const goldText = outline(gold, '#504032', '#382a22', 8);

const line = (text: string, top: number, fontSize: number, style: CSSProperties) => ({
  text,
  style: {top, fontSize, ...style},
});

const center = (text: string, top: number, fontSize: number, style: CSSProperties) =>
  line(text, top, Math.min(fontSize, 900 / Array.from(text).length), {
    left: 72, width: 936, textAlign: 'center', ...style,
  });

const sticker = (text: string, top: number, fontSize: number, style: CSSProperties) =>
  line(text, top, Math.min(fontSize, 874 / Math.max(1, ...text.split('\n').map((part) => Array.from(part).length))), {
    left: '50%', translate: '-50% 0', width: 'max-content', maxWidth: 930,
    textAlign: 'center', padding: '10px 28px 17px', ...style,
  });

type CoverLine = {readonly text: string; readonly style: CSSProperties};
type CoverLayout = (title: string, lead: string, details?: readonly string[]) => readonly CoverLine[];
type CoverExample = {readonly title: string; readonly lead: string; readonly details?: readonly string[]};

const defineLayout = <Id extends string>(
  id: Id, label: string, reference: string, lines: CoverLayout, example?: CoverExample,
) => ({id, label, reference, lines, example});

const fit = (text: string, size: number, width: number) =>
  Math.min(size, width / Math.max(1, Array.from(text).length));
const iceText = outline('#eefaff', '#3c7296', '#143649', 9);
const warmText = outline('#fff1d9', '#6e503a', ink, 9);
const amberText = outline('#ffe871', '#493319', '#291b12', 9);
const coralText = outline('#fff1e8', '#aa4160', '#531e34', 10);
const stack = (parts: readonly string[], top: number, step: number, size: number, style: CSSProperties) =>
  parts.slice(0, 4).map((part, index) => center(part, top + index * step, size, style));
const checklist = (parts: readonly string[], left: number, top: number, step: number, width: number) =>
  parts.slice(0, 4).map((part, index) => {
    const text = '✓  ' + part;
    return line(text, top + step * index, fit(text, 63, width), {
      left, ...outline(index % 2 ? '#fff9db' : '#d1f3bf', '#28472e', '#142a20', 8),
    });
  });

// Add an entry here to make it available in the preview library.
export const coverLayouts = [
  defineLayout('C01', '竖排红条与蓝色清单', 'IMG_4081.PNG',
    (title, lead) => [
      center(title, 135, 124, whiteText),
      line('温泉小院', 395, 82, {
        left: 112, padding: '18px 10px', backgroundColor: '#a52943d9',
        writingMode: 'vertical-rl', letterSpacing: 11, ...outline(warmWhite, '#a52943', '#791632', 8),
      }),
      line('✓  泡汤\n✓  发呆\n✓  慢下来', 420, 66, {
        right: 116, lineHeight: 1.42, ...outline('#c3f1ff', '#255476', '#142b3d', 9),
      }),
      center(lead, 890, 72, outline('#fff0f4', '#a82949')),
    ],
  ),
  defineLayout('C02', '上下双层粉底', 'IMG_4081.PNG',
    (title, lead) => [
      sticker(title, 140, 116, {backgroundColor: '#bd4375', ...outline('#fff8fc', '#9a3056', '#772041', 7)}),
      sticker('温泉小院', 294, 101, {backgroundColor: '#e977a4', ...outline('#fff8fc', '#c44c7c', '#772041', 7)}),
      center(lead, 672, 83, whiteText),
    ],
  ),
  defineLayout('C03', '橙白红三段', 'IMG_4082.PNG',
    (title, lead) => [
      center('温泉小院', 173, 112, outline('#fff0b5', '#f18731', '#933e19')),
      center(title, 421, 112, outline('#fff9ec', '#a75741', '#623327')),
      center(lead, 855, 104, outline('#fff4ef', '#dc382d', '#8c2020', 15)),
    ],
  ),
  defineLayout('C04', '上部三行粉字', 'IMG_4083.PNG',
    (title, lead) => [
      center(title, 107, 108, pinkText),
      center('温泉小院', 240, 75, outline('#fff5eb', '#a74660', '#602c3a')),
      center(lead, 340, 68, pinkText),
    ],
  ),
  defineLayout('C05', '粉蓝三段问句', 'IMG_4083.PNG',
    (title, lead) => [
      center(title, 140, 129, pinkText),
      center('去泡个温泉', 647, 112, outline('#b2f0ff', '#326382', '#1b3e5d', 10)),
      center(lead, 1030, 82, pinkText),
    ],
  ),
  defineLayout('C06', '双行白字与左侧清单', 'IMG_4084.PNG',
    (title, lead) => [
      center('温泉小院', 156, 119, whiteText),
      center(title, 295, 112, whiteText),
      line(`✅  ${lead}\n✅  慢慢泡\n✅  慢慢聊`, 580, 60, {
        left: 132, right: 90, lineHeight: 1.5, ...outline('#ffc1d6', '#69374e', '#341b27', 9),
      }),
    ],
  ),
  defineLayout('C07', '蓝字黄边与粉色副标题', 'IMG_4085.PNG',
    (title, lead) => [
      center(title, 200, 144, blueText),
      center(lead, 630, 96, pinkText),
      center('温泉小院', 762, 58, whiteText),
    ],
  ),
  defineLayout('C08', '红字横幅与黄绿短条', 'IMG_4085.PNG',
    (title, lead) => [
      center(title, 174, 133, outline('#ef4b36', '#fff4e9', '#7d2924', 15)),
      sticker(lead, 355, 72, {backgroundColor: '#f5f1aa', color: '#314326', textShadow: '0 3px 0 #fff9'}),
    ],
  ),
  defineLayout('C09', '金字留白', 'IMG_4086.PNG',
    (title, lead) => [
      center('温泉小院', 140, 92, whiteText),
      center(title, 594, 111, goldText),
      center(lead, 755, 90, goldText),
    ],
  ),
  defineLayout('C10', '黄底贴纸与粉色短句', 'IMG_4088.PNG',
    (title, lead) => [
      sticker(title, 186, 81, {
        backgroundColor: '#ffe868', color: '#302215', borderRadius: 16, boxShadow: '0 6px 0 #684519',
      }),
      center(lead, 339, 91, outline('#ffadca', '#7a3346', '#482230', 9)),
    ],
  ),
  defineLayout('C11', '双行粉字与下方清单', 'IMG_4087.PNG',
    (title, lead) => [
      center('温泉小院', 145, 112, pinkText),
      center(title, 280, 113, pinkText),
      line('✅  慢慢泡\n✅  说说话\n✅  放空一下', 567, 60, {
        left: 125, right: 90, lineHeight: 1.46, ...outline('#ffeec0', '#60432e', '#281c14', 9),
      }),
      line(lead, 921, 78, {left: 125, right: 90, ...outline('#fff1e9', '#d54037', '#823129', 12)}),
    ],
  ),
  defineLayout('C12', '粉蓝两行紧排', 'IMG_4087.PNG',
    (title, lead) => [
      center(title, 300, 132, pinkText),
      center(lead, 446, 111, outline('#b7eeff', '#28709a', '#1d405c')),
    ],
  ),
  defineLayout('C13', '白黄双色双行', '第一梯队 · 701.1 万',
    (title, lead) => {
      const fitted = {whiteSpace: 'nowrap' as const, lineHeight: 1.1, textShadow: '0 6px 2px #140d09'};
      return [
        line(title, 509, fit(title, 111, 890), {...outline('#fffdf7', '#221c16', ink, 11), ...fitted, left: 92}),
        line(lead, 635, fit(lead, 89, 933), {...outline('#ffef68', '#221c16', ink, 11), ...fitted, left: 48}),
      ];
    },
    {title: '情侣私密浪漫', lead: '属于两个人的私汤别墅'},
  ),
  defineLayout('C14', '红白标题与左侧蓝色权益', '第一梯队 · 444.0 万',
    (title, lead, details = ['私汤', '24小时温泉水', '独门独院私密性好']) => [
      center(title, 130, 117, outline('#fff3ed', '#ae4b50', '#45161b', 13)),
      center(lead, 264, 73, outline('#fff1eb', '#8f5557', ink, 8)),
      ...details.slice(0, 3).map((detail, index) =>
        line(detail, 540 + index * 128, fit(detail, 72, 795), {left: 125, ...iceText})),
    ],
    {title: '情侣约会小院', lead: '情侣约会 家庭温泉'},
  ),
  defineLayout('C15', '上方地点与底部问句', '第一梯队 · 212.0 万',
    (title, lead, details = ['一院一私汤', '情侣约会私密性好']) => [
      center(title, 130, 111, outline('#fff3a3', '#2d4f71', '#152336', 12)),
      ...stack(details, 570, 114, 84, warmText),
      center(lead, 1050, 65, whiteText),
    ],
    {title: '辽宁温泉民宿', lead: '现在约会谁还去酒店啊？'},
  ),
  defineLayout('C16', '顶部蓝白标题与底部价格', '第一梯队 · 141.2 万 / 16.1 万',
    (title, lead, details = ['室内外温泉｜干净私密｜住泡一体', '199就能在这住上两天一晚']) => [
      center(title, 109, 98, iceText),
      center(lead, 221, 82, iceText),
      center(details[0] ?? '', 326, 47, whiteText),
      center(details[1] ?? '', 1125, 58, amberText),
    ],
    {title: '一院一私汤', lead: '情侣夫妻 2-4 人约会'},
  ),
  defineLayout('C17', '左竖排与右侧勾选清单', '第一梯队 · 46.2 万 / 第二梯队 · 1.2 万',
    (title, lead, details = ['家人聚会 情侣约会', '温泉随便泡', 'KTV+麻将机+台球']) => [
      center(title, 115, 111, whiteText),
      line(lead, 350, fit(lead, 72, 645), {
        left: 108, writingMode: 'vertical-rl', textOrientation: 'upright',
        letterSpacing: 7, ...outline('#fff4ed', '#a83143', '#5f1726', 10),
      }),
      ...checklist(details, 300, 360, 103, 635),
    ],
    {title: '营口温泉民宿', lead: '两天一晚人均100+'},
  ),
  defineLayout('C18', '珊瑚描边居中分段', '第二梯队 · 3.6 万',
    (title, lead, details = ['人均100+就能泡到私汤', '适合夫妻 情侣约会', '吃饭 泡汤 住一晚']) => [
      center(title, 240, 88, coralText),
      center(lead, 343, 62, coralText),
      ...stack(details, 530, 128, 66, coralText),
    ],
    {title: '两人泡温泉', lead: '辽宁营口鲅鱼圈思拉堡'},
  ),
  defineLayout('C19', '白字主标题与水蓝权益三行', '第二梯队 · 3.0 万',
    (title, lead, details = ['一院一私汤', '24小时天然温泉水', '独门独院私密性好']) => [
      center(title, 210, 112, whiteText),
      center(lead, 342, 70, warmText),
      ...stack(details, 479, 116, 68, iceText),
    ],
    {title: '私汤温泉民宿', lead: '情侣约会 家庭温泉'},
  ),
  defineLayout('C20', '顶部金色钩子与中下三层', '第二梯队 · 1.7 万',
    (title, lead, details = ['二人世界专属', '私密空间', '一院一私汤', '情侣约会私密性好']) => [
      ...stack(details.slice(0, 2), 108, 96, 78, amberText),
      center(title, 363, 101, outline('#fff2a8', '#477e9f', '#152c3c', 11)),
      ...stack(details.slice(2), 570, 112, 75, warmText),
      center(lead, 905, 60, whiteText),
    ],
    {title: '辽宁温泉民宿', lead: '现在约会谁还去酒店啊？'},
  ),
  defineLayout('C21', '顶部白字标题与两行小字', '第二梯队 · 1.5 万',
    (title, lead, details = ['一客一换｜私汤温泉｜配套拉满']) => [
      center(title, 96, 125, whiteText),
      center(lead, 231, 53, warmText),
      ...stack(details, 316, 96, 42, whiteText),
    ],
    {title: '神仙私汤民宿', lead: '超干净放心'},
  ),
  defineLayout('C22', '地名在上与双行金字卖点', '第二梯队 · 1.4 万 / 9134',
    (title, lead, details = ['一院一私汤']) => [
      center(title, 160, 94, whiteText),
      center(lead, 635, 101, amberText),
      ...stack(details, 763, 115, 97, amberText),
    ],
    {title: '思拉堡温泉小院', lead: '一屋一庭院'},
  ),
  defineLayout('C23', '上部三行金色描边', '第二梯队 · 1.4 万 / 片头花字',
    (title, lead, details = ['私密性高']) => [
      center(title, 139, 96, amberText),
      center(lead, 258, 79, amberText),
      ...stack(details, 365, 101, 75, amberText),
    ],
    {title: '享受2人世界', lead: '情侣私汤必备'},
  ),
  defineLayout('C24', '顶部双行白字与左侧清单', '第二梯队 · 1.0 万',
    (title, lead, details = ['情侣约会 家人聚会', '独门独院私汤', 'KTV+麻将机+台球']) => [
      center(title, 105, 104, whiteText),
      center(lead, 231, 91, whiteText),
      ...checklist(details, 127, 588, 94, 790),
    ],
    {title: '温泉私汤小院', lead: '约会私密性好'},
  ),
  defineLayout('C25', '粉色地名、金字亮点与分组权益', '第二梯队 · 8856',
    (title, lead, details = ['各种房型可以选', '私汤入户 人均100+', 'KTV+麻将机+台球', '室内外大泡池']) => [
      center(title, 120, 102, coralText),
      center(lead, 349, 63, amberText),
      center(details[0] ?? '', 431, 57, amberText),
      center(details[1] ?? '', 664, 75, coralText),
      ...details.slice(2, 5).map((detail, index) =>
        line(detail, 858 + index * 94, fit(detail, 63, 800), {left: 125, ...iceText})),
    ],
    {title: '思拉堡温泉民宿', lead: '做民宿第十二年'},
  ),
  defineLayout('C26', '白粉双行与可选前缀清单', '第二梯队 · 7403 / 7352',
    (title, lead, details = ['KTV+麻将机', '私汤温泉']) => [
      center(title, 104, 111, whiteText),
      center(lead, 238, 90, coralText),
      ...checklist(details, 113, 566, 96, 820),
    ],
    {title: '营口温泉民宿', lead: '约会私密性好'},
  ),
  defineLayout('C27', '顶部小号暖金双行', '第二梯队 · 5628',
    (title, lead) => [
      center(title, 149, 67, warmText),
      center(lead, 243, 58, amberText),
    ],
    {title: '把身体交给热汤', lead: '泡池边就是餐桌'},
  ),
  defineLayout('C28', '三行粉色描边', '第二梯队 · 视频片头花字',
    (title, lead, details = ['私密性好']) => [
      center(title, 163, 99, coralText),
      center(lead, 272, 80, coralText),
      ...stack(details, 383, 94, 76, coralText),
    ],
    {title: '情侣约会', lead: '2人私汤小院'},
  ),
  defineLayout('C29', '单行蓝白标题', '第二梯队 · 视频片头花字',
    (title) => [center(title, 128, 99, iceText)],
    {title: '多家庭温泉庭院', lead: ''},
  ),
  defineLayout('C30', '顶部三行白字短句', '第二梯队 · 视频片头花字',
    (title, lead, details = ['泡着不烧心']) => [
      ...stack([title, lead, ...details], 157, 98, 75, whiteText),
    ],
    {title: '贵是贵了点', lead: '但这私汤温泉'},
  ),
  defineLayout('C31', '橙红钩子与金色双色字', '第二梯队 · 视频片头花字',
    (title, lead, details = ['私密性好']) => [
      center(title, 133, 98, outline('#fff087', '#ba3433', '#482418', 11)),
      ...stack([lead, ...details], 263, 100, 77, amberText),
    ],
    {title: '约会必备', lead: '情侣私汤小院'},
  ),
] as const;

export type CoverLayoutId = (typeof coverLayouts)[number]['id'];

export const getCoverLayout = (id: CoverLayoutId) =>
  coverLayouts.find((layout) => layout.id === id) ?? coverLayouts[0];
