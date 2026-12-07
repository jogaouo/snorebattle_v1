"""可選 Pygame 無視窗測試：沒有圖像依賴時跳過。"""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
os.environ['SDL_VIDEODRIVER']='dummy'
os.environ['SDL_AUDIODRIVER']='dummy'
os.environ['PYGAME_HIDE_SUPPORT_PROMPT']='1'
if sys.platform=='win32' and sys.version_info[:2]==(3,12):
    sys.path.insert(0,str(ROOT/'.vendor'))
try:
    import pygame
    from snorebattle.app import App,GOLD,PREVIEW,initial_window_size
    from snorebattle.core import Game
except ModuleNotFoundError:
    pygame=None

@unittest.skipIf(pygame is None,'未安裝 Pygame，略過圖像測試')
class UITests(unittest.TestCase):
    def setUp(self):
        with patch('pygame.display.get_desktop_sizes',return_value=[(1920,1080)]):
            self.app=App(ROOT)
        self.app.game=Game(self.app.config,self.app.catalog,seed=17)
        self.app.scene='battle'
        self.app.seen_events=len(self.app.game.events)

    def tearDown(self):
        pygame.quit()

    def test_small_desktop_fits_window_and_preserves_click_mapping(self):
        self.assertEqual(initial_window_size((1920,1080)),(1280,840))
        for desktop in [(1366,768),(1280,720),(800,600)]:
            width,height=initial_window_size(desktop)
            self.assertLessEqual(width,desktop[0]*.9)
            self.assertLessEqual(height,desktop[1]*.9)
        with patch('pygame.display.get_desktop_sizes',return_value=[(1366,768)]):
            app=App(ROOT)
        self.app=app
        app.preferences['tutorial_done']=True
        self.assertEqual(app.screen.get_size(),initial_window_size((1366,768)))
        self.assertEqual(app.canvas.get_size(),(1280,840))
        self.assertFalse(app.screen.get_flags() & pygame.FULLSCREEN)
        app.render()
        v=app.viewport
        click=(round(v.x+200*v.width/1280),round(v.y+355*v.height/840))
        with patch('snorebattle.app.Game',side_effect=lambda config,catalog,save_dir:Game(config,catalog,seed=17)):
            app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=click))
        self.assertEqual(app.scene,'singleplayer')
        self.assertIsNone(app.game)

    def test_audio_volume_persists_separately_and_card_plays_once_on_success(self):
        import json,shutil,tempfile
        app=self.app
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            shutil.copytree(ROOT/'data',root/'data')
            app.root=root
            app.set_sfx_volume(.3)
            self.assertAlmostEqual(app.assets.sounds['card'].get_volume(),.3,delta=.01)
            app.save_settings()
            balance=json.loads((root/'saves/settings.json').read_text(encoding='utf-8'))
            self.assertEqual(set(balance),{'config','copies'})
            self.assertEqual(json.loads((root/'saves/preferences.json').read_text())['sfx_volume'],.3)
            reloaded=App(root)
            self.assertEqual(reloaded.preferences['sfx_volume'],.3)
        with patch.object(app.assets,'sound') as sound:
            app.select(app.game.players[0].hand[0].uid)
            app.render()
            sound.assert_not_called()
            app.command('play')  # 行動階段不可出牌，不播放。
            sound.assert_not_called()
            app.command('to_cards')
            app.select(app.game.players[0].hand[0].uid)
            app.command('play')
            sound.assert_called_once_with('card')

    def test_clicking_hand_plays_selection_sound_once_and_deselect_is_silent(self):
        app=self.app
        first,second=app.game.players[0].hand[:2]
        self.assertIn('card_select',app.assets.sounds)
        with patch.object(app.assets,'sound') as sound:
            app.select_hand(first.uid,0)
            sound.assert_called_once_with('card_select')
            app.render()
            self.assertEqual(sound.call_count,1)
            app.select_hand(first.uid,0)
            self.assertIsNone(app.selected)
            self.assertEqual(sound.call_count,1)
            app.select_hand(second.uid,1)
            self.assertEqual(sound.call_count,2)
        app.set_sfx_volume(.3)
        self.assertAlmostEqual(app.assets.sounds['card_select'].get_volume(),.3,delta=.01)

    def test_combined_settings_scroll_and_volume_limits_and_mute(self):
        from unittest.mock import Mock
        app=self.app;app.scene='settings';app.render()
        with patch.object(app,'mouse',return_value=(600,300)):
            app.handle(pygame.event.Event(pygame.MOUSEWHEEL,y=-1,x=0))
        self.assertEqual(app.settings_scroll,48)
        with patch.object(app,'mouse',return_value=(600,780)):
            app.handle(pygame.event.Event(pygame.MOUSEWHEEL,y=-1,x=0))
        self.assertEqual(app.settings_scroll,48)
        fake_sound=Mock();app.assets.sounds['card']=fake_sound
        app.set_sfx_volume(-1)
        app.assets.sound('card')
        fake_sound.set_volume.assert_called_with(0)
        fake_sound.play.assert_not_called()
        app.set_sfx_volume(2)
        self.assertEqual(app.preferences['sfx_volume'],1)
        app.assets.sound('card')
        fake_sound.play.assert_called_once()

    def test_initial_action_and_center_marker(self):
        self.app.render()
        self.assertEqual(self.app.game.phase,'action')
        self.assertEqual(tuple(self.app.canvas.get_at((640,160)))[:3],GOLD)

    def test_automatic_landing_eased_camera_and_input_lock(self):
        app=self.app
        with patch('pygame.time.get_ticks',return_value=1000):
            app.command('to_cards')
            app.select(app.game.players[0].hand[0].uid)
            app.command('play')
            target=app.game.x
            self.assertEqual((app.game.active,app.game.phase),(1,'action'))
            app.render()
            self.assertEqual(app.camera_x,0)
            self.assertTrue(app.camera_moving())
            revision=app.game.revision
            app.command('to_cards')
            self.assertEqual(app.game.revision,revision)
        with patch('pygame.time.get_ticks',return_value=1325):
            app.render()
            self.assertAlmostEqual(app.camera_x,target/2)
            self.assertTrue(app.camera_moving())
        with patch('pygame.time.get_ticks',return_value=1650):
            app.render()
            self.assertAlmostEqual(app.camera_x,target)
            self.assertFalse(app.camera_moving())
            app.command('to_cards')
            self.assertEqual(app.game.phase,'cards')


    def test_click_preview_in_action_and_cards_and_cancel(self):
        app=self.app; g=app.game
        card=next(c for c in g.draw_pile+g.players[0].hand if c.definition=='ripple')
        if card in g.draw_pile: g.draw_pile.remove(card)
        else: g.players[0].hand.remove(card)
        g.players[0].hand.insert(0,card)
        app.render()
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(250,650)))
        self.assertEqual(app.selected,card.uid)
        self.assertEqual(g.phase,'action')
        app.render()
        def preview_pixel_count():
            return sum(tuple(app.canvas.get_at((x,y)))[:3]==PREVIEW
                       for x in range(641,805) for y in range(150,389))
        self.assertGreater(preview_pixel_count(),20)
        cached=app.selected_wave_preview()
        self.assertIs(cached,app.selected_wave_preview())
        app.command('to_cards')
        app.select(card.uid); app.render()
        self.assertGreater(preview_pixel_count(),20)
        self.assertEqual(g.phase,'cards')
        app.select(card.uid); app.render()
        self.assertIsNone(app.selected_wave_preview())
        self.assertEqual(preview_pixel_count(),0)

    def test_blackout_hides_both_wave_lines(self):
        app=self.app; g=app.game
        card=next(c for c in g.draw_pile+g.players[0].hand if c.definition=='ripple')
        if card in g.draw_pile:
            g.draw_pile.remove(card); g.players[0].hand.append(card)
        app.select(card.uid)
        g.apply_effect(dict(kind='blackout',duration=5,target='self'))
        app.render()
        count=sum(tuple(app.canvas.get_at((x,y)))[:3]==PREVIEW
                  for x in range(641,805) for y in range(150,389))
        self.assertEqual(count,0)


    def test_hud_and_on_screen_log_do_not_reveal_height(self):
        app=self.app
        texts=[]
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:texts.append(str(text))):
            app.render()
            hud=next(text for text in texts if text.startswith('x = '))
            self.assertNotIn('高度',hud)
            self.assertNotIn('y=',hud)
            texts.clear()
            app.log_open=True
            app.render()
            self.assertFalse(any('y=' in text for text in texts))
        self.assertTrue(any('y' in event for event in app.game.events))





    def test_long_details_scroll_without_moving_hand(self):
        app=self.app; g=app.game
        card=g.players[0].hand[0]
        g.catalog[card.definition]['description']='很長的測試敘述。'*50
        app.select(card.uid)
        app.render()
        with patch.object(app,'mouse',return_value=(950,700)):
            app.handle(pygame.event.Event(pygame.MOUSEWHEEL,y=-2,x=0))
        app.render()
        self.assertEqual(app.detail_scroll,2)
        self.assertEqual(app.hand_offset,0)
        app.select(card.uid)
        self.assertEqual(app.detail_scroll,0)


    def test_extra_hand_card_peeks_and_can_be_revealed(self):
        from snorebattle.app import PANEL,BG
        app=self.app; g=app.game
        g.draw(0,6-len(g.players[0].hand))
        fifth=g.players[0].hand[4]
        app.render()
        self.assertEqual(tuple(app.canvas.get_at((800,600)))[:3],PANEL)
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(800,650)))
        self.assertEqual(app.selected,fifth.uid)
        self.assertEqual(app.hand_offset,1)
        app.hand_offset=len(g.players[0].hand)-4
        app.render()
        self.assertEqual(tuple(app.canvas.get_at((800,600)))[:3],BG)
        self.assertTrue(all(rect.right<=815 for rect,fn in app.buttons if rect.top==576))


    def test_hand_peeks_both_sides_and_left_click_reveals(self):
        from snorebattle.app import PANEL,BG
        app=self.app; g=app.game
        g.draw(0,8-len(g.players[0].hand))
        app.render()
        self.assertEqual(tuple(app.canvas.get_at((215,600)))[:3],BG)
        self.assertEqual(tuple(app.canvas.get_at((800,600)))[:3],PANEL)
        app.hand_offset=2; app.render()
        self.assertEqual(tuple(app.canvas.get_at((215,600)))[:3],PANEL)
        self.assertEqual(tuple(app.canvas.get_at((800,600)))[:3],PANEL)
        previous=g.players[0].hand[1]
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(215,650)))
        self.assertEqual(app.selected,previous.uid)
        self.assertEqual(app.hand_offset,1)
        app.hand_offset=len(g.players[0].hand)-4; app.render()
        self.assertEqual(tuple(app.canvas.get_at((215,600)))[:3],PANEL)
        self.assertEqual(tuple(app.canvas.get_at((800,600)))[:3],BG)
        self.assertTrue(all(rect.left>=205 and rect.right<=815
                            for rect,fn in app.buttons if rect.top==576))


    def test_slap_base_setting_steps_by_point01_without_threshold_note(self):
        app=self.app; app.scene='settings'
        app.config['slap_base']=1.05; app.config['amplitude']=50
        texts=[]
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:texts.append(str(text))):
            app.render()
        self.assertFalse(any('正閾值' in text for text in texts))
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(480,510)))
        self.assertEqual(app.config['slap_base'],1.06)
        app.config['slap_base']=1.1; texts.clear()
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:texts.append(str(text))):
            app.render()
        self.assertFalse(any('正閾值' in text for text in texts))


    def test_height_label_is_near_marker_and_hidden_by_blackout(self):
        app=self.app
        labels=[]
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:labels.append((str(text),args))):
            app.render()
        matches=[args for text,args in labels if text=='+0.0']
        self.assertEqual(len(matches),1)
        self.assertLess(matches[0][0]+app.assets.font(17).size('+0.0')[0],640)
        self.assertGreaterEqual(matches[0][1],149)
        self.assertLess(matches[0][1],389)
        app.game.apply_effect(dict(kind='blackout',duration=5,target='self'))
        labels.clear()
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:labels.append((str(text),args))):
            app.render()
        self.assertFalse(any(text=='+0.0' for text,args in labels))




    def test_combined_settings_clips_controls_reaches_last_card_and_keeps_footer(self):
        from snorebattle.app import SETTINGS_VIEW
        app=self.app;app.scene='settings';app.render()
        footer=[rect.copy() for rect,fn in app.buttons if rect.top==770]
        self.assertEqual(len(footer),2)
        app.scroll_settings(10**6);app.render()
        self.assertEqual(app.settings_scroll,app.settings_height()-SETTINGS_VIEW.height)
        self.assertEqual([rect for rect,fn in app.buttons if rect.top==770],footer)
        key,card=list(app.catalog.items())[-1];before=card['copies']
        last_plus=max((rect for rect,fn in app.buttons if rect.left==1155),key=lambda rect:rect.top)
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=last_plus.center))
        self.assertEqual(app.catalog[key]['copies'],before+1)
        # 卡牌列離開可視區後，不會留下可誤觸的增減按鈕。
        self.assertFalse(any(rect.collidepoint(1170,80) for rect,fn in app.buttons))
        app.scroll_settings(-10**6);self.assertEqual(app.settings_scroll,0)

    def test_combined_settings_audio_slider_and_no_tabs_or_extra_notes(self):
        app=self.app;app.scene='settings'
        texts=[];labels=[];original=app.button
        def button(label,*args,**kwargs):
            labels.append(label);return original(label,*args,**kwargs)
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:texts.append(str(text))),patch.object(app,'button',side_effect=button):
            app.render()
        self.assertIn('音效',texts);self.assertIn('基礎波型與對局',texts);self.assertIn('卡牌組成',texts)
        self.assertFalse(any(label in ('音效','對局設定','卡牌組成') or '試聽' in label for label in labels))
        with patch.object(app,'mouse',return_value=(620,185)):
            app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(620,185)))
        self.assertAlmostEqual(app.preferences['sfx_volume'],.5)

    def test_battle_and_card_details_have_no_equipment_controls(self):
        app=self.app;texts=[];buttons=[]
        original=app.button
        def button(label,*args,**kwargs):
            buttons.append(label);return original(label,*args,**kwargs)
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:texts.append(str(text))),patch.object(app,'button',side_effect=button):app.render()
        self.assertFalse(any('道具' in text for text in texts+buttons))
        card=app.game.players[0].hand[0];app.select(card.uid)
        self.assertEqual(app.selected_details()[0]['id'],card.definition)
        app.select(card.uid);self.assertIsNone(app.selected_details())

    def test_setting_card_descriptions_wrap_fully_without_overlapping_controls(self):
        app=self.app;app.scene='settings'
        key=next(iter(app.catalog));app.catalog[key]['description']='很長的卡牌效果說明。'*30
        rows=app.settings_card_rows();row=next(row for row in rows if row[0]==key)
        self.assertEqual(''.join(row[2]),app.catalog[key]['description'])
        self.assertGreater(row[3],44)
        self.assertTrue(all(app.assets.font(15).size(line)[0]<=680 for line in row[2]))
        app.scroll_settings(485);app.render()
        self.assertTrue(any(rect.left==1155 for rect,fn in app.buttons))

    def test_unsaved_settings_are_discarded_on_exit_and_reopen(self):
        from copy import deepcopy
        app=self.app;app.set_scene('menu')
        config=deepcopy(app.config);copies={k:c['copies'] for k,c in app.catalog.items()}
        volume=app.preferences['sfx_volume']
        app.set_scene('settings');app.adjust('period',3);app.adjust_copies('ripple',1);app.set_sfx_volume(.23)
        app.scroll_settings(200)
        app.set_scene('menu')
        self.assertEqual(app.config,config)
        self.assertEqual({k:c['copies'] for k,c in app.catalog.items()},copies)
        self.assertEqual(app.preferences['sfx_volume'],volume)
        app.set_scene('settings')
        self.assertEqual(app.config,config);self.assertEqual(app.settings_scroll,0)

    def test_save_commits_current_settings_but_later_unsaved_edits_are_reverted(self):
        import tempfile,json
        app=self.app;app.set_scene('menu')
        with tempfile.TemporaryDirectory() as folder:
            app.root=Path(folder);app.set_scene('settings')
            app.adjust('period',2);app.adjust_copies('ripple',1);app.set_sfx_volume(.31)
            saved_period=app.config['period'];saved_count=app.catalog['ripple']['copies']
            app.save_settings()
            app.adjust('period',4);app.adjust_copies('ripple',2);app.set_sfx_volume(.91)
            app.handle(pygame.event.Event(pygame.KEYDOWN,key=pygame.K_ESCAPE))
            app.set_scene('settings')
            self.assertEqual(app.config['period'],saved_period)
            self.assertEqual(app.catalog['ripple']['copies'],saved_count)
            self.assertEqual(app.preferences['sfx_volume'],.31)
            self.assertEqual(json.loads((app.root/'saves/settings.json').read_text(encoding='utf-8'))['config']['period'],saved_period)

    def test_failed_save_does_not_commit_settings_draft(self):
        app=self.app;app.set_scene('menu');before=app.config['period']
        app.set_scene('settings');app.adjust('period',1)
        with patch('pathlib.Path.write_text',side_effect=OSError('test failure')):app.save_settings()
        self.assertIn('儲存失敗',app.message)
        app.set_scene('menu');self.assertEqual(app.config['period'],before)

if __name__=='__main__': unittest.main()
