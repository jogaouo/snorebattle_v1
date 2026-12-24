"""打巴掌動畫：門檻、播放期間的暫停與各模式的銜接。"""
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
from snorebattle.slap_anim import SlapAnimation,GOLD_AURA,BLUE_AURA


class SlapAnimationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        shutil.copytree(ROOT/'data',self.root/'data')
        self.now=1000
        self.time=patch('pygame.time.get_ticks',side_effect=lambda:self.now);self.time.start()
        self.app=App(self.root);self.app.preferences['tutorial_done']=True

    def tearDown(self):
        self.time.stop();pygame.quit();self.temp.cleanup()

    def slapper_turn(self,y=30.0):
        """推進到打巴掌者的行動階段，並指定落點高度。"""
        app=self.app
        if app.game is None:app.start_game()
        steps={'handoff':'next','landing':'land','action':'to_cards','cards':'skip'}
        for _ in range(12):
            if app.game.active==1 and app.game.phase=='action':break
            app._dispatch_local(steps[app.game.phase]);self.now+=5000;app.render()
        app.game.y=y;app.render()
        return app.game

    def finish(self):
        self.now=self.app.slap_anim.started+self.app.slap_anim.TOTAL;self.app.render()

    def test_aura_follows_thresholds_and_turns_blue_at_200(self):
        self.app.start_game();self.app.render()
        for height,level in ((5,0),(39.9,0),(40,1),(80,2),(120,3),(160,4),(199.9,4),(200,5),(400,5)):
            anim=SlapAnimation(self.app,height,9,self.app.canvas)
            self.assertEqual(anim.level,level)
            self.assertEqual(anim.aura_size(anim.MOVE)>0,level>0)
            if level:self.assertIs(anim.aura_colors(anim.MOVE),BLUE_AURA if level==5 else GOLD_AURA)
            self.assertAlmostEqual(anim.charge(anim.CHARGED),height)
        sizes=[SlapAnimation(self.app,h,9,self.app.canvas) for h in (40,80,120,160,200)]
        sizes=[anim.aura_size(anim.MOVE) for anim in sizes]
        self.assertEqual(sizes,sorted(set(sizes)))

    def test_every_moment_draws_for_extreme_heights_and_scores(self):
        self.app.start_game();self.app.render()
        for height,points in ((.01,2),(40,0),(200,17293),(900,10**19)):
            anim=SlapAnimation(self.app,height,points,self.app.canvas)
            for now in range(0,anim.TOTAL+100,90):anim.play(self.app.canvas,now)

    def test_slap_scores_at_once_and_pauses_everything_until_it_ends(self):
        app=self.app;g=self.slapper_turn()
        before,snore=g.players[1].score,app.displayed_snore_score()
        with patch.object(app.assets,'sound') as sound:
            app.command('slap')
            anim=app.slap_anim
            self.assertIsNotNone(anim)
            self.assertEqual(g.players[1].score,before+anim.points)
            sound.assert_not_called()
            revision,camera=g.revision,app.camera_x
            app.command('to_cards');self.assertEqual(g.revision,revision)
            self.now+=anim.HIT;app.render()
            self.assertEqual([c.args[0] for c in sound.call_args_list],['slap_swing','slap'])
            self.assertEqual(app.buttons,[])
            app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN,button=1,pos=(100,490)))
            self.now=anim.started+anim.OUT+50;app.render()
            self.assertEqual([c.args[0] for c in sound.call_args_list],['slap_swing','slap','score'])
        self.assertEqual(app.camera_x,camera)
        self.assertEqual(app.displayed_snore_score(),snore)
        self.finish()
        self.assertIsNone(app.slap_anim)
        self.assertEqual(app.seen_events,len(g.events))
        self.assertTrue(app.camera_moving())
        self.assertEqual(g.revision,revision)

    def test_charge_sound_follows_volume_and_stops_when_leaving(self):
        app=self.app;app.start_game();app.render()
        def start(height):
            anim=SlapAnimation(app,height,9,app.canvas);anim.play(app.canvas,anim.CHARGE);return anim
        short,full=start(30),start(200)
        self.assertLess(short.charge_sound.get_length(),full.charge_sound.get_length())
        self.assertAlmostEqual(full.charge_sound.get_volume(),app.assets.sfx_volume,delta=.01)
        full.silence()
        app.assets.set_sfx_volume(0);self.assertIsNone(start(200).charge_sound)

    def test_match_ending_waits_for_the_slap_animation(self):
        app=self.app;g=self.slapper_turn()
        g.x=g.stat('duration')
        with patch.object(g,'end_turn',side_effect=lambda *a:setattr(g,'phase','ended')):app.command('slap')
        app.render();self.assertIsNone(app.match_ending)
        self.assertIsNotNone(app.slap_anim)
        self.finish();self.assertIsNotNone(app.match_ending)

    def test_computer_waits_and_turn_notice_starts_after_animation(self):
        app=self.app;app.start_pve(1,'beginner')
        for _ in range(60):
            if app.game.active==1 and app.game.phase=='action':break
            self.now+=1500;app.render()
            if app.game.active==1:app.command('skip' if app.game.phase=='cards' else 'to_cards')
        self.now+=2000;app.game.y=90.0;app.render();app.command('slap')
        revision,start=app.game.revision,self.now;total=app.slap_anim.TOTAL
        for elapsed in range(100,total,400):
            self.now=start+elapsed;app.render()
            self.assertEqual(app.game.revision,revision)
        self.now=start+total;app.render()
        self.assertEqual(app.lab_mode.turn_notice['start'],self.now)
        self.assertEqual(app.game.revision,revision)
        for _ in range(4):self.now+=1500;app.render()
        self.assertGreater(app.game.revision,revision)

    def test_leaving_or_restarting_drops_the_animation(self):
        app=self.app;self.slapper_turn();app.command('slap')
        app.handle(pygame.event.Event(pygame.KEYDOWN,key=pygame.K_ESCAPE,mod=0))
        self.assertEqual(app.scene,'menu');self.assertIsNone(app.slap_anim)
        app.start_game();self.slapper_turn();app.command('slap');app.start_game()
        self.assertIsNone(app.slap_anim)

    def test_replay_speed_shortens_the_animation(self):
        app=self.app;app.start_game();app.render()
        anim=SlapAnimation(app,50,12,app.canvas,started=self.now,speed=4)
        self.assertFalse(anim.finished(self.now+anim.TOTAL/4-1));self.assertTrue(anim.finished(self.now+anim.TOTAL/4))


if __name__=='__main__':unittest.main()
