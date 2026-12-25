from copy import deepcopy
from pathlib import Path
import unittest
from snorebattle.core import Game,load_data
from snorebattle.replay import state_digest
from snorebattle.ai.policy import profile
from snorebattle.ai.formula import FormulaObserver,FormulaPolicy,validate

ROOT=Path(__file__).resolve().parents[1]

class FormulaTests(unittest.TestCase):
    def game(self,ids=('ripple','ripple_reverse','swell','invert','stagnation')):
        config,catalog=load_data(ROOT);config.update(preview=1,interval=1.5,duration=60)
        g=Game(config,catalog,seed=27);cards=g.players[0].hand+g.players[1].hand+g.draw_pile
        own=[]
        for id in ids:own.append(next(c for c in cards if c.definition==id and c not in own))
        remaining=[c for c in cards if c not in own];g.players[1].hand=own;g.players[0].hand=remaining[:3];g.draw_pile=remaining[3:]
        g.active=1;g.phase='cards';g.players[1].turns=1
        return g
    def data(self):
        return dict(schema=1,kind='formula',role=1,name='formula_test',baseline=dict(profile(1,'peak'),kind='expert',tactics={'slap_setup':1}))
    def play(self,g,id):
        if g.phase=='action':g.to_cards()
        g.play(next(c.uid for c in g.players[g.active].hand if c.definition==id))
    def pass_turn(self,g):
        if g.phase=='action':g.to_cards()
        g.skip()
    def test_future_own_landings_and_peak_positions_are_calculated_from_formula(self):
        g=self.game();o=FormulaObserver()(g)
        self.assertEqual(o['formula_status'],'ready')
        p=o['formula_plans']['current'];self.assertEqual(p['self_x'],3)
        self.assertAlmostEqual(p['self'],50)
        self.assertTrue(any(abs(peak['x']-3)<.02 for peak in p['wave_peaks']))
        self.assertGreater(p['own_landings'][-1]['x'],g.x+g.stat('preview',1))
    def test_one_card_projection_matches_actual_game_after_opponent_pass(self):
        g=self.game();before=state_digest(g);o=FormulaObserver()(g);plan=o['formula_plans']['ripple']
        self.assertEqual(before,state_digest(g));self.play(g,'ripple');self.pass_turn(g)
        self.assertEqual(g.active,1);self.assertAlmostEqual(g.x,plan['self_x']);self.assertAlmostEqual(g.y,plan['self'])
    def test_two_card_order_matches_actual_fifo_wave_and_current_hand(self):
        g=self.game();o=FormulaObserver()(g)
        pair=next(p for p in o['formula_pairs']['ripple'] if p['second']=='ripple_reverse')
        self.play(g,'ripple');self.pass_turn(g);self.play(g,'ripple_reverse');self.pass_turn(g)
        predicted=pair['own_landings'][0]
        self.assertAlmostEqual(g.x,predicted['x']);self.assertAlmostEqual(g.y,predicted['y'])
        self.assertFalse(any(p['second']=='ripple' for p in o['formula_pairs']['ripple']))
    def test_interval_change_and_stagnation_use_corresponding_own_positions(self):
        g=self.game(('stagnation','fast'));o=FormulaObserver()(g)
        self.assertEqual(o['formula_plans']['stagnation']['self_x'],1.5)
        self.assertEqual(o['formula_plans']['fast']['self_x'],2)
    def test_public_history_rebuilds_period_changes_and_slap_reset(self):
        g=self.game(('period','ripple','swell'));observer=FormulaObserver()
        observer(g);self.play(g,'period');self.pass_turn(g)
        self.assertEqual(observer(g)['formula_status'],'ready')
        self.assertGreater(g.y,0);g.slap()
        if g.active==0:self.pass_turn(g)
        o=observer(g);self.assertEqual(o['formula_status'],'ready')
        self.assertAlmostEqual(observer.wave.value(g.x),g.y)
    def test_real_hidden_future_draw_order_and_rng_are_not_used(self):
        g=self.game();a=FormulaObserver()(g);before=state_digest(g);old=g.wave.value;end=g.x+g.stat('preview',1)
        def protected(x):
            if x>end+1e-9:raise AssertionError('read real hidden future')
            return old(x)
        g.wave.value=protected;g.draw_pile.reverse();g.rng.seed(999)
        g.players[0].hand[0],g.draw_pile[0]=g.draw_pile[0],g.players[0].hand[0]
        b=FormulaObserver()(g)
        self.assertEqual(a['formula_plans'],b['formula_plans']);self.assertEqual(a['formula_pairs'],b['formula_pairs'])
        self.assertIn(FormulaPolicy(self.data(),5).choose(b),b['legal'])
    def test_blindness_falls_back_and_choices_are_legal_repeatable(self):
        g=self.game();o=FormulaObserver()(g);before=state_digest(g)
        a,b=FormulaPolicy(self.data(),5),FormulaPolicy(self.data(),5)
        self.assertEqual(a.choose(o),b.choose(o));self.assertIn(a.choose(o),o['legal']);self.assertEqual(before,state_digest(g))
        g.apply_effect(dict(kind='blackout',duration=6,target='self'));blind=FormulaObserver()(g)
        self.assertEqual(blind['formula_status'],'disabled');self.assertNotIn('formula_pairs',blind)
        self.assertIn(a.choose(blind),blind['legal']);self.assertIsNone(a.last_formula)
    def test_invalid_options_and_nonpublic_wave_modifications_are_not_silently_trusted(self):
        for options in ({'horizon':float('nan')},{'discount':True},{'horizon':100}):
            with self.assertRaises(ValueError):validate(dict(self.data(),formula=options))
        g=self.game();g.wave.amplitude=100
        self.assertEqual(FormulaObserver()(g)['formula_status'],'public_history_mismatch')

if __name__=='__main__':unittest.main()
