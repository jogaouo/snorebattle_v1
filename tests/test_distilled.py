from copy import deepcopy
from pathlib import Path
import unittest
from snorebattle.core import Game,load_data
from snorebattle.replay import state_digest
from snorebattle.ai.policy import profile
from snorebattle.ai.expert import observe,ExpertPolicy
from snorebattle.ai.learning import POLICY_SIZE
from snorebattle.ai.distilled import StudentModel,DistilledPolicy,features,feature_size,key_of,fit,metrics

ROOT=Path(__file__).resolve().parents[1]

class DistillationTests(unittest.TestCase):
    def game(self):
        config,catalog=load_data(ROOT);config.update(preview=.1)
        g=Game(config,catalog,seed=15);cards=g.players[0].hand+g.players[1].hand+g.draw_pile
        own=[next(c for c in cards if c.definition==id) for id in ('bonus','swell','invert','stagnation')]
        g.players[1].hand=own;g.players[0].hand=[];g.draw_pile=[c for c in cards if c not in own]
        g.active=1;g.phase='cards';g.x=3;g.y=50
        return g
    def data(self,g):
        baseline=dict(profile(1,'peak'),kind='expert',tactics={'slap_setup':1})
        return dict(schema=1,kind='distilled',role=1,baseline=baseline,model=StudentModel(sorted(g.catalog)).data())
    def test_untrained_student_preserves_baseline_and_critical_card_rules(self):
        g=self.game();data=self.data(g);o=observe(g)
        a=DistilledPolicy(data,9);b=ExpertPolicy(data['baseline'],9)
        self.assertEqual(a.choose(o),b.choose(o));self.assertNotEqual(a.choose(o)[0],'play')
    def test_legal_repeatable_choices_do_not_read_hidden_cards_or_mutate_game(self):
        g=self.game();data=self.data(g);before=state_digest(g);a=observe(g)
        move=DistilledPolicy(data,7).choose(a);self.assertIn(move,a['legal']);self.assertEqual(state_digest(g),before)
        g.draw_pile.reverse();g.rng.seed(100)
        b=observe(g);self.assertEqual(a,b)
        self.assertEqual(move,DistilledPolicy(data,7).choose(b))
    def test_sparse_features_have_fixed_dimensions_and_model_roundtrips(self):
        g=self.game();o=observe(g);ids=sorted(g.catalog);baseline=key_of(o,ExpertPolicy(self.data(g)['baseline']).choose(o))
        f=features(o,baseline,baseline,ids)
        self.assertTrue(all(0<=i<feature_size(ids) for i,v in f))
        model=StudentModel(ids);copy=StudentModel(ids,model.data())
        self.assertEqual(model.scores([f]),copy.scores([f]))
        self.assertAlmostEqual(sum(model.probabilities([f,[]])),1)
    def test_visible_later_landings_affect_features_and_blindness_hides_them(self):
        g=self.game();o=observe(g);ids=sorted(g.catalog);base=('skip',None);key=('play','swell')
        o['plans']['swell']['own_landings']=[dict(x=5,y=20)]
        a=features(o,key,base,ids)
        o['plans']['swell']['own_landings'].append(dict(x=7,y=180))
        self.assertNotEqual(a,features(o,key,base,ids))
        o['blind']=True;b=features(o,key,base,ids)
        o['plans']['swell']['own_landings']=[dict(x=7,y=9000)]
        self.assertEqual(b,features(o,key,base,ids))
    def test_fit_learns_correction_and_rejects_cross_game_leakage(self):
        rows=[dict(game=str(i),split='validation' if i==0 else 'train',baseline=0,target=1,
            features=[[(POLICY_SIZE,1.0)],[(0,1.0)]]) for i in range(8) for _ in range(4)]
        model,info=fit(rows,['example'],epochs=20)
        self.assertGreater(info['after']['agreement'],info['before']['agreement'])
        self.assertFalse(set(info['training_games'])&set(info['validation_games']))
        bad=deepcopy(rows);bad.append(dict(bad[0],split='train'))
        with self.assertRaises(ValueError):fit(bad,['example'])
    def test_invalid_models_rejected(self):
        g=self.game();data=self.data(g)
        for change in (dict(role=0),dict(margin=float('nan'))):
            with self.assertRaises(ValueError):DistilledPolicy(dict(data,**change))
        malformed=deepcopy(data);malformed['model']['weights'][0]=float('nan')
        with self.assertRaises(ValueError):DistilledPolicy(malformed)
    def test_weighted_validation_counts_teacher_corrections_without_changing_raw_agreement(self):
        model=StudentModel(['example'])
        rows=[dict(baseline=0,target=0,features=[[(POLICY_SIZE,1.0)],[]]),
              dict(baseline=0,target=1,features=[[(POLICY_SIZE,1.0)],[]])]
        report=metrics(model,rows,correction_weight=4)
        self.assertEqual(report['agreement'],.5);self.assertEqual(report['weighted_agreement'],.2)
        for weight in (True,float('nan'),0,20):
            with self.assertRaises(ValueError):fit([],['example'],correction_weight=weight)

if __name__=='__main__':unittest.main()
