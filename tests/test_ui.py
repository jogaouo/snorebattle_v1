"""可選 Pygame 無視窗測試：沒有圖像依賴時跳過。"""
import os
import sys
import tempfile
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
    from snorebattle.app import App,CYAN,GOLD,PREVIEW,TEXT,HEIGHT,MENU_BG_TOP,MENU_BG_BOTTOM,initial_window_size
    from snorebattle.card_visuals import (
        CARD_VISUAL_RENDERERS,
        compute_card_visual_layout,
        has_card_visual,
        render_card_visual,
    )
    from snorebattle.core import Game,Card
except ModuleNotFoundError:
    pygame=None

@unittest.skipIf(pygame is None,'未安裝 Pygame，略過圖像測試')
class UITests(unittest.TestCase):
    def setUp(self):
        with patch('pygame.display.get_desktop_sizes',return_value=[(1920,1080)]):
            self.app=App(ROOT)
        self.app.catalog['ripple']['copies']=3
        self.app.game=Game(self.app.config,self.app.catalog,seed=17)
        self.app.scene='battle'
        self.app.seen_events=len(self.app.game.events)

    def tearDown(self):
        pygame.quit()

    def test_card_name_is_centered_without_a_registered_icon(self):
        app=self.app
        game=app.game
        game.players[0].hand=[Card(game.card_count+1,'amplitude')]
        app.selected=None
        app.canvas.fill((0,0,0))
        with patch.dict(CARD_VISUAL_RENDERERS,clear=True):
            app.draw_hand()

        rect=pygame.Rect(339,576,120,185)
        text_pixels=[
            (x,y) for x in range(rect.left,rect.right)
            for y in range(rect.top,rect.bottom)
            if tuple(app.canvas.get_at((x,y)))[:3]==TEXT
        ]
        self.assertTrue(text_pixels)
        bounds=pygame.Rect(
            min(x for x,y in text_pixels),min(y for x,y in text_pixels),
            max(x for x,y in text_pixels)-min(x for x,y in text_pixels)+1,
            max(y for x,y in text_pixels)-min(y for x,y in text_pixels)+1)
        self.assertLessEqual(abs(bounds.centerx-rect.centerx),3)
        self.assertLessEqual(abs(bounds.centery-rect.centery),1)

    def test_volume_card_bars_hold_at_rest_and_cycle_on_hover(self):
        rect=pygame.Rect(0,0,96,116)

        def lit_bars(card_id,elapsed=None):
            icon=pygame.Surface(rect.size,pygame.SRCALPHA)
            render_card_visual(icon,card_id,rect,hover_elapsed=elapsed)
            return sum(icon.get_at((47+11*index,58)).a>180 for index in range(4))

        for card_id,idle,expected in (
            ('swell',4,[0,1,2,3,4,4,0]),
            ('quiet',1,[4,3,2,1,0,0,4]),
        ):
            with self.subTest(card=card_id):
                self.assertEqual(lit_bars(card_id),idle)
                self.assertEqual(
                    [lit_bars(card_id,time) for time in (0,.15,.29,.43,.57,1.04,1.06)],
                    expected)

    def test_card_visual_layout_and_ripple_renderer(self):
        app=self.app
        card_rect=pygame.Rect(339,576,120,185)
        title=app.assets.font(22).render('夢中漣漪',True,TEXT)
        title_rect,icon_rect=compute_card_visual_layout(
            card_rect,title.get_size())
        self.assertEqual(title_rect.center,
                         (card_rect.centerx,card_rect.top+int(card_rect.height*.18)))
        self.assertGreaterEqual(title_rect.top,card_rect.top+10)
        self.assertGreaterEqual(icon_rect.top,title_rect.bottom+8)
        self.assertEqual(icon_rect.left,
                         card_rect.left+max(10,int(card_rect.width*.1)))
        self.assertEqual(icon_rect.right,
                         card_rect.right-max(10,int(card_rect.width*.1)))
        self.assertEqual(
            icon_rect.bottom,
            card_rect.bottom-max(12,int(card_rect.height*.08)))
        self.assertGreaterEqual(
            icon_rect.top,card_rect.top+int(card_rect.height*.29))
        self.assertTrue(has_card_visual('ripple'))
        self.assertFalse(has_card_visual('unregistered'))

        icon=pygame.Surface(icon_rect.size,pygame.SRCALPHA)
        local_icon=pygame.Rect((0,0),icon_rect.size)

        def render_at(ticks,hover_elapsed=0,card_id='ripple'):
            icon.fill((0,0,0,0))
            with patch('pygame.time.get_ticks',return_value=ticks):
                render_card_visual(icon,card_id,local_icon,hover_elapsed=hover_elapsed)
            return icon.copy()

        first=render_at(0)
        second=render_at(250)
        self.assertNotEqual(
            pygame.image.tobytes(first,'RGBA'),
            pygame.image.tobytes(second,'RGBA'))
        for x in (0,icon_rect.width-1):
            self.assertLess(
                max(first.get_at((x,y)).a for y in range(icon_rect.height)),10)

        center_y=icon_rect.height/2
        wave_range=range(
            int(center_y-icon_rect.height*.17-5),
            int(center_y+icon_rect.height*.17+6))

        def trough_x(frame):
            pixels=[
                (x,y) for x in range(40,81) for y in wave_range
                if frame.get_at((x,y)).a>=170
            ]
            self.assertTrue(pixels)
            trough_y=max(y for _,y in pixels)
            return sum(x for x,y in pixels if y>=trough_y-1)/sum(
                1 for _,y in pixels if y>=trough_y-1)

        self.assertEqual(trough_x(first),trough_x(second))
        self.assertGreater(trough_x(first),trough_x(render_at(250,.25))+5)
        reverse=render_at(0,card_id='ripple_reverse')
        first_lobe_x=round(icon_rect.width*.325)
        def brightest_y(frame):
            return max(wave_range,key=lambda y:frame.get_at((first_lobe_x,y)).a)
        self.assertLess(brightest_y(first),center_y)
        self.assertGreater(brightest_y(reverse),center_y)

        dim=render_at(1309)
        bright=render_at(436)
        plus_center=(icon_rect.width//2,round(center_y))
        self.assertGreater(
            bright.get_at(plus_center).a,dim.get_at(plus_center).a+100)
        for dx,dy in [(-6.5,0),(6.5,0),(0,-6.5),(0,6.5)]:
            x=round(plus_center[0]+dx)
            y=round(plus_center[1]+dy)
            self.assertGreater(
                max(bright.get_at((px,py)).a
                    for px in range(x-1,x+2) for py in range(y-1,y+2)),180)

    def test_card_visual_renderer_clips_to_icon_rect(self):
        target=pygame.Surface((40,40),pygame.SRCALPHA)
        target.fill((8,12,16,255))
        icon_rect=pygame.Rect(10,11,12,13)
        before=target.copy()

        def draw_overflow(canvas,t,theme_color):
            pygame.draw.rect(
                canvas,(220,40,40,255),
                (-10,-10,canvas.get_width()+20,canvas.get_height()+20))

        with patch.dict(CARD_VISUAL_RENDERERS,{'overflow_probe':draw_overflow}):
            render_card_visual(target,'overflow_probe',icon_rect)

        self.assertNotEqual(target.get_at(icon_rect.center),before.get_at(icon_rect.center))
        for x in range(target.get_width()):
            for y in range(target.get_height()):
                if not icon_rect.collidepoint(x,y):
                    self.assertEqual(target.get_at((x,y)),before.get_at((x,y)))

    def test_debug_icon_bounds_draws_a_dashed_safe_frame(self):
        target=pygame.Surface((40,40),pygame.SRCALPHA)
        icon_rect=pygame.Rect(10,11,12,13)
        with patch.dict(CARD_VISUAL_RENDERERS,{'empty_probe':lambda *_:None}), \
             patch('snorebattle.card_visuals.DEBUG_ICON_BOUNDS',True):
            render_card_visual(target,'empty_probe',icon_rect)
        self.assertGreater(target.get_at(icon_rect.topleft).a,0)
        self.assertEqual(target.get_at((icon_rect.left+4,icon_rect.top)).a,0)

    def test_ripple_card_wave_is_revealed_only_in_blackout_spotlight(self):
        app=self.app
        game=app.game
        game.players[0].hand=[Card(game.card_count+1,'ripple')]
        app.selected=None
        rect=pygame.Rect(339,576,120,185)
        title=app.assets.font(22).render('夢中漣漪',True,TEXT)
        _,icon_rect=compute_card_visual_layout(rect,title.get_size())
        icon=pygame.Surface(icon_rect.size,pygame.SRCALPHA)
        local_icon=pygame.Rect((0,0),icon_rect.size)
        with patch('pygame.time.get_ticks',return_value=0):
            render_card_visual(icon,'ripple',local_icon)
            center_y=icon_rect.height/2
            amplitude=min(icon_rect.height*.17,icon_rect.width*.22)
            wave_y_range=range(int(center_y-amplitude-5),
                               int(center_y+amplitude+6))
            candidates=[
                (x,y,icon.get_at((x,y)).a)
                for x in range(20,34) for y in wave_y_range
            ]
            x,y,_=max(candidates,key=lambda point:point[2])
            wave_spotlight=(icon_rect.left+x,icon_rect.top+y)
            plus_spotlight=(icon_rect.centerx,
                            round(icon_rect.top+icon_rect.height*.5))
            with patch.object(app,'mouse',return_value=(0,0)):
                app.render()
            app.game.apply_effect(dict(kind='blackout',duration=6,target='self'))
            with patch.object(app,'mouse',return_value=(0,0)):
                app.render()
            dark_wave=sum(app.canvas.get_at(wave_spotlight)[:3])
            dark_plus=sum(app.canvas.get_at(plus_spotlight)[:3])
            with patch.object(app,'mouse',return_value=plus_spotlight):
                app.render()
            lit_wave=sum(app.canvas.get_at(wave_spotlight)[:3])
            lit_plus=sum(app.canvas.get_at(plus_spotlight)[:3])
        self.assertGreater(lit_wave,dark_wave+50)
        self.assertGreater(lit_plus,dark_plus+50)

    def test_small_desktop_fits_window_and_preserves_click_mapping(self):
        self.assertEqual(initial_window_size((1920,1080)),(1280,840))
        for desktop in [(1366,768),(1280,720),(890,600)]:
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
        click=(round(v.x+640*v.width/1280),round(v.y+380*v.height/840))
        with patch('snorebattle.app.Game',side_effect=lambda config,catalog,save_dir:Game(config,catalog,seed=17)):
            app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=click))
        self.assertEqual(app.scene,'singleplayer')
        self.assertIsNone(app.game)

    def test_main_menu_uses_deep_wave_palette(self):
        app=self.app
        app.scene='menu'
        app.preferences['tutorial_completed']=[]
        with patch.object(app,'mouse',return_value=(-1,-1)):
            app.render()
        self.assertEqual(tuple(app.canvas.get_at((640,0)))[:3],MENU_BG_TOP)
        self.assertEqual(tuple(app.canvas.get_at((640,HEIGHT-1)))[:3],MENU_BG_BOTTOM)
        self.assertEqual(tuple(app.canvas.get_at((463,420)))[:3],(15,23,42))
        self.assertEqual(tuple(app.canvas.get_at((510,380)))[:3],(39,194,170))
        self.assertEqual(tuple(app.canvas.get_at((510,460)))[:3],(39,194,170))
        self.assertEqual(tuple(app.canvas.get_at((510,538)))[:3],(39,194,170))
        self.assertEqual([fn for _,fn in app.buttons[:3]],
                         [app.request_start_game,app.request_online,app.start_tutorial])
        app.preferences['tutorial_completed']=list(app.tutorial_lesson_ids)
        with patch.object(app,'mouse',return_value=(-1,-1)):
            app.render()
        self.assertEqual(tuple(app.canvas.get_at((510,460)))[:3],(39,194,170))
        self.assertEqual(tuple(app.canvas.get_at((510,538)))[:3],(53,62,82))
        app.scene='settings'
        app.render()
        self.assertEqual(tuple(app.canvas.get_at((640,0)))[:3],MENU_BG_TOP)
        self.assertEqual(tuple(app.canvas.get_at((640,HEIGHT-1)))[:3],MENU_BG_BOTTOM)

    def test_shared_night_background_precedes_each_scene(self):
        from unittest.mock import Mock
        app=self.app
        routes=[
            ('menu',app,'menu'),
            ('settings',app,'settings'),
            ('setup',app,'settings'),
            ('achievements',app,'achievements'),
            ('singleplayer',app,'singleplayer'),
            ('battle',app,'battle'),
            ('tutorial',app,'tutorial_intro'),
            ('lab',app.lab_menu,'draw'),
        ]
        for scene,owner,method in routes:
            order=[]
            foreground=patch.object(owner,method,
                                    side_effect=lambda:order.append('foreground'))
            with patch.object(app,'draw_shared_night_background',
                              side_effect=lambda:order.append('background')),foreground:
                app.scene=scene
                app.render()
            self.assertEqual(order,['background','foreground'],scene)

        order=[]
        online=Mock()
        online.draw.side_effect=lambda:order.append('foreground')
        with patch.object(app,'online',online), \
             patch.object(app,'draw_shared_night_background',
                          side_effect=lambda:order.append('background')):
            app.scene='online'
            app.render()
        self.assertEqual(order,['background','foreground'])

    def test_battle_dawn_background_and_stars_follow_game_progress(self):
        app=self.app
        duration=app.game.stat('duration')

        def capture_background(progress):
            app.scene='battle'
            app.game.x=duration*progress
            with patch('pygame.time.get_ticks',return_value=1200), \
                 patch('pygame.draw.circle',wraps=pygame.draw.circle) as circles:
                app.draw_shared_night_background()
            star_alphas=[call.args[1][3] for call in circles.call_args_list]
            return (tuple(app.canvas.get_at((640,0)))[:3],
                    tuple(app.canvas.get_at((640,HEIGHT-1)))[:3],star_alphas)

        night_top,night_bottom,night_stars=capture_background(0)
        _,_,mid_stars=capture_background(.5)
        dawn_top,dawn_bottom,dawn_stars=capture_background(1)
        self.assertEqual(night_top,MENU_BG_TOP)
        self.assertEqual(night_bottom,MENU_BG_BOTTOM)
        self.assertEqual(dawn_top,(59,49,84))
        self.assertEqual(dawn_bottom,(110,59,40))
        self.assertEqual(tuple(app.canvas.get_at((640,round((HEIGHT-1)*.58)))[:3]),
                         (200,109,59))
        self.assertEqual(mid_stars,[round(alpha*.25) for alpha in night_stars])
        self.assertEqual(dawn_stars,[0 for _ in night_stars])

        app.game.x=duration
        app.scene='battle'
        with patch('pygame.draw.circle'):
            app.draw_shared_night_background()
        moon_region=tuple(app.canvas.get_at((1028,162)))[:3]
        moon_free_region=tuple(app.canvas.get_at((640,162)))[:3]
        self.assertEqual(moon_region,moon_free_region)
        app.scene='menu'
        with patch('pygame.draw.circle'):
            app.draw_shared_night_background()
        self.assertEqual(tuple(app.canvas.get_at((640,0)))[:3],MENU_BG_TOP)

    def test_main_menu_uses_cached_polygon_glyphs_without_font_rendering(self):
        app=self.app
        self.assertIsNotNone(app.menu_moon_image)
        self.assertEqual(app.menu_moon_image.get_size(),(105,105))
        self.assertEqual(app.menu_moon_image.get_at((62,43)).a,0)
        self.assertNotIn('title_logo',app.assets.images)
        self.assertEqual(set(app.menu_title_glyphs),set('SNOREBATL'))
        self.assertEqual(app.menu_title_glyphs['O'].get_size(),(54,124))
        self.assertEqual(app.menu_title_glyphs['O'].get_at((27,62)).a,0)
        self.assertEqual(app.menu_title_glyphs['R'].get_at((27,40)).a,0)
        self.assertEqual(app.menu_title_glyphs['B'].get_at((27,40)).a,0)
        self.assertEqual(app.menu_title_glyphs['B'].get_at((27,84)).a,0)
        self.assertEqual(app.menu_title_glyphs['A'].get_at((27,45)).a,0)
        angles=[entry['angle'] for entry in app.menu_title_layout]
        self.assertTrue(all(-1<=angle<=1 for angle in angles))
        self.assertTrue(all(angles[i]*angles[i+1]<0 for i in range(len(angles)-1)))
        self.assertLessEqual(abs(max(entry['x']+54 for entry in app.menu_title_layout)
                                 -min(entry['x'] for entry in app.menu_title_layout)-640),1)
        self.assertEqual(app.menu_title_layout[5]['x']
                         -(app.menu_title_layout[4]['x']+54),36)
        self.assertTrue(all(-1<=entry['y_offset']<=1 for entry in app.menu_title_layout))
        with patch.object(app.assets,'font',side_effect=AssertionError('title used a font')):
            app.draw_menu_title()
        app.scene='menu'
        app.menu_z_spawn_at=10**9
        with patch.object(app,'mouse',return_value=(-1,-1)):
            app.render()
        self.assertEqual(len(app.buttons),7)
        self.assertEqual([rect.y for rect,_ in app.buttons],[354,432,510,588,666,26,26])
        self.assertTrue(all(rect.x==488 and rect.width==304 and rect.height==56
                            for rect,_ in app.buttons[:5]))

    def test_moon_asset_is_generated_and_black_background_is_removed(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'assets'/'images'/'moon.png'
            generated=App.create_menu_moon_asset(path)
            self.assertEqual(generated.get_size(),(160,160))
            self.assertEqual(generated.get_at((95,65)).a,0)
            self.assertEqual(generated.get_at((28,80)).a,255)

            black=pygame.Surface((4,4),pygame.SRCALPHA)
            black.fill((0,0,0,255))
            black.set_at((1,1),(64,128,192,255))
            pygame.image.save(black,str(path))
            cleaned=App.load_menu_moon_asset(path)
            self.assertEqual(cleaned.get_at((0,0)).a,0)
            self.assertEqual(cleaned.get_at((1,1)),pygame.Color(64,128,192,192))

    def test_menu_z_particles_spawn_and_expire(self):
        app=self.app
        app.menu_z_particles=[]
        app.menu_title_wave_times=[]
        app.menu_z_spawn_at=1000
        with patch('pygame.time.get_ticks',return_value=1000):
            app.draw_menu_z_particles()
        self.assertEqual(len(app.menu_z_particles),1)
        self.assertEqual(app.menu_title_wave_times,[1000])
        self.assertGreaterEqual(app.menu_z_spawn_at,1600)
        self.assertLessEqual(app.menu_z_spawn_at,1800)
        particle=app.menu_z_particles[0]
        start_x,start_y=particle['start']
        self.assertTrue(.78*1280<=start_x<=.92*1280)
        self.assertTrue(.72*840<=start_y<=.88*840)
        target_x,target_y=particle['target']
        if target_x<.5*1280:
            self.assertTrue(.05*1280<=target_x<=.32*1280)
            self.assertTrue(.08*840<=target_y<=.65*840)
        else:
            self.assertTrue(.62*1280<=target_x<=.95*1280)
            self.assertTrue(.05*840<=target_y<=.38*840)

        app.menu_z_spawn_at=100000
        expiry=int(particle['born']+particle['duration'])+1
        with patch('pygame.time.get_ticks',return_value=expiry):
            app.draw_menu_z_particles()
        self.assertEqual(app.menu_z_particles,[])

    def test_menu_z_shape_is_drawn_without_a_font(self):
        with patch.object(self.app.assets,'font',side_effect=AssertionError('font rendering used')):
            shape=self.app.draw_menu_z_polygon(120,12)
        self.assertTrue(shape.get_flags() & pygame.SRCALPHA)
        self.assertGreater(pygame.mask.from_surface(shape).count(),0)
        self.assertEqual(shape.get_at((0,0)).a,0)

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
            app.command('play')
            sound.assert_called_once_with('card')

    def test_snore_score_animation_reveals_bonuses_before_updating_scoreboard(self):
        app=self.app
        game=app.game
        game.y=game.config['amplitude']
        for _ in range(3):
            game.apply_effect(dict(kind='score_bonus',target='self',amount=5))
        before=game.players[0].score
        with patch('pygame.time.get_ticks',return_value=1000):
            app.command('score')
            self.assertEqual(app.displayed_snore_score(),before)
            app.render()
        self.assertEqual(game.players[0].score,before+25)
        animation=app.snore_score_animations[0]
        self.assertEqual(animation['parts'],[10,5,5,5])
        now=int(animation['end'])+1
        with patch('pygame.time.get_ticks',return_value=now):
            self.assertEqual(app.displayed_snore_score(),before+25)
            app.camera_from=0
            app.camera_target=1.5
            app.camera_started=now
            app.camera_duration=650
            game.emit('snore_turn_scored',points=1)
            app.events()
        self.assertEqual(app.snore_score_animations[0]['parts'],[1])
        self.assertEqual(app.snore_score_animations[0]['start'],now+650)

    def test_score_sound_plays_only_when_points_are_gained(self):
        app=self.app
        self.assertIn('score',app.assets.sounds)
        g=app.game
        with patch.object(app.assets,'sound') as sound:
            g.events.append({'type':'snore_scored','points':10})
            app.events()
            sound.assert_called_once_with('snore')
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

    def test_eligible_snorer_must_confirm_before_skipping_action(self):
        app=self.app
        app.game.y=app.game.config['amplitude']
        app.render()
        next(callback for rect,callback in app.buttons if rect.collidepoint(1100,495))()
        self.assertEqual(app.game.phase,'action')
        app.render()
        self.assertEqual(len(app.buttons),2)
        app.close_cards_confirmation()
        self.assertEqual(app.game.phase,'action')
        app.request_cards_phase()
        app.render()
        next(callback for rect,callback in app.buttons if rect.collidepoint(740,465))()
        self.assertEqual(app.game.phase,'cards')

    def test_tutorial_skips_cards_confirmation_and_uses_scripted_command(self):
        app=self.app
        app.game.y=app.game.config['amplitude']
        with patch.object(app,'tutorial') as tutorial:
            tutorial.allow_command.return_value=False
            app.request_cards_phase()
            self.assertIsNone(app.cards_confirmation)
            tutorial.allow_command.assert_called_once_with('to_cards',None)
            self.assertEqual(app.game.phase,'action')
            tutorial.allow_command.return_value=True
            app.request_cards_phase()
            self.assertIsNone(app.cards_confirmation)
            self.assertEqual(app.game.phase,'cards')

    def finish_match(self,scores,now=1000):
        app=self.app
        for player,score in zip(app.game.players,scores):player.score=score
        with patch('pygame.time.get_ticks',return_value=now):
            app.render()
            app.game.finish()
            app.events()
            app.render()
        return app.match_ending

    def click_at(self,pos,now):
        v=self.app.viewport
        screen=(v.x+pos[0]*v.width/self.app.canvas.get_width(),v.y+pos[1]*v.height/self.app.canvas.get_height())
        with patch('pygame.time.get_ticks',return_value=now):
            self.app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=screen))
            self.app.render()

    def test_ending_plays_for_every_result_without_drawing_battle(self):
        app=self.app
        for scores,slapper_won in (((34,12),False),((12,34),True),((20,20),None)):
            with self.subTest(scores=scores):
                app.game=Game(app.config,app.catalog,seed=17);app.message=''
                app.game.achievements.new.append('測試成就')
                ending=self.finish_match(scores)
                self.assertIs(ending.animation.won,slapper_won)
                with patch.object(app,'battle') as battle:
                    for elapsed in (3000,9000,16000,17499):
                        with patch('pygame.time.get_ticks',return_value=1000+elapsed):app.render()
                        self.assertEqual(app.buttons,[])
                    self.assertFalse(app.message)
                    with patch('pygame.time.get_ticks',return_value=1000+17500):app.render()
                    battle.assert_not_called()
                self.assertIn('測試成就',app.message)
                self.assertEqual([tuple(rect) for rect,_ in app.buttons],[(60,682,250,52),(970,682,250,52)])
                self.assertIs(app.match_ending,ending)

    def test_match_ending_ignores_input_until_it_has_played_through(self):
        app=self.app
        for scores in ((34,12),(12,34),(20,20)):
            with self.subTest(scores=scores):
                app.game=Game(app.config,app.catalog,seed=17)
                ending=self.finish_match(scores);game=app.game
                with patch.object(ending.animation,'draw',wraps=ending.animation.draw) as draw:
                    for elapsed in (300,700,3000,9000,16200,17499):
                        for pos in ((640,400),(185,708),(1095,708),(1120,498),(1185,46)):
                            self.click_at(pos,1000+elapsed)
                            self.assertEqual(draw.call_args.args[1],elapsed)
                            self.assertEqual(app.buttons,[])
                        with patch('pygame.time.get_ticks',return_value=1000+elapsed):
                            for key in (pygame.K_ESCAPE,pygame.K_F3,pygame.K_SPACE,pygame.K_RETURN):
                                app.handle(pygame.event.Event(pygame.KEYDOWN,key=key,mod=0))
                        self.assertEqual((app.scene,app.log_open,ending.started),('battle',False,1000))
                self.assertIs(app.game,game);self.assertIs(app.match_ending,ending)
                self.click_at((640,400),18500)
                self.assertEqual((app.scene,len(app.buttons)),('battle',2))
        self.click_at((185,708),18600)
        self.assertEqual(app.scene,'menu');self.assertIsNone(app.match_ending)

    def test_window_can_close_while_match_ending_plays(self):
        self.finish_match((34,12))
        with patch('pygame.time.get_ticks',return_value=3000):
            self.app.handle(pygame.event.Event(pygame.QUIT))
        self.assertFalse(self.app.running)

    def test_match_ending_restart_plays_again_from_the_beginning(self):
        app=self.app
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder)/'saves').mkdir()
            with patch.object(app,'root',Path(folder)):
                first=self.finish_match((34,12));old=app.game
                self.click_at((640,400),18500)
                self.click_at((1095,708),18600)
                self.assertIsNot(app.game,old);self.assertEqual(app.game.phase,'action')
                self.assertIsNone(app.match_ending)
                second=self.finish_match((12,34),now=50000)
                self.assertIsNot(second,first)
                self.assertEqual((second.started,app.buttons),(50000,[]))

    def test_tie_ending_passes_fifteen_random_cases(self):
        app=self.app;passed=set()
        for _ in range(4):
            app.game=Game(app.config,app.catalog,seed=17)
            ending=self.finish_match((20,20))
            for elapsed in (6000,11500,17500):
                with patch('pygame.time.get_ticks',return_value=1000+elapsed):app.render()
            exam=ending.animation.exam
            self.assertTrue(exam.tie)
            self.assertEqual(len(exam.passed),15)
            self.assertEqual((exam.judged(exam.TOTAL),sum(i<30 for i in exam.passed)),(30,15))
            self.assertEqual(len(app.buttons),2)
            passed.add(frozenset(exam.passed))
        self.assertGreater(len(passed),1)

    def test_initial_action_and_center_marker(self):
        self.app.game.y=0
        self.app.render()
        self.assertEqual(self.app.game.phase,'action')
        self.assertEqual(tuple(self.app.canvas.get_at((642,284)))[:3],GOLD)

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
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(340,650)))
        self.assertEqual(app.selected,card.uid)
        self.assertEqual(g.phase,'action')
        app.render()
        def preview_pixel_count():
            return sum(tuple(app.canvas.get_at((x,y)))[:3]==PREVIEW
                       for x in range(641,805) for y in range(168,400))
        self.assertGreater(preview_pixel_count(),20)
        cached=app.selected_wave_preview()
        self.assertIs(cached,app.selected_wave_preview())
        app.command('to_cards')
        app.render()
        self.assertGreater(preview_pixel_count(),20)
        self.assertEqual(g.phase,'cards')
        app.select(card.uid); app.render()
        self.assertIsNone(app.selected_wave_preview())
        self.assertEqual(preview_pixel_count(),0)

    def test_blackout_hides_both_wave_lines(self):
        app=self.app; g=app.game
        card=next((c for c in g.draw_pile+g.players[0].hand
                   if c.definition=='ripple'),None)
        if card is None:
            card=Card(g.card_count+1,'ripple')
            g.players[0].hand.append(card)
        if card in g.draw_pile:
            g.draw_pile.remove(card); g.players[0].hand.append(card)
        app.select(card.uid)
        g.apply_effect(dict(kind='blackout',duration=6,target='self'))
        draw_line=pygame.draw.line
        with patch('pygame.draw.line',wraps=draw_line) as line_calls:
            app.draw_graph()
        graph_lines=[call for call in line_calls.call_args_list
                     if call[0][0] is app.canvas]
        self.assertEqual(graph_lines,[])
        app.render()
        count=sum(tuple(app.canvas.get_at((x,y)))[:3]==PREVIEW
                  for x in range(641,805) for y in range(168,400))
        self.assertEqual(count,0)

    def test_blackout_card_duration_and_description_keep_five_seconds(self):
        card=self.app.catalog['blackout']
        self.assertEqual(card['effects'][0]['duration'],5)
        self.assertIn('5秒',card['description'].replace(' ',''))

    def test_blackout_covers_header_and_spotlight_cannot_reveal_wave(self):
        app=self.app
        app.render()
        baseline=app.canvas.copy()
        app.game.apply_effect(dict(kind='blackout',duration=6,target='self'))
        texts=[]
        original_text=app.text
        def capture_text(text,*args,**kwargs):
            texts.append(str(text))
            return original_text(text,*args,**kwargs)
        with patch.object(app,'mouse',return_value=(640,300)), \
             patch.object(app,'text',side_effect=capture_text):
            app.canvas=baseline.copy()
            app.draw_blackout_overlay()
        wave_dark=app.canvas.get_at((800,300))
        top_dark=app.canvas.get_at((50,30))
        self.assertLess(sum(wave_dark[:3]),sum(baseline.get_at((800,300))[:3]))
        self.assertLess(sum(top_dark[:3]),sum(baseline.get_at((50,30))[:3]))
        self.assertFalse(any(text.startswith('關燈中') for text in texts))
        self.assertFalse(any('剩餘' in text for text in texts))
        with patch.object(app,'mouse',return_value=(50,30)):
            app.canvas=baseline.copy()
            app.draw_blackout_overlay()
        top_lit=app.canvas.get_at((50,30))
        self.assertGreater(sum(top_lit[:3]),sum(top_dark[:3])+50)
        button_text,button_rect=next(
            (rendered,rect) for rendered,rect in app.button_texts
            if rect.top<75)
        text_rect=button_text.get_rect(center=button_rect.center)
        with patch.object(app,'mouse',return_value=(640,300)):
            app.canvas=baseline.copy()
            app.draw_blackout_overlay()
        dark_text=app.canvas.subsurface(text_rect)
        dark_text_sum=sum(sum(dark_text.get_at((x,y))[:3])
                          for x in range(dark_text.get_width())
                          for y in range(dark_text.get_height()))
        with patch.object(app,'mouse',return_value=button_rect.center):
            app.canvas=baseline.copy()
            app.draw_blackout_overlay()
        lit_text=app.canvas.subsurface(text_rect)
        lit_text_sum=sum(sum(lit_text.get_at((x,y))[:3])
                         for x in range(lit_text.get_width())
                         for y in range(lit_text.get_height()))
        self.assertGreater(lit_text_sum,dark_text_sum+100)

    def test_blackout_keeps_card_description_and_preserves_spotlight_mask(self):
        app=self.app
        card=app.game.players[0].hand[0]
        app.select(card.uid)
        app.render()
        card_center=app._hand_card_rects[card.uid].center
        app.game.apply_effect(dict(kind='blackout',duration=6,target='self'))
        description=app.game.catalog[card.definition]['description']
        original_text=app.text
        texts=[]
        def capture_text(text,*args,**kwargs):
            texts.append(str(text))
            return original_text(text,*args,**kwargs)
        with patch.object(app,'mouse',return_value=(640,300)), \
             patch.object(app,'text',side_effect=capture_text):
            app.render()
        for line in app.description_lines(description,bold=True)[:6]:self.assertIn(line,texts)
        self.assertNotIn('?',texts)
        title_rect=app._hand_card_rects[card.uid]
        title_area=pygame.Rect(
            title_rect.centerx-50,title_rect.centery-20,100,40)
        title_pixels=app.canvas.subsurface(title_area)
        hidden_title_pixels=sum(
            max(title_pixels.get_at((x,y))[:3])>80
            for x in range(title_pixels.get_width())
            for y in range(title_pixels.get_height()))
        self.assertEqual(hidden_title_pixels,0)
        texts.clear()
        with patch.object(app,'mouse',return_value=card_center), \
             patch.object(app,'text',side_effect=capture_text):
            app.render()
        for line in app.description_lines(description,bold=True)[:6]:self.assertIn(line,texts)
        self.assertNotIn('?',texts)
        self.assertTrue(any(text==app.game.catalog[card.definition]['name']
                            for text in texts))
        revealed_title=app.canvas.subsurface(title_area)
        self.assertGreater(
            sum(max(revealed_title.get_at((x,y))[:3])>80
                for x in range(revealed_title.get_width())
                for y in range(revealed_title.get_height())),0)

    def test_battle_graph_layout_and_moon_follow_live_duration(self):
        app=self.app
        inner=pygame.Rect(50,168,1180,232)
        self.assertEqual(app.battle_moon_image.get_size(),(68,68))
        with patch.object(app,'translucent_rect',wraps=app.translucent_rect) as layer:
            app.draw_graph()
        self.assertEqual([call.args for call in layer.call_args_list[:2]], [
            (pygame.Rect(37,128,1216,304),(8,10,23),150,14),
            (pygame.Rect(32,120,1216,304),(25,37,60),115,14),
        ])
        app.game.x=5
        with patch.object(app.game,'stat',return_value=10):
            self.assertEqual(app._battle_moon_position(inner),(640,113))
        with patch.object(app.game,'stat',return_value=20):
            self.assertEqual(app._battle_moon_position(inner),(924,179))
            app.game.x=30
            self.assertEqual(app._battle_moon_position(inner),(72,378))
            app.game.x=-1
            self.assertEqual(app._battle_moon_position(inner),(1208,378))
        with patch.object(app.game,'stat',return_value=0):
            self.assertEqual(app._battle_moon_position(inner),(1208,378))
            app.game.x=1
            self.assertEqual(app._battle_moon_position(inner),(1208,378))

    def test_unknown_cloud_caches_angular_layers_in_tutorial(self):
        app=self.app
        unknown=pygame.Rect(800,168,430,232)
        with patch.object(app,'_make_angular_cloud',wraps=app._make_angular_cloud) as make, \
             patch.object(app,'text') as text:
            app.draw_unknown_cloud(unknown)
            cached=app._angular_cloud_cache
            with patch.object(app,'tutorial',object()):
                app.draw_unknown_cloud(unknown.move(10,10))
        self.assertEqual(make.call_count,3)
        self.assertIs(app._angular_cloud_cache,cached)
        self.assertEqual(cached[0],unknown.size)
        text.assert_not_called()

    def test_dream_sheep_animates_within_cloud_center(self):
        app=self.app
        unknown=pygame.Rect(800,168,430,232)

        def capture_frame(ticks):
            app.canvas.fill((10,20,30))
            with patch('pygame.time.get_ticks',return_value=ticks):
                app.draw_unknown_cloud(unknown)
            center=(round(unknown.x+unknown.width*.52),
                    round(unknown.y+unknown.height*.52))
            region=pygame.Rect(center[0]-90,center[1]-55,180,110)
            return app.canvas.subsurface(region).copy()

        ground_frame=capture_frame(900)
        jump_frame=capture_frame(1170)
        changed_pixels=sum(
            ground_frame.get_at((x,y))!=jump_frame.get_at((x,y))
            for x in range(ground_frame.get_width())
            for y in range(ground_frame.get_height())
        )
        self.assertGreater(changed_pixels,100)

    def test_dream_sheep_keep_their_spacing_as_the_cloud_narrows(self):
        app=self.app
        self.assertEqual(app._dream_sheep_ground.get_size(),(106,80))
        self.assertEqual(app._dream_sheep_jumping.get_size(),(106,80))
        with patch('pygame.time.get_ticks',return_value=0), \
             patch('pygame.transform.rotate',wraps=pygame.transform.rotate) as rotate:
            app.draw_unknown_cloud(pygame.Rect(800,168,430,232))
        self.assertEqual(rotate.call_count,3)
        self.assertEqual([round(call.args[1]) for call in rotate.call_args_list],
                         [10,-5,-5])
        with (
            patch('pygame.time.get_ticks',return_value=0),
            patch('pygame.transform.rotate',wraps=pygame.transform.rotate) as rotate,
        ):
            app.draw_unknown_cloud(pygame.Rect(1075,168,155,232))
        self.assertEqual(rotate.call_count,1)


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
        with patch.object(app,'mouse',return_value=(1040,700)):
            app.handle(pygame.event.Event(pygame.MOUSEWHEEL,y=-2,x=0))
        app.render()
        self.assertEqual(app.detail_scroll,2)
        self.assertEqual(app.hand_offset,0)
        app.select(card.uid)
        self.assertEqual(app.detail_scroll,0)


    def test_hand_scroll_and_selection_survive_entering_card_phase(self):
        app=self.app; g=app.game
        g.draw(0,6-len(g.players[0].hand))
        g.draw(1,5-len(g.players[1].hand))
        card=g.players[0].hand[5]
        app.draw_hand()
        app.scroll_hand(2)
        app.select(card.uid)
        app.command('to_cards')
        app.draw_hand()
        self.assertEqual((app.hand_offset,app.selected),(2,card.uid))

        app.command('skip')
        app.draw_hand()
        self.assertEqual(app.hand_offset,0)
        app.scroll_hand(1)
        app.draw_hand()
        g.active=0
        app.draw_hand()
        self.assertEqual(app.hand_offset,2)
        g.active=1
        app.draw_hand()
        self.assertEqual(app.hand_offset,1)

    def test_extra_hand_card_peeks_and_can_be_revealed(self):
        from snorebattle.app import PANEL
        app=self.app; g=app.game
        g.draw(0,6-len(g.players[0].hand))
        fifth=g.players[0].hand[4]
        app.render()
        self.assertEqual(tuple(app.canvas.get_at((890,600)))[:3],PANEL)
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(890,650)))
        self.assertEqual(app.selected,fifth.uid)
        self.assertEqual(app.hand_offset,1)
        app.hand_offset=len(g.players[0].hand)-4
        app.render()
        self.assertNotEqual(tuple(app.canvas.get_at((890,600)))[:3],PANEL)
        self.assertTrue(all(rect.right<=905 for rect,fn in app.buttons if rect.top==576))


    def test_hand_peeks_both_sides_and_left_click_reveals(self):
        from snorebattle.app import PANEL
        app=self.app; g=app.game
        g.draw(0,8-len(g.players[0].hand))
        app.render()
        self.assertNotEqual(tuple(app.canvas.get_at((305,586)))[:3],PANEL)
        self.assertEqual(tuple(app.canvas.get_at((890,600)))[:3],PANEL)
        app.hand_offset=2; app.render()
        self.assertEqual(tuple(app.canvas.get_at((305,586)))[:3],PANEL)
        self.assertEqual(tuple(app.canvas.get_at((890,600)))[:3],PANEL)
        previous=g.players[0].hand[1]
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(305,650)))
        self.assertEqual(app.selected,previous.uid)
        self.assertEqual(app.hand_offset,1)
        app.hand_offset=len(g.players[0].hand)-4; app.render()
        self.assertEqual(tuple(app.canvas.get_at((305,586)))[:3],PANEL)
        self.assertNotEqual(tuple(app.canvas.get_at((890,600)))[:3],PANEL)
        self.assertTrue(all(rect.left>=295 and rect.right<=905
                            for rect,fn in app.buttons if rect.top==576))


    def test_slap_base_setting_steps_by_point01_without_threshold_note(self):
        app=self.app; app.scene='settings'
        app.config['slap_base']=1.05; app.config['amplitude']=50
        texts=[]
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:texts.append(str(text))):
            app.render()
        self.assertFalse(any('正閾值' in text for text in texts))
        slap_base_plus=max((rect for rect,_ in app.buttons if rect.left==465),key=lambda rect:rect.top)
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=slap_base_plus.center))
        self.assertEqual(app.config['slap_base'],1.06)
        app.config['slap_base']=1.1; texts.clear()
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:texts.append(str(text))):
            app.render()
        self.assertFalse(any('正閾值' in text for text in texts))


    def test_wave_labels_are_not_drawn_during_blackout(self):
        app=self.app
        labels=[]
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:labels.append((str(text),args))):
            app.render()
        matches=[args for text,args in labels if text=='+0.0']
        self.assertEqual(len(matches),1)
        self.assertLess(matches[0][0]+app.assets.font(17).size('+0.0')[0],640)
        self.assertGreaterEqual(matches[0][1],168)
        self.assertLess(matches[0][1],400)
        app.game.apply_effect(dict(kind='blackout',duration=6,target='self'))
        labels.clear()
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:labels.append((str(text),args))):
            app.draw_graph()
        self.assertFalse(any(text=='+0.0' for text,args in labels))
        self.assertFalse(any(text=='0' or text.isdigit() for text,args in labels))
        self.assertFalse(any(text.startswith('+') and text!='+0.0'
                             for text,args in labels))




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

    def test_combined_settings_audio_slider_and_deck_tabs(self):
        app=self.app;app.scene='settings'
        texts=[];labels=[];original=app.button
        def button(label,*args,**kwargs):
            labels.append(label);return original(label,*args,**kwargs)
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:texts.append(str(text))),patch.object(app,'button',side_effect=button):
            app.render()
        self.assertIn('音效',texts);self.assertIn('基礎波型與對局',texts);self.assertIn('卡牌組成',texts)
        self.assertIn('自訂牌組',labels);self.assertIn('標準牌組',labels)
        self.assertFalse(any(label in ('音效','對局設定','卡牌組成') or '試聽' in label for label in labels))
        with patch.object(app,'mouse',return_value=(620,185)):
            app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(620,185)))
        self.assertAlmostEqual(app.preferences['sfx_volume'],.5)

    def test_standard_settings_tab_shows_pve_preset_and_keeps_custom_draft(self):
        from snorebattle.app import SETTINGS_RULES_Y, SETTINGS_VIEW
        from snorebattle.pve import standard_match_settings
        app=self.app;app.set_scene('settings')
        standard_config,standard_catalog=standard_match_settings(app.root)
        app.adjust('duration',10);app.adjust_copies('ripple',1)
        custom_duration=app.config['duration'];custom_copies=app.catalog['ripple']['copies']
        app.render()
        self.assertIsNone(app._settings_standard)
        tab_y=SETTINGS_VIEW.top+SETTINGS_RULES_Y-15
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(280,tab_y)))
        app.render()
        self.assertEqual(app._settings_standard,(standard_config,standard_catalog))
        self.assertEqual(app.settings_card_rows()[0][1]['copies'],standard_catalog[app.settings_card_rows()[0][0]]['copies'])
        self.assertFalse(any(rect.left==465 for rect,fn in app.buttons))
        app.scroll_settings(10000);app.render()
        self.assertFalse(any(rect.left==1155 for rect,fn in app.buttons))
        app.scroll_settings(-10000);app.render()
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(135,tab_y)))
        app.render()
        self.assertIsNone(app._settings_standard)
        self.assertEqual(app.config['duration'],custom_duration)
        self.assertEqual(app.catalog['ripple']['copies'],custom_copies)
        app.select_settings_deck(True)
        app.set_scene('menu');app.set_scene('settings')
        self.assertIsNone(app._settings_standard)

    def test_battle_and_card_details_have_no_equipment_controls(self):
        app=self.app;texts=[];buttons=[]
        original=app.button
        def button(label,*args,**kwargs):
            buttons.append(label);return original(label,*args,**kwargs)
        with patch.object(app,'text',side_effect=lambda text,*args,**kwargs:texts.append(str(text))),patch.object(app,'button',side_effect=button):app.render()
        self.assertFalse(any('道具' in text for text in texts+buttons))
        card=app.game.players[0].hand[0];app.select(card.uid)
        self.assertEqual(app.selected_details()['id'],card.definition)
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
