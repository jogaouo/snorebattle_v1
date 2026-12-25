from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import random,unittest
from snorebattle.core import Game,load_data
from snorebattle.effects import Effect,WAVE_KINDS
from snorebattle.wave import Wave
from snorebattle.replay import state_digest
from snorebattle.ai.policy import profile
from snorebattle.ai.formula import FormulaObserver
from snorebattle.ai.search import SearchPolicy,FormulaSearchObserver,validate_profile

ROOT=Path(__file__).resolve().parents[1]

class FormulaSearchTests(unittest.TestCase):
    def game(self):
        config,catalog=load_data(ROOT);config.update(preview=1,duration=18,interval=1.5)
        g=Game(config,catalog,seed=42);cards=g.players[0].hand+g.players[1].hand+g.draw_pile
        own=[next(c for c in cards if c.definition==id) for id in ('ripple','period','swell','bonus')]
        remaining=[c for c in cards if c not in own];g.players[1].hand=own;g.players[0].hand=remaining[:3];g.draw_pile=remaining[3:]
        g.active=1;g.phase='cards';g.players[1].turns=1
        return g
    def data(self):
        expert=dict(profile(1,'peak'),kind='expert',tactics={'slap_setup':1})
        formula=dict(schema=1,kind='formula',role=1,name='test_formula',baseline=expert)
        return dict(schema=1,kind='search',role=1,name='formula_search_test',persistent_fallback=True,wave_model='public_formula',
            rollouts=[dict(profile(0,'peak'),kind='expert'),formula],
            search=dict(iterations=8,tree_depth=4,rollout_commands=6,max_seconds=0))
    def play(self,g,id):
        if g.phase=='action':g.to_cards()
        g.play(next(c.uid for c in g.players[g.active].hand if c.definition==id))
    def pass_turn(self,g):
        if g.phase=='action':g.to_cards()
        g.skip()
    def test_sample_future_and_new_effects_match_formal_wave(self):
        g=self.game();self.play(g,'ripple');self.pass_turn(g);self.play(g,'period');self.pass_turn(g);g.to_cards()
        o=FormulaSearchObserver()(g);s=o['_position'].sample(random.Random(1))
        self.assertIsNot(s.wave,g.wave)
        self.assertEqual(sum(e.kind in WAVE_KINDS for e in s.effects),sum(e.kind in WAVE_KINDS for e in g.effects))
        for x in (g.x,g.x+.1,9,12,17):self.assertAlmostEqual(s.wave.value(x),g.wave.value(x))
        self.play(g,'swell');self.play(s,'swell')
        for x in (8,9,10,12,17):self.assertAlmostEqual(s.wave.value(x),g.wave.value(x))
        self.pass_turn(s)
        self.assertEqual(FormulaObserver(diagnostics=False,combinations=False)(s)['formula_status'],'ready')
    def test_slap_reset_uses_base_wave_in_simulation(self):
        g=self.game();self.play(g,'ripple');self.pass_turn(g);self.play(g,'swell');self.pass_turn(g)
        self.assertGreater(g.y,0)
        s=FormulaSearchObserver()(g)['_position'].sample(random.Random(2))
        g.slap();s.slap();self.pass_turn(g);self.pass_turn(s)
        for x in (g.x,g.x+.25,12,17):self.assertAlmostEqual(g.wave.value(x),s.wave.value(x))
        self.assertEqual(FormulaObserver(diagnostics=False,combinations=False)(s)['formula_status'],'ready')
    def test_snapshot_does_not_read_real_unknown_wave_or_hidden_cards(self):
        g=self.game();a=FormulaSearchObserver()(g);original=g.wave.value;end=g.x+g.stat('preview',1)
        def protected(x):
            if x>end+1e-9:raise AssertionError('real hidden wave queried')
            return original(x)
        g.wave.value=protected;g.players[0].hand[0],g.draw_pile[0]=g.draw_pile[0],g.players[0].hand[0]
        g.draw_pile.reverse();g.rng.seed(999)
        b=FormulaSearchObserver()(g)
        self.assertEqual(asdict(a['_position']),asdict(b['_position']))
        self.assertNotIn('seed',b['_position'].config)
    def test_search_is_legal_repeatable_and_keeps_bonus_filter(self):
        g=self.game();o=FormulaSearchObserver()(g);before=state_digest(g)
        a,b=SearchPolicy(self.data(),4),SearchPolicy(self.data(),4)
        self.assertEqual(a.choose(o),b.choose(o));self.assertIn(a.choose(o),o['legal'])
        self.assertEqual(state_digest(g),before);self.assertFalse(a.last_search['errors'])
        self.assertEqual(a.last_search['wave_model'],'public_formula')
        self.assertEqual(a.last_search['iterations'],8)
        self.assertNotIn(['play','bonus'],a.last_search['actions'])
    def test_compact_publications_preserve_current_fade_and_same_x_order(self):
        observer=FormulaObserver();observer.wave=Wave(50,12,.5);observer.waves=[]
        first=Effect('scale',0,None,None,dict(factor=2));second=Effect('sin_add',.1,4,None,dict(amplitude=45,period=5))
        observer.wave.publish(0,[first]);observer.wave.publish(.1,[first,second]);observer.wave.publish(.1,[second])
        for start in (.1,.2,.7):
            data=observer.public_snapshot(start);w=Wave(data['amplitude'],data['period'],data['fade'])
            for p in data['publications']:w.publish(p['x'],[Effect(**e) for e in p['effects']])
            for x in (start,start+.001,start+.1,start+1):self.assertAlmostEqual(w.value(x),observer.wave.value(x))
        self.assertEqual(len(observer.public_snapshot(.7)['publications']),1)
    def test_blind_root_does_not_get_exact_formula_snapshot(self):
        g=self.game();g.apply_effect(dict(kind='blackout',duration=6,target='self'))
        o=FormulaSearchObserver()(g);self.assertIsNone(o['_position'].formula)
        a=SearchPolicy(self.data(),2);self.assertIn(a.choose(o),o['legal']);self.assertEqual(a.last_search['wave_model'],'approximate')
    def test_invalid_formula_search_options_rejected(self):
        for change in ({'wave_model':'unknown'},{'rollout_formula_combinations':'yes'},{'root_top_k':True},{'root_top_k':-1},{'rollout_formula_horizon':2}):
            with self.assertRaises(ValueError):validate_profile(dict(self.data(),**change))
    def test_root_shortlist_keeps_baseline_and_respects_budget(self):
        g=self.game();o=FormulaSearchObserver()(g);data=dict(self.data(),root_top_k=4,rollout_formula_horizon=6)
        a=SearchPolicy(data,2);self.assertIn(a.choose(o),o['legal'])
        self.assertLessEqual(len(a.last_search['actions']),4);self.assertTrue(a.last_search['pruned_actions'])
        action,uid=a.last_search['baseline'];definition=next((c['id'] for c in o['hand'] if c['uid']==uid),None)
        self.assertIn([action,definition],a.last_search['actions']);self.assertFalse(a.last_search['errors'])

if __name__=='__main__':unittest.main()
