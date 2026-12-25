from pathlib import Path
from copy import deepcopy
import unittest
from snorebattle.core import Game,Command,load_data
from snorebattle.ai.expert import load_expert,observe
from snorebattle.ai.search import load_search,validate_profile
from snorebattle.ai.factory import make_agent

ROOT=Path(__file__).resolve().parents[1]
class SnorerSearchTests(unittest.TestCase):
    def setup_game(self):
        config,cards=load_data(ROOT);g=Game(config,cards,seed=9700000001)
        p=load_search(ROOT/'data/ai/expert_slapper_5s.json');p.update(role=0,name='test_snorer')
        p['rollouts'][0]=load_expert(ROOT/'data/ai/expert_tactics_snorer_v1.json')
        p['search'].update(iterations=8,rollout_commands=6)
        policy,observer=make_agent(validate_profile(p),9)
        return g,policy,observer
    def test_public_physics_does_not_replace_expert_visible_plans(self):
        g,p,observer=self.setup_game();g.to_cards()
        ordinary=observe(g);o=observer(g)
        for key in ordinary:self.assertEqual(o[key],ordinary[key])
        self.assertIsNotNone(o['_position'].formula)
        self.assertIn(p.choose(o),o['legal']);self.assertFalse(p.last_search['errors'])
    def test_exchange_reobserves_hand_and_keeps_deadline(self):
        g,p,observer=self.setup_game();g.y=50
        o=observer(g);p.choose(o);deadline=p.short_policy.turn_deadline
        action,uid=next(m for m in o['legal'] if m[0]=='action_exchange')
        old={c.uid for c in g.players[0].hand};g.dispatch(Command(0,action,uid,g.revision))
        fresh=observer(g);self.assertNotEqual(old,{c['uid'] for c in fresh['hand']})
        self.assertEqual(fresh['legal'],[('to_cards',None)])
        self.assertEqual(p.choose(fresh),('to_cards',None));self.assertEqual(p.short_policy.turn_deadline,deadline)
        g.to_cards();fresh=observer(g)
        self.assertIn(p.choose(fresh),fresh['legal']);self.assertEqual(p.short_policy.turn_deadline,deadline)
        self.assertFalse(p.last_search['errors'])
    def test_score_then_cards_keeps_budget(self):
        g,p,observer=self.setup_game();g.y=50;p.choose(observer(g));deadline=p.short_policy.turn_deadline
        g.score();p.choose(observer(g));g.to_cards();o=observer(g)
        self.assertIn(p.choose(o),o['legal']);self.assertEqual(p.short_policy.turn_deadline,deadline)
    def test_hidden_hands_do_not_affect_snapshot(self):
        g,p,observer=self.setup_game();a=observer(g)
        g.players[1].hand[0],g.draw_pile[0]=g.draw_pile[0],g.players[1].hand[0];g.draw_pile.reverse();g.rng.seed(123)
        b=observer(g);self.assertEqual(a['_position'],b['_position'])
if __name__=='__main__':unittest.main()
