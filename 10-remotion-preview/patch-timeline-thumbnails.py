from pathlib import Path
import re
root=Path(__file__).resolve().parent/'node_modules/@remotion/studio/dist'
def single_frame(source):
 if '// One centered thumbnail per clip' in source:return source
 pattern=r'const drawRepeatedFrame = \(frame\) => \{.*?\n\s*\};\n\s*const getCachedFrozenFrame'
 replacement="""// One centered thumbnail per clip; playback remains unchanged.
        const drawRepeatedFrame = (frame) => {
            clearCanvas();ctx.save();ctx.resetTransform();
            const aspect = frame.displayWidth / frame.displayHeight;
            const height = Math.min(canvas.height, canvas.width / aspect);
            const width = height * aspect;
            ctx.drawImage(frame, Math.round((canvas.width-width)/2), Math.round((canvas.height-height)/2), width, height);
            ctx.restore();
        };
        const getCachedFrozenFrame"""
 source,count=re.subn(pattern,replacement,source,count=1,flags=re.S)
 if count!=1:raise RuntimeError('Filmstrip renderer changed')
 pattern=r'(const times = [^;]*?getTimelineVideoFilmstripTimes[^;]*?)frozenMediaFrame\b,?'
 source,count=re.subn(pattern,lambda m:m[1]+'frozenMediaFrame: frozenMediaFrame ?? (mediaStartFrame + Math.floor(durationInFrames * playbackRate / 2)),',source,count=1,flags=re.S)
 if count!=1:raise RuntimeError('Filmstrip sampling changed')
 return source

def compact_headers(source):
 marker='// Compact production timeline container rows'
 if marker not in source:return source
 start=source.index(marker)
 end=source.index('    });',start)+len('    });')
 return source[:start]+'return rows;'+source[end:]

def compact_virtual(source):
 helper="""function compactProductionHeader(row) {
    const sequence = row.track.sequence;
    return sequence.displayName === '<AbsoluteFill>' ||
        (row.childScenes && row.childScenes.length > 0 &&
        ['画面镜头', '画面花字', '封面文字', '字幕', '口播配音', '原创配乐'].includes(sequence.displayName));
}
"""
 if 'function compactProductionHeader' in source:
  return re.sub(r'(?ms)^function compactProductionHeader\(row\) \{.*?^\}\n', lambda _: helper, source, count=1)
 source=helper+source
 needle='layoutSnapshot.timeline.map((row, index) => (row.items === null'
 assert source.count(needle)==1
 source=source.replace(needle,'layoutSnapshot.timeline.map((row, index) => compactProductionHeader(row) ? 0 : (row.items === null',1)
 needle='.filter((index) => {'
 start=source.index('return virtualGroups.flatMap(')
 index=source.index(needle,start)+len(needle)
 return source[:index]+'\n            if (compactProductionHeader(layoutSnapshot.timeline[index])) return false;'+source[index:]


def coalesce_scrub(source):
    marker = '// Coalesce scrubbing to the latest pointer position per animation frame.'
    if marker in source:
        return source
    section_start = source.index('TimelineDragHandlerInner = ')
    section_end = source.index('TimelineDragHandlerInnerMemo = ', section_start)
    before, source, after = source[:section_start], source[section_start:section_end], source[section_end:]
    start = source.index('onMove: onPointerMoveScrubbing,')
    matches = list(re.finditer(r'(?m)^(?P<indent> +)const endSession = [^\n]+\{\n', source[:start]))
    if not matches:
        raise RuntimeError('Studio scrub setup changed')
    match = matches[-1]
    indent = match['indent']
    setup = """// Coalesce scrubbing to the latest pointer position per animation frame.
let scrubFrame = null;
let pendingScrubMove = null;
const cancelPendingScrubMove = () => {
    if (scrubFrame !== null) cancelAnimationFrame(scrubFrame);
    scrubFrame = null;
    pendingScrubMove = null;
};
"""
    source = source[:match.start()] + ''.join(indent + line for line in setup.splitlines(keepends=True)) + source[match.start():]
    move_indent = re.search(r'(?m)^( +)onMove: onPointerMoveScrubbing,', source)[1]
    step = move_indent[len(indent):]
    original_move = move_indent + 'onMove: onPointerMoveScrubbing,'
    move = """onMove: (event) => {
    pendingScrubMove = event;
    if (scrubFrame !== null) return;
    scrubFrame = requestAnimationFrame(() => {
        scrubFrame = null;
        const latestMove = pendingScrubMove;
        pendingScrubMove = null;
        if (latestMove !== null) onPointerMoveScrubbing(latestMove);
    });
},"""
    if source.count(original_move) != 1:
        raise RuntimeError('Studio scrub move changed')
    source = source.replace(original_move, '\n'.join(move_indent + line for line in move.splitlines()), 1)
    end = move_indent + 'onEnd: (reason, endEvent) => {'
    if source.count(end) != 1:
        raise RuntimeError('Studio scrub release changed')
    source = source.replace(end, end + '\n' + move_indent + step + 'cancelPendingScrubMove();', 1)
    cleanup = indent + 'return () => {\n' + move_indent + 'scroller.stop();'
    if source.count(cleanup) != 1:
        raise RuntimeError('Studio scrub cleanup changed')
    source = source.replace(cleanup, indent + 'return () => {\n' + move_indent + 'cancelPendingScrubMove();\n' + move_indent + 'scroller.stop();', 1)
    return before + source + after

