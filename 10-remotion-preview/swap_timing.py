"""Fit a shot swap by moving nearby cut points within a small frame budget."""
import math


def plan_swap(clips, source_from, target_from, paths, occupied, unused_windows,
              maximum_shift=9, minimum_duration=21, maximum_duration=54):
    clips = sorted(clips, key=lambda clip: clip['from'])
    indices = {clip['from']: i for i, clip in enumerate(clips)}
    first, second = indices[source_from], indices[target_from]
    affected = {i for slot in (first, second) for i in (slot - 1, slot, slot + 1)
                if 0 <= i < len(clips)}
    chosen = list(clips)
    chosen[first], chosen[second] = chosen[second], chosen[first]
    cuts = [clip['from'] for clip in clips] + [clips[-1]['from'] + clips[-1]['duration']]
    if any(clip['from'] + clip['duration'] != cuts[i + 1] for i, clip in enumerate(clips)):
        raise ValueError('镜头之间有空隙或重叠，请先调整时间线')
    windows = {path: unused_windows(path, occupied) for path in set(paths.values())}
    states = {0: (0, [])}
    for index, clip in enumerate(clips):
        end_offsets = range(-maximum_shift, maximum_shift + 1) if (
            index in affected and index + 1 in affected) else (0,)
        next_states = {}
        for begin_offset, (cost, assignments) in states.items():
            for end_offset in end_offsets:
                start = cuts[index] + begin_offset
                length = cuts[index + 1] + end_offset - start
                if index not in affected:
                    next_states[end_offset] = (cost, assignments + [(clip, start, length, clip['trim'])])
                    continue
                original = chosen[index]
                rate = original['attrs'].get('playbackRate', {}).get('value') or 1
                if rate != 1:
                    if begin_offset or end_offset or length != original['duration']:
                        continue
                if length < min(minimum_duration, clip['duration']) or length > max(maximum_duration, clip['duration']):
                    continue
                preferred = original['trim'] + (start - clip['from'] if index not in (first, second) else 0)
                trims = []
                for begin, end in windows[paths[original['src']]]:
                    lower = math.ceil(begin * 30 - 0.000001)
                    upper = math.floor(end * 30 - length * rate + 0.000001)
                    if upper >= lower:
                        trims.append(max(lower, min(preferred, upper)))
                if not trims:
                    continue
                trim = min(trims, key=lambda value: abs(value - preferred))
                score = cost + abs(begin_offset) * 100 + abs(end_offset) * 100 + abs(trim - preferred)
                if end_offset not in next_states or score < next_states[end_offset][0]:
                    next_states[end_offset] = (score, assignments + [(original, start, length, trim)])
        states = next_states
        if not states:
            raise ValueError('相邻切点小幅调整后仍无足够的未用片段，请选择其他镜头')
    result = states[0][1]
    reserved = {}
    for original, start, length, trim in result:
        path = paths[original['src']].casefold()
        rate = original['attrs'].get('playbackRate', {}).get('value') or 1
        end = trim + length * rate
        if any(trim < stop - 0.000001 and end > begin + 0.000001 for begin, stop in reserved.get(path, [])):
            raise ValueError('调整后会重复使用同一素材片段，请选择其他镜头')
        reserved.setdefault(path, []).append((trim, end))
    return result
