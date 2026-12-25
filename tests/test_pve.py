"""獨立PvE、角色配對、玩家視角與開發者入口。"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'.vendor')]
os.environ['SDL_VIDEODRIVER']='dummy';os.environ['SDL_AUDIODRIVER']='dummy'
os.environ['PYGAME_HIDE_SUPPORT_PROMPT']='1'
import pygame
from snorebattle.app import App
from snorebattle.ai.environment import observe
from snorebattle.ai.policy import Policy,profile
from snorebattle.replay import Replay,state_digest


class PvETests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        shutil.copytree(ROOT/'data',self.root/'data')
        self.now=1000
        self.time=patch('pygame.time.get_ticks',side_effect=lambda:self.now);self.time.start()
        self.app=App(self.root);self.app.preferences['tutorial_done']=True

    def tearDown(self):
        self.app.stop_computer();self.time.stop();pygame.quit();self.temp.cleanup()

    def test_public_menu_only_exposes_singleplayer_and_roles_match_frozen_profiles(self):
        labels=[];original=self.app.menu_button
        def capture(label,*args,**kwargs):labels.append(label);return original(label,*args,**kwargs)
        with patch.object(self.app,'menu_button',side_effect=capture):self.app.render()
        self.assertIn('單人模式',labels)
        self.assertNotIn('開始遊戲',labels);self.assertNotIn('測試 AI ／ 回放',labels)
        self.app.set_pve_difficulty('expert')
        self.app.request_start_game();self.assertEqual(self.app.scene,'singleplayer')
        self.assertEqual(self.app.pve_difficulty,'beginner')
        for role,name in [(0,'loose_1'),(1,'tight_0')]:
            with self.subTest(role=role):
                self.app.start_pve(role,'medium')
                mode=self.app.lab_mode
                self.assertEqual(self.app.scene,'battle');self.assertEqual(mode.kind,'pve')
                self.assertEqual(mode.profile['name'],name);self.assertEqual(mode.profile['role'],1-role)
                self.assertEqual(mode.human_role,role)
                self.assertEqual(self.app.game.save_dir,self.root/'saves')
                before=deepcopy(self.app.game.config)
                self.app.config['duration']+=1
                self.assertEqual(self.app.game.config,before)
        manifest=json.loads((self.root/'data/ai/manifest.json').read_text(encoding='utf-8'))
        for name,digest in manifest['sha256'].items():
            self.assertEqual(hashlib.sha256((ROOT/name).read_bytes()).hexdigest(),digest)

    def test_developer_hotkeys_are_menu_only_and_lab_can_list_bundled_models(self):
        event=lambda key:pygame.event.Event(pygame.KEYDOWN,key=key,mod=pygame.KMOD_CTRL)
        self.app.handle(event(pygame.K_F8))
        self.assertEqual(self.app.scene,'battle');self.assertIsNone(self.app.lab_mode)
        game=self.app.game
        self.app.handle(event(pygame.K_F9))
        self.assertIs(self.app.game,game);self.assertEqual(self.app.scene,'battle')
        self.app.set_scene('menu');self.app.handle(event(pygame.K_F9))
        self.assertEqual(self.app.scene,'lab')
        self.app.lab_menu.profiles(0)
        self.assertTrue(any(path.name=='loose_1.json' for label,path in self.app.lab_menu.entries))
        self.app.lab_menu.profiles(1)
        self.assertTrue(any(path.name=='tight_0.json' for label,path in self.app.lab_menu.entries))

    def test_computer_turn_blocks_manual_actions_shows_player_hand_and_obeys_blackout(self):
        self.app.start_pve(1);mode=self.app.lab_mode;game=self.app.game
        self.assertTrue(mode.is_bot_turn())
        revision=game.revision;self.app.command('to_cards')
        self.assertEqual(game.revision,revision)
        card=game.players[1].hand[0]
        self.app.select_hand(card.uid,0)
        first_action=mode.next_action
        with patch('pygame.time.get_ticks',return_value=first_action-1):
            mode.tick();self.assertEqual(game.revision,revision)
        with patch('pygame.time.get_ticks',return_value=first_action):
            mode.tick();self.assertGreater(game.revision,revision)
        self.assertEqual(mode.next_action,first_action+1450)
        self.assertEqual(self.app.selected,card.uid)
        mode.next_action=10**15
        self.app.render()
        self.assertEqual(set(self.app._hand_card_rects),{card.uid for card in game.players[1].hand})
        self.assertEqual(self.app.selected_details()['id'],card.definition)
        game.apply_effect(dict(kind='preview',amount=50,target='self'))
        game.apply_effect(dict(kind='blackout',duration=6,target='opponent'))
        self.assertEqual(self.app.view_player(),1)
        texts=[]
        with patch.object(self.app,'text',side_effect=lambda text,*args,**kwargs:texts.append(str(text))):self.app.render()
        self.assertEqual(self.app.blackout_scope(),1)
        self.assertFalse(any(t==f'{game.y:+.1f}' for t in texts))
        observation=observe(game)
        self.assertNotIn('opponent_hand',observation);self.assertNotIn('draw_pile',observation)
        self.assertFalse(observation['blind'])  # 電腦只受自己的效果影響。

    def test_computer_under_blackout_gets_reproducible_noisy_wave_estimates(self):
        self.app.toggle_pve_settings()
        self.app.config['preview']=3
        self.app.start_pve(0)
        game=self.app.game
        game.active=1
        game.apply_effect(dict(kind='blackout',duration=6,target='self'))
        observation=observe(game)
        repeated=observe(game)
        self.assertTrue(observation['blind'])
        self.assertEqual(observation['y'],repeated['y'])
        self.assertNotAlmostEqual(observation['y'],game.y)
        for role in ('opponent','self'):
            x=game.x+game.stat('interval',game.active)*(1 if role=='opponent' else 2)
            actual=game.wave.value(x)
            estimate=observation['landings'][role]
            self.assertIsNotNone(estimate)
            self.assertNotAlmostEqual(estimate,actual)
            self.assertLessEqual(abs(estimate-actual),game.config['amplitude']*.4)
        self.assertEqual(observation['future'],[])
        self.assertEqual(observation['previews'],{})
        self.assertAlmostEqual(game.y,game.wave.value(game.x))

    def test_setup_toggle_uses_preset_or_custom_configuration(self):
        app=self.app
        app.config['period']=17
        app.catalog['ripple']['copies']=1
        app.request_start_game()
        app.render()
        toggle=next(callback for rect,callback in app.buttons if rect.collidepoint(1100,760))
        app.start_pve(0)
        self.assertEqual((app.game.config['period'],app.game.catalog['ripple']['copies']),(12,4))
        toggle()
        app.start_pve(0)
        self.assertEqual((app.game.config['period'],app.game.catalog['ripple']['copies']),(17,1))
        toggle()
        app.start_pve(0)
        self.assertEqual((app.game.config['period'],app.game.catalog['ripple']['copies']),(12,4))

    def test_player_blackout_on_computer_keeps_screen_bright_and_shows_hint(self):
        self.app.start_pve(0)
        game=self.app.game
        game.active=1
        self.app.lab_mode.next_action=10**15
        with patch('pygame.time.get_ticks',return_value=1000), \
             patch.object(self.app,'mouse',return_value=(20,500)):
            self.app.render()
            wave_rect=pygame.Rect(32,120,1216,304)
            baseline=pygame.image.tobytes(
                self.app.canvas.subsurface(wave_rect),'RGB')
        game.apply_effect(dict(kind='blackout',duration=6,target='self'))
        for active in (1,0):
            game.active=active
            texts=[]
            original_text=self.app.text
            def capture_text(text,*args,**kwargs):
                texts.append(str(text))
                return original_text(text,*args,**kwargs)
            with patch('pygame.time.get_ticks',return_value=1000), \
                 patch.object(self.app,'mouse',return_value=(20,500)), \
                 patch.object(self.app,'text',side_effect=capture_text):
                self.app.render()
            self.assertIsNone(self.app.blackout_scope())
            self.assertEqual(
                pygame.image.tobytes(self.app.canvas.subsurface(wave_rect),'RGB'),
                baseline)
            self.assertIn('摸黑中...',texts)

    def test_achievements_only_credit_human_and_pve_toasts_are_enabled(self):
        self.app.start_pve(0);achievements=self.app.game.achievements
        for _ in range(3):achievements.consume(dict(type='card_played',player=1,card_id='ripple',timestamp='ai'))
        self.assertNotIn('triple_card',achievements.unlocked)
        for _ in range(3):achievements.consume(dict(type='card_played',player=0,card_id='ripple',timestamp='human'))
        self.assertIn('triple_card',achievements.unlocked)
        self.assertTrue((self.root/'saves/achievements.json').exists())
        with patch.object(self.app,'notify') as notify:
            self.app.events();notify.assert_called_once()
        self.assertFalse(achievements.new)

    def test_complete_both_roles_replay_every_command_and_restart_as_pve(self):
        self.app.pve_use_custom_settings=True
        self.app.config.update(duration=18,seed=41)
        # 此流程測試固定總長，避免牌堆循環延時讓測試場數不確定。
        for card in self.app.catalog.values():
            if any(e['kind']=='duration' for e in card['effects']):card['copies']=0
        for role in (0,1):
            with self.subTest(role=role):
                self.app.start_pve(role);mode=self.app.lab_mode;self.app.camera_duration=0
                human=Policy(profile(role,'heuristic'),123)
                for _ in range(600):
                    self.now+=1000
                    if self.app.game.phase=='ended':break
                    if mode.is_bot_turn():mode.tick()
                    else:
                        o=observe(self.app.game);action,uid=human.choose(o)
                        self.app.selected=uid;self.app.command(action)
                        # 不經render時出牌動畫不會自行結束，直接播完。
                        if self.app.card_anim:self.app.finish_card_animation()
                    self.assertFalse(mode.message,mode.message)
                self.assertEqual(self.app.game.phase,'ended')
                self.assertTrue(mode.saved)
                path=self.root/'saves/replays'/f'{self.app.game.id}.json'
                replay=Replay(path)
                self.assertEqual(replay.data['metadata']['mode'],'pve')
                while replay.step():pass
                self.assertEqual(state_digest(replay.game),state_digest(self.app.game))
                old_id=self.app.game.id;self.app.restart_match()
                self.assertEqual(self.app.lab_mode.kind,'pve')
                self.assertEqual(self.app.lab_mode.human_role,role)
                self.assertNotEqual(self.app.game.id,old_id)

    def test_match_ending_restart_button_starts_same_singleplayer_match(self):
        self.app.start_pve(1,'beginner');self.app.camera_duration=0;self.app.render()
        old=self.app.game;old.players[1].score=30;old.finish();self.app.render()
        ending=self.app.match_ending;self.assertTrue(ending.animation.won)
        self.now+=ending.animation.TOTAL;self.app.render()
        self.app.buttons[1][1]();self.app.render()
        self.assertIsNot(self.app.game,old);self.assertIsNone(self.app.match_ending)
        self.assertEqual((self.app.lab_mode.kind,self.app.lab_mode.human_role,self.app.lab_mode.difficulty),
                         ('pve',1,'beginner'))

    def test_leaving_saves_partial_game_and_debug_menu_can_find_it(self):
        self.app.start_pve(0);game=self.app.game
        self.app.set_scene('menu')
        path=self.root/'saves/replays'/f'{game.id}.json'
        data=json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(data['metadata']['result']['reason'],'interrupted')
        self.app.lab_menu.replays()
        self.assertIn(path,[p for label,p in self.app.lab_menu.entries])

    def test_missing_model_reports_error_on_role_page(self):
        (self.root/'data/ai/loose_1.json').unlink()
        self.app.start_pve(0)
        self.assertEqual(self.app.scene,'singleplayer');self.assertIsNone(self.app.lab_mode)
        self.assertTrue(self.app.message.startswith('無法開始單人模式'))

    def test_beginner_both_roles_finish_replay_and_restart_at_same_difficulty(self):
        from snorebattle.ai.beginner import BeginnerPolicy
        self.app.pve_use_custom_settings=True
        self.app.config.update(duration=12,seed=19)
        for card in self.app.catalog.values():
            if any(e['kind']=='duration' for e in card['effects']):card['copies']=0
        for role in (0,1):
            self.app.start_pve(role,'beginner');mode=self.app.lab_mode;self.app.camera_duration=0
            self.assertIsInstance(mode.agent,BeginnerPolicy)
            self.assertEqual(mode.difficulty,'beginner')
            human=Policy(profile(role,'heuristic'),43)
            for _ in range(400):
                self.now+=1000
                if self.app.game.phase=='ended':break
                if mode.is_bot_turn():mode.tick()
                else:
                    o=observe(self.app.game);action,uid=human.choose(o)
                    self.app.selected=uid;self.app.command(action)
                    # 不經render時出牌動畫不會自行結束，直接播完。
                    if self.app.card_anim:self.app.finish_card_animation()
                self.assertFalse(mode.message,mode.message)
            self.assertEqual(self.app.game.phase,'ended')
            replay=Replay(self.root/'saves/replays'/f'{self.app.game.id}.json')
            self.assertEqual(replay.data['metadata']['difficulty'],'beginner')
            while replay.step():pass
            self.assertEqual(state_digest(replay.game),state_digest(self.app.game))
            self.app.restart_match()
            self.assertEqual(self.app.lab_mode.difficulty,'beginner')

    def test_difficulty_layout_opens_both_expert_roles(self):
        self.app.request_start_game()
        labels=[]
        with patch.object(self.app,'button',side_effect=lambda label,*args,**kwargs:labels.append((label,kwargs))):self.app.render()
        self.assertEqual([label for label,_ in labels[:3]],['簡單','中等','困難'])
        self.assertTrue(labels[2][1].get('enabled',True))
        self.app.set_pve_difficulty('beginner');self.assertEqual(self.app.pve_difficulty,'beginner')
        self.app.set_pve_difficulty('expert');self.assertEqual(self.app.pve_difficulty,'expert')
        labels=[]
        with patch.object(self.app,'button',side_effect=lambda label,*args,**kwargs:labels.append((label,kwargs))):self.app.render()
        disabled=[label for label,options in labels if options.get('enabled') is False]
        self.assertEqual(disabled,[])
        from tests.test_background_ai import FakeBackground
        with patch('snorebattle.pve_search.BackgroundAgent',FakeBackground):self.app.request_pve(1)
        self.assertEqual(self.app.scene,'battle')
        self.assertEqual(self.app.lab_mode.profile['role'],0)

    def test_beginner_is_deterministic_and_does_not_change_observation(self):
        from snorebattle.ai.beginner import BeginnerPolicy
        self.app.start_pve(1,'beginner')
        self.app.game.to_cards()
        o=observe(self.app.game);before=deepcopy(o)
        a=BeginnerPolicy(0,123);b=BeginnerPolicy(0,123)
        first=[a.choose(o) for _ in range(20)]
        self.assertEqual(first,[b.choose(o) for _ in range(20)])
        self.assertTrue(all(action in o['legal'] for action in first))
        self.assertEqual(o,before)

    def test_pve_turn_banner_uses_shared_renderer_without_blocking_actions(self):
        self.app.start_pve(0);mode=self.app.lab_mode
        self.assertEqual(mode.turn_notice['text'],'我的回合')
        notice=mode.turn_notice
        with patch('snorebattle.banners.draw') as draw:
            self.now+=350;mode.draw_turn_notice()
            self.assertEqual(draw.call_args.args[1],'我的回合')
        self.app.command('to_cards')
        self.assertIs(mode.turn_notice,notice)
        self.app.command('skip')
        self.assertEqual(mode.turn_notice['text'],'對方的回合')
        self.now+=1000;mode.draw_turn_notice()
        self.assertIsNone(mode.turn_notice)
