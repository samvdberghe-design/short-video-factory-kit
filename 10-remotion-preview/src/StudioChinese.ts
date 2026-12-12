import words from './studio-zh.json';
import {getRemotionEnvironment} from 'remotion';

const dictionary = words as Record<string, string>;
const attributes = ['title', 'aria-label', 'placeholder'];
const excluded = '#remotion-canvas, #studio-material-review, pre, code, script, style, [contenteditable="true"]';
const renderTypes: Record<string, string> = {'video': '视频', 'audio': '音频', 'still': '静帧', 'image sequence': '图像序列'};
const renderLocations: Record<string, string> = {'on the server': '在服务端渲染', 'in the browser': '在浏览器中渲染', 'via CLI': '通过命令行渲染'};

export function enableChineseStudio() {
  if (!getRemotionEnvironment().isStudio || (window as any).__studioChinese) return;
  (window as any).__studioChinese = true;
  document.documentElement.lang = 'zh-CN';

  let projectNames: Record<string, string> = {};

  function translate(value: string, kind: 'attribute' | 'text' = 'text', inDialog = false) {
    const label = value.trim();
    const renderTitle = /^Render (.+) (on the server|in the browser|via CLI)$/.exec(label);
    let translated = Object.prototype.hasOwnProperty.call(dictionary, label) ? dictionary[label] : label;
    if (renderTitle) {
      translated = renderLocations[renderTitle[2]] + '「' + renderTitle[1] + '」';
    } else if (inDialog && Object.prototype.hasOwnProperty.call(renderTypes, label)) {
      translated = renderTypes[label];
    } else if (kind === 'attribute') {
      translated = translated
        .replace(/^Close (.+) tab$/, '关闭「$1」标签页')
        .replace(/^(Show|Hide|Mute|Unmute) (audio )?(.+)$/, (_, action: string, audio: string | undefined, name: string) => dictionary[action] + (audio ? '音频' : '') + '「' + name + '」')
        .replace(/^Timeline zoom \(([\d.]+)px\/frame\)$/, '时间线缩放（$1 像素/帧）')
        .replace(/^Start frame: (\d+)$/, '起始帧：$1')
        .replace(/^End frame: (\d+)$/, '结束帧：$1');
    }
    return value.replace(label, () => translated).replace(/\b(?:LongmenTrial\d+|CoverLayout(?:Library|FirstTier|SecondTier))\b/g, (id) => dictionary[id] || projectNames[id] || id);
  }

  function translateAttribute(element: Element, attr: string) {
    const value = element.getAttribute(attr);
    if (!value) return;
    const next = translate(value, 'attribute');
    if (next !== value) element.setAttribute(attr, next);
  }

  function visit(node: Node) {
    if (node.nodeType === Node.TEXT_NODE) {
      const parent = node.parentElement;
      if (!parent || parent.closest(excluded + ', input, textarea')) return;
      const value = node.nodeValue ?? '';
      const next = translate(value, 'text', Boolean(parent.closest('dialog, [role="dialog"]')));
      if (next !== value) node.nodeValue = next;
      return;
    }

    if (!(node instanceof Element) || node.closest(excluded)) return;
    for (const attr of attributes) translateAttribute(node, attr);
    if (node.matches('input, textarea')) return;
    node.childNodes.forEach(visit);
  }

  const observer = new MutationObserver((records) => {
    for (const record of records) {
      if (record.type === 'childList') {
        record.addedNodes.forEach(visit);
      } else if (record.type === 'attributes' && record.target instanceof Element && record.attributeName && !record.target.closest(excluded)) {
        translateAttribute(record.target, record.attributeName);
      } else if (record.type === 'characterData') {
        visit(record.target);
      }
    }
  });
  observer.observe(document.body, {childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: attributes});
  visit(document.body);

  function translateTitle() {
    const next = translate(document.title);
    if (next !== document.title) document.title = next;
  }

  const titleObserver = new MutationObserver(translateTitle);
  const title = document.querySelector('title');
  if (title) titleObserver.observe(title, {childList: true, subtree: true, characterData: true});

  const refreshNames = async () => {
    try {
      const response = await fetch('http://127.0.0.1:9155/project-names');
      if (!response.ok) return;
      projectNames = await response.json();
      visit(document.body);
      translateTitle();
    } catch {
      // Keep Studio usable while the local bridge restarts.
    }
  };

  void refreshNames();
  window.addEventListener('focus', () => void refreshNames());
}
