"""可換圖像／音效，不讓資源缺少阻止基本遊戲執行。"""
from pathlib import Path
import pygame
from .music import MusicEngine
from . import glide

# 個別音效相對於「音效音量」的比例；按鈕聲較常聽到，調小一半。
SOUND_GAIN={'click':0.5}

class Assets:
    def __init__(self, root):
        self.root=Path(root)/'assets'
        self.fonts={}
        candidates=[Path('C:/Windows/Fonts/msjh.ttc'),Path('C:/Windows/Fonts/msyh.ttc'),
                    self.root/'fonts/font.ttf']
        self.font_path=next((str(p) for p in candidates if p.exists()),None)
        self.images={}
        self.tutorial_images={}
        for name in ('snorer','slapper','background','avatar_idle','avatar_snorer_idle',
                     'avatar_sleep','avatar_score','avatar_surprised','avatar_cards','avatar_mischief'):
            path=self.root/'images'/f'{name}.png'
            if path.exists():
                try: self.images[name]=pygame.image.load(str(path)).convert_alpha()
                except pygame.error: pass
        self.sounds={}
        self.sfx_volume=1.0
        if pygame.mixer.get_init():
            for name in ('card','card_select','slap','slap_swing','slap_boom','score','snore','click'):
                path=self.root/'audio'/f'{name}.wav'
                if path.exists():
                    try: self.sounds[name]=pygame.mixer.Sound(str(path))
                    except pygame.error: pass
        self.music_volume=.35
        self.music=MusicEngine(self.root/'audio',Path(root)/'saves'/'music_cache',self.music_volume)
        self.music_path=self.music.source

    def font(self,size,bold=False):
        key=(size,bold)
        if key not in self.fonts:
            font=pygame.font.Font(self.font_path,size)
            font.set_bold(bold)
            self.fonts[key]=font
        return self.fonts[key]

    def tutorial_image(self,name):
        if not name or Path(name).name!=name:
            return None
        if name not in self.tutorial_images:
            try:
                image=pygame.image.load(self.root/'tutorial'/f'{name}.png').convert_alpha()
            except (OSError,pygame.error):
                image=None
            self.tutorial_images[name]=image
        return self.tutorial_images[name]

    def set_sfx_volume(self,volume):
        self.sfx_volume=max(0.0,min(1.0,float(volume)))
        for name,sound in self.sounds.items(): sound.set_volume(self.sfx_volume*SOUND_GAIN.get(name,1.0))

    def set_music_volume(self,volume):
        self.music_volume=max(0.0,min(1.0,float(volume)))
        self.music.set_volume(self.music_volume)

    def play_glide(self,heights,duration):
        """依波形路徑即時合成表達升降趨勢的嘟嘟聲並播放；路徑平坦或靜音時不播。"""
        init=pygame.mixer.get_init()
        if not init or self.sfx_volume<=0 or not glide.has_motion(heights): return None
        freq,fmt,channels=init
        if fmt!=-16: return None
        data=glide.synthesize(heights,duration,freq,channels)
        if not data: return None
        try: sound=pygame.mixer.Sound(buffer=data)
        except pygame.error: return None
        sound.set_volume(self.sfx_volume*SOUND_GAIN.get('glide',1.0))
        sound.play()
        self.glide_sound=sound  # 保留參照，播放中不被回收
        return sound

    def synth(self,name,make):
        """準備即時合成的音效，由呼叫端播放；make(取樣率,聲道數) 回傳 16-bit PCM。靜音或沒有音效裝置時不合成。"""
        init=pygame.mixer.get_init()
        if not init or init[1]!=-16 or self.sfx_volume<=0: return None
        try: sound=pygame.mixer.Sound(buffer=make(init[0],init[2]))
        except pygame.error: return None
        sound.set_volume(self.sfx_volume*SOUND_GAIN.get(name,1.0))
        return sound

    def sound(self,name,gain=1.0):
        if self.sfx_volume>0 and name in self.sounds:
            channel=self.sounds[name].play()
            if channel is not None and gain!=1.0: channel.set_volume(gain)