def keep_scrub_paused(source):
    marker = '// Timeline scrubbing leaves playback paused.'
    start = source.index('TimelineDragHandlerInner = ')
    end = source.index('TimelineDragHandlerInnerMemo = ', start)
    section = source[start:end]
    if marker in section:
        return source

    section, removed = re.subn(
        r'(?m)^( +)if \(dragging.wasPlaying\) \{\n[ ]+play\(\);\n\1\}\n',
        '', section,
    )
    if removed != 2:
        raise RuntimeError('Studio scrub playback handlers changed')

    edits = {
        '{ isPlaying, play, pause, seek }': '{ pause, seek }',
        'left, seek, isPlaying, pause]': 'left, seek, pause]',
        'dragging, left, play, videoConfig': 'dragging, left, videoConfig',
        '[dragging, play]': '[dragging]',
    }
    for old, new in edits.items():
        if section.count(old) != 1:
            raise RuntimeError('Studio scrub playback hook changed: ' + old)
        section = section.replace(old, new, 1)

    section, removed = re.subn(r'(?m)^ +wasPlaying: isPlaying\(\),\n', '', section)
    if removed != 1:
        raise RuntimeError('Studio scrub playback state changed')
    section, removed = re.subn(r'(?m)^ +pause\(\);\n', '', section)
    if removed != 1:
        raise RuntimeError('Studio scrub pause changed')
    section, inserted = re.subn(
        r'(?m)^( +)seek\(frame\);(?=\n +setDragging)',
        lambda m: f'{m[1]}{marker}\n{m[1]}pause();\n{m[0]}',
        section,
    )
    if inserted != 1:
        raise RuntimeError('Studio scrub seek changed')
    return source[:start] + section + source[end:]


def replace_count_markup(source, esm=False):
    marker = '// Show the row total at the right edge.'
    if marker in source:
        return source
    start = source.index('var badgeStyle =' if esm else 'const badgeStyle =')
    end = source.index('var TimelineDuplicateCount =' if esm else 'const TimelineDuplicateCount =', start)
    style = source[start:end].replace('flexShrink: 0,', 'flexShrink: 0,\n    marginLeft: "auto",\n    marginRight: 6,\n    order: 1,')
    source = source[:start] + marker + '\n' + style + source[end:]
    source, labels = re.subn(r'const label = `\$\{count\} other programmatically duplicated [^\n]+;', 'const label = `共 ${count} 段`;', source, count=1)
    source, markup = re.subn(r'children: \[\s*"\+",\s*count\s*\]', 'children: [count]', source, count=1)
    if (labels, markup) != (1, 1):
        raise RuntimeError('Timeline count badge markup changed')
    return source


