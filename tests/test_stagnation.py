"""停滯不前：只跳過一次前進、同座標落點、當下波形與回放。"""
from pathlib import Path
import tempfile
import unittest
from snorebattle.core import Game,Command,load_data
from snorebattle.ai.environment import observe
from snorebattle.network import snapshot,restore_view
from snorebattle.replay import Recorder,Replay,state_digest

ROOT=Path(__file__).resolve().parents[1]


class StagnationTests(unittest.TestCase):
    def game(self):
        config,catalog=load_data(ROOT);config.update(duration=18,preview=9)
        for c in catalog.values():c['copies']=4
        g=Game(config,catalog,seed=3)
        card=next(c for c in g.draw_pile+g.players[0].hand+g.players[1].hand if c.definition=='stagnation')
        for zone in [g.draw_pile]+[p.hand for p in g.players]:
            if card in zone:zone.remove(card)
        g.players[0].hand.append(card)
        return g,card

    def do(self,g,action,uid=None):g.dispatch(Command(g.active,action,uid,g.revision))

    def test_stationary_once_keeps_interval_and_overlays_previous_point(self):
        g,card=self.game();previous=g.points[-1].copy()
        self.do(g,'to_cards');self.do(g,'play',card.uid)
        self.assertEqual((g.active,g.phase,g.x),(1,'action',0))
        self.assertEqual(g.y,g.wave.value(0));self.assertEqual(g.points[-2],previous)
        self.assertEqual([(p['x'],p['y']) for p in g.points],[(0,0),(0,0)])
        self.assertEqual([p['player'] for p in g.points],[0,1])
        self.assertTrue(g.points[-1]['stationary']);self.assertFalse(g.players[1].stay_next)
        self.assertEqual(g.stat('interval',1),1.5)
        self.do(g,'to_cards');self.do(g,'skip')
        self.assertEqual((g.active,g.x),(0,1.5));self.assertFalse(g.points[-1]['stationary'])
        self.do(g,'to_cards');self.do(g,'skip');self.assertEqual((g.active,g.x),(1,3))

    def test_height_uses_actual_wave_and_endpoint_does_not_advance_early(self):
        g,card=self.game();g.x=g.config['duration']=9;g.y=999
        self.do(g,'to_cards');self.do(g,'play',card.uid)
        self.assertEqual((g.phase,g.x),('action',9))
        self.assertAlmostEqual(g.y,-50);self.assertNotEqual(g.y,999)
        self.do(g,'to_cards');self.do(g,'skip');self.assertEqual(g.phase,'ended')

    def test_prediction_stays_visible_and_respects_blackout(self):
        g,card=self.game();o=observe(g)
        self.assertEqual(o['tempo_previews']['stagnation'],g.wave.value(g.x))
        self.assertEqual(o['landing_previews']['stagnation']['opponent'],0)
        self.assertEqual(o['landing_previews']['stagnation']['self'],g.wave.value(1.5))
        g.apply_effect(dict(kind='blackout',target='self',duration=5));o=observe(g)
        self.assertIsNone(o['tempo_previews']['stagnation'])
        self.assertTrue(all(v is None for v in o['landing_previews']['stagnation'].values()))

    def test_replay_and_snapshot_keep_stagnation_history(self):
        config,catalog=load_data(ROOT);config.update(duration=9)
        for key,c in catalog.items():c['copies']=4 if key in ('stagnation','ripple') else 0
        for seed in range(100):
            g=Game(config,catalog,seed=seed)
            if any(c.definition=='stagnation' for c in g.players[0].hand):break
        recorder=Recorder(g)
        uid=next(c.uid for c in g.players[0].hand if c.definition=='stagnation')
        for action,card_uid in [('to_cards',None),('play',uid),('to_cards',None),('skip',None)]:
            command=Command(g.active,action,card_uid,g.revision);g.dispatch(command);recorder.append(g,command)
        for role in (0,1):
            restored=restore_view(snapshot(g,role))
            self.assertEqual(restored.points,g.points);self.assertEqual(restored.view(role),g.view(role))
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'replay.json';recorder.save(path,g);r=Replay(path)
            while r.step():pass
            self.assertEqual(state_digest(g),state_digest(r.game))
            self.assertEqual(r.game.points,g.points)
