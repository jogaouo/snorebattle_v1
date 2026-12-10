"""同名封鎖：補牌前留牌、重複牌、禁止選取／出棄牌、到期、隱私與回放。"""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from snorebattle.core import Game,Command,RuleError,load_data
from snorebattle.ai.environment import observe
from snorebattle.ai.beginner import BeginnerPolicy
from snorebattle.ai.policy import Policy,profile
from snorebattle.network import snapshot,restore_view,encode
from snorebattle.replay import Recorder,Replay,state_digest
import json

ROOT=Path(__file__).resolve().parents[1]


class LockingTests(unittest.TestCase):
    def game(self,first,second):
        config,catalog=load_data(ROOT);config.update(duration=18,preview=9)
        for c in catalog.values():c['copies']=8
        g=Game(config,catalog,seed=4)
        pool=g.draw_pile+g.discard+sum([p.hand for p in g.players],[])
        for player,ids in zip(g.players,(first,second)):
            player.hand=[]
            for kind in ids:
                card=next(c for c in pool if c.definition==kind);pool.remove(card);player.hand.append(card)
        g.draw_pile=pool;g.discard=[]
        return g

    def do(self,g,action,uid=None):g.dispatch(Command(g.active,action,uid,g.revision))

    def silence(self,g):
        card=next(c for c in g.players[g.active].hand if c.definition=='silence')
        self.do(g,'to_cards');self.do(g,'play',card.uid)

    def test_matching_uses_remaining_hand_before_refill_and_locks_all_duplicates(self):
        g=self.game(['silence','ripple','ripple'],['ripple','ripple','swell'])
        bonus=next(c for c in g.draw_pile if c.definition=='swell')
        g.draw_pile.remove(bonus);g.draw_pile.append(bonus)
        self.silence(g)
        self.assertTrue(any(c.definition=='swell' for c in g.players[0].hand))
        self.assertEqual(g.players[1].blocked_names,[g.catalog['ripple']['name']])
        self.assertEqual([g.card_locked(1,c.uid) for c in g.players[1].hand],[True,True,False])
        self.do(g,'to_cards');before=state_digest(g)
        for card in g.players[1].hand[:2]:
            self.assertIsNone(g.preview_wave(card.uid))
            for action in ('play','discard'):
                with self.assertRaises(RuleError):self.do(g,action,card.uid)
                self.assertEqual(state_digest(g),before)
        self.do(g,'discard',g.players[1].hand[-1].uid)
        self.assertEqual(g.players[1].blocked_names,[])
        pending=list(g.players[1].pending_locked_discards)
        self.assertTrue(set(pending).issubset({c.uid for c in g.players[1].hand}))
        self.assertGreaterEqual(len(pending),2)
        kept=[c.uid for c in g.players[1].hand if c.uid not in pending]
        g.config['hand_limit']=len(kept)+len(pending)+1
        self.do(g,'to_cards');self.do(g,'skip')
        self.assertEqual([c.uid for c in g.players[1].hand[:len(kept)]],kept)
        self.assertEqual(len(g.players[1].hand),g.stat('hand_limit',1))
        self.assertTrue(set(pending).issubset({c.uid for c in g.discard}))
        self.assertEqual(g.players[1].pending_locked_discards,[])
        self.assertTrue(all(not g.card_locked(1,c.uid) for c in g.players[1].hand))

    def test_no_match_empty_source_and_all_locked_skip(self):
        for first,second,count in [(['silence'],['ripple'],0),(['silence','ripple'],['swell'],0),
                                   (['silence','ripple'],['ripple','ripple'],2)]:
            g=self.game(first,second);self.silence(g);self.do(g,'to_cards')
            self.assertEqual(sum(g.card_locked(1,c.uid) for c in g.players[1].hand),count)
            if count==len(second):
                o=observe(g);self.assertEqual(o['legal'],[('skip',None)])
                self.assertEqual(BeginnerPolicy(1).choose(o),('skip',None))
                self.assertEqual(Policy(profile(1)).choose(o),('skip',None))
            self.do(g,'skip');self.assertEqual(g.players[1].blocked_names,[])

    def test_extra_draw_is_also_locked_by_name_and_slap_ends_lock(self):
        g=self.game(['silence','ripple'],['swell']);self.silence(g)
        card=next(c for c in g.draw_pile if c.definition=='ripple')
        g.draw_pile.remove(card);g.draw_pile.append(card);g.draw(1,1)
        self.assertTrue(g.card_locked(1,card.uid))
        g.y=50;self.do(g,'slap')
        self.assertEqual(g.players[1].blocked_names,[])
        self.assertIn(card.uid,g.players[1].pending_locked_discards)
        self.do(g,'to_cards');self.do(g,'skip')
        self.assertIn(card,g.discard)

    def test_snapshot_hides_unmatched_source_names_and_copies_lock_to_view(self):
        g=self.game(['silence','ripple','swell'],['ripple','quiet']);self.silence(g)
        wire=json.loads(encode(snapshot(g,1)))
        self.assertEqual(wire['players'][1]['blocked_names'],[g.catalog['ripple']['name']])
        self.assertEqual(wire['players'][0]['hand'],[])
        self.assertEqual(wire['players'][0]['blocked_names'],[])
        self.assertTrue(all('names' not in e for e in wire['events']))
        view=restore_view(wire)
        self.assertEqual(view.view(1),g.view(1))
        self.assertTrue(view.card_locked(1,g.players[1].hand[0].uid))

    def test_new_card_and_lock_state_replay_deterministically(self):
        config,catalog=load_data(ROOT);config.update(duration=9)
        for key,c in catalog.items():c['copies']=4 if key in ('silence','ripple','swell') else 0
        for seed in range(100):
            g=Game(config,catalog,seed=seed)
            if any(c.definition=='silence' for c in g.players[0].hand):break
        recorder=Recorder(g)
        for _ in range(60):
            if g.phase=='ended':break
            o=observe(g)
            action,uid=('to_cards',None) if g.phase=='action' else next(((a,u) for a,u in o['legal'] if a=='play' and next(c for c in g.players[g.active].hand if c.uid==u).definition=='silence'),o['legal'][0])
            command=Command(g.active,action,uid,g.revision);g.dispatch(command);recorder.append(g,command)
        self.assertEqual(g.phase,'ended')
        self.assertTrue(any(e['type']=='hand_locked' for e in g.events))
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'replay.json';recorder.save(path,g);replay=Replay(path)
            while replay.step():pass
            self.assertEqual(state_digest(replay.game),state_digest(g))
