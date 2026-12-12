const fs = require('fs');
const path = require('path');
const ts = require('typescript');
const root = __dirname;
const job = JSON.parse(fs.readFileSync(path.join(root, '当前导出任务.json'), 'utf8')).job_dir;
const state = JSON.parse(fs.readFileSync(path.join(job, '导出状态.json'), 'utf8'));
const result = {};
for (const row of state.jobs) {
  const filename = row.id + '.tsx';
  const source = fs.readFileSync(path.join(job, '工程快照', 'src', filename), 'utf8');
  const ast = ts.createSourceFile(filename, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const audio = [];
  function literal(attribute) {
    const node = ts.isJsxExpression(attribute.initializer) ? attribute.initializer.expression : attribute.initializer;
    if (ts.isNumericLiteral(node)) return Number(node.text);
    if (ts.isStringLiteral(node)) return node.text;
    if (node.kind === ts.SyntaxKind.TrueKeyword) return true;
    if (node.kind === ts.SyntaxKind.FalseKeyword) return false;
    if (ts.isCallExpression(node) && node.expression.getText(ast) === 'staticFile' && ts.isStringLiteral(node.arguments[0])) return node.arguments[0].text;
    throw new Error('Unsupported audio expression in ' + filename + ': ' + node.getText(ast));
  }
  function visit(node) {
    if (ts.isJsxSelfClosingElement(node) && node.tagName.getText(ast) === 'Audio') {
      const fields = {};
      for (const attribute of node.attributes.properties) {
        if (!ts.isJsxAttribute(attribute)) throw new Error('Audio spread is unsupported');
        const name = attribute.name.getText(ast);
        if (['src', 'from', 'durationInFrames', 'trimBefore', 'playbackRate', 'volume', 'loop', 'muted'].includes(name)) fields[name] = attribute.initializer ? literal(attribute) : true;
      }
      if (fields.loop || (fields.playbackRate ?? 1) !== 1) throw new Error('Unsupported audio timing in ' + filename);
      audio.push(fields);
    }
    ts.forEachChild(node, visit);
  }
  visit(ast);
  if (audio.length !== 2) throw new Error('Expected voice and music in ' + filename);
  result[row.id] = audio;
}
process.stdout.write(JSON.stringify(result));
