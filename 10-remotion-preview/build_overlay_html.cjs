// Generate exact transparent 1080x1920 (@2x = 2160x3840) HTML overlays
// using the project's actual coverLayouts.ts and FullLengthCopyLayouts.ts.
const fs = require('fs');
const path = require('path');
const ts = require('typescript');

const [specPath, rootDir, publicDir] = process.argv.slice(2);
const specs = JSON.parse(fs.readFileSync(specPath, 'utf8'));

function loadTs(relPath) {
  const src = fs.readFileSync(path.join(rootDir, relPath), 'utf8');
  const js = ts.transpileModule(src, {
    compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020},
  }).outputText;
  const mod = {exports: {}};
  new Function('exports', 'require', 'module', js)(mod.exports, require, mod);
  return mod.exports;
}

const {font, getCoverLayout} = loadTs('src/coverLayouts.ts');
const {fullLengthCopyLayouts} = loadTs('src/FullLengthCopyLayouts.ts');

const fontPath = path.join(publicDir, 'fonts/AlibabaPuHuiTi-3-115-Black.ttf');
const fontB64 = fs.readFileSync(fontPath).toString('base64');

const unitless = new Set(['fontWeight', 'lineHeight', 'opacity', 'zIndex', 'zoom', 'flex']);
function styleToCss(obj) {
  return Object.entries(obj)
    .filter(([, v]) => v !== undefined && v !== null)
    .map(([k, v]) => {
      const cssKey = k.replace(/[A-Z]/g, m => '-' + m.toLowerCase());
      const val = typeof v === 'number' && !unitless.has(k) ? `${v}px` : String(v);
      return `${cssKey}:${val}`;
    })
    .join(';');
}

function esc(text) {
  return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

function wrapHtml(bodyHtml) {
  return `<!doctype html><html><head><meta charset="utf-8"><style>
@font-face { font-family: '${font}'; src: url(data:font/ttf;base64,${fontB64}) format('truetype'); font-weight: 900; }
html, body { margin:0; padding:0; width:1080px; height:1920px; background:transparent; overflow:hidden; }
</style></head><body>${bodyHtml}</body></html>`;
}

function renderFullLengthCopy(spec) {
  const lines = String(spec.text).split('\n');
  const lineWidth = Math.max(1, ...lines.map(l => [...l].length));
  const selectedLayout = spec.layout ? fullLengthCopyLayouts[spec.layout] : undefined;
  const styledLayout = selectedLayout && selectedLayout.lines.length === lines.length ? selectedLayout : undefined;

  const badge = `<div style="${styleToCss({
    position: 'absolute', top: 278, right: 80, color: '#fffdf2',
    backgroundColor: '#151714d9', padding: '7px 14px', borderRadius: 5,
    fontFamily: font, fontSize: 34, fontWeight: 900, lineHeight: 1.1,
  })}">${esc(spec.number)}</div>`;

  let containerStyle, innerHtml;
  if (styledLayout) {
    containerStyle = {
      position: 'absolute', top: styledLayout.top, left: 94, right: 94,
      display: 'flex', flexDirection: 'column', alignItems: 'center', gap: styledLayout.gap,
      fontFamily: font, fontWeight: 900, lineHeight: 1.19,
    };
    innerHtml = styledLayout.lines.map((line, index) => {
      const chars = Math.max(1, [...lines[index]].length);
      const st = {
        display: 'block', whiteSpace: 'nowrap',
        fontSize: Math.min(line.size, 805 / chars),
        alignSelf: line.align,
        marginTop: line.spaceBefore,
        transform: line.angle ? `rotate(${line.angle}deg)` : undefined,
        ...line.textStyle,
      };
      return `<span style="${styleToCss(st)}">${esc(lines[index])}</span>`;
    }).join('');
  } else {
    containerStyle = {
      position: 'absolute', left: 80, top: spec.top || 460, maxWidth: 920,
      color: '#fffdf2', backgroundColor: '#141713c9', borderRadius: 14,
      padding: '30px 34px', boxSizing: 'border-box',
      fontFamily: font, fontSize: Math.min(56, Math.floor(850 / lineWidth)),
      fontWeight: 900, lineHeight: 1.42, whiteSpace: 'pre-wrap',
    };
    innerHtml = esc(spec.text);
  }
  return wrapHtml(`${badge}<div style="${styleToCss(containerStyle)}">${innerHtml}</div>`);
}

function renderOpeningCover(spec) {
  const lines = getCoverLayout(spec.layoutId || 'C13').lines(spec.title, spec.lead || '一起泡个汤', spec.details || []);
  const match = (spec.productionName || '').match(/^\d{4}(\d{2})-(\d{3,})-/);
  const lookupNumber = match ? match[1] + match[2] : '';

  const badgeHtml = lookupNumber ? `<div style="${styleToCss({
    position: 'absolute', top: 28, right: 32, padding: '5px 12px',
    borderRadius: 8, background: '#171412cc', color: '#fffdf2',
    fontFamily: font, fontWeight: 900, fontSize: 34, lineHeight: 1.12, letterSpacing: 1,
  })}">${esc(lookupNumber)}</div>` : '';

  const linesHtml = lines.map(({text, style}) => {
    const base = {
      position: 'absolute', fontFamily: font, fontWeight: 900, lineHeight: 1.16,
      paintOrder: 'stroke fill', whiteSpace: 'pre-line', ...style,
    };
    return `<div style="${styleToCss(base)}">${esc(text)}</div>`;
  }).join('');

  return wrapHtml(`<div style="position:absolute;left:0;top:50%;width:100%;aspect-ratio:3/4;max-height:100%;transform:translateY(-50%);">${badgeHtml}${linesHtml}</div>`);
}

function renderPictureAccent(spec) {
  const st = {
    position: 'absolute', top: 360, left: 72, right: 72,
    fontFamily: font, fontSize: 58, fontWeight: 900, color: spec.color || '#ffeb55',
    WebkitTextStroke: '8px #1d2330', paintOrder: 'stroke fill',
    textAlign: 'center', whiteSpace: 'pre-line', lineHeight: 1.2,
  };
  return wrapHtml(`<div style="${styleToCss(st)}">${esc(spec.text)}</div>`);
}

for (const spec of specs) {
  const html = spec.kind === 'full_length_copy'
    ? renderFullLengthCopy(spec)
    : spec.kind === 'picture_accent'
      ? renderPictureAccent(spec)
      : renderOpeningCover(spec);
  fs.mkdirSync(path.dirname(spec.outHtml), {recursive: true});
  fs.writeFileSync(spec.outHtml, html, 'utf8');
}
console.log(`BUILT_OVERLAY_HTML ${specs.length}`);