def wire_production_counts(source, esm=False):
    marker = '// Count complete production tracks before applying viewport virtualization.'
    source = wire_scene_counts(source)
    if marker in source:
        return source
    root = source.index('var TimelineList = () =>' if esm else 'const TimelineList = () =>')
    anchor = source.index('const sceneGroups =', root)
    indent = re.search(r' +$', source[:anchor]).group()
    setup = [
        marker,
        'const productionCounts = new Map();',
        'for (const row of rows) {',
        '    const {sequence} = row.track;',
        '    if (!row.childScenes || !["\u753b\u9762\u955c\u5934", "\u753b\u9762\u82b1\u5b57", "\u5b57\u5e55"].includes(sequence.displayName)) continue;',
        '    const isPicture = sequence.displayName === "\u753b\u9762\u955c\u5934";',
        '    const count = row.childScenes.filter(({sequence: child}) => isPicture',
        '        ? child.type === "video"',
        '        : child.displayName !== "\u5c01\u9762").length;',
        '    productionCounts.set(sequence.timelineTrack?.id, count);',
        '}',
    ]
    source = source[:anchor] + ('\n' + indent).join(setup) + '\n' + indent + source[anchor:]
    source, props = re.subn(r'TimelineListTrack = ([^\n]+)\(\{ row, start, height \}', r'TimelineListTrack = \1({ row, start, height, productionCount }', source, count=1)
    source, item = re.subn(r'(numberOfHiddenDuplicates: row.items !== null)', r'productionCount, \1', source, count=1)
    lookup = 'productionCount: productionCounts.get(rows[virtualItem.index].track.sequence.timelineTrack?.id)'
    source, row = re.subn(r'(row: rows\[virtualItem.index\],\s+)(start: virtualItem.start)', lambda match: match[1] + lookup + ', ' + match[2], source, count=1)
    if (props, item, row) != (1, 1, 1):
        raise RuntimeError('Production timeline row props changed')
    return source


def wire_scene_counts(source):
    marker = '// Pass the count to the active clip label.'
    if marker in source:
        return source
    source, items = re.subn(
        r'group.items.push\(\{ row, start: item.start, height: item.size \}\);',
        'group.items.push({ row, start: item.start, height: item.size, productionCount: productionCounts.get(row.track.sequence.timelineTrack?.id) }); ' + marker,
        source, count=1,
    )
    source, props = re.subn(
        r'(\.map\(\(\{ row, start, height)( \}\) =>[^\n]+TimelineListTrack, \{)',
        r'\1, productionCount\2', source, count=1,
    )
    source, render = re.subn(
        r'(TimelineListTrack, \{\s*(?:row: row(?=,)|row(?=,)),\s*)(start: start - group.start)',
        r'\1productionCount, \2', source, count=1,
    )
    if (items, props, render) != (1, 1, 1):
        raise RuntimeError('Active scene label layout changed')
    return source


def wire_count_label(source):
    marker = '// Use the production total where the row represents a whole track.'
    if marker in source:
        return source
    start = source.index('TimelineSequenceLabelInner =')
    end = source.index('const TimelineSequenceLabel =' if 'const TimelineSequenceLabel =' in source[start:] else 'var TimelineSequenceLabel =', start)
    section = source[start:end]
    section, params = re.subn(r'(\bnumberOfHiddenDuplicates)(,?\s*\})',r'productionCount, \1\2',section,count=1)
    section, conditional = re.subn(r'numberOfHiddenDuplicates > 0 \?',r'(productionCount ?? numberOfHiddenDuplicates) > 0 ?',section,count=1)
    section, value = re.subn(r'count: numberOfHiddenDuplicates',r'count: productionCount ?? (numberOfHiddenDuplicates + 1)',section,count=1)
    assert (params, conditional, value) == (1, 1, 1)
    source = source[:start] + section + source[end:]
    source = source.replace('first.numberOfHiddenDuplicates === second.numberOfHiddenDuplicates', 'first.productionCount === second.productionCount && first.numberOfHiddenDuplicates === second.numberOfHiddenDuplicates', 1)
    start = source.index('TimelineSequenceItemInner =')
    end = source.index('=> {', start)
    params = source[start:end]
    assert params.count('numberOfHiddenDuplicates') == 1
    source = source[:start] + params.replace('numberOfHiddenDuplicates','productionCount, numberOfHiddenDuplicates') + source[end:]
    start = source.index('displayName: timelineDisplayName', start)
    tail, props = re.subn(r'(\bnumberOfHiddenDuplicates(?:: numberOfHiddenDuplicates)?,)',r'productionCount, \1',source[start:],count=1)
    assert props == 1
    return marker + '\n' + source[:start] + tail


def show_scene_labels_immediately(source):
    marker = '// Show the active scene labels without a slide transition.'
    if marker in source:
        return source
    start = source.index('TimelineSceneList =')
    end = source.index('TimelineListTrack, {', source.index('return groups.map(', start))
    section = source[start:end]
    setup = section.rindex('\n', 0, section.index('const lastFrame')) + 1
    render = section.index('return groups.map(', setup)
    indent = section[setup:section.index('const lastFrame', setup)]
    if 'startSlideViewTransition' not in section[setup:render]:
        raise RuntimeError('Studio scene label transition changed')
    section = section[:setup] + indent + marker + '\n' + indent + section[render:]
    section, labels = re.subn(r'^ +const activeRows = .*;\n', '', section, flags=re.M)
    section, refs = re.subn(r'ref: \(element\) => \{[\s\S]*?panels.current.set\(group.id, element\);\s*\}\s*\},\s*', '', section)
    section, filters = re.subn(
        r'activeRows.includes\(row.track.sequence.id\)',
        'row.sceneRange !== null && frame >= row.sceneRange.activeFrom && frame < row.sceneRange.activeEnd',
        section,
    )
    if (labels, refs, filters) != (1, 1, 1):
        raise RuntimeError('Studio scene label layout changed')
    return source[:start] + section + source[end:]


