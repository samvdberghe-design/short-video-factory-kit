const path = require('node:path');
const fs = require('node:fs');

function checkProductionNames(batch, config, plans, names) {
  const read = file => JSON.parse(fs.readFileSync(path.join(batch, file), 'utf8'));
  const scripts = read(config.scripts || '文案.json');
  const edits = new Map(read(config.edit_plan || '剪辑计划.json').map(edit => [edit.project, edit]));
  const audioDir = path.join(batch, config.audio_dir || '.');
  const date = config.date ?? path.basename(batch).split('-')[0];
  const expected = new Map(scripts.map(([number, title], index) => [
    'LongmenTrial' + String(number).padStart(2, '0'),
    {title, basename: `${date}-${String(index + 1).padStart(3, '0')}-${title}`},
  ]));

  for (const plan of plans) {
    const script = expected.get(plan.project);
    const fail = label => {
      throw new Error(`${plan.project} ${script?.basename ?? ''}：${label}与制片文件名不对应`);
    };
    for (const [label, item] of [['配音计划', plan], ['剪辑计划', edits.get(plan.project)], ['工程登记', names[plan.project]]]) {
      if (!script || item?.basename !== script.basename || item.title !== script.title) fail(label);
    }
    const {basename} = script;
    const paths = [
      ['配音', plan.master, basename + path.extname(plan.master || '')],
      ['SRT', plan.subtitle_path || path.join(audioDir, basename + '.srt'), basename + '.srt'],
      ['配乐', edits.get(plan.project).music_master || path.join(audioDir, basename + '.music.wav'), basename + '.music.wav'],
    ];
    for (const [label, filePath, filename] of paths) {
      if (!filePath || path.basename(filePath) !== filename || !fs.existsSync(filePath)) fail(label);
    }
  }
}

function publicationOutput(entry, useFolders) {
  if (!useFolders) return path.join(entry.delivery_dir, entry.basename + '.mp4');
  const match = /^(\d{6}-\d{3,})-(.+)$/.exec(entry.basename);
  if (!match) throw new Error('发布文件需要完整制片编号：' + entry.basename);
  const title = match[2].replace(/[\p{P}\p{S}]/gu, '').trim();
  if (!title) throw new Error('发布标题去除标点后为空：' + entry.basename);
  const name = match[1] + '-' + title;
  return path.join(entry.delivery_dir, name, name + '.mp4');
}

module.exports = {publicationOutput, checkProductionNames};
