// Remotion 4.0.543 serializes Unicode source paths into an HTTP header.
// JSON Unicode escaping keeps the exact revision guard while making it ASCII-safe.
const fs = require('node:fs');
const path = require('node:path');
const base = path.join(__dirname, 'node_modules', '@remotion', 'studio', 'dist');
const files = [path.join(base, 'components', 'call-api.js'), ...fs.readdirSync(path.join(base, 'esm')).filter(f => f.endsWith('.mjs')).map(f => path.join(base, 'esm', f))];
let changed = 0;
for (const file of files) {
  const old = fs.readFileSync(file, 'utf8');
  if (!old.includes('x-remotion-source-revision')) continue;
  const replacement = String.raw`JSON.stringify(guard).replace(/[\u007f-\uffff]/g, c => '\\u' + c.charCodeAt(0).toString(16).padStart(4, '0'))`;
  if (old.includes(replacement)) continue;
  const next = old.replace(/(['"]x-remotion-source-revision['"]:\s*)JSON\.stringify\(guard\)/g, (_, prefix) => prefix + replacement);
  if (next === old) throw new Error('Unicode header patch pattern changed: ' + file);
  fs.writeFileSync(file, next);
  changed++;
}
console.log('Patched Unicode-safe source guards:', changed);
