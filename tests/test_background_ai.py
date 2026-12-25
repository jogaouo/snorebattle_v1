from copy import deepcopy
import json,os,shutil,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'.vendor')]
os.environ['SDL_VIDEODRIVER']='dummy';os.environ['SDL_AUDIODRIVER']='dummy';os.environ['PYGAME_HIDE_SUPPORT_PROMPT']='1'
import pygame
from snorebattle.app import App
from snorebattle.core import Game,Command,load_data
from snorebattle.ai.background import BackgroundAgent
from snorebattle.ai.search import FormulaSearchObserver
from snorebattle.ai.worker import encode_observation,decode_observation,card_phase_observation
from snorebattle.ai.environment import stable_seed
from snorebattle.replay import state_digest

def profile():
    data=json.loads((ROOT/'data/ai/expert_slapper_5s.json').read_text(encoding='utf-8'))
    data['short_search']['turn_seconds']=.1;data['search']['max_seconds']=.1
    return data

def game():
    config,catalog=load_data(ROOT);config.update(seed=19,preview=1,duration=18)
    g=Game(config,catalog,seed=19);g.to_cards();g.skip();return g

class WorkerProtocolTests(unittest.TestCase):
    def test_protocol_only_transfers_masked_snapshot_and_card_phase_matches_real_game(self):
        g=game();o=FormulaSearchObserver()(g);before=state_digest(g)
        encoded=json.loads(json.dumps(encode_observation(o),allow_nan=False));decoded=decode_observation(encoded)
        self.assertNotIn('seed',decoded['_position'].config)
        self.assertFalse(any(k in encoded for k in ('events','opponent_hand','draw_pile','rng')))
        predicted=card_phase_observation(decoded);self.assertEqual(before,state_digest(g))
        g.dispatch(Command(1,'to_cards',None,g.revision));actual=FormulaSearchObserver()(g)
        for key in ('legal','hand','scores','formula_plans','formula_pairs','formula_delayed'):
            self.assertEqual(predicted[key],actual[key],key)
        self.assertEqual(predicted['_position'].public['revision'],g.revision)
    def test_real_hidden_process_streams_two_legal_actions_and_closes(self):
        g=game();client=BackgroundAgent(profile(),stable_seed(g.seed,1))
        try:
            request=client.submit(FormulaSearchObserver()(g),g.id,g.turn);messages=[];deadline=time.monotonic()+8
            while time.monotonic()<deadline:
                batch=client.poll();messages+=batch
                if any(m['type'] in ('done','error') for m in batch):break
                time.sleep(.01)
            self.assertFalse([m for m in messages if m['type']=='error'],messages)
            self.assertTrue(any(m['type']=='done' for m in messages),messages)
            results=[m for m in messages if m['type']=='decision']
            self.assertEqual(len(results),2)
            for r in results:
                self.assertEqual(r['request'],request);self.assertEqual(r['revision'],g.revision)
                o=FormulaSearchObserver()(g);self.assertIn((r['action'],r['card_uid']),o['legal'])
                g.dispatch(Command(1,r['action'],r['card_uid'],g.revision))
            self.assertEqual(g.active,0)
        finally:
            client.close();client.process.wait(timeout=3)
        self.assertTrue(client.closed);self.assertIsNotNone(client.process.poll())

class FakeBackground:
    instances=[]
    def __init__(self,*args,**kwargs):
        self.busy=False;self.closed=False;self.serial=0;self.messages=[];self.submissions=[];self.instances.append(self)
    def submit(self,o,game_id,turn):
        self.serial+=1;self.busy=True;self.submissions.append((deepcopy(o),game_id,turn));return self.serial
    def poll(self):
        items=self.messages;self.messages=[]
        if any(m['type'] in ('done','error') for m in items):self.busy=False
        return items
    def close(self):self.closed=True;self.busy=False

