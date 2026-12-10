"""困難候選的資訊邊界、真實落點預測與合法操作。"""
from copy import deepcopy
from pathlib import Path
import json,tempfile,unittest
from snorebattle.core import Game,Command,load_data
from snorebattle.ai.expert import ExpertPolicy,observe,load_expert,DEFAULTS
from snorebattle.ai.policy import profile
from snorebattle.replay import state_digest
ROOT=Path(__file__).resolve().parents[1]

class ExpertTests(unittest.TestCase):
    def setUp(self):
        self.config,self.catalog=load_data(ROOT)
        self.config.update(preview=12,duration=24,slaps=2,snore_turn_score=1)
    def game_with_card(self,kind,role=0):
        g=Game(deepcopy(self.config),deepcopy(self.catalog),seed=31)
        g.draw_pile.extend(g.players[role].hand);g.players[role].hand=[]
        c=next(c for c in g.draw_pile if c.definition==kind)
        g.draw_pile.remove(c);g.players[role].hand=[c]
        g.active=role;g.phase='cards'
        return g,c
    def test_visible_plans_match_real_opponent_and_self_landings(self):
        for kind in ('fast','slow','short','long','stagnation','ripple','period','invert'):
            with self.subTest(card=kind):
                g,c=self.game_with_card(kind)
                before=state_digest(g);o=observe(g);plan=o['plans'][kind]
                self.assertEqual(state_digest(g),before)
                g.dispatch(Command(0,'play',c.uid,g.revision))
                if g.phase=='ended':continue
                self.assertAlmostEqual(g.x,plan['opponent_x'])
                self.assertAlmostEqual(g.y,plan['opponent'])
                g.dispatch(Command(1,'to_cards',None,g.revision));g.dispatch(Command(1,'skip',None,g.revision))
                if g.phase!='ended':
                    self.assertAlmostEqual(g.x,plan['self_x']);self.assertAlmostEqual(g.y,plan['self'])
    def test_no_peeking_beyond_visible_range_or_blackout(self):
        g,c=self.game_with_card('fast');g.config['preview']=.1
        o=observe(g)
        self.assertIsNone(o['plans']['fast']['opponent']);self.assertIsNone(o['plans']['fast']['self'])
        g.apply_effect(dict(kind='blackout',duration=5,target='self'))
        o=observe(g);self.assertEqual(o['plans'],{});self.assertEqual(o['future'],[])
        self.assertEqual(o['previews'],{});self.assertNotIn('opponent_hand',o);self.assertNotIn('draw_pile',o)
    def test_opponent_hidden_cards_do_not_change_observation(self):
        g,c=self.game_with_card('silence');a=observe(g)
        g.players[1].hand.reverse();g.draw_pile.reverse()
        self.assertEqual(observe(g),a)
    def test_lock_excludes_cards_and_all_locked_can_skip(self):
        g,c=self.game_with_card('quiet')
        g.players[0].blocked_names=[g.catalog['quiet']['name']]
        o=observe(g);self.assertEqual(o['legal'],[('skip',None)]);self.assertEqual(o['hand'],[])
        self.assertNotIn('quiet',o['plans'])
        p=ExpertPolicy(dict(profile(0,'peak'),kind='expert',expert=dict(DEFAULTS)),4)
        self.assertEqual(p.choose(o),('skip',None))
    def test_deterministic_legal_commands_do_not_mutate_observation(self):
        g,c=self.game_with_card('stagnation',1);o=observe(g);before=deepcopy(o)
        data=dict(profile(1,'peak'),kind='expert',expert=dict(DEFAULTS))
        a=ExpertPolicy(data,42);b=ExpertPolicy(data,42)
        self.assertEqual([a.choose(o) for _ in range(10)],[b.choose(o) for _ in range(10)])
        self.assertEqual(o,before);self.assertIn(a.choose(o),o['legal'])
    def test_last_positive_opportunity_uses_slap(self):
        g=Game(self.config,self.catalog,seed=33);g.active=1;g.phase='action';g.x=23.9;g.y=134
        o=observe(g);o['y']=134;o['duration']=24;o['scores']=[1000,0]
        p=ExpertPolicy(profile(1,'peak'),42)
        self.assertEqual(p.choose(o),('slap',None))
    def test_profile_rejects_nonfinite_or_out_of_bounds_weights(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'expert.json';data=dict(profile(0,'peak'),kind='expert',expert=dict(DEFAULTS))
            p.write_text(json.dumps(data),encoding='utf-8');self.assertEqual(load_expert(p)['role'],0)
            for value in (float('nan'),True,10000):
                data['expert']['risk']=value;p.write_text(json.dumps(data),encoding='utf-8')
                with self.assertRaises(ValueError):load_expert(p)
