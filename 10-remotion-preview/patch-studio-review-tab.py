from pathlib import Path
import re
ROOT=Path(__file__).resolve().parent
base=ROOT/'node_modules/@remotion/studio/dist'
marker='studio-material-review-host'
def patch(text,esm=False):
 if marker in text:return text
 key='localStorageKey2' if esm else 'localStorageKey'
 needle=f'const panel = localStorage.getItem({key});'
 text=text.replace(needle,needle+f"\n    if (!localStorage.getItem('studio.materialReviewDocked')) {{localStorage.setItem('studio.materialReviewDocked','1');localStorage.setItem({key},'material-review');return 'material-review';}}\n    if (panel === 'material-review') return 'material-review';",1)
 text=text.replace('selectInspectorPanel: () => {',"selectInspectorPanel: () => {\n if(localStorage.getItem('remotion.sidebarPanel')==='material-review')return;",1)
 if not esm:
  node="(0, jsx_runtime_1.jsx)(Tabs_1.Tab, { selected: panel === 'material-review', onClick: () => {setPanel('material-review');localStorage.setItem('remotion.sidebarPanel','material-review');}, children: '素材纠正' }), "
  needle='(0, jsx_runtime_1.jsx)(RendersTab_1.RendersTab, { onClick: onRendersSelected'
  assert needle in text;text=text.replace(needle,node+needle,1)
  needle='children: [(0, jsx_runtime_1.jsx)("div", { style: tabsContainer'
  host="(0, jsx_runtime_1.jsx)('div', {id:'studio-material-review-host', style:{position:'absolute',top:27,bottom:0,left:0,right:0,display:panel === 'material-review'?'flex':'none',flexDirection:'column',overflow:'hidden'}}), "
  assert needle in text;text=text.replace(needle,'children: ['+host+'(0, jsx_runtime_1.jsx)("div", { style: tabsContainer',1)
  needle="panel === 'inspector' ? ((0, jsx_runtime_1.jsx)(\"div\", { style: inspectorContainer"
  assert needle in text;text=text.replace(needle,"panel === 'material-review' ? null : "+needle,1)
 else:
  jsx=re.search(r'jsx as (\w+)',text).group(1)
  needle=f'{jsx}(RendersTab, {{'
  node=f"{jsx}(Tab, {{selected: panel === 'material-review', onClick: () => {{setPanel('material-review');localStorage.setItem('remotion.sidebarPanel','material-review');}},children:'素材纠正'}}), "
  assert needle in text;text=text.replace(needle,node+needle,1)
  needle=f'children: [\n      /* @__PURE__ */ {jsx}("div", {{\n        style: tabsContainer2,'
  host=f"{jsx}('div',{{id:'studio-material-review-host',style:{{position:'absolute',top:27,bottom:0,left:0,right:0,display:panel === 'material-review'?'flex':'none',flexDirection:'column',overflow:'hidden'}}}}),"
  assert needle in text;text=text.replace(needle,'children: [\n'+host+f'\n      {jsx}("div", {{\n        style: tabsContainer2,',1)
  needle='panel === "inspector" ? /* @__PURE__ */ '+jsx+'("div", {\n        style: inspectorContainer,'
  assert needle in text;text=text.replace(needle,"panel === 'material-review' ? null : "+needle,1)
 return text
p=base/'components/OptionsPanel.js';s=p.read_text(encoding='utf-8');out=patch(s);p.write_text(out,encoding='utf-8')
for p in (base/'esm').glob('*.mjs'):
 s=p.read_text(encoding='utf-8')
 if '// src/components/OptionsPanel.tsx' not in s:continue
 a=s.rfind('// src/components/OptionsPanel.tsx',0,s.index('var localStorageKey2'));b=s.index('// src/components/Tabs/vertical.tsx',a)
 s=s[:a]+patch(s[a:b],True)+s[b:];p.write_text(s,encoding='utf-8')
print('Native review tab ready')
