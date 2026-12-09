"""背景音樂變速：門檻、樂句對齊、逐級平滑切換。"""
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
os.environ['SDL_AUDIODRIVER']='dummy'
os.environ['PYGAME_HIDE_SUPPORT_PROMPT']='1'
if sys.platform=='win32' and sys.version_info[:2]==(3,12):
    sys.path.insert(0,str(ROOT/'.vendor'))
try:
    import pygame
    from snorebattle import music
except ModuleNotFoundError:
    pygame=None

@unittest.skipIf(pygame is None,'未安裝 Pygame，略過音樂測試')
class MusicTests(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(music.target_level(None),music.NORMAL)
        self.assertEqual(music.target_level(100),music.NORMAL)
        self.assertEqual(music.target_level(-100),music.NORMAL)
        self.assertEqual(music.target_level(100.5),len(music.LEVELS)-1)
        self.assertEqual(music.target_level(-100.5),0)

    def test_speed_versions_exist_and_change_moderately(self):
        tempos=[t for t,_ in music.LEVELS]
        self.assertEqual(tempos,sorted(tempos))
        self.assertTrue(.7<=tempos[0]<1<tempos[-1]<=1.35)
        self.assertTrue(all(b-a<=.065 for a,b in zip(tempos,tempos[1:])))   # 每級變化很小
        for _,name in music.LEVELS:
            if name: self.assertTrue((ROOT/'assets/audio'/name).exists(),name)

    def test_new_version_meets_old_one_at_crossfade_midpoint(self):
        length,half=200.0,music.CROSSFADE/2
        start=music.aligned_start(.5,1.0,1.1,length)
        self.assertAlmostEqual(.5+half*1.0/length,start+half*1.1/length)

    def test_switch_point_avoids_note_onsets(self):
        engine=music.MusicEngine.__new__(music.MusicEngine)
        engine.audio_dir=ROOT/'assets/audio';engine.freq,engine.frame_bytes=44100,4
        engine._load_onsets()
        self.assertTrue(engine.onsets)
        def onset_sum(k):
            t=k/4/44100; h=engine.onset_hop
            return sum(engine.onsets[i] for i in range(int((30+t-music.SPLICE_GUARD)/h),int((30+t+music.CROSSFADE+music.SPLICE_GUARD)/h)+1))
        k=engine.fade_start(30.0,1.0)
        g=int((music.SPLICE_GUARD/engine.onset_hop+1)*engine.onset_hop*44100)*4
        self.assertLessEqual(onset_sum(k),onset_sum(g))

    def test_splice_keeps_volume_steady(self):
        from array import array
        pygame.mixer.init(44100,-16,2)
        try:
            engine=music.MusicEngine(ROOT/'assets/audio',ROOT/'saves/music_cache',.5,start_thread=False)
            engine.prepare([music.NORMAL,music.NORMAL+1])
            old,new=engine.tracks[music.NORMAL],engine.tracks[music.NORMAL+1]
            def rms(b):
                x=array('h',b);return math.sqrt(sum(v*v for v in x)/len(x))
            worst=0
            for seconds in (20,45,80,130,190):
                off=int(seconds*44100)*4
                start=music.aligned_start(off/old.total,old.tempo,new.tempo,engine.source_seconds)
                noff=engine._align(old,new,off,int(start*new.total)//4*4)
                ob,_=old.read(off,engine.fade_bytes); nb,_=new.read(noff,engine.fade_bytes)
                ref=math.sqrt((rms(ob)**2+rms(nb)**2)/2)
                if ref<300: continue
                db=20*math.log10(rms(music.crossfade(ob,nb,2,engine.last_rho))/ref)
                worst=max(worst,abs(db))
            self.assertLess(worst,1.5)   # 接合時音量不會明顯凹陷或鼓起
            for t in engine.tracks.values(): t.close()
            engine.stop()
        finally:
            pygame.mixer.quit()

    def test_speed_is_held_briefly_after_landing_returns_to_normal(self):
        pygame.mixer.init(44100,-16,2)
        try:
            engine=music.MusicEngine(ROOT/'assets/audio',ROOT/'saves/music_cache',.5,start_thread=False)
            engine.prepare()
            engine.set_wave(150)
            for _ in range(10): engine.next_chunk()
            top=len(music.LEVELS)-1
            self.assertEqual(engine.level,top)
            engine.set_wave(0)
            held=int(music.HOLD_SECONDS/music.CHUNK_SECONDS)
            for _ in range(held): engine.next_chunk()
            self.assertEqual(engine.level,top)          # 先維持一下
            for _ in range(20): engine.next_chunk()
            self.assertEqual(engine.level,music.NORMAL)  # 再慢慢回原速
            for t in engine.tracks.values(): t.close()
            engine.stop()
        finally:
            pygame.mixer.quit()

    def test_missing_music_file_is_reported(self):
        pygame.mixer.init()
        try:
            with tempfile.TemporaryDirectory() as empty:
                engine=music.MusicEngine(empty,empty,.5)
                self.assertEqual(engine.status,'missing')
        finally:
            pygame.mixer.quit()

    def test_crossfade_is_equal_power_and_clamped(self):
        from array import array
        old=array('h',[20000,20000]*100).tobytes(); new=array('h',[-20000,-20000]*100).tobytes()
        mixed=array('h',music.crossfade(old,new,2))
        self.assertGreater(mixed[0],19000); self.assertLess(mixed[-1],-19000)
        loud=array('h',[32000]*400).tobytes()
        self.assertEqual(max(array('h',music.crossfade(loud,loud,2))),32767)

    def test_engine_steps_one_level_at_a_time_sample_exactly(self):
        pygame.mixer.init(44100,-16,2)
        try:
            with tempfile.TemporaryDirectory() as cache:
                engine=music.MusicEngine(ROOT/'assets/audio',cache,.5,start_thread=False)
                engine.prepare()
                self.assertEqual(len(list(Path(cache).glob('*.pcm'))),len(music.LEVELS))
                for _ in range(3): engine.next_chunk()
                engine.set_wave(150)
                levels=[]
                for _ in range(12):
                    before=(engine.level,engine.offset/engine.tracks[engine.level].total)
                    k=engine.fade_start(before[1]*engine.source_seconds,engine.tracks[engine.level].tempo)
                    k_sec=k/engine.frame_bytes/engine.freq
                    chunk=engine.next_chunk()
                    self.assertEqual(len(chunk),engine.chunk_bytes)
                    if engine.level!=before[0]:
                        # 新版本的起點＝舊版本確切位置換算到淡入中點，沒有計時誤差
                        old,new=engine.tracks[before[0]],engine.tracks[engine.level]
                        half=music.CROSSFADE/2
                        expected=(before[1]+(k_sec+half)*old.tempo/engine.source_seconds
                                  +(music.CHUNK_SECONDS-k_sec-half)*new.tempo/engine.source_seconds)%1
                        self.assertAlmostEqual(engine.offset/new.total,expected,delta=music.ALIGN_SEARCH*1.2/engine.source_seconds)
                    levels.append(engine.level)
                self.assertEqual(levels,[6,7,8,9,10]+[10]*7)
                engine.set_wave(-150)
                for _ in range(20): engine.next_chunk()
                self.assertEqual(engine.level,0)
                engine.set_wave(0)
                for _ in range(10): engine.next_chunk()
                self.assertEqual(engine.level,music.NORMAL)
                for track in engine.tracks.values(): track.close()
                engine.stop()
        finally:
            pygame.mixer.quit()

if __name__=='__main__':
    unittest.main()
