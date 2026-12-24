"""連線Pygame流程：兩個App使用真TCP交換操作與各自可見手牌。"""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'.vendor')]
os.environ['SDL_VIDEODRIVER']='dummy';os.environ['SDL_AUDIODRIVER']='dummy'
os.environ['PYGAME_HIDE_SUPPORT_PROMPT']='1'
import pygame
from snorebattle.app import App
from snorebattle.core import Game
from snorebattle.network import RoomServer
from snorebattle.discovery import RoomBrowser, DISCOVERY_PORT


class OnlineTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.apps=[]
        for index in range(2):
            root=Path(self.temp.name)/str(index);shutil.copytree(ROOT/'data',root/'data')
            with patch('pygame.display.get_desktop_sizes',return_value=[(1920,1080)]):
                app=App(root)
            app.config.update(duration=6,interval=1.5)
            for card in app.catalog.values():card['copies']=3 if card['id'] in ('ripple','swell','quiet') else 0
            app.camera_duration=0;self.apps.append(app)

    def tearDown(self):
        for app in self.apps:
            if app.online:app.online.close()
        pygame.quit();self.temp.cleanup()

    def pump(self,condition):
        end=time.monotonic()+5
        while time.monotonic()<end:
            for app in self.apps:app.render()
            if condition():return
            time.sleep(.01)
        self.fail('連線介面沒有完成預期狀態：'+str([a.online.status if a.online else a.scene for a in self.apps]))

    def pair(self):
        host,guest=self.apps
        host.request_online();guest.request_online()
        host.online.host_role=1
        def server(config,catalog,role,port,replay_dir):
            return RoomServer(config,catalog,role,port=0,bind='127.0.0.1',replay_dir=replay_dir)
        with patch('snorebattle.online.RoomServer',side_effect=server):host.online.host()
        guest.online.address=f'127.0.0.1:{host.online.server.port}'
        guest.online.code=host.online.server.code;guest.online.join()
        self.pump(lambda:all(a.scene=='battle' for a in self.apps))
        self.assertEqual(host.online.role,1);self.assertEqual(guest.online.role,0)
        return host,guest

    def test_match_ending_returns_to_online_lobby(self):
        host,guest=self.pair()
        for _ in range(60):
            if host.game.phase=='ended' and guest.game.phase=='ended':break
            actor=host if host.online.my_turn() else guest
            revision=actor.game.revision
            action='to_cards' if actor.game.phase=='action' else 'skip'
            if actor.game.phase=='action' and actor.game.active==0 and actor.game.eligible():action='score'
            actor.command(action)
            self.pump(lambda:all(a.game.revision>revision for a in self.apps))
        self.assertEqual(guest.game.phase,'ended')
        labels=[];original=guest.button
        def capture(label,*args,**kwargs):labels.append(label);return original(label,*args,**kwargs)
        guest.match_ending.started-=guest.match_ending.animation.TOTAL
        with patch.object(guest,'button',side_effect=capture):guest.render()
        self.assertEqual(labels,['返回主畫面','返回連線大廳'])
        guest.buttons[1][1]();guest.render()
        self.assertEqual((guest.scene,guest.online.page),('online','home'))
        self.assertIsNone(guest.match_ending);self.assertIsNone(guest.game)

    def test_both_players_see_the_slap_animation_before_the_turn_notice(self):
        host,guest=self.pair()
        for action in ('to_cards','skip'):
            revision=guest.game.revision;guest.command(action)
            self.pump(lambda:all(a.game.revision>revision for a in self.apps))
        self.assertTrue(host.game.eligible())
        host.command('slap')
        self.pump(lambda:all(a.slap_anim is not None for a in self.apps))
        points=host.slap_anim.points
        for app in self.apps:
            self.assertEqual((app.slap_anim.points,app.game.players[1].score),(points,points))
            app.slap_anim.started-=app.slap_anim.TOTAL;app.render()
            self.assertIsNone(app.slap_anim);self.assertIsNotNone(app.online.turn_notice)
            self.assertEqual(app.seen_events,len(app.game.events))

    def test_two_apps_full_match_preview_waiting_and_return(self):
        host,guest=self.pair()
        self.assertFalse(host.online.my_turn());self.assertTrue(guest.online.my_turn())
        # 等待對手時仍能選自己的牌看預覽，不可借此執行操作。
        card=next(c for c in host.game.players[1].hand if host.game.catalog[c.definition]['effects'])
        host.select_hand(card.uid,host.game.players[1].hand.index(card));host.render()
        self.assertEqual(host.selected,card.uid)
        self.assertIsNotNone(host.selected_wave_preview())
        before=host.game.revision;host.command('to_cards')
        self.assertEqual(host.game.revision,before)
        while guest.game.phase!='ended':
            actor=guest if guest.game.active==0 else host
            revision=actor.game.revision
            actor.command('to_cards' if actor.game.phase=='action' else 'skip')
            self.assertTrue(actor.online.pending)
            # 重複按不會排入第二次操作。
            actor.command('skip')
            self.pump(lambda:all(a.game.revision==revision+1 for a in self.apps))
        self.assertEqual(host.game.view(1)['scores'],guest.game.view(0)['scores'])
        server=host.online.server
        host.set_scene('menu')
        self.assertIsNone(host.online);self.assertFalse(server.thread.is_alive())
        self.pump(lambda:not guest.online.connected)
        self.assertTrue(list((host.root/'saves/replays').glob('online_*.json')))
        for app in self.apps:
            self.assertFalse((app.root/'saves/achievements.json').exists())

    def test_lobby_input_validation_and_guest_uses_host_settings(self):
        app=self.apps[0];app.request_online();online=app.online;online.page='join'
        online.focus='address';online.address=''
        app.handle(pygame.event.Event(pygame.TEXTINPUT,text='127.0.0.1:47851'))
        self.assertEqual(online.address,'127.0.0.1:47851')
        app.handle(pygame.event.Event(pygame.KEYDOWN,key=pygame.K_BACKSPACE))
        self.assertEqual(online.address,'127.0.0.1:4785')
        app.handle(pygame.event.Event(pygame.KEYDOWN,key=pygame.K_a,mod=pygame.KMOD_CTRL))
        app.handle(pygame.event.Event(pygame.TEXTINPUT,text='192.168.1.20:47851'))
        self.assertEqual(online.address,'192.168.1.20:47851')
        online.code='';online.join();self.assertIn('密碼',online.status)
        self.assertIsNone(online.client)
        self.apps[1].config['period']=99
        host,guest=self.pair()
        self.assertEqual(guest.game.config['period'],host.config['period'])
        self.assertEqual(guest.config['period'],99)

    def test_disconnect_freezes_commands_and_escape_closes_resources(self):
        host,guest=self.pair();before=host.game.revision
        guest.set_scene('menu');self.pump(lambda:not host.online.connected)
        host.command('to_cards');self.assertEqual(host.game.revision,before)
        host.handle(pygame.event.Event(pygame.KEYDOWN,key=pygame.K_ESCAPE))
        self.assertEqual(host.scene,'menu');self.assertIsNone(host.online)

    def test_room_list_click_joins_without_typing_address_or_password(self):
        host,guest=self.apps
        def browser(rules,protocol):
            return RoomBrowser(rules,protocol,targets=[('127.0.0.1',DISCOVERY_PORT)])
        with patch('snorebattle.online.RoomBrowser',side_effect=browser):
            host.request_online();guest.request_online()
        def server(config,catalog,role,port,replay_dir):
            return RoomServer(config,catalog,role,port=0,bind='127.0.0.1',replay_dir=replay_dir)
        with patch('snorebattle.online.RoomServer',side_effect=server):host.online.host()
        guest.online.refresh_rooms()
        room_id=host.online.server.room_id
        self.pump(lambda:any(r['room_id']==room_id for r in guest.online.browser.listing()))
        self.assertEqual(guest.online.code,'')
        rooms=guest.online.browser.listing();index=next(i for i,r in enumerate(rooms) if r['room_id']==room_id)
        guest.render();v=guest.viewport
        pos=(round(v.x+400*v.width/1280),round(v.y+(300+index*80)*v.height/840))
        guest.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=pos))
        self.pump(lambda:all(a.scene=='battle' for a in self.apps))
        self.assertEqual(guest.online.role,1);self.assertEqual(host.online.role,0)
        self.assertEqual(guest.online.code,'')

    def test_incompatible_room_has_no_join_click(self):
        guest=self.apps[1];guest.request_online()
        room=dict(room_id='a'*24,name='測試房間',host_role=0,compatible=False)
        with patch.object(guest.online.browser,'listing',return_value=[room]):guest.render()
        self.assertFalse(any(rect==pygame.Rect(65,270,1150,68) for rect,fn in guest.buttons))

    def test_turn_notice_uses_local_perspective_without_blocking_or_repeating(self):
        host,guest=self.pair()
        self.assertEqual(host.online.turn_notice['text'],'對方的回合')
        self.assertEqual(guest.online.turn_notice['text'],'我的回合')
        initial=guest.online.turn_notice
        revision=guest.game.revision
        # 不必等橫幅結束就可操作；同回合切到出牌階段不重播。
        guest.command('to_cards')
        self.pump(lambda:guest.game.revision==revision+1 and host.game.revision==revision+1)
        self.assertIs(guest.online.turn_notice,initial)
        guest.command('skip')
        self.pump(lambda:host.game.active==1 and guest.game.active==1)
        self.assertEqual(host.online.turn_notice['text'],'我的回合')
        self.assertEqual(guest.online.turn_notice['text'],'對方的回合')
        notice=host.online.turn_notice
        with patch('pygame.time.get_ticks',return_value=notice['start']+999):
            host.online.draw_turn_notice();self.assertIsNotNone(host.online.turn_notice)
        with patch('pygame.time.get_ticks',return_value=notice['start']+1000):
            host.online.draw_turn_notice();self.assertIsNone(host.online.turn_notice)

    def test_snorer_action_exchange_sends_selected_uid_and_keeps_action_phase(self):
        host,guest=self.pair()
        guest.command('to_cards');self.pump(lambda:guest.game.revision==1 and host.game.revision==1)
        guest.command('skip');self.pump(lambda:guest.game.revision==2 and host.game.revision==2)
        host.command('to_cards');self.pump(lambda:guest.game.revision==3 and host.game.revision==3)
        host.command('skip');self.pump(lambda:guest.game.revision==4 and host.game.revision==4)
        self.assertTrue(guest.game.eligible())
        card=guest.game.players[0].hand[0];score=guest.game.players[0].score
        guest.select(card.uid);guest.command('action_exchange')
        self.pump(lambda:guest.game.revision==5 and host.game.revision==5)
        self.assertEqual(guest.game.phase,'action');self.assertEqual(guest.game.active,0)
        self.assertEqual(len(guest.game.players[0].hand),4)
        self.assertEqual(guest.game.players[0].score,score)
        self.assertTrue(any(c.uid==card.uid for c in host.game.discard))

    def test_locked_card_is_red_crossed_unclickable_and_synchronized(self):
        host,guest=self.apps
        for app in self.apps:
            for key,card in app.catalog.items():card['copies']=6 if key in ('ripple','silence') else 0
        for seed in range(100):
            g=Game(host.config,host.catalog,seed=seed)
            if ({c.definition for c in g.players[0].hand}=={'ripple','silence'}
                    and any(c.definition=='ripple' for c in g.players[1].hand)):break
        host.config['seed']=seed
        host,guest=self.pair()
        guest.command('to_cards');self.pump(lambda:all(a.game.revision==1 for a in self.apps))
        silence=next(c for c in guest.game.players[0].hand if c.definition=='silence')
        guest.select(silence.uid);guest.command('play')
        self.pump(lambda:all(a.game.revision==2 for a in self.apps))
        locked=next(c for c in host.game.players[1].hand if host.game.card_locked(1,c.uid))
        index=host.game.players[1].hand.index(locked)
        host.render();x=host._hand_card_rects[locked.uid].left
        self.assertEqual(tuple(host.canvas.get_at((x+18,600)))[:3],(130,24,36))
        self.assertFalse(any(rect.collidepoint(x+60,668) for rect,fn in host.buttons))
        host.select_hand(locked.uid,index);host.select(locked.uid)
        self.assertIsNone(host.selected)
        host.command('to_cards');self.pump(lambda:all(a.game.revision==3 for a in self.apps))
        # 即使繞過UI直接送封鎖牌，權威端仍拒絕，雙方版本均不變。
        host.online.client.send(dict(type='command',action='discard',card_uid=locked.uid,revision=3))
        self.pump(lambda:'封鎖' in host.message)
        self.assertTrue(all(a.game.revision==3 for a in self.apps))
        host.command('skip');self.pump(lambda:all(a.game.revision==4 for a in self.apps))
        self.assertFalse(host.game.card_locked(1,locked.uid))

    def test_stagnation_switches_turn_without_camera_jump_and_keeps_gold_marker(self):
        host,guest=self.apps
        for key,card in host.catalog.items():card['copies']=4 if key in ('stagnation','ripple') else 0
        for seed in range(100):
            g=Game(host.config,host.catalog,seed=seed)
            if any(c.definition=='stagnation' for c in g.players[0].hand):break
        host.config['seed']=seed;host,guest=self.pair()
        guest.command('to_cards');self.pump(lambda:all(a.game.revision==1 for a in self.apps))
        card=next(c for c in guest.game.players[0].hand if c.definition=='stagnation')
        guest.select(card.uid);guest.command('play')
        self.pump(lambda:all(a.game.revision==2 for a in self.apps))
        for app in self.apps:
            self.assertEqual((app.game.active,app.game.x),(1,0))
            self.assertEqual(len(app.game.points),2);self.assertTrue(app.game.points[-1]['stationary'])
            self.assertFalse(app.camera_moving())
            with patch.object(app.online,'draw_turn_notice'):
                app.render()
            self.assertEqual(tuple(app.canvas.get_at((640,284)))[:3],(247,204,113))
        self.assertEqual(host.online.turn_notice['text'],'我的回合')
        self.assertEqual(guest.online.turn_notice['text'],'對方的回合')
