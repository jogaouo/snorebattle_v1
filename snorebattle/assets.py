"""可換圖像／音效，不讓資源缺少阻止基本遊戲執行。"""
from pathlib import Path
import pygame

class Assets:
    def __init__(self, root):
        self.root=Path(root)/'assets'
        self.fonts={}
        candidates=[Path('C:/Windows/Fonts/msjh.ttc'),Path('C:/Windows/Fonts/msyh.ttc'),
                    self.root/'fonts/font.ttf']
        self.font_path=next((str(p) for p in candidates if p.exists()),None)
        self.images={}
        self.tutorial_images={}
        for name in ('snorer','slapper','background'):
            path=self.root/'images'/f'{name}.png'
            if path.exists():
                try: self.images[name]=pygame.image.load(str(path)).convert_alpha()
                except pygame.error: pass
        self.sounds={}
        self.sfx_volume=1.0
        if pygame.mixer.get_init():
            for name in ('card','card_select','slap','tool','score'):
                path=self.root/'audio'/f'{name}.wav'
                if path.exists():
                    try: self.sounds[name]=pygame.mixer.Sound(str(path))
                    except pygame.error: pass
            path=self.root/'audio/music.ogg'
            if path.exists():
                try:
                    pygame.mixer.music.load(str(path))
                    pygame.mixer.music.set_volume(.35)
                    pygame.mixer.music.play(-1)
                except pygame.error: pass

    def tutorial_image(self,name):
        if not name:return None
        if name not in self.tutorial_images:
            path=self.root/'tutorial'/f'{name}.png'
            try:self.tutorial_images[name]=pygame.image.load(str(path)).convert_alpha() if path.exists() else None
            except pygame.error:self.tutorial_images[name]=None
        return self.tutorial_images[name]

    def font(self,size):
        if size not in self.fonts: self.fonts[size]=pygame.font.Font(self.font_path,size)
        return self.fonts[size]

    def set_sfx_volume(self,volume):
        self.sfx_volume=max(0.0,min(1.0,float(volume)))
        for sound in self.sounds.values(): sound.set_volume(self.sfx_volume)

    def sound(self,name):
        if self.sfx_volume>0 and name in self.sounds: self.sounds[name].play()
