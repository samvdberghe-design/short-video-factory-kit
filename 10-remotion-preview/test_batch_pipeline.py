import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import batch_pipeline as pipeline
from pipeline_core import Batch, ROOT, load, save, sha, choices_for, shot_windows, cache_matches_audio


class PipelineTests(unittest.TestCase):
    def test_business_names_match_across_stages(self):
        batch=Batch(ROOT.parent.parent/'000002-制片厂/261115-龙门汤/批次配置.json')
        self.assertEqual(batch.basename(1,'私汤周末'),'261115-01-私汤周末')
        self.assertEqual(batch.basename(20,'两人的约会'),'261115-20-两人的约会')
        with self.assertRaises(ValueError):batch.basename(0,'私汤')
    def test_picture_pacing_independent_of_long_sentence(self):
        rules=load(ROOT/'batch_rules.json')
        for span in range(24,601):
            for preferences in (1,2,3):
                cuts=shot_windows(0,span,preferences,list(range(0,span,7)),rules)
                durations=[b-a for a,b in zip(cuts,cuts[1:])]
                self.assertEqual(sum(durations),span)
                self.assertLessEqual(max(durations),rules['ordinary_max_frames'])
                if len(durations)>1:self.assertGreaterEqual(min(durations),rules['ordinary_min_frames'])

    def test_numbers_are_not_limited_to_two_digits(self):
        self.assertEqual(choices_for({'123':[['a']]},'LongmenTrial123'),[['a']])
        self.assertEqual(choices_for({'03':[['b']]},'LongmenTrial03'),[['b']])
        self.assertEqual(choices_for({'003':[['c']]},'LongmenTrial03'),[['c']])
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / '批次配置.json'
            save(config, {'date': '261120'})
            batch = Batch(config)
            for number, label in ((1, '001'), (99, '099'), (100, '100'), (101, '101')):
                self.assertEqual(batch.basename(number, '泡汤'), f'261120-{label}-泡汤')

    def test_modified_voice_invalidates_asr_cache(self):
        with tempfile.TemporaryDirectory()as temp:
            master=Path(temp)/'voice.wav';master.write_bytes(b'old');cache=Path(temp)/'words.json';cache.write_text('{}')
            fingerprints={cache.name:sha(master)}
            self.assertTrue(cache_matches_audio(cache,master,fingerprints))
            master.write_bytes(b'changed')
            self.assertFalse(cache_matches_audio(cache,master,fingerprints))

    def test_existing_manual_timeline_is_protected(self):
        batch=Batch(ROOT.parent.parent/'000002-制片厂/261113-龙门汤/批次配置.json')
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'src').mkdir();(root/'src/LongmenTrial11.tsx').write_text('manual')
            with patch.object(pipeline,'ROOT',root),patch.object(pipeline,'ensure_media_reference',side_effect=AssertionError('must reject before linking')),patch.object(pipeline,'load',return_value=[{'project':'LongmenTrial11','file':'LongmenTrial11.tsx'}]):
                with self.assertRaisesRegex(ValueError,'时间线已存在'):pipeline.attach(batch)

    def test_status_stays_offline_after_old_projects_are_removed(self):
        with patch.object(pipeline.urllib.request,'urlopen',side_effect=AssertionError('status must stay offline')):
            result=pipeline.run(ROOT.parent.parent/'000002-制片厂/261113-龙门汤/批次配置.json')
            self.assertEqual(result['projects'],20)
            self.assertEqual(result['existing_timelines'],0)
            self.assertEqual(result['complete_voices'],20)

    def test_legacy_asr_reuses_existing_audio_and_timestamps(self):
        with patch.object(pipeline.urllib.request,'urlopen',side_effect=AssertionError('cached ASR must not be repeated')):
            pipeline.asr(Batch(ROOT.parent.parent/'000002-制片厂/261113-龙门汤/批次配置.json'))

    def test_whole_batch_registration_is_one_reversible_transaction(self):
        from studio_history import StudioHistory
        bridge=pipeline.b
        with tempfile.TemporaryDirectory()as temp:
            root=Path(temp)/'studio';(root/'src').mkdir(parents=True)
            history=root/'history';history.mkdir();ledger=root.parent/'ledger';ledger.mkdir()
            root_file=root/'src/Root.tsx';root_file.write_text('export const Root=()=> (<> </>);')
            original=root_file.read_bytes();mapping=root/'mapping.json';save(mapping,{'asset_sources':{}});save(ledger/'规则与状态.json',{'projects':{}})
            with patch.multiple(bridge,ROOT=root,HISTORY=history,LEDGER_DIR=ledger,MAPPING=mapping,DISCARDS=ledger/'丢弃素材.json',SLIP_USAGE=ledger/'素材滑移占用.json',PROJECTS={}),patch.object(bridge,'request',return_value={'groups':[]}):
                h=StudioHistory(bridge)
                payload={'artifacts':[{'project':'LongmenTrial123','duration':90,'source':'export const LongmenTrial123=()=>null;'}],'asset_sources':{}}
                h.operation('新增批次',bridge.attach_pipeline,payload)
                source=root/'src/LongmenTrial123.tsx'
                self.assertTrue(source.exists());self.assertIn('LongmenTrial123',root_file.read_text())
                h.step('undo',{'version':h.status()['version']})
                self.assertFalse(source.exists());self.assertEqual(root_file.read_bytes(),original)
                h.step('redo',{'version':h.status()['version']})
                self.assertTrue(source.exists());self.assertIn('LongmenTrial123',root_file.read_text())


    def test_repeated_slips_reserve_the_sweep_and_undo_with_the_shot(self):
        from studio_history import StudioHistory
        bridge = pipeline.b
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source_dir = root / 'src'
            source_dir.mkdir()
            history_dir = root / 'history'
            history_dir.mkdir()
            ledger = root / 'ledger'
            ledger.mkdir()
            shot = source_dir / 'LongmenTrial01.tsx'
            shot.write_text('export const Shot = () => <Video name={"Shot"} src={staticFile("a.mp4")} durationInFrames={30} trimBefore={30} />;', encoding='utf-8')
            source = root / 'a.mp4'
            source.touch()
            mapping = root / 'mapping.json'
            save(mapping, {'assets': {}, 'asset_sources': {'a.mp4': str(source)}})
            slips = ledger / 'slips.json'

            def inspect_fixture():
                return bridge.json.loads(bridge.subprocess.check_output(
                    [bridge.TOOLS['node'], str(ROOT / 'clip-source.cjs'), str(bridge.get_source())],
                    cwd=ROOT, creationflags=bridge.subprocess.CREATE_NO_WINDOW,
                ))

            with patch.multiple(bridge, ROOT=root, SOURCE=shot, HISTORY=history_dir, MAPPING=mapping,
                                PROJECTS={'LongmenTrial01': shot}, LEDGER_DIR=ledger,
                                DISCARDS=ledger / 'discard.json', SLIP_USAGE=slips), \
                    patch.object(bridge, 'inspect', side_effect=inspect_fixture), \
                    patch.object(bridge, 'duration', return_value=10), \
                    patch.object(bridge, 'source_head_seconds', return_value=1/3), \
                    patch('studio_history.sync_history'):
                history = StudioHistory(bridge)
                from opening_preferences import shots
                self.assertEqual(shots(shot.read_text(encoding='utf-8'))[0]['timeline_frame'], 0)
                timeline = bridge.inspect()
                self.assertEqual(timeline['clips'][0]['from'], 0)
                moved = bridge.fast_source_changes(timeline, [{
                    'src': 'a.mp4', 'from': 0, 'newSrc': 'a.mp4', 'name': 'Shot',
                    'trim': 30, 'newFrom': 12,
                }])
                self.assertIn('from={12}', moved['source'])
                payload = {'src': 'a.mp4', 'from': 0, 'hash': sha(shot), 'frames': 60}
                first = history.operation('素材滑移', bridge.slip_shot, payload)
                self.assertEqual(first['trim'], 90)
                self.assertEqual(load(slips)[str(source).casefold()]['intervals'], [[1, 4]])
                second = history.operation('素材滑移', bridge.slip_shot, {**payload, 'hash': first['hash'], 'frames': 15})
                self.assertEqual(second['trim'], 105)
                self.assertEqual(load(slips)[str(source).casefold()]['intervals'], [[1, 4.5]])
                self.assertIn((4.5, 10), map(tuple, bridge.unused_windows(str(source), bridge.live_usage_intervals())))
                save(ledger / '规则与状态.json', {'projects': {}, 'reuse_policy': 'test'})
                state = {'groups': [], 'revision': 0, 'merge_revision': 0}
                with patch.object(bridge, 'request', return_value=state):
                    exported = bridge.build_usage_ledger()
                asset = next(iter(exported['assets'].values()))
                self.assertEqual(asset['slip_intervals'], [[1, 4.5]])
                self.assertEqual(asset['used_or_reserved_intervals'], [[1, 4.5]])
                self.assertEqual(exported['overlap_conflicts'], [])
                before = shot.read_bytes(), slips.read_bytes()
                with self.assertRaisesRegex(ValueError, '剩余长度不足'):
                    history.operation('素材滑移', bridge.slip_shot, {**payload, 'hash': second['hash'], 'frames': 500})
                self.assertEqual(before, (shot.read_bytes(), slips.read_bytes()))
                save(ledger / '锁定快照' / 'another.json', {'records': [{
                    'project': 'another', 'original_path': str(source),
                    'source_in_seconds': 5, 'source_out_seconds': 6,
                }]})
                with self.assertRaisesRegex(ValueError, '已占用'):
                    history.operation('素材滑移', bridge.slip_shot, {**payload, 'hash': second['hash'], 'frames': 30})
                self.assertEqual(before, (shot.read_bytes(), slips.read_bytes()))
                history.step('undo', {'version': history.data['version']})
                self.assertEqual(bridge.inspect()['clips'][0]['trim'], 90)
                self.assertEqual(load(slips)[str(source).casefold()]['intervals'], [[1, 4]])
                history.step('redo', {'version': history.data['version']})
                self.assertEqual(before, (shot.read_bytes(), slips.read_bytes()))


if __name__=='__main__':unittest.main()
