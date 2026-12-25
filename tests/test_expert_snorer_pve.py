from copy import deepcopy
import json,time,unittest
from unittest.mock import patch
from tests.test_background_ai import ExpertPvETests,FakeBackground,ROOT
from snorebattle.ai.factory import make_agent
from snorebattle.pve_search import SnorerBackground
from snorebattle.core import Game,Command,load_data

class SnorerControllerTests(ExpertPvETests):
    # 繼承既有巴掌回歸測試，同時增加打呼逐步觀察檢查。
    def start_snorer(self):
        self.app.stop_computer()
        self.extra_patch=patch('snorebattle.pve_search.BackgroundAgent',FakeBackground)
        self.extra_patch.start();self.addCleanup(self.extra_patch.stop)
        self.app.start_pve(1,'expert');self.app.camera_duration=0
        return self.app.lab_mode,self.app.game
    def test_snorer_available_and_exchange_resubmits_actual_hand(self):
        mode,g=self.start_snorer();self.now+=2000;mode.tick()
        self.assertEqual(mode.profile['role'],0);self.assertEqual(mode.agent.options['max_seconds'],5)
        mode.background.clock=lambda:mode.background.turn_started # 讓測試不觸發watchdog
        bg=mode.background.client;r=g.revision
        g.y=50;o=mode.observe(g);uid=next(uid for action,uid in o['legal'] if action=='action_exchange')
        original={c.uid for c in g.players[0].hand}
        bg.messages=[dict(type='decision',request=mode._background_request,game_id=g.id,turn=g.turn,
            revision=r,action='action_exchange',card_uid=uid,decision='test',search=None),dict(type='done',request=mode._background_request)]
        mode.tick();self.assertEqual(g.revision,r+1)
        self.assertNotEqual(original,{c.uid for c in g.players[0].hand})
        self.now+=2000;mode.tick();mode.tick()
        fresh=bg.submissions[-1][0]
        self.assertEqual({c['uid'] for c in fresh['hand']},{c.uid for c in g.players[0].hand})
        self.assertEqual(fresh['legal'],[('to_cards',None)])
        self.app.render()
    def test_snorer_timeout_falls_back_instead_of_stopping(self):
        mode,g=self.start_snorer();self.now+=2000;mode.tick();r=g.revision
        mode.background.clock=lambda:mode.background.turn_started+9
        mode.tick()
        self.assertEqual(g.revision,r+1);self.assertEqual(mode.message,'')
        self.assertTrue(mode.background.disabled);self.assertFalse(mode.background.closed)
        self.assertTrue(mode.background.client.closed);self.app.render()
        self.assertIn('Expert保底',mode.recorder.data['commands'][-1]['decision'])
    def test_snorer_win_is_recorded(self):
        mode,g=self.start_snorer()
        g.achievements.consume(dict(type='game_ended',winner=1,player=1,timestamp='test'))
        self.assertIn('win_expert_snorer',g.achievements.unlocked)

class RealSnorerWorkerTests(unittest.TestCase):
    def test_real_worker_returns_one_action_and_accepts_actual_new_hand(self):
        config,cards=load_data(ROOT);g=Game(config,cards,seed=44)
        profile=json.loads((ROOT/'data/ai/expert_snorer_5s.json').read_text(encoding='utf-8'))
        profile['short_search']['turn_seconds']=.1;profile['search']['max_seconds']=.1
        agent,observer=make_agent(profile,4);client=SnorerBackground(profile,4)
        def request():
            client.submit(observer(g),g.id,g.turn);messages=[];deadline=time.monotonic()+6
            while time.monotonic()<deadline:
                messages+=client.poll()
                if any(m['type']=='done' for m in messages):break
                time.sleep(.01)
            self.assertFalse(client.disabled,messages)
            moves=[m for m in messages if m['type']=='decision'];self.assertEqual(len(moves),1)
            self.assertIn((moves[0]['action'],moves[0]['card_uid']),observer(g)['legal'])
            return moves[0]
        try:
            request()
            g.y=50;o=observer(g)
            action,uid=next(m for m in o['legal'] if m[0]=='action_exchange')
            g.dispatch(Command(0,action,uid,g.revision))
            move=request();self.assertEqual(move['action'],'to_cards')
            g.to_cards();move=request()
            self.assertEqual(move['revision'],g.revision)
        finally:client.close();client.client.process.wait(timeout=3)
if __name__=='__main__':unittest.main()
