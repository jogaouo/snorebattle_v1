"""出牌小動畫：動畫期間狀態不變，播完才真正出牌／送出連線命令。"""
import os
import queue
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'.vendor')]
os.environ['SDL_VIDEODRIVER']='dummy'
os.environ['SDL_AUDIODRIVER']='dummy'
os.environ['PYGAME_HIDE_SUPPORT_PROMPT']='1'
import pygame
from snorebattle.app import App
from snorebattle.core import Game,Card
from snorebattle.online import Online
from snorebattle import card_anim


class FakeClient:
    def __init__(self): self.sent=[]; self.incoming=queue.Queue()
    def send(self,message): self.sent.append(message); return True
    def close(self): pass


class CardAnimTests(unittest.TestCase):
    def setUp(self):
        with patch('pygame.display.get_desktop_sizes',return_value=[(1920,1080)]):
            self.app=App(ROOT)
        self.app.camera_duration=0
        self.app.game=Game(self.app.config,self.app.catalog,seed=17)
        self.app.scene='battle'
        self.app.seen_events=len(self.app.game.events)

    def tearDown(self):
        if self.app.online:self.app.online.close()
        pygame.quit()

    def give(self,definition):
        """把指定牌放進目前出牌方手牌並進入出牌階段。"""
        g=self.app.game
        self.app.command('to_cards')
        self.assertEqual(g.phase,'cards')
        player=g.active
        card=Card(g.card_count+1000,definition)
        g.players[player].hand.append(card)
        self.assertFalse(g.card_locked(player,card.uid))
        return card

    def expire(self):
        self.app.card_anim.started-=self.app.card_anim.duration+1

    def test_registered_ids_exist_in_catalog(self):
        self.assertIn('forecast',card_anim.ANIMATIONS)
        self.assertIn('pocket',card_anim.ANIMATIONS)
        for card_id in card_anim.ANIMATIONS:self.assertIn(card_id,self.app.catalog)

    def test_local_play_waits_for_animation(self):
        app=self.app; g=app.game
        card=self.give('forecast')
        revision,active=g.revision,g.active
        with patch.object(app.assets,'sound') as sound:
            app.select(card.uid); app.command('play')
            self.assertIsNotNone(app.card_anim)
            sound.assert_called_once_with('card')
            app.render()
            app.command('skip')  # 動畫期間其他操作被擋住
            self.assertEqual((g.revision,g.active),(revision,active))
            self.assertIn(card,g.players[active].hand)
            self.expire(); app.render()
            self.assertIsNone(app.card_anim)
            self.assertGreater(g.revision,revision)
            self.assertNotEqual(g.active,active)
            self.assertNotIn(card,g.players[active].hand)
            # 'card' 只在動畫開始時播一次，card_played 事件不重播。
            self.assertEqual([c.args for c in sound.call_args_list].count(('card',)),1)
        self.assertFalse(app.card_anim_sound)

    def test_card_without_animation_plays_immediately(self):
        app=self.app; g=app.game
        card=self.give('ripple')
        revision,active=g.revision,g.active
        with patch.object(app.assets,'sound') as sound:
            app.select(card.uid); app.command('play')
            self.assertIsNone(app.card_anim)
            self.assertGreater(g.revision,revision)
            self.assertNotIn(card,g.players[active].hand)
            sound.assert_any_call('card')

    def test_mouse_input_blocked_during_animation(self):
        app=self.app
        card=self.give('pocket')
        app.select(card.uid); app.command('play')
        app.render()
        called=[]
        app.buttons=[(pygame.Rect(0,0,2000,2000),lambda:called.append(1))]
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(10,10)))
        app.handle(pygame.event.Event(pygame.MOUSEWHEEL,x=0,y=-1))
        self.assertEqual(called,[])
        self.assertIsNotNone(app.card_anim)

    def test_online_sends_only_after_animation(self):
        app=self.app; g=app.game
        card=self.give('forecast')
        with patch.object(Online,'start_browser'):
            online=Online(app)
        online.client=FakeClient(); online.connected=True; online.role=g.active
        app.online=online
        revision=g.revision
        app.select(card.uid); app.command('play')
        self.assertIsNotNone(app.card_anim)
        app.selected=None  # 收到 state 會清掉選牌；uid 必須記在動畫上
        app.render()
        self.assertEqual(online.client.sent,[])
        self.assertEqual(g.revision,revision)
        self.expire(); app.render()
        self.assertEqual(online.client.sent,[dict(type='command',action='play',card_uid=card.uid,revision=revision)])
        self.assertTrue(online.pending)
        self.assertTrue(app.card_anim_sound)
        # 伺服器拒絕時清掉音效旗標
        online.client.incoming.put(dict(type='rejected',message='x'))
        online.tick()
        self.assertFalse(app.card_anim_sound)

    def test_leaving_battle_flushes_animation(self):
        app=self.app; g=app.game
        card=self.give('forecast')
        active=g.active
        app.select(card.uid); app.command('play')
        app.set_scene('menu')
        self.assertIsNone(app.card_anim)
        self.assertNotIn(card,g.players[active].hand)

    def test_played_card_hidden_from_hand_during_animation(self):
        app=self.app; g=app.game
        card=self.give('forecast')
        app.select(card.uid); app.render()
        self.assertIn(card.uid,app._hand_card_rects)
        others={c.uid:app._hand_card_rects.get(c.uid) for c in g.players[g.active].hand if c.uid!=card.uid}
        app.command('play'); app.render()
        self.assertIsNotNone(app.card_anim)
        self.assertNotIn(card.uid,app._hand_card_rects)
        self.assertEqual({uid:app._hand_card_rects.get(uid) for uid in others},others)

    def test_shown_preview_smooths_over_400ms(self):
        app=self.app
        app._preview_anim=None
        with patch('pygame.time.get_ticks',return_value=1000):
            self.assertEqual(app.shown_preview(1),1)
            self.assertEqual(app.shown_preview(3),1)  # 目標剛改變，仍從舊值開始
        with patch('pygame.time.get_ticks',return_value=1200):
            mid=app.shown_preview(3)
            self.assertGreater(mid,1); self.assertLess(mid,3)
            self.assertAlmostEqual(mid,2.0)
        with patch('pygame.time.get_ticks',return_value=1400):
            self.assertEqual(app.shown_preview(3),3)
        with patch('pygame.time.get_ticks',return_value=5000):
            self.assertEqual(app.shown_preview(3),3)

    def test_animations_draw_at_key_times(self):
        app=self.app; g=app.game
        app.render()
        for definition in ('forecast','pocket'):
            card=Card(g.card_count+2000,definition)
            anim=card_anim.create(app,card,g.active)
            self.assertIsInstance(anim,card_anim.ANIMATIONS[definition])
            for t in (0,.25,.5,.75,1.0):
                anim.draw(app.canvas,t)


if __name__=='__main__':
    unittest.main()