def add_reveal_source_menu(source):
    marker = 'open-original-source-folder'
    if marker in source:
        return source
    start = source.index('getSequenceContextMenuItems =')
    anchor = re.search(r"""value: ['"]show-asset['"][\s\S]*?: null,""", source[start:])
    if anchor is None:
        raise RuntimeError('Studio asset context menu changed')
    index = start + anchor.end()
    indent = ' ' * (4 if 'var getSequenceContextMenuItems =' in source else 8)
    item = [
        'sequence.type === "video" && assetLinkInfo?.kind === "local" &&',
        '    window.longmenSourceExplorer?.canReveal(assetLinkInfo.assetPath) ? {',
        '        type: "item",',
        '        id: "open-original-source-folder",',
        '        label: "\u6253\u5f00\u539f\u7d20\u6750\u6240\u5728\u76ee\u5f55",',
        '        keyHint: null,',
        '        leftItem: null,',
        '        disabled: false,',
        '        onClick: () => window.longmenSourceExplorer?.reveal(assetLinkInfo.assetPath),',
        '        quickSwitcherLabel: null,',
        '        subMenu: null,',
        '        value: "open-original-source-folder",',
        '    } : null,',
    ]
    return source[:index] + ''.join('\n' + indent + line for line in item) + source[index:]


drag=root/'components/Timeline/TimelineDragHandler.js'
drag.write_text(keep_scrub_paused(coalesce_scrub(drag.read_text(encoding='utf-8'))),encoding='utf-8')
groups=root/'components/Timeline/timeline-track-groups.js'
groups.write_text(compact_headers(groups.read_text(encoding='utf-8')),encoding='utf-8')
virtual=root/'components/Timeline/TimelineVirtualization.js'
virtual.write_text(compact_virtual(virtual.read_text(encoding='utf-8')),encoding='utf-8')
for component, transform in (
 ('TimelineDuplicateCount', replace_count_markup),
 ('TimelineList', lambda source: show_scene_labels_immediately(wire_production_counts(source))),
 ('TimelineSequenceItem', wire_count_label),
 ('get-sequence-context-menu-items', add_reveal_source_menu),
):
 path = root/'components/Timeline'/f'{component}.js'
 path.write_text(transform(path.read_text(encoding='utf-8')), encoding='utf-8')
video=root/'components/Timeline/TimelineVideoInfo.js'
video.write_text(single_frame(video.read_text(encoding='utf-8')),encoding='utf-8')
path=root/'helpers/timeline-layout.js'
s=path.read_text(encoding='utf-8')
for key,value in [('TIMELINE_LAYER_FILMSTRIP_HEIGHT',160),('TIMELINE_VIDEO_INFO_WAVEFORM_HEIGHT',4)]:
 s,count=re.subn(r'(exports\.'+key+r' = )\d+(;)',lambda m:m[1]+str(value)+m[2],s)
 if count!=1:raise RuntimeError('Timeline layout changed: '+key)
path.write_text(s,encoding='utf-8')
for path in (root/'esm').glob('*.mjs'):
 s=path.read_text(encoding='utf-8')
 if 'var TIMELINE_LAYER_FILMSTRIP_HEIGHT =' not in s:continue
 for key,value in [('TIMELINE_LAYER_FILMSTRIP_HEIGHT',160),('TIMELINE_VIDEO_INFO_WAVEFORM_HEIGHT',4)]:
  s,count=re.subn(r'(var '+key+r' = )\d+(;)',lambda m:m[1]+str(value)+m[2],s)
  if count!=1:raise RuntimeError('Timeline layout changed: '+key)
 s=single_frame(s)
 s=compact_headers(s)
 s=compact_virtual(s)
 s=add_reveal_source_menu(s)
 s=wire_count_label(wire_production_counts(replace_count_markup(s, esm=True), esm=True))
 s=show_scene_labels_immediately(s)
 s=keep_scrub_paused(coalesce_scrub(s))
 path.write_text(s,encoding='utf-8')
print('Timeline: 160px thumbnails, 4px video audio stripe, 16px name strip')
