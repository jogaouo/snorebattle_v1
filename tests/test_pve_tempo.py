from pathlib import Path
import json,unittest
from copy import deepcopy
from snorebattle.core import Game,Card,load_data
from snorebattle.pve_tempo import make_demo_agent
ROOT=Path(__file__).resolve().parents[1]

class TempoTests(unittest.TestCase):
    def state(self,role,ids,score=(100,0),x=9,y=0):
        config,catalog=load_data(ROOT);g=Game(config,catalog,seed=63)
        g.active=role;g.x=x;g.y=y;g.phase='cards'
        for i,s in enumerate(score):g.players[i].score=s
        g.players[role].hand=[Card(1000+i,id) for i,id in enumerate(ids)]
        p=json.loads((ROOT/'data/ai'/('expert_snorer_5s.json' if role==0 else 'expert_slapper_5s.json')).read_text(encoding='utf-8'))
        p=dict(p['rollouts'][role],demo_tempo='economy_v2')
        agent,observe=make_demo_agent(p,4)
        return agent,observe(g),g
    def ids(self,o,moves):return {(a,next((c['id'] for c in o['hand'] if c['uid']==u),None)) for a,u in moves}
    def test_snorer_leading_only_compresses_time(self):
        a,o,g=self.state(0,['fast','slow','short','long','ripple'])
        moves,why=a.choices(o);self.assertEqual(self.ids(o,moves),{('play','slow'),('play','short')})
    def test_snorer_trailing_only_extends_time(self):
        a,o,g=self.state(0,['fast','slow','short','long','ripple'],score=(0,100))
        moves,why=a.choices(o);self.assertEqual(self.ids(o,moves),{('play','fast'),('play','long')})
    def test_snorer_filters_instead_of_casual_wave_play(self):
        a,o,g=self.state(0,['ripple','ripple_reverse','amplitude','period','blackout'])
        moves,why=a.choices(o);self.assertTrue(all(m[0]=='discard' for m in moves))
    def test_snorer_negative_shuffle_is_hand_cap_investment(self):
        a,o,g=self.state(0,['shuffle','ripple'],y=-10)
        moves,why=a.choices(o);self.assertEqual(self.ids(o,moves),{('play','shuffle')})
    def test_snorer_action_filters_before_bonus_and_scores_after_bonus(self):
        a,o,g=self.state(0,['ripple','period'],y=50);g.phase='action'
        from snorebattle.ai.expert import observe
        o=observe(g);moves,why=a.choices(o);self.assertTrue(all(m[0]=='action_exchange' for m in moves))
        o['bonus']=5;moves,why=a.choices(o);self.assertEqual(moves,[('score',None)])
    def test_slappers_early_whitelist_and_short_is_never_discarded(self):
        for id in ('fast','pocket','forecast','amplitude'):
            a,o,g=self.state(1,[id,'short','ripple','bonus'],score=(100,0))
            moves,why=a.choices(o);self.assertEqual(self.ids(o,moves),{('play',id)})
        a,o,g=self.state(1,['short','ripple','bonus'],score=(100,0))
        moves,why=a.choices(o);self.assertTrue(all(m[0]=='discard' for m in moves))
        self.assertNotIn(('discard','short'),self.ids(o,moves))
    def test_slappers_negative_shuffle_and_positive_shuffle_preserve_short(self):
        a,o,g=self.state(1,['shuffle','short','ripple'],score=(100,0),y=-20)
        self.assertEqual(self.ids(o,a.choices(o)[0]),{('play','shuffle')})
        a,o,g=self.state(1,['shuffle','short','ripple','period','bonus'],score=(100,0),y=20,x=40)
        self.assertNotIn(('play','shuffle'),self.ids(o,a.choices(o)[0]))
    def test_slappers_release_short_only_when_leading(self):
        for score,allowed in [((100,0),False),((0,100),True)]:
            a,o,g=self.state(1,['short','ripple'],score=score,x=40)
            self.assertEqual(('play','short') in self.ids(o,a.choices(o)[0]),allowed)
    def test_noop_interval_at_minimum_is_not_played(self):
        a,o,g=self.state(1,['fast','ripple','short'],score=(100,0));o['interval']=.5
        self.assertNotIn(('play','fast'),self.ids(o,a.choices(o)[0]))
    def test_urgent_snorer_defense_overrides_economy(self):
        a,o,g=self.state(0,['quiet','bonus','ripple'])
        o['plans']['current'].update(opponent=200,opponent_x=10)
        for id in ('bonus','ripple'):o['plans'][id]=dict(o['plans']['current'])
        o['plans']['quiet']=dict(o['plans']['current'],opponent=100)
        moves,why=a.choices(o);self.assertEqual(self.ids(o,moves),{('play','quiet')})
    def test_search_cannot_restore_opposite_tempo_or_mutate_observation(self):
        a,o,g=self.state(0,['fast','slow','short','ripple'])
        p=json.loads((ROOT/'data/ai/expert_snorer_5s.json').read_text(encoding='utf-8'))
        p['search'].update(iterations=4,rollout_commands=4,max_seconds=.05);p['short_search']['turn_seconds']=.05
        a,observer=make_demo_agent(p,4);o=observer(g);before=list(o['legal'])
        move=a.choose(o);self.assertIn(move,o['legal']);self.assertEqual(before,o['legal'])
        self.assertEqual(a.last_search['errors'],[])
        self.assertIn(self.ids(o,[move]).pop(),{('play','slow'),('play','short')})
if __name__=='__main__':unittest.main()