class ExpertPvETests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        shutil.copytree(ROOT/'data',self.root/'data');self.now=1000
        self.clock=patch('pygame.time.get_ticks',side_effect=lambda:self.now);self.clock.start()
        self.background=patch('snorebattle.ai.background.BackgroundAgent',FakeBackground);self.background.start()
        self.app=App(self.root);self.app.preferences['tutorial_done']=True;self.app.start_pve(0,'expert');self.app.camera_duration=0
    def tearDown(self):
        self.app.stop_computer();self.background.stop();self.clock.stop();pygame.quit();self.temp.cleanup()
    def bot_turn(self):
        self.app.command('to_cards');self.app.command('skip')
        self.assertEqual(self.app.game.active,1)
        return self.app.lab_mode,self.app.game
    def test_expert_bundled_model_has_five_second_budget(self):
        mode=self.app.lab_mode
        self.assertEqual(mode.profile['name'],'expert_slapper_economy_v2')
        self.assertEqual(mode.agent.options['max_seconds'],5)
        self.assertEqual(mode.agent.short_policy.short['turn_seconds'],5)
        self.assertEqual(mode.profile['training_run'],'search-improved5s-20261225-183120-718871')
    def test_starts_during_animation_without_blocking_or_applying_early(self):
        mode,g=self.bot_turn();self.app.card_anim=object();before=g.revision
        with patch.object(mode.agent,'choose',side_effect=AssertionError('main thread search')):mode.tick()
        self.assertTrue(mode.background.busy);self.assertEqual(len(mode.background.submissions),1)
        self.assertEqual(g.revision,before);self.app.card_anim=None
    def test_valid_plan_applies_in_order_and_is_recorded_without_exposing_selection(self):
        mode,g=self.bot_turn();mode.tick();bg=mode.background;r=g.revision;request=mode._background_request
        selected=self.app.selected
        bg.messages=[dict(type='decision',request=request,game_id=g.id,turn=g.turn,revision=r,action='to_cards',card_uid=None,decision='test',search=None),
            dict(type='decision',request=request,game_id=g.id,turn=g.turn,revision=r+1,action='skip',card_uid=None,decision='test',search=None),dict(type='done',request=request)]
        self.now+=2000;mode.tick();self.assertEqual(g.phase,'cards');self.assertEqual(g.revision,r+1)
        mode.tick();self.assertEqual(g.active,0);self.assertEqual(g.revision,r+2)
        self.assertEqual(mode.recorder.data['commands'][-1]['action'],'skip')
        self.assertEqual(self.app.selected,selected)
    def test_stale_revision_or_old_game_result_is_never_applied(self):
        mode,g=self.bot_turn();mode.tick();before=g.revision
        mode.background.messages=[dict(type='decision',request=mode._background_request,game_id=g.id,turn=g.turn,revision=before-1,action='to_cards',card_uid=None,decision='stale',search=None),dict(type='done',request=mode._background_request)]
        self.now+=2000;mode.tick();self.assertEqual(g.revision,before)
        mode.background.messages=[dict(type='decision',request=mode._background_request,game_id='old',turn=g.turn,revision=before,action='to_cards',card_uid=None,decision='old',search=None)]
        mode.tick();self.assertEqual(g.revision,before)
    def test_leaving_and_restarting_close_the_previous_worker(self):
        old=self.app.lab_mode.background;self.app.set_scene('menu');self.assertTrue(old.closed)
        self.app.start_pve(0,'expert');current=self.app.lab_mode.background
        self.assertIsNot(current,old);self.app.restart_match();self.assertTrue(current.closed)
        self.assertEqual(self.app.lab_mode.difficulty,'expert')
    def test_expert_win_achievement_only_credits_human_on_standard_setup(self):
        achievements=self.app.game.achievements
        achievements.consume(dict(type='game_ended',winner=0,player=0,timestamp='test'))
        self.assertIn('win_expert_slapper',achievements.unlocked)
    def test_background_error_stops_once_and_keeps_gui_available(self):
        mode,g=self.bot_turn();mode.tick();before=g.revision
        mode.background.messages=[dict(type='error',request=mode._background_request,error='worker failed')]
        mode.tick();self.assertTrue(mode.background.closed);self.assertEqual(mode.message,'worker failed')
        self.app.render();self.assertEqual(g.revision,before)

if __name__=='__main__':unittest.main()
