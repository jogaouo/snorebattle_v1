from copy import deepcopy
from pathlib import Path
import unittest
from snorebattle.core import Game,load_data
from snorebattle.replay import state_digest
from snorebattle.ai.policy import profile
from snorebattle.ai.search import SearchPolicy,FormulaSearchObserver,validate_profile

ROOT=Path(__file__).resolve().parents[1]

class ShortSearchTests(unittest.TestCase):
    def game(self):
        config,catalog=load_data(ROOT);config.update(preview=1,duration=18,interval=1.5)
        g=Game(config,catalog,seed=19);g.to_cards();g.skip()
        return g
    def data(self,**short):
        base=dict(profile(1,'peak'),kind='expert',tactics={'slap_setup':1})
        formula=dict(schema=1,kind='formula',role=1,name='short_test_formula',baseline=base)
        return dict(schema=1,kind='search',role=1,name='short_test',persistent_fallback=True,wave_model='public_formula',
            search_mode='paired_adaptive',short_search=dict(turn_seconds=5,**short),
            rollout_formula_horizon=6,rollouts=[dict(profile(0,'peak'),kind='expert'),formula],
            search=dict(iterations=12,tree_depth=6,rollout_commands=6,max_seconds=5))
    def test_low_value_early_slap_skips_search_and_keeps_budget_for_cards(self):
        g=self.game();p=SearchPolicy(self.data(),4)
        p.short_policy._simulate=lambda *args:(_ for _ in ()).throw(AssertionError('unnecessary simulation'))
        self.assertEqual(p.choose(FormulaSearchObserver()(g)),('to_cards',None))
        self.assertEqual(p.last_search['iterations'],0);self.assertIsNotNone(p.last_search['skipped'])
    def test_paired_actions_use_same_world_and_accept_consistent_improvement(self):
        g=self.game();g.to_cards();data=self.data(max_candidates=2,min_pairs=2);data['search']['iterations']=18
        p=SearchPolicy(data,4);p.short_policy.clock=lambda:0
        worlds={};calls=[]
        def simulate(position,move,seed,deadline):
            first=seed not in worlds;worlds.setdefault(seed,move);calls.append((seed,move))
            return float(not first),True,True
        p.short_policy._simulate=simulate;o=FormulaSearchObserver()(g);before=state_digest(g)
        self.assertIn(p.choose(o),o['legal']);self.assertEqual(state_digest(g),before)
        self.assertEqual(p.last_search['decision'],'search');self.assertEqual(p.last_search['iterations'],18)
        self.assertEqual(len(worlds),9)
        for seed in worlds:self.assertEqual(sum(s==seed for s,m in calls),2)
        self.assertNotEqual(p.last_search['chosen'],[p.last_search['baseline'][0],next((c['id'] for c in o['hand'] if c['uid']==p.last_search['baseline'][1]),None)])
    def test_action_and_cards_share_one_deadline_and_new_turn_resets_it(self):
        g=self.game();data=self.data(max_candidates=2);data['search']['iterations']=2000
        p=SearchPolicy(data,3);clock=[0.0];p.short_policy.clock=lambda:clock[0];observer=FormulaSearchObserver()
        p.choose(observer(g));deadline=p.short_policy.turn_deadline;self.assertEqual(deadline,5)
        g.to_cards();clock[0]=1
        def simulate(*args):clock[0]+=.5;return .5,True,True
        p.short_policy._simulate=simulate;p.choose(observer(g))
        self.assertEqual(p.short_policy.turn_deadline,deadline);self.assertEqual(p.last_search['turn_elapsed'],5)
        self.assertEqual(p.last_search['iterations'],8)
        g.skip();g.to_cards();g.skip();clock[0]=10;p.choose(observer(g))
        self.assertEqual(p.short_policy.turn_deadline,15)
    def test_real_rollouts_are_legal_repeatable_and_do_not_read_hidden_state(self):
        g=self.game();g.to_cards();o=FormulaSearchObserver()(g);before=state_digest(g)
        a,b=SearchPolicy(self.data(),5),SearchPolicy(self.data(),5)
        a.short_policy.clock=b.short_policy.clock=lambda:0
        self.assertEqual(a.choose(o),b.choose(o));self.assertIn(a.last_search['baseline'][0],('play','discard','skip'))
        self.assertEqual(state_digest(g),before);self.assertFalse(a.last_search['errors'])
        g.players[0].hand[0],g.draw_pile[0]=g.draw_pile[0],g.players[0].hand[0];g.draw_pile.reverse();g.rng.seed(999)
        c=SearchPolicy(self.data(),5);c.short_policy.clock=lambda:0
        c.choose(FormulaSearchObserver()(g));self.assertEqual(a.last_search['chosen'],c.last_search['chosen'])
        self.assertEqual(a.last_search['paired_stats'],c.last_search['paired_stats'])
    def test_insufficient_paired_evidence_keeps_baseline(self):
        g=self.game();g.to_cards();data=self.data(max_candidates=2);data['search']['iterations']=2
        p=SearchPolicy(data,2);p.short_policy.clock=lambda:0
        p.choose(FormulaSearchObserver()(g));self.assertTrue(p.last_search['decision'].startswith('策略保底'))
    def test_last_chance_small_slap_is_not_blocked(self):
        g=self.game();g.x=17.9;g.y=g.wave.value(g.x)
        p=SearchPolicy(self.data(),2);p.short_policy.clock=lambda:0
        self.assertEqual(p.choose(FormulaSearchObserver()(g)),('slap',None))
    def test_invalid_short_search_settings_rejected(self):
        for change in ({'max_candidates':True},{'min_pairs':0},{'confidence':float('nan')},{'unknown':3}):
            with self.assertRaises(ValueError):validate_profile(self.data(**change))

if __name__=='__main__':unittest.main()
