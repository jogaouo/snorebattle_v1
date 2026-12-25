from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import json,random,tempfile,unittest
from snorebattle.core import Game,Command,load_data
from snorebattle.ai.policy import profile,Policy
from snorebattle.ai.search import SearchPolicy,observe,ForecastWave,load_search,guarded_choice
from snorebattle.ai.learning import Model,fit,state_features,action_features
from snorebattle.replay import state_digest
ROOT=Path(__file__).resolve().parents[1]

def search_profile(role=0,**options):
    return dict(schema=1,kind='search',name='search_test',role=role,rollouts=[profile(i,'peak') for i in (0,1)],
                search=dict(iterations=12,tree_depth=4,rollout_commands=4,max_seconds=0,**options))

class SearchTests(unittest.TestCase):
    def setUp(self):
        self.config,self.catalog=load_data(ROOT);self.config.update(preview=3,duration=18)
    def game(self):
        g=Game(deepcopy(self.config),deepcopy(self.catalog),seed=411);g.to_cards();return g
    def test_search_is_legal_repeatable_and_does_not_mutate_real_game(self):
        g=self.game();before=state_digest(g);o=observe(g)
        a=SearchPolicy(search_profile(),33);b=SearchPolicy(search_profile(),33)
        self.assertEqual(a.choose(o),b.choose(o));self.assertIn(a.choose(o),o['legal'])
        self.assertEqual(state_digest(g),before);self.assertFalse(a.last_search['errors'])
        self.assertEqual(sum(a.last_search['visits']),12)
        self.assertEqual(a.last_search['terminal']+a.last_search['cutoffs'],12)
    def test_hidden_hand_draw_order_rng_and_real_future_do_not_enter_snapshot(self):
        g=self.game();a=observe(g);p1=a['_position'];seed=19
        # 在未知集合內交換，不改自己的牌、公開棄牌或對手張數。
        g.players[1].hand[0],g.draw_pile[0]=g.draw_pile[0],g.players[1].hand[0]
        g.draw_pile.reverse();g.rng.seed(999)
        old=g.wave.value;end=g.x+g.stat('preview',0)
        g.wave.value=lambda x:old(x) if x<=end+1e-8 else 999999
        b=observe(g)
        self.assertEqual(asdict(p1),asdict(b['_position']))
        sa=SearchPolicy(search_profile(),seed);sb=SearchPolicy(search_profile(),seed)
        self.assertEqual(sa.choose(a),sb.choose(b));self.assertEqual(sa.last_search['visits'],sb.last_search['visits'])
        sample=p1.sample(random.Random(5))
        self.assertNotEqual(sample.seed,g.seed);self.assertIsNone(sample.save_dir);self.assertEqual(sample.events,[])
        self.assertFalse(any(k in asdict(p1) for k in ('wave','rng','events','opponent_hand','draw_pile')))
    def test_sampler_preserves_cards_counts_own_uids_and_constraints(self):
        g=self.game();o=observe(g);s=o['_position'].sample(random.Random(7))
        self.assertEqual(s.players[0].hand,g.players[0].hand)
        self.assertEqual(len(s.players[1].hand),len(g.players[1].hand))
        cards=s.draw_pile+s.discard+s.players[0].hand+s.players[1].hand
        self.assertEqual(len(cards),g.card_count);self.assertEqual(len({c.uid for c in cards}),g.card_count)

    def test_fallback_maps_duplicate_card_uids_to_search_representative(self):
        from unittest.mock import patch
        g=self.game();cards=g.players[0].hand+g.players[1].hand+g.draw_pile
        grouped={}
        for c in cards:grouped.setdefault(c.definition,[]).append(c)
        duplicates=next(cs[:2] for cs in grouped.values() if len(cs)>=2)
        g.players[0].hand=duplicates;g.players[1].hand=[]
        g.draw_pile=[c for c in cards if c not in duplicates]
        data=search_profile();data['search']['iterations']=1
        with patch.object(Policy,'choose',return_value=('play',duplicates[1].uid)):
            p=SearchPolicy(data,7)
            self.assertEqual(p.choose(observe(g)),('play',duplicates[0].uid))

    def test_public_formula_prediction_is_bounded_and_includes_effect_expiry(self):
        from snorebattle.effects import Effect
        from snorebattle.wave import Wave
        g=self.game();g.x=3;g.config['preview']=1
        g.effects=[Effect('sin_add',0,5,None,dict(amplitude=45,period=5))]
        g.wave.publish(0,g.effects);g.y=g.wave.value(g.x)
        # 不可見的真實Wave故意污染；推算必須只依公開公式。
        end=g.x+g.stat('preview',0);original=g.wave.value
        g.wave.value=lambda x: original(x) if x<=end+1e-8 else 999999
        samples=observe(g)['_position'].samples
        expected=Wave(g.config.get('wave_amplitude',g.config['amplitude']),g.config['period'])
        predicted=[(x,y) for x,y in samples if x>end]
        self.assertTrue(predicted);self.assertAlmostEqual(predicted[-1][0],end+2)
        for x,y in predicted:self.assertAlmostEqual(y,expected._pipeline(g.effects,x))

    def test_search_preserves_immediate_snorer_defense_at_multiple_budgets(self):
        from snorebattle.effects import Effect
        g=self.game();g.x=3;g.config['interval']=.5
        g.effects=[Effect('base_amplitude',0,None,None,dict(factor=6))]
        g.wave.publish(0,g.effects);g.y=g.wave.value(g.x)
        cards=g.players[0].hand+g.players[1].hand+g.draw_pile+g.discard
        own=[next(c for c in cards if c.definition==name) for name in ('quiet','ripple')]
        g.players[0].hand=own;g.players[1].hand=[];g.discard=[]
        g.draw_pile=[c for c in cards if c not in own]
        o=observe(g);quiet=('play',own[0].uid);ripple=('play',own[1].uid)
        selected,guard=guarded_choice(o,ripple,quiet)
        self.assertEqual(selected,quiet);self.assertGreater(guard['before'],guard['after']*2)
        for budget in (16,128):
            for seed in (101,202,303):
                data=search_profile();data['search']['iterations']=budget
                agent=SearchPolicy(data,seed)
                self.assertEqual(agent.choose(o),quiet)
                self.assertFalse(agent.last_search['errors'])
                if agent.last_search['decision']!='search':
                    target=agent.last_search['actions'].index(agent.last_search['chosen'])
                    self.assertEqual(agent.last_search['policy_targets'][target],sum(agent.last_search['visits']))
        for change in (dict(blind=True),dict(slaps_left=0),dict(role=1)):
            selected,guard=guarded_choice(dict(o,**change),ripple,quiet)
            self.assertEqual(selected,ripple);self.assertIsNone(guard)
    def test_forecast_keeps_visible_points_applies_new_scale_and_resets_after_slap(self):
        from snorebattle.effects import Effect
        w=ForecastWave(self.config,[(0,10),(1,20),(3,30)],random.Random(4))
        self.assertAlmostEqual(w.value(1),20)
        w.publish(0,[Effect('scale',0,6,None,dict(factor=2))])
        self.assertAlmostEqual(w.value(1),40)
        w.publish(1,[])
        from math import sin,tau
        self.assertAlmostEqual(w.value(2),self.config['amplitude']*sin(tau*2/self.config['period']))
    def test_blind_snapshot_contains_no_exact_future_and_respects_root_legal_actions(self):
        g=self.game();g.active=1;g.phase='action';g.y=100
        g.apply_effect(dict(kind='blackout',duration=5,target='self'))
        o=observe(g);self.assertEqual(len(o['_position'].samples),1)
        s=o['_position'].sample(random.Random(8));self.assertGreater(s.y,0)
        self.assertNotEqual(s.y,g.y);self.assertEqual(o['_position'].public['blind'],True)
    def test_search_prefers_terminal_winning_slap_over_losing_skip(self):
        g=self.game();g.active=1;g.phase='action';g.x=17.99;g.y=200;g.slaps_left=1
        g.draw_pile.extend(g.players[1].hand);g.players[1].hand=[]
        g.players[0].score=10;g.players[1].score=0
        data=search_profile(1);data['search'].update(iterations=32)
        p=SearchPolicy(data,4)
        self.assertEqual(p.choose(observe(g)),('slap',None))
        self.assertGreater(p.last_search['terminal'],0)
        self.assertFalse(p.last_search['errors'])

    def test_forced_action_does_not_waste_simulations(self):
        g=Game(self.config,self.catalog,seed=1);o=observe(g)
        p=SearchPolicy(search_profile(),1);self.assertEqual(p.choose(o),('to_cards',None))
        self.assertEqual(p.last_search['iterations'],0);self.assertTrue(p.last_search['forced'])
    def test_updated_slapper_search_preserves_critical_card_and_bonus_rules(self):
        g=self.game();g.active=1;g.phase='cards';g.config['preview']=.1
        cards=g.players[0].hand+g.players[1].hand+g.draw_pile
        own=[next(c for c in cards if c.definition==id) for id in ('bonus','swell','invert','stagnation')]
        g.players[1].hand=own;g.players[0].hand=[];g.draw_pile=[c for c in cards if c not in own]
        p=search_profile(1);p['persistent_fallback']=True
        p['rollouts'][1].update(kind='expert',tactics={'slap_setup':1})
        agent=SearchPolicy(p,11);move=agent.choose(observe(g))
        self.assertNotEqual(move[0],'play')
        self.assertFalse(any(action=='play' for action,id in agent.last_search['actions']))
        self.assertEqual(len(agent.last_search['filtered_actions']),4)
        self.assertFalse(agent.last_search['errors'])
    def test_optional_fallback_retains_public_observation_between_decisions(self):
        g=self.game();data=search_profile();data['persistent_fallback']=True
        agent=SearchPolicy(data,11);original=agent.fallback
        agent.choose(observe(g));g.players[1].score=20;g.x+=1
        agent.choose(observe(g))
        self.assertIs(agent.fallback,original)
        self.assertEqual(agent.fallback.last_opponent_score,20)
        self.assertIsNotNone(agent.fallback.recent_opponent_rate)
    def test_profile_rejects_invalid_budget_and_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'x.json'
            for change in ({'iterations':0},{'c':float('nan')},{'tree_depth':True}):
                data=search_profile();data['search'].update(change);p.write_text(json.dumps(data),encoding='utf-8')
                with self.assertRaises(ValueError):load_search(p)
            data=search_profile();data['model']={'feature_version':1,'value':[0]};p.write_text(json.dumps(data),encoding='utf-8')
            with self.assertRaises(ValueError):load_search(p)
    def test_learning_rejects_invalid_data_and_preserves_assigned_splits(self):
        g=self.game();o=observe(g);keys=[('skip',None),('play',o['hand'][0]['id'])]
        rows=[dict(game=str(i),split='validation' if i==0 else 'train',state_features=state_features(o),action_features=[action_features(o,k) for k in keys],visits=[1,4],outcome=float(i%2)) for i in range(6)]
        model,report=fit(rows,epochs=2)
        self.assertEqual(report['validation_games'],['0'])
        again,other=fit(rows+[dict(rows[-1],game='new',split='train')],model.data(),epochs=2)
        self.assertEqual(other['validation_games'],['0'])
        for field,value in [('visits',[-1,2]),('outcome',float('nan')),('state_features',[0])]:
            bad=deepcopy(rows);bad[0][field]=value
            with self.assertRaises(ValueError):fit(bad)
        bad=deepcopy(rows);bad.append(dict(bad[0],split='train'))
        with self.assertRaises(ValueError):fit(bad)

    def test_learning_uses_guarded_targets_without_rewriting_raw_visits(self):
        g=self.game();o=observe(g);keys=[('skip',None),('play',o['hand'][0]['id'])]
        rows=[dict(game=str(i),split='validation' if i==0 else 'train',state_features=state_features(o),
                   action_features=[action_features(o,k) for k in keys],visits=[20,1],policy_targets=[0,21],outcome=None) for i in range(6)]
        corrected=[dict(r,visits=[0,21]) for r in rows]
        model,_=fit(rows,epochs=3);expected,_=fit(corrected,epochs=3)
        self.assertEqual(model.data(),expected.data())
        self.assertEqual(rows[0]['visits'],[20,1])

    def test_learning_groups_games_and_serializes_both_heads(self):
        g=self.game();o=observe(g);actions=[('play',o['hand'][0]['id']),('skip',None)]
        rows=[]
        for game in range(8):
            rows.append(dict(game=str(game),state_features=state_features(o),action_features=[action_features(o,k) for k in actions],visits=[9,1],outcome=1))
        model,report=fit(rows,epochs=8)
        self.assertTrue(report['updated']);self.assertGreater(model.samples,0)
        self.assertFalse(set(report['training_games'])&set(report['validation_games']))
        restored=Model(json.loads(json.dumps(model.data())))
        self.assertEqual(restored.probabilities(rows[0]['action_features']),model.probabilities(rows[0]['action_features']))
        self.assertGreater(restored.probabilities(rows[0]['action_features'])[0],.5)
        self.assertGreater(restored.value_of(rows[0]['state_features']),.5)
