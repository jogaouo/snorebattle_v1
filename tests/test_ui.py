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
    from snorebattle.core import Game,Tool
except ModuleNotFoundError:
    pygame=None

@unittest.skipIf(pygame is None,'未安裝 Pygame，略過圖像測試')
class UITests(unittest.TestCase):
    def setUp(self):
        with patch('pygame.display.get_desktop_sizes',return_value=[(1920,1080)]):
            self.app=App(ROOT)
        self.app.catalog['tool']['copies']=2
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
        self.assertEqual(app.scene,'battle')
        self.assertEqual(app.game.phase,'action')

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

    def test_wave_glide_follows_path_after_card(self):
        app=self.app
        g=app.game
        with patch.object(app.assets,'sound') as sound, patch.object(app.assets,'play_glide') as play_glide:
            app.command('to_cards')
            app.select(g.players[0].hand[0].uid)
            start_x=g.x
            app.command('play')
            sound.assert_called_once_with('card')
            heights,duration=play_glide.call_args.args
            self.assertAlmostEqual(duration,app.camera_duration/1000)
            # 取樣的是鏡頭沿途經過的實際波形，頭尾就是兩個落點
            self.assertAlmostEqual(heights[0],g.wave.value(start_x))
            self.assertAlmostEqual(heights[-1],g.y)
            play_glide.reset_mock()
            g.events.append({'type':'card_discarded'})
            g.events.append({'type':'landed','y':80})
            app.events()
            play_glide.assert_not_called()  # 換牌、略過後的落點不播

    def test_beeps_show_overall_trend(self):
        from snorebattle import glide
        do,re_,mi,sol,la,hi=glide.SCALE
        up=[float(i) for i in range(50)]
        self.assertEqual(glide.trend_notes(up),[do,re_,mi,sol,la,hi])
        self.assertEqual(glide.trend_notes(up[::-1]),[hi,la,sol,mi,re_,do])
        # 只往上一點點再大往下＝往下；往下一點點再大往上＝往上
        self.assertEqual(glide.trend_notes(list(range(8))+[7-i for i in range(60)]),[hi,la,sol,mi,re_,do])
        self.assertEqual(glide.trend_notes(glide.demo_path('dip_up')),[do,re_,mi,sol,la,hi])
        # 兩段都夠大：依比例分配，上 2 下 3／上 4 下 1
        self.assertEqual(glide.trend_notes(list(range(25))+[24-i for i in range(50)]),[re_,mi,sol,mi,re_,do])
        self.assertEqual(glide.trend_notes(list(range(60))+[59-i for i in range(25)]),[do,re_,mi,sol,la,sol])
        # 音高不隨波形高度變高：振幅放大 10 倍結果一樣
        self.assertEqual(glide.trend_notes([10*h for h in up]),glide.trend_notes(up))
        self.assertEqual(glide.trend_notes([3.0]*10),[])
        self.assertEqual(glide.synthesize([3.0]*10),b'')
        pcm=glide.synthesize(up,None,16000,1)
        self.assertEqual(len(pcm)//2,int(glide.BEEP_INTERVAL*5*16000)+int(glide.BEEP_LENGTH*16000))

    def test_score_sound_plays_only_when_points_are_gained(self):
        app=self.app
        self.assertIn('score',app.assets.sounds)
        g=app.game
        with patch.object(app.assets,'sound') as sound:
            g.events.append({'type':'snore_scored','points':10})
            app.events()
            sound.assert_called_once_with('score')
            sound.reset_mock()
            g.events.append({'type':'snore_turn_scored','points':1})
            app.events()
            sound.assert_not_called()  # 每回合自動得分保持安靜。
            g.events.append({'type':'slapped','points':3,'y':20,'remaining':2})
            app.events()
            self.assertEqual([c.args[0] for c in sound.call_args_list],['slap','score'])
            sound.reset_mock()
            g.events.append({'type':'snore_scored','points':0})
            g.events.append({'type':'card_played'})
            app.events()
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

    def test_settings_tabs_volume_limits_and_mute(self):
        from unittest.mock import Mock
        app=self.app
        app.scene='settings'
        app.settings_tab='audio';app.render()
        app.handle(pygame.event.Event(pygame.MOUSEWHEEL,y=-1,x=0))
        self.assertEqual(app.deck_offset,0)
        app.set_settings_tab('cards');app.render()
        app.handle(pygame.event.Event(pygame.MOUSEWHEEL,y=-1,x=0))
        self.assertEqual(app.deck_offset,1)
        app.set_settings_tab('rules');app.render()
        fake_sound=Mock();app.assets.sounds['card']=fake_sound
        app.set_sfx_volume(-1)
        app.assets.sound('card')
        fake_sound.set_volume.assert_called_with(0)
        fake_sound.play.assert_not_called()
        app.set_sfx_volume(2)
        self.assertEqual(app.preferences['sfx_volume'],1)
        app.assets.sound('card')
        fake_sound.play.assert_called_once()

    def test_background_music_loops_across_scenes_and_volume_persists(self):
        import json,shutil,tempfile
        from unittest.mock import Mock
        from snorebattle.assets import Assets
        self.assertTrue((ROOT/'assets/audio/music.mp3').exists())
        music=Mock()
        with patch('pygame.mixer.get_init',return_value=(44100,-16,2)),patch('pygame.mixer.music',music),\
             patch('pygame.mixer.Sound'),patch('threading.Thread') as thread:
            assets=Assets(ROOT)
        # 有變速版本時由背景串流播放（原速版本先開始），不用 mixer.music
        self.assertEqual(assets.music.source,ROOT/'assets/audio/music.mp3')
        thread.return_value.start.assert_called_once()
        music.play.assert_not_called()
        app=self.app
        engine=app.assets.music
        with patch('pygame.mixer.music',music),patch('pygame.mixer.get_init',return_value=(44100,-16,2)),\
             patch.object(engine,'stop') as stop:
            for scene in ('menu','settings','battle','menu'):
                app.set_scene(scene);app.render()
            self.assertIs(app.assets.music,engine)   # 換畫面不會重建或停止音樂
            stop.assert_not_called()
            engine.streaming=False
            app.set_settings_tab('audio');app.set_scene('settings');app.render()
            app.set_music_volume(2)
            self.assertEqual(app.preferences['music_volume'],1)
            app.set_music_volume(.2)
            music.set_volume.assert_called_with(.2)
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            shutil.copytree(ROOT/'data',root/'data')
            app.root=root
            app.save_settings()
            self.assertEqual(json.loads((root/'saves/preferences.json').read_text())['music_volume'],.2)
            reloaded=App(root)
            self.assertEqual(reloaded.preferences['music_volume'],.2)

    def test_every_battle_button_plays_click(self):
        app=self.app
        labels={}
        original=App.button
        def recording(self_,label,rect,fn,*args,**kwargs):
            original(self_,label,rect,fn,*args,**kwargs);labels[tuple(pygame.Rect(rect))]=label
        heard=set()
        with patch.object(App,'button',recording):
            for _ in range(12):
                labels.clear();app.render()
                targets=[r for r,_ in app.buttons if tuple(r) in labels and labels[tuple(r)] not in ('主選單','紀錄 F3')]
                if not targets: break
                rect=targets[-1]
                with patch.object(app.assets,'sound') as sound:
                    app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=self.screen_pos(rect.center)))
                sound.assert_any_call('click')
                heard.add(labels[tuple(rect)])
        self.assertGreaterEqual(len(heard),2)
        self.assertGreaterEqual(pygame.mixer.get_num_channels(),16)

    def test_every_button_plays_click_sound_and_follows_sfx_volume(self):
        from unittest.mock import Mock
        self.assertTrue((ROOT/'assets/audio/click.wav').exists())
        app=self.app
        app.set_scene('menu');app.render()
        self.assertTrue(app.buttons)
        for scene in ('menu','settings','achievements','battle'):
            app.set_scene(scene);app.render()
            rect,fn=app.buttons[0]
            with patch.object(app.assets,'sound') as sound,patch.object(app,'set_scene'),patch.object(app,'start_game'):
                app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=self.screen_pos(rect.center)))
            sound.assert_any_call('click')
        fake=Mock();app.assets.sounds['click']=fake
        app.set_sfx_volume(.4);fake.set_volume.assert_called_with(.2)   # 按鈕聲是音效音量的一半
        app.press(lambda:None);fake.play.assert_called_once()
        app.set_sfx_volume(0);app.press(lambda:None);fake.play.assert_called_once()

    def screen_pos(self,point):
        v=self.app.viewport
        from snorebattle.app import WIDTH,HEIGHT
        return (v.x+point[0]*v.width/WIDTH,v.y+point[1]*v.height/HEIGHT)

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


    def equip_tool(self):
        g=self.app.game
        for zone in [g.draw_pile,g.discard]+[p.hand for p in g.players]:
            card=next((c for c in zone if c.definition=='tool'),None)
            if card:
                zone.remove(card)
                g.players[0].tool=Tool(card,0,2)
                return
        self.fail('缺少道具測試牌')

    def test_equipped_tool_inspection_does_not_activate(self):
        app=self.app; g=app.game
        self.equip_tool()
        before=(g.revision,len(g.events),g.y,g.players[0].tool.remaining)
        app.render()
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(400,790)))
        self.assertTrue(app.inspect_tool)
        self.assertIsNone(app.selected)
        self.assertEqual(app.selected_details()[0]['id'],'tool')
        self.assertEqual((g.revision,len(g.events),g.y,g.players[0].tool.remaining),before)
        app.render()
        # 裝備欄可再次點擊取消或重新查看。
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(400,790)))
        self.assertFalse(app.inspect_tool)
        app.render()
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(400,790)))
        self.assertTrue(app.inspect_tool)
        app.command('use_tool')
        self.assertTrue(app.inspect_tool)
        self.assertIn('剩餘 1 次',app.selected_details()[1])
        self.assertIn('本回合已使用',app.selected_details()[1])
        app.command('discard_tool')
        self.assertIsNone(app.selected_details())

    def test_hand_details_and_tool_selection_are_exclusive(self):
        app=self.app; g=app.game
        self.equip_tool()
        card=next(c for c in g.draw_pile+g.players[0].hand if c.definition=='ripple')
        if card in g.draw_pile:
            g.draw_pile.remove(card); g.players[0].hand.append(card)
        app.select(card.uid)
        self.assertEqual(app.selected_details()[0]['id'],'ripple')
        self.assertIsNotNone(app.selected_wave_preview())
        app.select_tool()
        self.assertIsNone(app.selected)
        self.assertIsNone(app.selected_wave_preview())
        app.select(card.uid)
        self.assertFalse(app.inspect_tool)
        self.assertEqual(app.selected_details()[0]['description'],g.catalog['ripple']['description'])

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


    def test_slap_base_setting_steps_by_point01_and_shows_threshold_score(self):
        app=self.app; app.scene='settings'; app.settings_tab='rules'
        app.config['slap_base']=1.05; app.config['amplitude']=50
        texts=[]
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:texts.append(str(text))):
            app.render()
        self.assertIn('正閾值 +50：巴掌 12 分',texts)
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(1090,400)))
        self.assertEqual(app.config['slap_base'],1.06)
        app.config['slap_base']=1.1; texts.clear()
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:texts.append(str(text))):
            app.render()
        self.assertIn('正閾值 +50：巴掌 118 分',texts)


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

if __name__=='__main__': unittest.main()


