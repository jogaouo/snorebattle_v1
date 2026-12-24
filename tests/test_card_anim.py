"""出牌小動畫：預知夢播完才出牌；睡衣口袋先出牌、補牌，新狀態出來後才播。"""
import os
from copy import deepcopy
import queue
import shutil
import sys
import tempfile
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
from snorebattle.core import Game,Card,Command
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
        self.app.render()  # 動畫需要目前夢境雲的位置
        return card

    def start_pve(self):
        """在暫存資料夾開單人對局，不寫入真正的 saves。"""
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        shutil.copytree(ROOT/'data',Path(temp.name)/'data')
        self.app.root=Path(temp.name)
        self.app.start_pve(0,'beginner'); self.app.camera_duration=0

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

    def test_animations_draw_at_key_times(self):
        app=self.app; g=app.game
        app.render()
        for definition in ('forecast','pocket'):
            card=Card(g.card_count+2000,definition)
            anim=card_anim.create(app,card,g.active)
            self.assertIsInstance(anim,card_anim.ANIMATIONS[definition])
            for t in (0,.1,.25,.5,.75,.9,1.0):
                anim.draw_under_cloud(app.canvas,t)
                anim.draw(app.canvas,t)

    def test_forecast_moves_cloud_during_animation_and_not_after(self):
        app=self.app; g=app.game
        card=self.give('forecast')
        before=app.unknown_rect.left
        app.select(card.uid); app.command('play')
        self.assertEqual(app.unknown_rect.left,before)  # 動畫以舊的雲建立
        self.assertEqual(len(app.card_anim.clouds),3)
        with patch.object(app.card_anim,'draw_under_cloud') as under:
            app.render(); under.assert_called_once()
        self.assertEqual(app.unknown_rect.left,before+52)
        # 單人模式的視角固定在出牌方，播完後雲停在同一位置。
        player=g.active
        with patch.object(app,'view_player',return_value=player):
            self.expire(); app.render(); self.assertIsNone(app.card_anim)
            app.render()
            self.assertEqual(app.unknown_rect.left,before+52)

    def test_forecast_without_visible_cloud_plays_immediately(self):
        app=self.app; g=app.game
        card=self.give('forecast'); revision=g.revision
        with patch.object(app,'blackout_scope',return_value=g.active):
            app.select(card.uid); app.command('play')
        self.assertIsNone(app.card_anim)
        self.assertGreater(g.revision,revision)

    def test_unknown_cloud_can_hide_sheep(self):
        app=self.app
        with patch.object(app,'_draw_dream_sheep') as sheep:
            app.draw_unknown_cloud(pygame.Rect(800,168,430,232),sheep=False); sheep.assert_not_called()
            app.draw_unknown_cloud(pygame.Rect(800,168,430,232)); sheep.assert_called_once()

    def test_pocket_plays_first_then_frames_the_new_card(self):
        app=self.app; g=app.game
        card=self.give('pocket'); player=g.active; revision=g.revision
        hand=g.players[player].hand
        hand[:]=[card,*[Card(g.card_count+3000+i,'ripple') for i in range(5)]]
        with patch.object(g,'refill_hand',side_effect=lambda p:g.draw(p,1)):
            app.select(card.uid); app.command('play')
        self.assertGreater(g.revision,revision)
        self.assertNotIn(card,hand)
        anim=app.card_anim
        self.assertIsNotNone(anim)
        self.assertEqual(len(hand),6)
        self.assertEqual(app.hand_offset,2)
        app.render()
        # 已換對手行動，畫面仍停在出牌方手牌，外框正好框住最後一張。
        self.assertEqual(app._hand_card_rects[hand[-1].uid],anim.slot)
        self.expire(); app.render()
        self.assertIsNone(app.card_anim)

    def test_pocket_without_a_new_card_has_no_animation(self):
        app=self.app; g=app.game
        card=self.give('pocket'); player=g.active
        with patch.object(g,'refill_hand'):
            app.select(card.uid); app.command('play')
        self.assertNotIn(card,g.players[player].hand)
        self.assertIsNone(app.card_anim)

    def test_pocket_with_empty_hand_finishes_at_once(self):
        app=self.app; g=app.game
        g.players[0].hand.clear()
        self.assertTrue(card_anim.create(app,Card(9999,'pocket'),0).finished())

    def test_online_pocket_waits_for_host_state(self):
        app=self.app; g=app.game
        card=self.give('pocket'); player=g.active
        with patch.object(Online,'start_browser'):
            online=Online(app)
        online.client=FakeClient(); online.connected=True; online.role=player; online.last_revision=g.revision
        app.online=online
        app.select(card.uid); app.command('play')
        self.assertEqual([m['card_uid'] for m in online.client.sent],[card.uid])
        app.render(); self.assertIsNone(app.card_anim)
        after=deepcopy(g); after.dispatch(Command(player,'play',card.uid,g.revision))
        with patch('snorebattle.online.restore_view',return_value=after):
            online.client.incoming.put(dict(type='state',state={})); online.tick()
        self.assertFalse(online.pending)
        self.assertIsInstance(app.card_anim,card_anim.PocketAnimation)
        app.render()
        self.assertEqual(app._hand_card_rects[after.players[player].hand[-1].uid],app.card_anim.slot)

    def test_online_rejection_cancels_pocket_animation(self):
        app=self.app; g=app.game
        card=self.give('pocket')
        with patch.object(Online,'start_browser'):
            online=Online(app)
        online.client=FakeClient(); online.connected=True; online.role=g.active
        app.online=online
        app.select(card.uid); app.command('play')
        online.client.incoming.put(dict(type='rejected',message='x')); online.tick()
        self.assertIsNone(app._after_play); self.assertIsNone(app.card_anim)

    def test_computer_plays_without_animation(self):
        app=self.app
        self.start_pve()
        g=app.game; mode=app.lab_mode
        for definition in ('forecast','pocket'):
            app.camera_duration=0
            for _ in range(20):
                if mode.is_bot_turn():break
                app.command('to_cards' if g.phase=='action' else 'skip')
            card=Card(g.card_count+4000+len(definition),definition)
            g.players[1].hand.append(card)
            app.render()
            for action,uid in (('to_cards',None),('play',card.uid)):
                app.selected=uid; mode.applying=True
                try: app.command(action)
                finally: mode.applying=False
            self.assertNotIn(card,g.players[1].hand)
            self.assertIsNone(app.card_anim)

    def test_computer_waits_and_hand_stays_visible_during_pocket(self):
        app=self.app
        self.start_pve()
        card=self.give('pocket'); g=app.game
        app.select(card.uid); app.command('play')
        self.assertTrue(app.lab_mode.is_bot_turn()); self.assertIsNotNone(app.card_anim)
        with patch.object(app.lab_mode,'tick') as tick:
            app.render(); tick.assert_not_called()
            self.assertIn(g.players[0].hand[-1].uid,app._hand_card_rects)
            self.expire(); app.render(); app.render(); tick.assert_called_once()


if __name__=='__main__':
    unittest.main()
