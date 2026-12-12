import tempfile,unittest,wave,json
from pathlib import Path
from unittest.mock import patch
from pipeline_core import Batch,save,load,sha,picture_beats,shot_windows,ROOT
from external_inputs import import_inputs
from subtitle_core import read_srt,validate,build_cues,frame_captions,write_cues
import batch_pipeline as pipeline
import review_bridge as bridge


class ProductionTests(unittest.TestCase):
    def test_tiny_spoken_line_does_not_force_a_flash_picture_cut(self):
        rules=load(ROOT/'batch_rules.json')
        rows=[{'text':'朋友喊我拍照','start':0,'end':2},{'text':'拍吧','start':2.02,'end':2.3},{'text':'拍得好看一点','start':2.32,'end':4.5}]
        beats=picture_beats(rows,[['a'],['b'],['c']],144,rules)
        self.assertEqual(len(beats),2)
        self.assertIn('拍吧',beats[0]['row']['text'])
        for i,beat in enumerate(beats):
            cuts=shot_windows(beat['start'],beat['end'],len(beat['ids']),[],rules,opening=i==0)
            self.assertTrue(all(24<=z-a<=75 for a,z in zip(cuts,cuts[1:])))
    def fixture(self,folder):
        save(folder/'批次配置.json',{'date':'261115','scripts':'scripts.json','audio_dir':'audio','plans':'audio/制作计划.json','choices':'choices.json','edit_plan':'edit.json','input_mode':'external'})
        save(folder/'scripts.json',[[21,'泡汤',['今天泡汤']]])
        batch=Batch(folder/'批次配置.json');batch.audio_dir.mkdir()
        base=batch.basename(1,'泡汤');audio=batch.audio_dir/(base+'.wav')
        with wave.open(str(audio),'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(8000);f.writeframes(b'\0\0'*16000)
        srt=batch.audio_dir/(base+'.srt');srt.write_text('1\n00:00:00,100 --> 00:00:01,800\n今天泡汤\n',encoding='utf-8')
        return batch,audio,srt

    def test_external_import_and_picture_plan_preserve_supplied_cues_without_asr(self):
        with tempfile.TemporaryDirectory() as temp:
            batch,audio,srt=self.fixture(Path(temp));before=(sha(audio),sha(srt))
            with patch.object(pipeline.urllib.request,'urlopen',side_effect=AssertionError('no TTS or ASR')):
                plans=import_inputs(batch);self.assertEqual(plans[0]['input_mode'],'external')
                pipeline.asr(batch)
                with self.assertRaisesRegex(ValueError,'外部配音'):pipeline.voice(batch)
                save(batch.choices_path,{'21':[['g','h']]})
                other={'project':'LongmenTrial22','manual_edit':'preserve'};save(batch.edit_path,[other])
                state={'groups':[{'id':'g','key':'group','members':[{'path':str(audio),'effective':'A','human':True,'source_changed':False,'cg_suspicion':False,'aspect':{'aspect_bucket':'9:16'}}]}]}
                state['groups'].append({'id':'h','key':'other-group','members':[
                    {**state['groups'][0]['members'][0],'path':str(Path(temp)/'other.mp4')}]})
                with patch.object(pipeline,'load',wraps=load),patch.object(bridge,'request',return_value=state),patch.object(bridge,'live_usage_intervals',return_value={}),patch.object(bridge,'unused_windows',return_value=[(0.5,10)]):
                    result=pipeline.plan(batch,['LongmenTrial21'])
                self.assertEqual(result[0]['captions'],frame_captions(read_srt(srt)))
                self.assertEqual(load(batch.edit_path)[1],other)
            self.assertEqual(before,(sha(audio),sha(srt)))
            self.assertFalse(list(batch.audio_dir.glob('*.words.json')))

    def test_failed_import_never_overwrites_existing_plan(self):
        with tempfile.TemporaryDirectory() as temp:
            batch,audio,srt=self.fixture(Path(temp));save(batch.plan_path,[{'project':'old'}]);before=batch.plan_path.read_bytes()
            srt.write_text('1\n00:00:00,100 --> 00:00:02,800\n今天泡汤\n',encoding='utf-8')
            with self.assertRaises(ValueError):import_inputs(batch)
            self.assertEqual(before,batch.plan_path.read_bytes())

    def test_music_master_is_preserved_outside_preview_cache_and_reused(self):
        import os
        with tempfile.TemporaryDirectory() as temp:
            batch,audio,srt=self.fixture(Path(temp));p=import_inputs(batch)[0]
            p.update(total_frames=60,clips=[],captions=[]);save(batch.edit_path,[p])
            batch.data['music_map']={p['basename']:str(audio)}
            engine=Path(temp)/'engine';public=engine/'public/assets';public.mkdir(parents=True);(engine/'src').mkdir()
            from asset_storage import ensure_media_reference
            ensure_media_reference(audio,public/'original-music.wav')
            with patch.object(pipeline,'ROOT',engine),patch.object(pipeline,'api',side_effect=lambda path,*args:{'token':'test'} if path=='/history' else {'projects':[]}):
                pipeline.attach(batch)
                master=batch.audio_dir/(p['basename']+'.music.wav');first=(sha(master),master.stat().st_mtime_ns)
                self.assertTrue(os.path.samefile(master,public/master.name))
                (public/master.name).unlink()
                pipeline.attach(batch)
                self.assertEqual(first,(sha(master),master.stat().st_mtime_ns))
                self.assertTrue(os.path.samefile(master,public/master.name))

    def test_srt_overlap_and_wrong_text_are_rejected(self):
        with self.assertRaises(ValueError):validate([{'start':0,'end':1,'text':'今天'},{'start':0.9,'end':2,'text':'泡汤'}],['今天泡汤'],2)
        with self.assertRaises(ValueError):validate([{'start':0,'end':1,'text':'明天泡汤'}],['今天泡汤'],2)

    def test_shared_builder_preserves_question_and_quotation_marks(self):
        p={'lines':['你说“泡汤”？','我说好。'],'full_text':'你说“泡汤”？我说好。','duration':4}
        text='你说泡汤我说好';rec={'words':[{'word':c,'start':i*0.4+0.1,'end':i*0.4+0.4} for i,c in enumerate(text)]}
        cues=build_cues(p,rec);self.assertEqual(cues[0]['text'],'你说“泡汤”？')
        with tempfile.TemporaryDirectory() as temp:
            f=Path(temp)/'sub.srt';write_cues(f,cues);validate(read_srt(f),p['lines'],4)

    def test_unified_ledger_survives_deleted_projects_and_deduplicates_snapshots(self):
        with tempfile.TemporaryDirectory() as temp:
            ledger=Path(temp);frozen=ledger/'锁定快照';frozen.mkdir()
            save(ledger/'规则与状态.json',{'projects':{},'reuse_policy':'used_intervals_only'})
            record={'project':'LongmenTrial01','status':'rendered','shot':1,'shot_name':'old','asset_id':'a','original_path':str(ledger/'original.mp4'),'source_in_seconds':1,'source_out_seconds':3,'timeline_in_seconds':0,'timeline_duration_seconds':2,'group_key':'g'}
            for name in ['batch','project']:save(frozen/(name+'.json'),{'records':[record]})
            before=[p.read_bytes() for p in sorted(frozen.glob('*.json'))]
            with patch.multiple(bridge,LEDGER_DIR=ledger,PROJECTS={}),patch.object(bridge,'request',return_value={'groups':[],'revision':0,'merge_revision':0}),patch.object(bridge,'duration',return_value=10),patch.object(bridge,'is_discarded',return_value=False):result=bridge.build_usage_ledger()
            self.assertEqual(result['counts']['historical_shots'],1);self.assertEqual(result['counts']['current_shots'],0)
            self.assertEqual(result['assets']['a']['used_or_reserved_intervals'],[[1,3]])
            self.assertEqual(result['assets']['a']['remaining_intervals'],[[0,1],[3,10]])
            self.assertEqual(before,[p.read_bytes() for p in sorted(frozen.glob('*.json'))])

if __name__=='__main__':unittest.main()
