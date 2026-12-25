from copy import deepcopy
from pathlib import Path
import unittest
from snorebattle.core import Game,load_data
from snorebattle.ai.policy import profile
from snorebattle.ai.expert import ExpertPolicy,observe
from snorebattle.ai.tactics import DEFAULTS,context,play_value,reserve_value,critical_setup
from snorebattle.ai.search import SearchPolicy
ROOT=Path(__file__).resolve().parents[1]

class TacticsTests(unittest.TestCase):
    def game(self,ids,role=0):
        config,catalog=load_data(ROOT);config.update(duration=90,preview=.1,slaps=2)
        g=Game(config,catalog,seed=51);all_cards=g.players[0].hand+g.players[1].hand+g.draw_pile
        own=[]
        for id in ids:own.append(next(c for c in all_cards if c.definition==id and c not in own))
        g.players[role].hand=own;g.players[1-role].hand=[];g.draw_pile=[c for c in all_cards if c not in own]
        g.active=role;g.phase='cards';g.x=3;g.y=60
        return g
    def agent(self,role=0,tactics=True):
        p=dict(profile(role,'peak'),kind='expert')
        if tactics:p['tactics']=dict(DEFAULTS)
        return ExpertPolicy(p,7)
    def test_early_snorer_can_invest_action_score_in_exchange_but_cash_out_late(self):
        g=self.game(['period']);g.phase='action';o=observe(g)
        self.assertEqual(self.agent(tactics=False).choose(o),('score',None))
        self.assertEqual(self.agent().choose(o),('action_exchange',g.players[0].hand[0].uid))
        g.x=89.5;o=observe(g)
        self.assertEqual(self.agent().choose(o),('score',None))
    def test_snorer_ends_winning_match_and_does_not_end_losing_match(self):
        g=self.game(['long','short']);g.config['duration']=60;g.x=58
        g.players[0].score=200;g.players[1].score=50;o=observe(g)
        uid=next(c.uid for c in g.players[0].hand if c.definition=='short')
        self.assertEqual(self.agent().choose(o),('play',uid))
        g.players[0].score=10;g.players[1].score=200;o=observe(g)
        self.assertNotEqual(self.agent().choose(o),('play',uid))
        agent=self.agent();c=context(agent,o)
        long=next(x for x in o['hand'] if x['id']=='long');short=next(x for x in o['hand'] if x['id']=='short')
        self.assertGreater(play_value(agent,o,long,c),play_value(agent,o,short,c))
    def test_defensive_reserve_diminishes_for_duplicates_and_expiring_match(self):
        g=self.game(['invert']);agent=self.agent();o=observe(g);card=o['hand'][0]
        one=reserve_value(agent,o,card,context(agent,o));self.assertGreater(one,0)
        o['hand'].append(dict(card,uid=999));two=reserve_value(agent,o,card,context(agent,o));self.assertLess(two,one)
        o['x']=o['duration']-.01;self.assertLess(reserve_value(agent,o,card,context(agent,o)),two)
    def test_repeated_extensions_do_not_keep_a_winning_bot_in_permanent_setup(self):
        g=self.game(['long','short']);o=observe(g)
        o.update(x=200,duration=480,own_turns=100,scores=[10000,100],bonus=10)
        c=context(self.agent(),o)
        self.assertEqual(c['build'],0);self.assertLess(c['pace'],0)
    def test_no_blind_peeking_and_repeatable_legal_choices(self):
        g=self.game(['ripple','pocket','bonus'],1);g.apply_effect(dict(kind='blackout',duration=10,target='self'))
        a=observe(g);g.players[0].hand.reverse();g.draw_pile.reverse();b=observe(g)
        self.assertEqual(a,b);before=deepcopy(a)
        x,y=self.agent(1),self.agent(1)
        self.assertEqual(x.choose(a),y.choose(a));self.assertIn(x.choose(a),a['legal']);self.assertEqual(a,before)
    def test_invalid_tactics_rejected_in_direct_and_search_profiles(self):
        for tactics in ({'filter':True},{'tempo':float('nan')},{'target_hand':100},{'typo':2}):
            p=dict(profile(0,'peak'),kind='expert',tactics=tactics)
            with self.assertRaises(ValueError):ExpertPolicy(p)
            search=dict(schema=1,kind='search',role=0,rollouts=[p,profile(1,'peak')])
            with self.assertRaises(ValueError):SearchPolicy(search)
    def test_winning_slap_is_taken_on_last_opportunity(self):
        g=self.game(['pocket'],1);g.x=89.9;g.y=140;g.phase='action';g.players[0].score=1000
        self.assertEqual(self.agent(1).choose(observe(g)),('slap',None))
    def test_visible_later_own_landing_can_enable_critical_card(self):
        g=self.game(['swell'],1);o=observe(g);a=self.agent(1);a.tactics['slap_setup']=1
        card=o['hand'][0]
        o['plans']['swell']['own_landings']=[dict(x=5,y=30),dict(x=7,y=180)]
        o['plans']['current']['own_landings']=[dict(x=5,y=15),dict(x=7,y=90)]
        self.assertTrue(critical_setup(a,o,card))
        o['plans']['swell']['own_landings']=[dict(x=5,y=30),dict(x=7,y=60)]
        self.assertFalse(critical_setup(a,o,card))
        o['plans']['swell']['own_landings']=[]
        self.assertFalse(critical_setup(a,o,card))
    def test_slapper_does_not_play_bonus_or_unseen_critical_cards(self):
        g=self.game(['bonus','swell','invert','stagnation'],1);a=self.agent(1);a.tactics['slap_setup']=1
        action,uid=a.choose(observe(g));self.assertNotEqual(action,'play')
    def test_observation_lists_all_visible_own_landings_only(self):
        g=self.game(['swell'],1);g.config['preview']=10;o=observe(g)
        points=o['plans']['current']['own_landings']
        self.assertGreater(len(points),1)
        self.assertTrue(all(g.x<p['x']<=g.x+10 for p in points))
        self.assertEqual(points[0]['y'],o['plans']['current']['self'])

if __name__=='__main__':unittest.main()
