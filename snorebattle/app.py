from copy import deepcopy
from itertools import takewhile
from pathlib import Path
import json
import math
import os
import random
import tempfile
import pygame
from .assets import Assets
from . import glide
from .ending import MatchEnding
from .core import Game,Command,RuleError,ROLES
from .scoring import slap_points
from .achievements import Achievements,DEFINITIONS
from .lab_modes import LabMenu
from .pve import standard_match_settings
from .tutorial import load_lessons
from .localization import Translator
from . import card_anim
from .slap_anim import SlapAnimation
from .card_visuals import (
    compute_card_visual_layout,
    has_card_visual,
    render_card_visual,
)

WIDTH,HEIGHT=1280,840
SETTINGS_VIEW=pygame.Rect(20,100,1240,640)
SETTINGS_RULES_Y=318
SETTINGS_CARDS_Y=SETTINGS_RULES_Y+330
DEFAULT_PREFERENCES={'sfx_volume':.7,'music_volume':.35,'tutorial_done':False,'tutorial_completed':[],
                     'opening_seen':False,'page_guides_seen':[],'language':'zh'}
BG=(15,22,40); PANEL=(25,37,60); LINE=(53,70,98)
TEXT=(231,238,249); MUTED=(151,169,194); CYAN=(89,216,211)
CORAL=(255,146,124); GOLD=(247,204,113); PREVIEW=(220,159,255)
MENU_BG_TOP=(11,16,32); MENU_BG_BOTTOM=(22,31,54)
MENU_BLUE=(56,189,248)
CATEGORIES={'波形':CYAN,'功能':(146,180,255),'特殊':(200,157,247)}
PHASES={'landing':'落點','action':'行動','cards':'出牌','handoff':'換人','ended':'結算'}
SCORE_EVENTS=('snore_scored','slapped')  # 打呼者每回合自動得分不播放得分音效
SCORE_FLIGHT_MS=650
SCORE_FADE_MS=700
CARD_ACTION_RECTS={'play':(650,475,180,46),'discard':(840,475,180,46),
                   'skip':(1030,475,200,46)}
EVENT_NAMES={'card_played':'出牌','card_discarded':'棄牌','landed':'落點','slapped':'打巴掌',
 'snore_turn_scored':'打呼回合得分','snore_scored':'打呼得分','deck_shuffled':'洗牌',
 'effects_cleared':'清除可重置效果','cards_drawn':'抽牌','turn_started':'回合開始',
 'hand_locked':'手牌封鎖','hand_unlocked':'封鎖解除',
 'card_skipped':'略過出牌','game_ended':'對局結束'}

def initial_window_size(desktop):
    """畫布維持1280×840；啟動視窗配合桌面縮小，預留標題列及工作列空間。"""
    scale=min(1.0,max(1,desktop[0])*.9/WIDTH,max(1,desktop[1])*.9/HEIGHT)
    return max(1,int(WIDTH*scale)),max(1,int(HEIGHT*scale))


class App:
    def __init__(self,root):
        pygame.mixer.pre_init(44100,-16,2,2048)
        pygame.init()
        if pygame.mixer.get_init() and pygame.mixer.get_num_channels()<16:
            pygame.mixer.set_num_channels(16)
        self.root=Path(root)
        os.environ.setdefault('SDL_VIDEO_CENTERED','1')
        desktop=pygame.display.get_desktop_sizes()[0]
        self.screen=pygame.display.set_mode(initial_window_size(desktop),pygame.RESIZABLE)
        self.canvas=pygame.Surface((WIDTH,HEIGHT))
        self.spotlight_mask,self.spotlight_glow=self.build_spotlight_surfaces()
        moon=self.load_menu_moon_asset(self.root/'assets'/'images'/'moon.png')
        moon_scale=min(105/moon.get_width(),105/moon.get_height())
        moon_size=(max(1,round(moon.get_width()*moon_scale)),
                   max(1,round(moon.get_height()*moon_scale)))
        self.menu_moon_image=pygame.transform.smoothscale(moon,moon_size)
        self.battle_moon_image=pygame.transform.smoothscale(moon,(68,68))
        self._angular_cloud_cache=None
        self._dream_sheep_ground=self._make_dream_sheep(False)
        self._dream_sheep_jumping=self._make_dream_sheep(True)
        self.assets=Assets(root)
        self.translator=Translator(self.root)
        self.preferences=deepcopy(DEFAULT_PREFERENCES)
        self.opening=None
        self.page_guide=None
        self.reset_confirmation=False
        try:
            saved_preferences=json.loads((self.root/'saves/preferences.json').read_text(encoding='utf-8'))
            volume=saved_preferences.get('sfx_volume',.7)
            if not isinstance(volume,bool) and isinstance(volume,(int,float)) and math.isfinite(volume):
                self.preferences['sfx_volume']=max(0.0,min(1.0,volume))
            volume=saved_preferences.get('music_volume',.35)
            if not isinstance(volume,bool) and isinstance(volume,(int,float)) and math.isfinite(volume):
                self.preferences['music_volume']=max(0.0,min(1.0,volume))
            self.preferences['tutorial_done']=saved_preferences.get('tutorial_done') is True
            self.preferences['opening_seen']=saved_preferences.get('opening_seen') is True
            if saved_preferences.get('language')=='en':self.preferences['language']='en'
            seen=saved_preferences.get('page_guides_seen',[])
            if isinstance(seen,list):
                self.preferences['page_guides_seen']=list(dict.fromkeys(x for x in seen if isinstance(x,str)))
            completed=saved_preferences.get('tutorial_completed',[])
            if isinstance(completed,list):
                self.preferences['tutorial_completed']=list(dict.fromkeys(x for x in completed if isinstance(x,str)))
        except (OSError,ValueError,TypeError,AttributeError): pass
        pygame.display.set_caption(self.tr('Snore Battle｜打呼卡牌對戰 · 基礎版'))
        try:
            self.tutorial_lesson_ids=frozenset(load_lessons(self.root))
        except (OSError,ValueError,KeyError,TypeError):
            self.tutorial_lesson_ids=frozenset()
        self.assets.set_sfx_volume(self.preferences['sfx_volume'])
        self.assets.set_music_volume(self.preferences['music_volume'])
        self.settings_scroll=0
        self._settings_canvas=None
        self._settings_draw_offset=None
        self._settings_snapshot=None
        self._settings_standard=None
        self.pve_difficulty='medium'
        self.pve_use_custom_settings=False
        self.config,self.catalog=standard_match_settings(self.root)
        settings=self.root/'saves/settings.json'
        if settings.exists():
            try:
                saved=json.loads(settings.read_text(encoding='utf-8'))
                self.config.update(saved['config'])
                for key,count in saved['copies'].items():
                    if key in self.catalog: self.catalog[key]['copies']=max(0,int(count))
            except (ValueError,KeyError,TypeError): pass
        self.config.pop('slap_divisor',None)
        self.config['amplitude']=50
        self.scene='menu'
        self.lab_mode=None
        self.online=None
        self.tutorial=None
        self.lab_menu=LabMenu(self)
        self.game=None
        self.running=True
        self.buttons=[]
        self.button_texts=[]
        self._hand_card_rects={}
        self._graph_glow_points=[]
        self.selected=None
        self.detail_scroll=0
        self._card_visual_hover=None
        self._preview_key=None
        self._preview_wave=None
        self.reset_hand_scroll()
        self.message=''
        self.message_until=0
        self.log_open=False
        self.seen_events=0
        self.cards_confirmation=None
        self.match_ending=None
        self._battle_frame_id=None  # 畫布上目前是哪一局的對戰畫面
        self.snore_score_animations=[]
        self.reset_card_animation()
        self._avatar_card_hold=None
        self._avatar_expression_state=None
        self._avatar_sway_start=None
        self.flash_until=0
        self.camera_x=0.0
        self.camera_from=0.0
        self.camera_target=0.0
        self.camera_started=0
        self.camera_duration=650
        self.clock=pygame.time.Clock()
        self.menu_title_glyphs=self.build_menu_title_glyphs()
        self.menu_title_layout=[]
        cursor=(WIDTH-640)//2
        for index,letter in enumerate('SNOREBATTLE'):
            if index==5:
                cursor+=90
            self.menu_title_layout.append({
                'letter':letter,
                'x':cursor,
                'angle':random.uniform(.2,1)*(1 if index%2==0 else -1),
                'y_offset':random.uniform(-1,1),
            })
            if index not in (4,10):
                cursor+=55
        self.menu_title_wave_times=[]
        self.menu_z_particles=[]
        self.menu_z_spawn_at=pygame.time.get_ticks()+random.randint(600,800)
        self.viewport=pygame.Rect(0,0,WIDTH,HEIGHT)

    def tr(self,text):
        text=str(text)
        return self.translator.english_text(text) if self.preferences['language']=='en' else text

    def set_language(self,language):
        if language==self.preferences['language']:return
        self.preferences['language']=language
        pygame.display.set_caption(self.tr('Snore Battle｜打呼卡牌對戰 · 基礎版'))
        self.buttons.clear()
        if self.opening and self.opening.guide:
            self.opening.guide.screen=None
        try:self.save_preferences({'language':language})
        except (OSError,ValueError):self.notify('無法儲存語言設定。')

    def draw_language_buttons(self,x=1044,y=26):
        for i,(label,language) in enumerate((('繁中','zh'),('EN','en'))):
            self.button(label,(x+i*83,y,76,40),lambda value=language:self.set_language(value),
                        accent=self.preferences['language']==language)

    def fitted_text(self,text,size,width,color=TEXT,*,minimum=11,bold=True):
        text=self.tr(text)
        font=self.assets.font(size,bold=bold)
        while size>minimum and font.size(text)[0]>width:
            size-=1
            font=self.assets.font(size,bold=bold)
        if font.size(text)[0]>width:
            while text and font.size(text+'…')[0]>width:text=text[:-1]
            text+='…'
        return font.render(text,True,color)

    def text(self,text,x,y,size=20,color=TEXT,*,bold=True):
        self.canvas.blit(self.assets.font(size,bold=bold).render(self.tr(text),True,color),(x,y))

    def battle_status_text(self,text,y,size,color):
        rendered=self.fitted_text(text,size,380,color,minimum=10)
        self.canvas.blit(rendered,rendered.get_rect(midtop=(233,y)))

    def wrap(self,text,x,y,width,size=18,color=TEXT,line_height=None,max_lines=20):
        lines=self.description_lines(text,width,size,bold=True)
        while len(lines)>max_lines and size>13 and self.preferences['language']=='en':
            size-=1
            lines=self.description_lines(text,width,size,bold=True)
        for i,line in enumerate(lines[:max_lines]):
            self.text(line,x,y+i*(line_height or size+6),size,color)
        return len(lines)*(line_height or size+6)

    def panel(self,rect,color=PANEL,radius=14):
        pygame.draw.rect(self.canvas,color,rect,border_radius=radius)

    def translucent_rect(self,rect,color,alpha,radius=0):
        rect=pygame.Rect(rect)
        if rect.width<=0 or rect.height<=0:
            return
        layer=pygame.Surface(rect.size,pygame.SRCALPHA)
        pygame.draw.rect(layer,(*color,alpha),layer.get_rect(),border_radius=radius)
        self.canvas.blit(layer,rect.topleft)

    def build_spotlight_surfaces(self):
        # A centered 120 × 185 card fits inside the bright part of the beam.
        bright_radius=math.ceil(math.hypot(120/2,185/2))
        feather=24
        radius=bright_radius+feather
        size=radius*2
        spotlight=pygame.Surface((size,size),pygame.SRCALPHA)
        glow=pygame.Surface((size,size),pygame.SRCALPHA)
        for y in range(size):
            for x in range(size):
                distance=math.hypot(x-radius,y-radius)
                strength=max(0.0,min(1.0,(radius-distance)/feather))
                strength=strength*strength*(3-2*strength)
                cut_alpha=round(242*strength)
                glow_alpha=round(28*strength)
                spotlight.set_at((x,y),(0,0,0,cut_alpha))
                glow.set_at((x,y),(255,220,150,glow_alpha))
        return spotlight,glow

    def button(self,label,rect,fn,enabled=True,accent=False,disabled_ready=False,fill=None):
        interactive=enabled
        if self.tutorial and self.scene=='battle':
            interactive=enabled and self.tutorial.button_enabled(label)
            enabled=enabled and (self.tutorial.button_enabled(label) or self.tutorial.illustrate_button(label))
        rect=pygame.Rect(rect)
        mouse=self.mouse()
        if self._settings_draw_offset is not None:mouse=(mouse[0],mouse[1]-self._settings_draw_offset)
        hovered=enabled and rect.collidepoint(mouse)
        gray=label in ('主選單','成就頁面','設定','新手教學') or label.startswith(('返回','關閉','取消'))
        if not enabled:
            color=(74,83,98) if disabled_ready else (31,41,57)
            ink=MUTED if disabled_ready else (85,100,125)
            depth=(61,40,87) if disabled_ready else (40,32,60)
            text_color=TEXT if disabled_ready else (92,108,131)
        elif accent:
            color=(61,223,198) if hovered else (39,194,170)
            ink,depth,text_color=(155,248,218),(109,46,179),(9,38,44)
        elif gray:
            color=(65,75,97) if hovered else (53,62,82)
            ink,depth,text_color=(139,154,174),(42,32,65),TEXT
        else:
            color=(29,56,73) if hovered else (18,32,53)
            ink,depth,text_color=(125,232,216),(109,46,179),TEXT
        if enabled and fill is not None:color=fill
        face=self.draw_arcade_button(rect,color,ink,depth,enabled and not accent and not gray)
        size=24 if rect.height>=55 else 21 if rect.height>=44 else 18
        rendered=self.fitted_text(label,size,max(10,face.width-12),text_color,minimum=10)
        self.canvas.blit(rendered,rendered.get_rect(center=face.center))
        self.button_texts.append((rendered.copy(),rect.copy()))
        if interactive: self.buttons.append((rect,fn))

    def draw_arcade_button(self,rect,fill,ink,depth,inset_lines):
        l,t,r,b=rect.left+2,rect.top,rect.right-7,rect.bottom-7
        cut=min(7,(r-l)//3,(b-t)//3)
        points=[(l+cut,t),(r-cut,t),(r,t+cut),(r,b-cut),
                (r-cut,b),(l+cut,b),(l,b-cut),(l,t+cut)]
        for offset in range(5,0,-1):
            pygame.draw.polygon(self.canvas,depth,[(x+offset,y+offset) for x,y in points])
        pygame.draw.polygon(self.canvas,fill,points)
        pygame.draw.lines(self.canvas,ink,True,points,2)
        if inset_lines and r-l>32:
            for y in (t+5,b-5):
                pygame.draw.line(self.canvas,(47,155,151),(l+13,y),(r-13,y))
        return pygame.Rect(l,t,r-l+1,b-t+1)

    def draw_frame(self,rect,fill=(22,35,58)):
        rect=pygame.Rect(rect)
        left,top,right,bottom=rect.left,rect.top,rect.right-1,rect.bottom-1
        cut=11
        outline=[(left+cut,top),(right-cut,top),(right,top+cut),
                 (right,bottom-cut),(right-cut,bottom),(left+cut,bottom),
                 (left,bottom-cut),(left,top+cut)]
        if fill is not None:
            pygame.draw.polygon(self.canvas,fill,outline)
        for offset in (4,2):
            pygame.draw.lines(self.canvas,(80,48,128),True,
                              [(x+offset,y+offset) for x,y in outline],2)
        pygame.draw.lines(self.canvas,(84,170,173),True,outline,2)
        for y in (top,bottom):
            pygame.draw.line(self.canvas,(132,216,210),(left+cut+5,y),
                             (left+cut+47,y),2)
            pygame.draw.line(self.canvas,(132,216,210),(right-cut-47,y),
                             (right-cut-5,y),2)

    def page_heading(self,label,x,y,size=34):
        title=self.assets.font(size,bold=True).render(self.tr(label),True,CYAN)
        frame=pygame.Rect(x-18,y-10,max(260,title.get_width()+44),title.get_height()+20)
        self.draw_frame(frame)
        self.canvas.blit(title,title.get_rect(center=frame.center))

    def draw_hand_corners(self,rect):
        for x,y,dx,dy in (
            (rect.left,rect.top,1,1), (rect.right-1,rect.top,-1,1),
            (rect.left,rect.bottom-1,1,-1), (rect.right-1,rect.bottom-1,-1,-1),
        ):
            def point(px,py):
                return round(x+dx*px),round(y+dy*py)

            curve=[point(25-25*math.cos(step*math.pi/32),
                         25-25*math.sin(step*math.pi/32)) for step in range(17)]
            points=[point(0,38),*curve,point(50,0)]
            pygame.draw.lines(self.canvas,(71,47,119),False,
                              [(px+4*dx,py+4*dy) for px,py in points],3)
            pygame.draw.lines(self.canvas,(104,188,190),False,points,2)
            pygame.draw.circle(self.canvas,(135,221,209),point(56,0),3,1)
            pygame.draw.circle(self.canvas,(135,221,209),point(0,43),3,1)
            pygame.draw.circle(self.canvas,(117,94,169),point(15,15),4,1)
            pygame.draw.circle(self.canvas,(117,94,169),point(23,11),2)

    def mouse(self):
        x,y=pygame.mouse.get_pos()
        v=self.viewport
        return ((x-v.x)*WIDTH/max(1,v.width),(y-v.y)*HEIGHT/max(1,v.height))

    def notify(self,message):
        self.message=message
        self.message_until=pygame.time.get_ticks()+6000

    def request_cards_phase(self):
        game=self.game
        if self.tutorial is None and game.active==0 and game.eligible():
            self.cards_confirmation=(game,game.revision)
            self.buttons.clear()
        else:
            self.command('to_cards')

    def close_cards_confirmation(self,proceed=False):
        pending=self.cards_confirmation
        self.cards_confirmation=None
        self.buttons.clear()
        if proceed and self.game is not None and pending==(self.game,self.game.revision):
            self.command('to_cards')

    def draw_cards_confirmation(self):
        if self.cards_confirmation is None:return
        if self.scene!='battle' or self.game is None or self.cards_confirmation!=(self.game,self.game.revision):
            self.cards_confirmation=None
            return
        self.buttons.clear()
        self.translucent_rect((0,0,WIDTH,HEIGHT),(0,0,0),165)
        self.draw_frame((365,320,550,194))
        self.text('目前可以行動',397,342,29,GOLD)
        self.text('確定要直接前往出牌階段嗎？',397,390,22)
        self.menu_button('取消',(397,447,190,43),self.close_cards_confirmation)
        self.menu_button('直接前往出牌階段',(607,447,276,43),
                         lambda:self.close_cards_confirmation(True),primary=True)

    def command(self,action):
        if self.card_anim is not None or self.slap_anim is not None:return
        g=self.game
        if self.online:
            if self.camera_moving() or self.start_card_animation(action):return
            after_play=self.after_play_card(action)
            if self.online.command(action) and action in CARD_ACTION_RECTS:
                self._after_play=after_play  # 等主機回傳新狀態後才播
                self._avatar_card_hold=(g.id,self.view_player(),g.turn) if action=='play' else None
            return
        if self.camera_moving():
            return
        if self.lab_mode and (self.lab_mode.kind=='replay' or
                              (self.lab_mode.is_bot_turn() and not self.lab_mode.applying)):
            return
        if self.tutorial and not self.tutorial.allow_command(action,self.selected):return
        if self.start_card_animation(action):return
        after_play=self.after_play_card(action)
        if self._dispatch_local(action):self.start_after_play_animation(after_play)

    def reset_card_animation(self):
        """換局或離開對局時丟掉動畫與上一局的雲位置。"""
        self.card_anim=None
        self.drop_slap_animation()
        self.card_anim_sound=False
        self._after_play=None  # 連線：已送出、等主機確認後才播動畫的牌
        self.unknown_rect=None

    def animated_card(self,action):
        """出牌方這次要打出的牌若有動畫，回傳（牌,出牌方）；電腦與教學劇本的自動出牌不播。"""
        g=self.game
        if action!='play' or g is None or g.phase!='cards':return None
        if self.lab_mode and self.lab_mode.is_bot_turn():return None
        if self.tutorial and self.tutorial.applying:return None
        if self.online and not self.online.my_turn():return None
        player=self.online.role if self.online else g.active
        card=next((c for c in g.players[player].hand if c.uid==self.selected),None)
        if card is None or g.card_locked(player,card.uid) or card.definition not in card_anim.ANIMATIONS:
            return None
        return card,player

    def start_card_animation(self,action):
        """先播動畫再出牌；成功回傳True，播完由finish_card_animation真正出牌。"""
        found=self.animated_card(action)
        if found is None:return False
        card,player=found
        kind=card_anim.ANIMATIONS[card.definition]
        if kind.after_play:return False
        # 看不到夢境雲（關燈、教學沒有雲、雲已在畫面外）時沒有東西可播，直接出牌。
        if kind.preview_bonus and (self.unknown_rect is None or self.blackout_scope() is not None):return False
        anim=card_anim.create(self,card,player)
        anim.revision=self.game.revision
        self.card_anim=anim
        self.assets.sound('card')
        self.card_anim_sound=True
        return True

    def after_play_card(self,action):
        """先出牌再播動畫的牌：記住牌、出牌方與出牌前的手牌。"""
        found=self.animated_card(action)
        if found is None or not card_anim.ANIMATIONS[found[0].definition].after_play:return None
        card,player=found
        return card,player,frozenset(c.uid for c in self.game.players[player].hand)

    def start_after_play_animation(self,after_play):
        """新狀態出來後才播；沒有補到新牌或對局已結束就不播。"""
        if after_play is None or self.scene!='battle' or self.game.phase=='ended':return
        card,player,previous=after_play
        if all(c.uid in previous for c in self.game.players[player].hand):return
        self.card_anim=card_anim.create(self,card,player)

    def finish_card_animation(self):
        anim=self.card_anim
        if anim is None:return
        self.card_anim=None
        if anim.after_play:return  # 牌早已打出
        self.selected=anim.card_uid
        g=self.game
        if self.online:
            if self.online.send_command('play',anim.card_uid,anim.revision):
                self._avatar_card_hold=(g.id,anim.player,g.turn)
            else:self.card_anim_sound=False
        elif not self._dispatch_local('play'):self.card_anim_sound=False

    def _dispatch_local(self,action):
        """在本機執行操作；規則拒絕時顯示原因並回傳False。"""
        g=self.game
        actor,card_uid=g.active,self.selected
        viewer=self.view_player()
        previous_x=g.x
        previous_turn=g.turn
        try:
            g.dispatch(Command(g.active,action,self.selected,g.revision))
            if not self.tutorial and actor==viewer and action in CARD_ACTION_RECTS:
                self._avatar_card_hold=(g.id,viewer,previous_turn) if action=='play' else None
            self.keep_hand_selection(viewer)
            if g.x != previous_x:
                self.camera_from=self.camera_x
                self.camera_target=g.x
                self.camera_started=pygame.time.get_ticks()
            self.events()
            if self.lab_mode: self.lab_mode.after_command(actor,action,card_uid)
            if self.tutorial:self.tutorial.after_command(actor,action,card_uid)
        except RuleError as error:
            self.notify(str(error))
            return False
        return True

    def camera_moving(self):
        return (abs(self.camera_target-self.camera_from)>1e-9
                and pygame.time.get_ticks()-self.camera_started<self.camera_duration)

    def update_camera(self):
        if not self.camera_moving():
            self.camera_x=self.camera_target
            return
        t=(pygame.time.get_ticks()-self.camera_started)/max(1,self.camera_duration)
        weight=t*t*(3-2*t)
        self.camera_x=self.camera_from+(self.camera_target-self.camera_from)*weight

    def start_slap_animation(self,event):
        """雙方畫面都播打巴掌動畫；分數已經結算，這裡只負責演出。"""
        hidden=self.tutorial and self.tutorial.uses_story_template and self.tutorial.role!=1
        if self.scene!='battle' or self._battle_frame_id!=self.game.id or hidden:return False
        speed=self.lab_mode.speed if self.lab_mode and self.lab_mode.kind=='replay' else 1
        self.log_open=False
        # app.canvas 此時仍是出手前的最後一幀。
        self.slap_anim=SlapAnimation(self,event['y'],event['points'],self.canvas,
                                     started=pygame.time.get_ticks(),speed=speed)
        return True

    def drop_slap_animation(self):
        if getattr(self,'slap_anim',None) is not None:self.slap_anim.silence()
        self.slap_anim=None

    def finish_slap_animation(self):
        """動畫播完才讓鏡頭前進，並補上期間暫停的事件、橫幅與電腦思考時間。"""
        self.slap_anim=None
        now=pygame.time.get_ticks()
        if self.camera_from!=self.camera_target:self.camera_started=now
        for mode in (self.lab_mode,self.online):
            if mode and getattr(mode,'turn_notice',None):mode.turn_notice['start']=now
        if self.lab_mode:self.lab_mode.next_action=max(self.lab_mode.next_action,now+1000)
        if self.tutorial:self.tutorial.after_slap_animation(now)
        self.events()

    def events(self):
        if self.slap_anim is not None:return  # 後面的事件等動畫播完再處理
        for index,event in enumerate(self.game.events[self.seen_events:],self.seen_events+1):
            if event['type']=='slapped' and self.start_slap_animation(event):
                self.seen_events=index
                return
            if event['type']=='slapped':
                self.assets.sound('slap')
                self.flash_until=pygame.time.get_ticks()+650
            elif event['type']=='card_played':
                if self.card_anim_sound:self.card_anim_sound=False  # 動畫開始時已播過
                else:self.assets.sound('card')
            elif event['type']=='landed':
                if not event.get('stationary') and self.camera_moving() and self.blackout_scope() is None:
                    duration=self.camera_duration/1000
                    heights=glide.camera_path(self.game.wave.value,self.camera_from,self.camera_target,duration)
                    self.assets.play_glide(heights,duration)
            if event['type'] in SCORE_EVENTS and event.get('points',0)>0:
                self.assets.sound('snore' if event['type']=='snore_scored' else 'score')
            if event['type'] in ('snore_scored','snore_turn_scored') and event['points']>0:
                self.animate_snore_score(event)
        self.seen_events=len(self.game.events)
        if self.game.phase!='ended' or not self.has_match_ending():
            self.show_achievements()

    def has_match_ending(self):
        return self.tutorial is None and (self.lab_mode is None or self.lab_mode.kind!='replay')

    def show_achievements(self):
        if self.game.achievements.new:
            if (self.lab_mode is None or self.lab_mode.kind=='pve') and self.tutorial is None:
                self.notify('成就解鎖：'+'、'.join(self.game.achievements.new))
            self.game.achievements.new.clear()

    def sync_match_ending(self):
        """對局結束時建立演出；離開或換局時清除，不留下上一局的狀態。"""
        if (self.scene!='battle' or self.game is None or self.game.phase!='ended' or self.slap_anim is not None
                or not self.has_match_ending()):
            self.match_ending=None
            return None
        if self.match_ending is None or self.match_ending.game is not self.game:
            self.log_open=False
            self.cards_confirmation=None
            if self._battle_frame_id!=self.game.id:
                self.draw_shared_night_background()
                self.battle()
            self.match_ending=MatchEnding(self.game,pygame.time.get_ticks(),self)
        return self.match_ending

    def draw_match_ending(self):
        ending=self.sync_match_ending()
        if ending is None:return False
        animated=ending.draw(self,pygame.time.get_ticks())
        if not animated:self.show_achievements()
        return animated

    def animate_snore_score(self,event):
        points=event['points']
        parts=[part for part in (event.get('base_points',points),*event.get('bonuses',[])) if part]
        stagger=min(70,280/max(1,len(parts)-1))
        start=pygame.time.get_ticks()
        if self.camera_moving():
            start=max(start,self.camera_started+self.camera_duration)
        particle_lifetime=SCORE_FLIGHT_MS+SCORE_FADE_MS
        velocities=[]
        for _ in parts:
            angle=math.radians(random.uniform(50,130))
            speed=random.uniform(200,245)
            velocities.append((speed*math.cos(angle),speed*math.sin(angle)))
        self.snore_score_animations.append(dict(
            start=start,end=start+stagger*(len(parts)-1)+particle_lifetime,stagger=stagger,
            parts=parts,rotations=[random.choice((-1,1))*random.uniform(10,24) for _ in parts],
            velocities=velocities,
            points=points,x=event.get('x',self.game.x),y=event.get('y',self.game.y)))

    def displayed_snore_score(self):
        now=pygame.time.get_ticks()
        self.snore_score_animations[:]=[item for item in self.snore_score_animations if item['end']>now]
        # 打巴掌動畫期間還沒處理的得分事件，等動畫播完再加上去。
        waiting=0 if self.slap_anim is None else sum(
            event['points'] for event in self.game.events[self.seen_events:]
            if event['type'] in ('snore_scored','snore_turn_scored'))
        return self.game.players[0].score-waiting-sum(item['points'] for item in self.snore_score_animations)

    def draw_snore_score_animation(self):
        if not self.snore_score_animations:return
        now=pygame.time.get_ticks()
        inner,left_x,pps,scale,cy=self.score_graph_geometry
        for item in self.snore_score_animations:
            x=inner.left+(item['x']-left_x)*pps
            y=cy-item['y']*scale
            for index,part in enumerate(item['parts']):
                elapsed=now-item['start']-index*item['stagger']
                fade_start=SCORE_FLIGHT_MS
                if not 0<=elapsed<fade_start+SCORE_FADE_MS:continue
                t=elapsed/1000
                vx,vy=item['velocities'][index]
                fade=max(0,elapsed-fade_start)/SCORE_FADE_MS
                drop=200*t*t-vy*t
                font=self.assets.font(25 if abs(part)<=1 else 31)
                was_bold=font.get_bold()
                font.set_bold(True)
                try:
                    rendered=font.render(f'{part:+g}',True,CYAN)
                finally:
                    font.set_bold(was_bold)
                rendered=pygame.transform.rotozoom(rendered,item['rotations'][index],1)
                rendered.set_alpha(round(255*(1-fade)))
                rect=rendered.get_rect(center=(round(x+vx*t),round(y+drop)))
                visible=rect.clip(inner)
                if visible:
                    source=visible.move(-rect.x,-rect.y)
                    self.canvas.blit(rendered,visible.topleft,source)

    def stop_computer(self):
        mode=self.lab_mode
        close=getattr(mode,'close',None)
        if close:close()

    def request_online(self):
        self.stop_computer()
        from .online import Online
        if self.online:self.online.close()
        self.tutorial=None;self.lab_mode=None;self.game=None
        self.online=Online(self);self.scene='online';self.log_open=False

    def request_start_game(self):
        self.pve_difficulty='beginner'
        self.stop_computer()
        self.tutorial=None;self.lab_mode=None;self.game=None
        self.set_scene('singleplayer')

    def request_pve(self,human_role):
        self.start_pve(human_role)

    def start_pve(self,human_role,difficulty=None):
        from .pve import start_pve
        self.stop_computer()
        self.tutorial=None;self.lab_mode=None;self.game=None
        self.scene='singleplayer'
        try:start_pve(self,human_role,difficulty or self.pve_difficulty)
        except (OSError,ValueError,KeyError) as error:
            self.scene='singleplayer';self.game=None;self.notify('無法開始單人模式：'+str(error))

    def start_tutorial(self):
        self.stop_computer()
        from .tutorial import Tutorial
        try:self.tutorial=Tutorial(self)
        except (OSError,ValueError,KeyError) as error:self.notify('無法載入教學：'+str(error))

    def start_opening(self,*,mark_seen=False):
        from .opening import Opening
        self.opening=Opening(mark_seen)
        self.set_scene('opening')

    def finish_opening(self):
        opening=self.opening
        if opening is None:return
        self.opening=None
        if opening.mark_seen:
            self.preferences['opening_seen']=True
            try:self.save_preferences()
            except OSError:self.notify('無法儲存開場播放紀錄。')
        self.set_scene('menu')

    def offer_page_guide(self):
        from .page_guide import GUIDES,PageGuide
        if self.scene in GUIDES and self.scene not in self.preferences['page_guides_seen']:
            self.page_guide=PageGuide(self.scene)
            self.buttons.clear()

    def finish_page_guide(self):
        guide=self.page_guide
        if guide is None:return
        self.page_guide=None
        self.buttons.clear()
        if guide.page=='settings':self.settings_scroll=0
        self.preferences['page_guides_seen'].append(guide.page)
        try:self.save_preferences({'page_guides_seen':self.preferences['page_guides_seen']})
        except (OSError,ValueError):self.notify('無法儲存頁面導覽紀錄。')

    def reset_game(self):
        folder=self.root/'saves'
        archived=[]
        try:
            config,catalog=standard_match_settings(self.root)
            config['amplitude']=50
            folder.mkdir(parents=True,exist_ok=True)
            backup=Path(tempfile.mkdtemp(prefix='reset-',dir=folder))
            staged=backup/'initial-settings.json'
            staged.write_text(json.dumps(dict(config=config,copies={k:c['copies'] for k,c in catalog.items()}),
                                         ensure_ascii=False,indent=2),encoding='utf-8')
            for name in ('settings.json','preferences.json','achievements.json'):
                path=folder/name
                if path.exists():
                    destination=backup/name
                    path.replace(destination)
                    archived.append((path,destination))
            staged.replace(folder/'settings.json')
        except (OSError,ValueError,KeyError) as error:
            for path,destination in reversed(archived):
                try:destination.replace(path)
                except OSError:continue
            self.reset_confirmation=False
            self.notify('重設失敗，請查看備份。' if archived else '重設失敗：'+str(error))
            return
        self._settings_snapshot=None
        self.config,self.catalog=config,catalog
        self.preferences=deepcopy(DEFAULT_PREFERENCES)
        self.set_sfx_volume(self.preferences['sfx_volume'])
        self.set_music_volume(self.preferences['music_volume'])
        self.pve_difficulty='medium'
        self.pve_use_custom_settings=False
        self.set_scene('menu')
        self.start_opening(mark_seen=True)

    def draw_reset_confirmation(self):
        self.buttons.clear()
        self.translucent_rect(self.canvas.get_rect(),(0,0,0),175)
        self.draw_frame((300,278,680,250))
        self.text('重設遊戲並重播開場？',326,302,28,GOLD)
        self.wrap('將還原設定與自訂牌組，清空成就、教學與導覽進度。原始存檔會備份，對戰紀錄與回放會保留。',
                  326,359,622,20,line_height=28,max_lines=3)
        self.button('取消',(326,455,170,49),self.cancel_reset)
        self.button('重設遊戲',(717,455,235,49),self.reset_game,accent=True)

    def cancel_reset(self):
        self.reset_confirmation=False
        self.buttons.clear()

    def request_reset(self):
        self.reset_confirmation=True
        self.buttons.clear()

    def set_pve_difficulty(self,difficulty):
        if difficulty in ('beginner','medium','expert'):self.pve_difficulty=difficulty

    def toggle_pve_settings(self):
        self.pve_use_custom_settings=not self.pve_use_custom_settings

    def singleplayer(self):
        from .pve import DIFFICULTIES
        level=DIFFICULTIES[self.pve_difficulty]
        self.page_heading('單人模式',65,43,38)
        self.text('選擇難度',68,115,23,GOLD)
        for i,(key,label) in enumerate(DIFFICULTIES.items()):
            self.button(label,(105+i*390,155,280,56),
                        lambda k=key:self.set_pve_difficulty(k),accent=self.pve_difficulty==key)
        beginner=self.pve_difficulty=='beginner'
        options=[(0,'我當打呼者','電腦：打巴掌者｜'+level,
                  '在得分區域累積分數，透過出牌安排未來落點。',
                 '對手會在一般高點出手，不刻意等待極高分。' if beginner else '對手會先濾牌養成，再尋找高分出手機會。' if self.pve_difficulty=='expert' else '對手會累積波型，等待高點出手。'),
                 (1,'我當打巴掌者','電腦：打呼者｜'+level,
                  '透過出牌創造高點，把握有限的巴掌機會。',
                  '對手以簡單出牌為主，較少連續壓制。' if beginner else '對手會濾牌累積收入，依比分調整剩餘時間。' if self.pve_difficulty=='expert' else '對手會控制危險波型，壓縮出手機會。')]
        for role,title,opponent,description,strategy in options:
            x=65+role*590
            self.draw_frame((x,255,555,370))
            self.text(title,x+25,280,29,CYAN if role==0 else CORAL)
            self.text(opponent,x+25,340,21,GOLD)
            self.wrap(description,x+25,390,505,21)
            self.wrap(strategy,x+25,450,505,18,MUTED)
            available=True
            self.button('開始單人對戰' if available else '尚未開放',(x+117,540,321,55),lambda r=role:self.request_pve(r),accent=available,enabled=available)
        self.button('返回主選單',(65,740,240,48),lambda:self.set_scene('menu'))
        setup='自訂牌組' if self.pve_use_custom_settings else '標準牌組'
        note='解鎖擊敗電腦的成就需使用標準牌組。'
        note_width=self.assets.font(17,bold=True).size(self.tr(note))[0]
        self.text(note,1200-note_width,709,17,MUTED)
        self.button(f'目前使用：{setup}',(895,740,305,48),self.toggle_pve_settings)

    def tutorial_intro(self):
        self.tutorial.draw_intro()

    def start_game(self):
        self.stop_computer()
        self.tutorial=None
        self.lab_mode=None
        self.camera_duration=650
        try:
            self.game=Game(deepcopy(self.config),deepcopy(self.catalog),self.root/'saves')
        except (ValueError,KeyError) as error:
            self.notify('設定有誤：'+str(error)); return
        self.reset_card_animation()
        self.scene='battle'
        self.camera_x=self.camera_from=self.camera_target=self.game.x
        self.selected=None
        self.detail_scroll=0
        self._preview_key=None
        self._preview_wave=None
        self.reset_hand_scroll()
        self.seen_events=len(self.game.events)
        self.snore_score_animations.clear()
        self.log_open=False

    def restart_match(self):
        if self.lab_mode and self.lab_mode.kind=='pve':
            self.start_pve(self.lab_mode.human_role,self.lab_mode.difficulty)
        elif self.lab_mode and self.lab_mode.kind=='bot':
            from .lab_modes import start_bot
            start_bot(self,self.lab_mode.profile_path,self.lab_mode.human_role)
        else:
            self.start_game()

    def menu(self):
        self.draw_menu_z_particles()
        self.draw_menu_title()

        panel_width=368
        panel_height=round(HEIGHT*.50)
        panel_rect=pygame.Rect((WIDTH-panel_width)//2,round(HEIGHT*.39),
                               panel_width,panel_height)
        self.draw_frame(panel_rect,(15,23,42))

        button_x=panel_rect.x+32
        button_width=panel_rect.width-64
        button_height=56
        button_y=panel_rect.y+26
        spacing=78
        self.menu_button('單人模式',(button_x,button_y,button_width,button_height),
                         self.request_start_game,primary=True)
        self.menu_button('連線對戰',(button_x,button_y+spacing,button_width,button_height),
                         self.request_online,primary=True)
        tutorial_finished=bool(self.tutorial_lesson_ids) and self.tutorial_lesson_ids.issubset(
            self.preferences['tutorial_completed'])
        self.menu_button('新手教學',(button_x,button_y+spacing*2,button_width,button_height),
                         self.start_tutorial,primary=not tutorial_finished)
        self.menu_button('成就頁面',(button_x,button_y+spacing*3,button_width,button_height),
                         lambda:self.set_scene('achievements'))
        self.menu_button('設定',(button_x,button_y+spacing*4,button_width,button_height),
                         lambda:self.set_scene('settings'))

        hint='操作：滑鼠選牌／按鈕，滾輪捲動手牌'
        hint_image=self.assets.font(16,bold=True).render(self.tr(hint),True,MUTED)
        self.canvas.blit(hint_image,hint_image.get_rect(center=(WIDTH//2,round(HEIGHT*.945))))
        self.draw_language_buttons()

    @staticmethod
    def create_menu_moon_asset(path):
        path=Path(path)
        path.parent.mkdir(parents=True,exist_ok=True)
        moon=pygame.Surface((160,160),pygame.SRCALPHA)
        outer_center=(80,80)
        inner_center=(95,65)
        for y in range(160):
            for x in range(160):
                outer_distance=math.hypot(x-outer_center[0],y-outer_center[1])
                inner_distance=math.hypot(x-inner_center[0],y-inner_center[1])
                alpha=0
                if inner_distance>=44:
                    if outer_distance<=52:
                        alpha=255
                    elif outer_distance<=68:
                        fade=(68-outer_distance)/16
                        alpha=round(42*fade*fade)
                if alpha:
                    moon.set_at((x,y),(226,242,254,alpha))
        pygame.image.save(moon,str(path))
        return moon

    @staticmethod
    def load_menu_moon_asset(path):
        path=Path(path)
        if not path.exists():
            App.create_menu_moon_asset(path)
        moon=pygame.image.load(str(path)).convert_alpha()
        corners=(moon.get_at((0,0)),moon.get_at((moon.get_width()-1,0)),
                 moon.get_at((0,moon.get_height()-1)),
                 moon.get_at((moon.get_width()-1,moon.get_height()-1)))
        black_background=all(
            pixel.a==255 and max(pixel.r,pixel.g,pixel.b)<=8 for pixel in corners)
        if black_background:
            for y in range(moon.get_height()):
                for x in range(moon.get_width()):
                    red,green,blue,_=moon.get_at((x,y))
                    brightness=max(red,green,blue)
                    moon.set_at((x,y),(red,green,blue,brightness))
            pygame.image.save(moon,str(path))
        return moon

    def build_menu_title_glyphs(self):
        def bar(left,top,right,bottom,bevel=3):
            return [
                (left+bevel,top),(right-bevel,top),(right,top+bevel),
                (right,bottom-bevel),(right-bevel,bottom),(left+bevel,bottom),
                (left,bottom-bevel),(left,top+bevel),
            ]

        strokes={
            'S':[
                bar(11,8,48,26),bar(5,17,23,62),bar(5,53,48,71),
                bar(31,62,48,107),bar(5,98,45,116),
            ],
            'N':[
                bar(5,8,22,116),
                [(15,8),(30,8),(48,101),(48,116),(34,116),(15,28)],
                bar(32,8,48,116),
            ],
            'O':[
                bar(5,22,22,102),bar(32,22,49,102),
                bar(13,8,41,26),bar(13,98,41,116),
            ],
            'R':[
                bar(5,8,22,116),bar(12,8,48,26),bar(32,17,48,66),
                bar(10,53,48,71),[(23,64),(37,61),(48,116),(34,116)],
            ],
            'E':[
                bar(5,8,22,116),bar(12,8,48,26),
                bar(12,53,43,71),bar(12,98,48,116),
            ],
            'B':[
                bar(5,8,22,116),bar(12,8,38,26),bar(10,53,38,71),
                bar(12,98,38,116),bar(32,17,48,108),
            ],
            'A':[
                [(4,116),(18,8),(31,8),(25,24),(18,116)],
                [(27,24),(31,8),(45,8),(49,116),(35,116),(31,58)],
                bar(10,67,44,85),
            ],
            'T':[
                bar(4,8,49,27),bar(19,22,36,70),bar(19,66,36,116),
            ],
            'L':[
                bar(5,8,22,102),bar(12,98,48,116),
                [(38,98),(48,103),(46,111),(40,116),(36,110)],
            ],
        }
        glyphs={}
        for letter,polygons in strokes.items():
            mask_surface=pygame.Surface((54,124),pygame.SRCALPHA)
            for polygon in polygons:
                pygame.draw.polygon(mask_surface,(255,255,255,255),polygon)
            mask=pygame.mask.from_surface(mask_surface)
            glyph=pygame.Surface((54,124),pygame.SRCALPHA)
            shadow=mask.to_surface(setcolor=(107,33,168,255),unsetcolor=(0,0,0,0))
            body=mask.to_surface(setcolor=(45,212,191,255),unsetcolor=(0,0,0,0))
            glyph.blit(shadow,(5,6))
            glyph.blit(body,(0,0))
            outline=mask.outline()
            if outline:
                pygame.draw.lines(glyph,(204,251,241,255),True,outline,2)
            outside=mask.copy()
            outside.invert()
            hole_clear=pygame.Surface((54,124),pygame.SRCALPHA)
            hole_clear.fill((255,255,255,255))
            for component in outside.connected_components():
                if component.get_at((0,0)):
                    continue
                clear_component=component.to_surface(
                    setcolor=(255,255,255,0),unsetcolor=(255,255,255,255))
                hole_clear.blit(clear_component,(0,0),special_flags=pygame.BLEND_RGBA_MIN)
            glyph.blit(hole_clear,(0,0),special_flags=pygame.BLEND_RGBA_MIN)
            glyphs[letter]=glyph
        return glyphs

    def draw_menu_title(self):
        now=pygame.time.get_ticks()
        self.menu_title_wave_times=[
            started for started in self.menu_title_wave_times if now-started<900
        ]
        last_index=len(self.menu_title_layout)-1
        for index,entry in enumerate(self.menu_title_layout):
            bounce=0.0
            delay=(last_index-index)*35
            for started in self.menu_title_wave_times:
                age=(now-started-delay)/320
                if 0<=age<=1:
                    bounce=max(bounce,math.sin(math.pi*age))

            breathing=math.sin(now/620+index*.8)
            rotation=entry['angle']+breathing*.1+random.uniform(-6,6)*bounce
            scale=1+.06*bounce
            image=pygame.transform.rotozoom(
                self.menu_title_glyphs[entry['letter']],rotation,scale)
            center=(entry['x']+27,
                    round(HEIGHT*.195+entry['y_offset']+breathing*.3-8*bounce))
            self.canvas.blit(image,image.get_rect(center=center))

    def draw_menu_z_particles(self):
        now=pygame.time.get_ticks()
        if now>=self.menu_z_spawn_at:
            start=(random.uniform(.78,.92)*WIDTH,random.uniform(.72,.88)*HEIGHT)
            if random.random()<.65:
                target=(random.uniform(.05,.32)*WIDTH,random.uniform(.08,.65)*HEIGHT)
            else:
                target=(random.uniform(.62,.95)*WIDTH,random.uniform(.05,.38)*HEIGHT)
            self.menu_z_particles.append({
                'born':now,
                'duration':random.uniform(4800,7200),
                'start':start,
                'target':target,
                'bend':random.uniform(-60,60),
                'curve_phase':random.uniform(0,math.tau),
                'curve_cycles':random.uniform(1.2,2.8),
                'end_size':random.uniform(130,165),
            })
            self.menu_title_wave_times.append(now)
            self.menu_z_spawn_at=now+random.randint(600,800)

        draw_layer=pygame.Surface((WIDTH,HEIGHT),pygame.SRCALPHA)
        alive=[]
        for particle in self.menu_z_particles:
            progress=(now-particle['born'])/particle['duration']
            if progress>=1:
                continue
            alive.append(particle)
            start_x,start_y=particle['start']
            target_x,target_y=particle['target']
            dx=target_x-start_x
            dy=target_y-start_y
            distance=max(1,math.hypot(dx,dy))
            normal=(-dy/distance,dx/distance)
            arc=particle['bend']*math.sin(math.pi*progress)*math.sin(
                math.tau*particle['curve_cycles']*progress+particle['curve_phase'])
            x=start_x+dx*progress+normal[0]*arc
            y=start_y+dy*progress+normal[1]*arc

            growth=progress*progress*(3-2*progress)
            size=round(18+(particle['end_size']-18)*growth)
            jitter=4*(.25+.75*growth)
            x+=random.uniform(-jitter,jitter)
            y+=random.uniform(-jitter,jitter)

            angle=random.uniform(-12,12)
            z_shape=self.draw_menu_z_polygon(size,angle)
            if progress>.88:
                z_shape.set_alpha(max(0,round(255*(1-progress)/.12)))
            draw_layer.blit(z_shape,z_shape.get_rect(center=(round(x),round(y))))

            line_count=2+int(random.random()<.5)
            for _ in range(line_count):
                spread=max(12,size*.32)
                start=(round(x+random.uniform(-spread,spread)),
                       round(y+random.uniform(-spread,spread)))
                middle=(round(start[0]+random.uniform(-7,7)),
                        round(start[1]+random.uniform(-7,7)))
                end=(round(middle[0]+random.uniform(-7,7)),
                     round(middle[1]+random.uniform(-7,7)))
                flicker=random.randint(70,170)
                pygame.draw.lines(draw_layer,(147,51,234,flicker),False,
                                  (start,middle,end),2)
        self.menu_z_particles=alive
        self.canvas.blit(draw_layer,(0,0))

    def draw_menu_z_polygon(self,size,angle):
        bounds=max(24,round(size*1.3))
        center=bounds/2
        outline=(
            (-.55,-.25),(-.43,-.46),(.40,-.46),(.55,-.58),(.43,-.20),
            (-.25,.25),(-.48,.36),(-.38,.48),(.40,.48),(.55,.58),
            (.40,.22),(-.20,.22),(.24,-.18),(-.43,-.18),
        )
        points=[(round(center+x*size),round(center+y*size)) for x,y in outline]
        shape=pygame.Surface((bounds,bounds),pygame.SRCALPHA)
        pygame.draw.polygon(shape,(107,33,168),points)
        pygame.draw.polygon(shape,(168,85,247),points,2)
        return pygame.transform.rotate(shape,angle)

    def menu_button(self,label,rect,fn,primary=False):
        self.button(label,rect,fn,accent=primary)

    def draw_shared_night_background(self):
        dawn_progress=self._battle_progress() if self.scene=='battle' else 0.0
        dawn_top=(59,49,84)
        dawn_mid=(200,109,59)
        dawn_bottom=(110,59,40)
        for y in range(HEIGHT):
            ratio=y/(HEIGHT-1)
            if ratio<=.58:
                segment=ratio/.58
                dawn_color=tuple(round(top+(middle-top)*segment)
                                 for top,middle in zip(dawn_top,dawn_mid))
            else:
                segment=(ratio-.58)/.42
                dawn_color=tuple(round(middle+(bottom-middle)*segment)
                                 for middle,bottom in zip(dawn_mid,dawn_bottom))
            night_color=tuple(round(top+(bottom-top)*ratio)
                              for top,bottom in zip(MENU_BG_TOP,MENU_BG_BOTTOM))
            color=tuple(round(night+(dawn-night)*dawn_progress)
                        for night,dawn in zip(night_color,dawn_color))
            pygame.draw.line(self.canvas,color,(0,y),(WIDTH,y))

        ticks=pygame.time.get_ticks()
        left_mask=pygame.Surface((WIDTH,HEIGHT),pygame.SRCALPHA)
        for x in range(0,WIDTH//2,2):
            ratio=x/(WIDTH//2)
            alpha=round(115*(1-ratio)*(1-ratio)*(1-dawn_progress))
            pygame.draw.rect(left_mask,(4,8,20,alpha),(x,0,2,HEIGHT))
        self.canvas.blit(left_mask,(0,0))

        stars=pygame.Surface((WIDTH,HEIGHT),pygame.SRCALPHA)
        star_visibility=(1-dawn_progress)**2
        for i in range(80):
            x=(i*347+97)%WIDTH
            y=(i*233+61)%HEIGHT
            color=(247,250,255) if i%2==0 else (216,240,255)
            if i<20:
                alpha=125+int(130*(1+math.sin(ticks/(480+i%5*90)+i*1.37))/2)
            else:
                alpha=75+int(135*(1+math.sin(ticks/(950+i%7*140)+i*1.91))/2)
            if i%10==0:
                radius=2
            elif i%4==0:
                radius=2
            else:
                radius=1
            cycle,age=divmod(ticks+i*997,14000+i%7*670)
            # 每顆星每輪只判定一次，讓亮閃跨影格連續。
            chance=((cycle+1)*2246822519 ^ (i+1)*3266489917)
            if age<320 and (chance ^ (chance>>16))%100<8:
                flash=math.sin(math.pi*age/320)
                alpha=round(alpha+(255-alpha)*flash)
                glow=round(245*flash*star_visibility)
                reach=2+round(4*flash)
                pygame.draw.line(stars,(*color,glow),(x-reach,y),(x+reach,y))
                pygame.draw.line(stars,(*color,glow),(x,y-reach),(x,y+reach))
            pygame.draw.circle(stars,(*color,round(alpha*star_visibility)),(x,y),radius)
        moon_rect=None
        if self.scene!='battle' and self.menu_moon_image:
            moon_x=round(WIDTH*.83+math.sin(ticks/510)*1.5)
            moon_y=round(HEIGHT*.19+math.sin(ticks/670)*2)
            moon_rect=self.menu_moon_image.get_rect(center=(moon_x,moon_y))
            for index,(relative_x,relative_y,color) in enumerate((
                (.52,.38,(226,232,240)),(.65,.41,(186,230,253)),
                (.59,.52,(226,232,240)),
            )):
                position=(moon_rect.x+round(self.menu_moon_image.get_width()*relative_x),
                          moon_rect.y+round(self.menu_moon_image.get_height()*relative_y))
                alpha=round((80+round(70*(1+math.sin(ticks/850+index*1.7))/2))
                            *(1-.8*dawn_progress))
                pygame.draw.circle(stars,(*color,alpha),position,1)
        self.canvas.blit(stars,(0,0))

        if moon_rect:
            self.canvas.blit(self.menu_moon_image,moon_rect)


    def set_scene(self,scene):
        if self.page_guide and self.page_guide.page!=scene:self.page_guide=None
        if self.scene=='battle' and scene!='battle' and self.card_anim is not None:
            self.finish_card_animation()
        if scene!='battle':self.drop_slap_animation()
        settings_scenes=('settings','setup')
        if self.scene in settings_scenes and scene not in settings_scenes:
            self.reset_confirmation=False
            self._settings_standard=None
            if self._settings_snapshot is not None:
                saved=self._settings_snapshot
                self.config=deepcopy(saved['config'])
                for key,count in saved['copies'].items():
                    if key in self.catalog:self.catalog[key]['copies']=count
                self.preferences['sfx_volume']=saved['volume']
                self.assets.set_sfx_volume(saved['volume'])
                self.set_music_volume(saved['music_volume'])
                self._settings_snapshot=None
        elif scene in settings_scenes and self.scene not in settings_scenes:
            self._settings_snapshot=self.settings_snapshot()
            self._settings_standard=None
        if self.online and scene not in ('online','battle'):
            self.online.close();self.online=None;self.game=None
        if self.tutorial and scene=='menu':
            self.tutorial=None;self.game=None
        if self.scene=='battle' and self.lab_mode and self.lab_mode.kind in ('bot','pve') and scene!='battle':
            self.lab_mode.save()
            self.stop_computer()
        self.scene=scene
        if scene in ('settings','setup'):self.settings_scroll=0

    def adjust(self,key,delta):
        if self.scene in ('settings','setup') and self._settings_standard is not None:return
        minimum={'duration':3,'interval':.5,'period':1,'amplitude':1,
                 'hand_limit':1,'initial_hand':1,'preview':0,'slaps':1,
                 'snore_score':0,'snore_turn_score':0,'slap_base':1.0}[key]
        value=round(max(minimum,self.config[key]+delta),2)
        self.config[key]=int(value) if key=='snore_turn_score' else value

    def adjust_copies(self,key,delta):
        if self.scene in ('settings','setup') and self._settings_standard is not None:return
        self.catalog[key]['copies']=max(0,min(99,self.catalog[key]['copies']+delta))

    def set_sfx_volume(self,volume):
        self.preferences['sfx_volume']=round(max(0.0,min(1.0,volume)),2)
        self.assets.set_sfx_volume(self.preferences['sfx_volume'])

    def set_music_volume(self,volume):
        self.preferences['music_volume']=round(max(0.0,min(1.0,volume)),2)
        self.assets.set_music_volume(self.preferences['music_volume'])

    def save_preferences(self,updates=None):
        folder=self.root/'saves'
        folder.mkdir(parents=True,exist_ok=True)
        path=folder/'preferences.json'
        preferences=self.preferences
        if updates is not None:
            try:preferences=json.loads(path.read_text(encoding='utf-8'))
            except FileNotFoundError:preferences={}
            if not isinstance(preferences,dict):raise ValueError('設定檔格式錯誤')
            preferences.update(updates)
        path.write_text(json.dumps(preferences,ensure_ascii=False,indent=2),encoding='utf-8')

    def settings_snapshot(self):
        return dict(config=deepcopy(self.config),copies={key:card['copies'] for key,card in self.catalog.items()},
                    volume=self.preferences['sfx_volume'],music_volume=self.preferences['music_volume'])

    def save_settings(self):
        folder=self.root/'saves'
        try:
            folder.mkdir(parents=True,exist_ok=True)
            (folder/'settings.json').write_text(json.dumps(dict(config=self.config,copies={k:c['copies'] for k,c in self.catalog.items()}),
                                       ensure_ascii=False,indent=2),encoding='utf-8')
            self.save_preferences()
        except OSError as error:
            self.notify('儲存失敗：'+str(error)); return
        if self.scene in ('settings','setup'):self._settings_snapshot=self.settings_snapshot()
        self.notify('設定已儲存。')

    def select_settings_deck(self,standard):
        if not standard:
            self._settings_standard=None
        elif self._settings_standard is None:
            try:self._settings_standard=standard_match_settings(self.root)
            except (OSError,ValueError,KeyError):self.notify('標準牌組讀取失敗。')

    def settings_card_rows(self):
        catalog=self.catalog if self._settings_standard is None else self._settings_standard[1]
        rows=[]
        for key,card in catalog.items():
            lines=self.description_lines(card['description'],680,15,bold=True)
            rows.append((key,card,lines,max(44,len(lines)*22+16)))
        return rows

    def settings_height(self):
        return SETTINGS_CARDS_Y+72+sum(row[3] for row in self.settings_card_rows())

    def scroll_settings(self,delta):
        self.settings_scroll=max(0,min(max(0,self.settings_height()-SETTINGS_VIEW.height),self.settings_scroll+delta))

    def seek_settings(self,y):
        maximum=max(0,self.settings_height()-SETTINGS_VIEW.height)
        self.settings_scroll=round(maximum*max(0,min(1,(y-SETTINGS_VIEW.top)/SETTINGS_VIEW.height)))

    def settings(self):
        self.page_heading('設定',58,26,32)
        view=SETTINGS_VIEW;content_height=max(view.height,self.settings_height())
        self.scroll_settings(0)
        if self._settings_canvas is None or self._settings_canvas.get_height()!=content_height:
            self._settings_canvas=pygame.Surface((WIDTH,content_height),pygame.SRCALPHA)
        screen_canvas=self.canvas;first_button=len(self.buttons)
        try:
            self.canvas=self._settings_canvas;self.canvas.fill((0,0,0,0))
            self._settings_draw_offset=view.top-self.settings_scroll
            self.audio_settings(0)
            self.rule_settings(SETTINGS_RULES_Y)
            self.card_settings(SETTINGS_CARDS_Y)
        finally:
            self.canvas=screen_canvas;self._settings_draw_offset=None
        content_buttons=self.buttons[first_button:];del self.buttons[first_button:]
        self.canvas.blit(self._settings_canvas,view.topleft,(view.left,self.settings_scroll,view.width,view.height))
        for rect,fn in content_buttons:
            rect=rect.move(0,view.top-self.settings_scroll).clip(view)
            if rect.width and rect.height:self.buttons.append((rect,fn))
        if content_height>view.height:
            track=pygame.Rect(1230,view.top,10,view.height)
            self.panel(track,LINE,5)
            height=max(34,round(view.height*view.height/content_height))
            top=view.top+round((view.height-height)*self.settings_scroll/(content_height-view.height))
            self.panel((track.x,top,track.width,height),CYAN,5)
            self.buttons.append((track.inflate(12,0),lambda:self.seek_settings(self.mouse()[1])))
        self.button('返回',(40,770,140,46),lambda:self.set_scene('menu'))
        self.button('儲存設定',(200,770,160,46),self.save_settings,accent=True)

    def audio_settings(self,y=0):
        self.draw_frame((40,y,1175,270))
        self.volume_control('音效',self.preferences['sfx_volume'],self.set_sfx_volume,y)
        self.volume_control('背景音樂',self.preferences['music_volume'],self.set_music_volume,y+135)

    def volume_control(self,label,volume,set_volume,y):
        self.text(label,65,y+18,25,CYAN)
        self.text(f'{round(volume*100)}%',1070,y+18,25,GOLD)
        self.button('－',(65,y+70,70,42),lambda:set_volume(volume-.1))
        self.button('＋',(1115,y+70,70,42),lambda:set_volume(volume+.1))
        bar=pygame.Rect(210,y+85,820,12)
        pygame.draw.rect(self.canvas,LINE,bar,border_radius=6)
        if volume>0:pygame.draw.rect(self.canvas,CYAN,(bar.x,bar.y,max(1,int(bar.width*volume)),bar.height),border_radius=6)
        pygame.draw.circle(self.canvas,GOLD,(bar.x+int(bar.width*volume),bar.centery),10)
        self.buttons.append((pygame.Rect(bar.x,y+70,bar.width,42),lambda:set_volume((self.mouse()[0]-bar.x)/bar.width)))

    def rule_settings(self,y=155):
        editable=self._settings_standard is None
        config=self.config if editable else self._settings_standard[0]
        self.draw_frame((40,y,1175,310))
        self.button('自訂牌組',(65,y-35,144,42),lambda:self.select_settings_deck(False),accent=editable)
        self.button('標準牌組',(217,y-35,144,42),lambda:self.select_settings_deck(True),accent=not editable)
        self.text('基礎波型與對局',65,y+18,25,CYAN)
        fields=[('基礎週期','period',1),('落點間隔','interval',.5),
                ('遊戲總長度','duration',1),('初始手牌','initial_hand',1),('手牌上限','hand_limit',1),
                ('預覽長度','preview',1),('巴掌次數','slaps',1),('打呼固定分','snore_score',1),('巴掌底數','slap_base',.01),('打呼回合得分','snore_turn_score',1)]
        for i,(label,key,step) in enumerate(fields):
            col=i%2;row=i//2
            x=65+col*590;yy=y+65+row*44
            self.text(label,x,yy+4,18)
            self.text(f'{config[key]:g}',x+250,yy+4,18,GOLD)
            self.button('-',(x+350,yy,42,32),lambda k=key,d=-step:self.adjust(k,d),enabled=editable)
            self.button('+',(x+400,yy,42,32),lambda k=key,d=step:self.adjust(k,d),enabled=editable)

    def card_settings(self,y=485):
        editable=self._settings_standard is None
        rows=self.settings_card_rows()
        self.draw_frame((40,y,1175,72+sum(row[3] for row in rows)))
        self.text('卡牌組成',65,y+18,25,CYAN)
        self.text(f'總張數 {sum(card["copies"] for _,card,_,_ in rows)}',1020,y+22,19,GOLD)
        yy=y+60
        for key,card,lines,height in rows:
            self.panel((60,yy,1135,height-3),(22,33,53),6)
            center=yy+(height-3)//2
            self.text(card['category'],75,center-9,17,CATEGORIES[card['category']])
            self.text(card['name'],165,center-10,18)
            for i,line in enumerate(lines):self.text(line,330,yy+7+i*22,15,MUTED)
            self.text(str(card['copies']),1045,center-10,18,GOLD)
            self.button('-',(1110,center-16,36,32),lambda k=key:self.adjust_copies(k,-1),enabled=editable)
            self.button('+',(1155,center-16,36,32),lambda k=key:self.adjust_copies(k,1),enabled=editable)
            yy+=height

    def achievements(self):
        self.page_heading('成就紀錄',65,40)
        self.text('僅限單人對戰解鎖。擊敗對手的成就須使用標準牌組。',65,104,18,MUTED)
        progress=Achievements(self.root/'saves/achievements.json').unlocked
        for i,(key,(name,description)) in enumerate(DEFINITIONS.items()):
            x=65+(i%2)*590
            y=151+(i//2)*120
            earned=key in progress
            self.draw_frame((x,y,555,110),(31,42,62) if earned else PANEL)
            self.text(name,x+22,y+15,24,GOLD if earned else TEXT)
            status='已解鎖' if earned else '未解鎖'
            status_width=self.assets.font(17,bold=True).size(self.tr(status))[0]
            self.text(status,x+531-status_width,y+20,17,CYAN if earned else MUTED)
            self.wrap(description,x+22,y+57,511,18,MUTED,max_lines=2)
        self.button('返回',(65,765,150,48),lambda:self.set_scene('menu'))

    def selected_wave_preview(self):
        if self.online:return self.online.preview()
        g=self.game
        key=(id(g),g.revision,g.x,g.y,self.selected)
        if key!=self._preview_key:
            self._preview_key=key
            self._preview_wave=g.preview_wave(self.selected)
        return self._preview_wave

    def view_player(self):
        if self.online:return self.online.role
        if self.lab_mode and self.lab_mode.kind in ('bot','pve'):
            return self.lab_mode.human_role
        # 補牌後的動畫播完前，同機對戰與教學仍停在出牌方的手牌。
        if self.card_anim is not None and self.card_anim.after_play:return self.card_anim.player
        return self.game.active

    def _battle_progress(self):
        duration=self.game.stat('duration')
        return 0.0 if duration<=0 else max(0.0,min(1.0,self.game.x/duration))

    def _battle_moon_position(self, inner):
        ratio=self._battle_progress()
        start_x=inner.right-22
        start_y=inner.bottom-22
        end_x=inner.left+22
        end_y=inner.bottom-22
        control_x=(start_x+end_x)/2
        apex_y=round(HEIGHT*.135)
        control_y=(4*apex_y-start_y-end_y)/2
        inverse=1-ratio
        moon_x=inverse**2*start_x+2*inverse*ratio*control_x+ratio**2*end_x
        moon_y=inverse**2*start_y+2*inverse*ratio*control_y+ratio**2*end_y
        return (round(moon_x),round(moon_y))

    def blackout_scope(self):
        if self.scene!='battle' or self.game is None:
            return None
        viewer=self.view_player()
        if self.game.stat('blackout',viewer):
            return viewer
        return None

    def _make_dream_sheep(self,jumping):
        scale=1.65
        sheep=pygame.Surface((106,80),pygame.SRCALPHA)
        def scaled(value):
            return round(value*scale)
        def scaled_point(point):
            return tuple(scaled(value) for value in point)
        def scaled_rect(values):
            return pygame.Rect(*(scaled(value) for value in values))

        leg_color=(71,85,105)
        legs=(
            ((23,26),(18,37)),((29,27),(25,38)),
            ((41,27),(38,38)),((47,26),(52,37)),
        ) if jumping else (
            ((23,26),(23,37)),((29,27),(29,38)),
            ((41,27),(41,38)),((47,26),(47,37)),
        )
        for start,end in legs:
            pygame.draw.line(sheep,leg_color,scaled_point(start),
                             scaled_point(end),scaled(3))
            pygame.draw.circle(sheep,leg_color,scaled_point(end),scaled(2))

        wool_rects=[
            pygame.Rect(16,14,28,20),
            pygame.Rect(15,13,14,14),
            pygame.Rect(20,8,14,14),
            pygame.Rect(28,6,14,14),
            pygame.Rect(36,9,14,14),
            pygame.Rect(40,15,14,14),
            pygame.Rect(30,20,14,14),
            pygame.Rect(46,18,10,10),
        ]
        wool_shape=pygame.Surface((106,80),pygame.SRCALPHA)
        inner_shape=pygame.Surface((106,80),pygame.SRCALPHA)
        for rect in wool_rects:
            scaled_shape=scaled_rect(rect)
            pygame.draw.ellipse(wool_shape,(255,255,255,255),scaled_shape)
            inner_rect=scaled_shape.inflate(-scaled(2),-scaled(2))
            pygame.draw.ellipse(inner_shape,(255,255,255,255),inner_rect)
        wool_mask=pygame.mask.from_surface(wool_shape)
        wool_outline=wool_mask.to_surface(
            setcolor=(100,116,139,255),unsetcolor=(0,0,0,0))
        sheep.blit(wool_outline,(0,0))
        inner_mask=pygame.mask.from_surface(inner_shape)
        wool_fill=inner_mask.to_surface(
            setcolor=(255,255,255,255),unsetcolor=(0,0,0,0))
        sheep.blit(wool_fill,(0,0))

        pygame.draw.ellipse(sheep,(71,85,105),scaled_rect((8,16,14,12)))
        pygame.draw.ellipse(sheep,(100,116,139),scaled_rect((17,14,7,4)))
        pygame.draw.ellipse(sheep,(255,255,255),scaled_rect((18,15,5,2)))
        pygame.draw.circle(sheep,(100,116,139),scaled_point((13,14)),scaled(5))
        pygame.draw.circle(sheep,(255,255,255),scaled_point((13,14)),scaled(4))
        pygame.draw.lines(sheep,(241,245,249),False,
                         [scaled_point(point) for point in
                          [(10,22),(12,23),(14,22)]],scaled(1))
        return sheep

    def _draw_dream_sheep(self,u_rect):
        ux,uy,uw,uh=u_rect
        frame_width=round(uw*.82)
        frame_height=round(uh*.58)
        frame_x=ux+round(uw*.09)
        frame_y=uy+round(uh*.25)
        if frame_width<self._dream_sheep_ground.get_width() or frame_height<=0:
            return
        frame=pygame.Surface((frame_width,frame_height),pygame.SRCALPHA)
        spacing=120
        interval=1800
        travel=uw*.64
        distance=(pygame.time.get_ticks()%interval)*spacing/interval
        while distance<travel:
            progress=distance/travel
            phase=distance/(3*spacing)*math.tau
            jump=abs(math.sin(phase))
            sheep_x=ux+uw*.82-distance
            sheep_y=(uy+uh*.54)-22*jump
            angle=math.cos(phase)*10
            if progress<.18:
                fade=progress/.18
            elif progress>.82:
                fade=(1-progress)/.18
            else:
                fade=1.0
            fade=max(0.0,min(1.0,fade))
            fade=fade*fade*(3-2*fade)
            sheep_sprite=(self._dream_sheep_jumping if jump>.12
                          else self._dream_sheep_ground)
            rotated=pygame.transform.rotate(sheep_sprite,angle)
            rotated.set_alpha(round(195*fade))
            frame.blit(rotated,rotated.get_rect(
                center=(round(sheep_x-frame_x),round(sheep_y-frame_y))))
            distance+=spacing
        self.canvas.blit(frame,(frame_x,frame_y))

    def draw_unknown_cloud(self,u_rect,sheep=True):
        u_rect=u_rect.move(0,-20)
        key=u_rect.size
        if self._angular_cloud_cache is None or self._angular_cloud_cache[0]!=key:
            w,h=key
            lower=self._make_angular_cloud(round(w*.53),round(h*.34),(197,205,220),8)
            main=self._make_angular_cloud(w,h,(219,225,236),8)
            upper=self._make_angular_cloud(round(w*.13),round(h*.13),(233,237,245),4,small=True)
            self._angular_cloud_cache=(key,lower,main,upper)
        _,lower,main,upper=self._angular_cloud_cache
        x,y,w,h=u_rect
        seconds=pygame.time.get_ticks()/1000
        drift=round(5*math.sin(seconds*.82))
        self.canvas.blit(lower,(round(x+w*.43+7*math.sin(seconds*.67+1.4)),round(y+h*.64)))
        self.canvas.blit(main,(x+drift,y-14))
        self.canvas.blit(upper,(round(x+w*.18+drift+3*math.sin(seconds*1.05-.8)),round(y+h*.08)))
        if sheep:self._draw_dream_sheep(u_rect.move(drift,4))

    def _make_angular_cloud(self,w,h,color,depth,small=False):
        w,h=max(1,w),max(1,h)
        stamp=pygame.Surface((w+2,h),pygame.SRCALPHA)
        if small:
            ridge=((0,.58),(.09,.39),(.27,.39),(.36,.19),(.65,.19),(.73,.39),
                   (.90,.39),(1,.61),(1,.81),(.91,1),(.09,1),(0,.81))
            pygame.draw.polygon(stamp,(255,255,255),
                                [(round(x*w),round(y*(h-1))) for x,y in ridge])
        else:
            for xf,yf,wf,hf,cut in ((.01,.39,.39,.51,.13),(.18,.20,.43,.69,.15),
                                    (.40,.10,.47,.77,.17),(.66,.33,.35,.54,.12)):
                l,t=round(w*xf),round(h*yf)
                r,b=l+round(w*wf),t+round(h*hf)
                c=min(round(h*cut),(r-l)//2,(b-t)//2)
                pygame.draw.polygon(stamp,(255,255,255),
                    [(l+c,t),(r-c,t),(r,t+c),(r,b-c),(r-c,b),(l+c,b),(l,b-c),(l,t+c)])
        mask=pygame.mask.from_surface(stamp)
        art=pygame.Surface((stamp.get_width()+depth,stamp.get_height()+depth+1),pygame.SRCALPHA)
        for dx,dy,ink in ((depth,depth+1,(13,16,26)),(depth//2,depth//2+1,(104,114,130)),(0,0,color)):
            art.blit(mask.to_surface(setcolor=(*ink,255),unsetcolor=(0,0,0,0)),(dx,dy))
        outline=mask.outline()
        if len(outline)>2:
            pygame.draw.lines(art,(156,166,181),True,outline,2 if small else 3)
        return art

    def draw_graph(self):
        g=self.game
        viewer=self.view_player()
        anim=self.card_anim
        visible_range=g.stat('preview',viewer)
        if anim is not None and not anim.after_play:
            visible_range+=anim.preview_bonus  # 動畫期間先露出出牌後的範圍，播完時雲不會再移動
        self.unknown_rect=None
        wave_blackout=self.blackout_scope() is not None
        rect=pygame.Rect(32,120,1216,304)
        inner=pygame.Rect(rect.left+18,rect.top+48,rect.width-36,rect.height-72)
        self.translucent_rect(rect.move(5,8),(8,10,23),150,14)
        moon_x,moon_y=self._battle_moon_position(inner)
        self.canvas.blit(self.battle_moon_image,
                         self.battle_moon_image.get_rect(center=(moon_x,moon_y)))
        self.translucent_rect(rect,PANEL,115,14)
        anchor=inner.centerx
        pps=52
        left_x=self.camera_x-(anchor-inner.left)/pps
        show_cloud=not self.tutorial or bool(
            self.tutorial.lesson and self.tutorial.lesson.get('show_unknown_cloud'))
        visible_end=g.stat('duration')
        if show_cloud:
            visible_end=min(visible_end,self.camera_x+visible_range)
        preview=self.selected_wave_preview()
        preview_samples=[]
        samples=[]
        for px in range(inner.left,inner.right,3):
            x=left_x+(px-inner.left)/pps
            if 0<=x<=visible_end:
                samples.append((px,x,g.wave.value(x)))
                if preview is not None and x>=g.x:
                    preview_samples.append((px,x,preview.value(x)))
        max_y=max([g.config['amplitude']*1.6,abs(g.y)*1.15]
                  +[abs(y)*1.1 for _,_,y in samples]
                  +[abs(y)*1.1 for _,_,y in preview_samples])
        scale=(inner.height/2-12)/max_y
        cy=inner.centery
        self.score_graph_geometry=(inner,left_x,pps,scale,cy)
        band=g.config['amplitude']*scale
        hidden_start=max(inner.left,min(inner.right,anchor+visible_range*pps))
        self._graph_glow_points=[]
        for point in g.points:
            px=inner.left+(point['x']-left_x)*pps
            py=cy-point['y']*scale
            if point['x']<=self.camera_x+1e-8 and inner.collidepoint(px,py):
                position=(round(px),round(py))
                self._graph_glow_points.append(position)
        marker_y=g.wave.value(self.camera_x) if self.camera_moving() else g.y
        marker_py=cy-marker_y*scale
        marker_position=(round(anchor),round(marker_py))
        self._graph_glow_points.append(marker_position)
        self._graph_glow_points=list(dict.fromkeys(self._graph_glow_points))
        if not wave_blackout:
            self.translucent_rect(
                pygame.Rect(inner.left,cy-band,inner.width,band*2),
                (29,56,64),115)
            for sign in (-1,1):
                yy=cy-sign*band
                pygame.draw.line(
                    self.canvas,(92,132,118),(inner.left,yy),(inner.right,yy),1)
                self.text(f'{sign*g.config["amplitude"]:+g}',
                          inner.left+5,yy-21,15,(141,187,153))
            pygame.draw.line(self.canvas,LINE,(inner.left,cy),(inner.right,cy))
            self.text('0',inner.left+5,cy+2,14,MUTED)
            for n in range(math.floor(left_x),
                           math.ceil(left_x+inner.width/pps)+1):
                px=inner.left+(n-left_x)*pps
                if inner.left<=px<=inner.right and n>=0:
                    pygame.draw.line(
                        self.canvas,(34,48,72),(px,inner.top),(px,inner.bottom),1)
                    self.text(str(n),px-4,inner.bottom+4,13,MUTED)
            last=None
            for px,x,y in samples:
                py=cy-y*scale
                if last and px-last[0]<=4:
                    pygame.draw.line(
                        self.canvas,CYAN if x>self.camera_x else (116,149,185),
                        last[:2],(px,py),3)
                last=(px,py,x)
            last=None
            for index,(px,x,y) in enumerate(preview_samples):
                py=cy-y*scale
                if last and px-last[0]<=4 and index%5<3:
                    pygame.draw.line(self.canvas,PREVIEW,last,(px,py),4)
                last=(px,py)
            for point in g.points:
                px=inner.left+(point['x']-left_x)*pps
                py=cy-point['y']*scale
                if point['x']<=self.camera_x+1e-8 and inner.collidepoint(px,py):
                    position=(round(px),round(py))
                    pygame.draw.circle(
                        self.canvas,CYAN if point['player']==0 else CORAL,
                        position,5)
            pygame.draw.circle(self.canvas,GOLD,marker_position,8)
            label=f'{marker_y:+.1f}'
            font=self.assets.font(17,bold=True)
            label_width,label_height=font.size(label)
            label_x=max(inner.left+8,anchor-14-label_width)
            label_y=max(
                inner.top+4,
                min(inner.bottom-label_height-4,marker_py-label_height-8))
            self.panel((label_x-4,label_y-2,label_width+8,label_height+4),BG,5)
            self.text(label,label_x,label_y,17,GOLD)
            if self.tutorial:
                self.tutorial.draw_graph_hint(
                    inner,left_x,pps,scale,cy,preview)
                pygame.draw.line(
                    self.canvas,GOLD,(anchor,inner.top),(anchor,inner.bottom),1)
            end_px=inner.left+(g.stat('duration')-left_x)*pps
            if inner.left<=end_px<=inner.right:
                pygame.draw.line(
                    self.canvas,CORAL,(end_px,inner.top),(end_px,inner.bottom),2)
                self.text('終點',min(end_px+5,inner.right-50),inner.top+4,16,CORAL)
        if show_cloud and anim is not None:
            anim.draw_under_cloud(self.canvas,anim.progress())
        if show_cloud and hidden_start<inner.right:
            unknown_rect=pygame.Rect(hidden_start,inner.top,
                                     inner.right-hidden_start,inner.height)
            self.unknown_rect=unknown_rect
            self.draw_unknown_cloud(unknown_rect)

    def boundaries(self):
        boundaries=set()
        for start,effects in self.game.wave.versions:
            if math.isfinite(start): boundaries.add(start)
            boundaries.update(e.end for e in effects if e.end is not None)
        return boundaries

    def battle(self):
        g=self.game
        self._hand_card_rects={}
        timing=f'x = {g.x:g} / {g.stat("duration"):g}    間隔 {g.stat("interval",g.active):g}'
        deck=f'牌堆 {len(g.draw_pile)}  棄牌 {len(g.discard)}'
        timing,deck=self.tr(timing),self.tr(deck)
        timing_x=56
        font=self.assets.font(19,bold=True)
        deck_x=max(325,timing_x+font.size(timing)[0]+28)
        edge=deck_x+font.size(deck)[0]+19
        tab=[(43,421),(edge+11,421),(edge,432),(edge,452),
             (edge-9,461),(52,461),(43,452)]
        pygame.draw.polygon(self.canvas,(32,25,56),[(x+3,y+4) for x,y in tab])
        pygame.draw.polygon(self.canvas,(22,34,57),tab)
        pygame.draw.lines(self.canvas,(75,95,126),False,tab[1:]+tab[:1],2)
        self.draw_graph()
        self.draw_frame(pygame.Rect(28,11,410,105),(22,35,58))
        self.draw_hand_corners(pygame.Rect(235,531,975,295))
        viewer=self.view_player()
        if self.tutorial and not self.tutorial.current.get('show_opponent'):
            viewer=self.tutorial.role
        my_turn=viewer==g.active
        arriving=my_turn and self.camera_moving()
        expression='sleep'
        if my_turn and not arriving:
            expression='snorer_idle' if viewer==0 else 'idle'
            if g.phase=='cards':
                expression='cards'
                if (not self.camera_moving()
                        and (not self.online or self.online.my_turn())
                        and (not self.tutorial or self.tutorial.button_enabled('出牌並補滿'))
                        and (not self.lab_mode or self.lab_mode.kind!='replay')
                        and pygame.Rect(CARD_ACTION_RECTS['play']).collidepoint(self.mouse())):
                    expression='mischief'
        elif self.blackout_scope() is None:
            opponent_y=g.y
            if arriving:
                previous=g.points[-2] if len(g.points)>=2 else None
                opponent_y=previous['y'] if previous and previous['player']!=viewer else 0
            reaction_height=opponent_y if viewer==0 else abs(opponent_y)
            if reaction_height>g.config['amplitude']:
                expression='surprised'
        if my_turn and not arriving and viewer==0 and g.phase=='action':
            turn_events=takewhile(lambda event:event['turn']==g.turn,reversed(g.events))
            if any(event['type']=='snore_scored' for event in turn_events):
                expression='score'
        avatar_role=viewer
        hold=self._avatar_card_hold
        if hold:
            game_id,actor,played_turn=hold
            awaiting_host=self.online and self.online.pending and g.turn==played_turn
            moving_to_opponent=g.turn==played_turn+1 and self.camera_moving()
            if game_id==g.id and (awaiting_host or moving_to_opponent):
                avatar_role,expression=actor,'mischief'
            else:
                self._avatar_card_hold=None
        if not self.tutorial:
            self.draw_player_avatar(avatar_role,expression)
        color=CYAN if g.active==0 else CORAL
        self.battle_status_text(f'{ROLES[g.active]} 的回合',22,29,color)
        self.battle_status_text(f'第 {g.turn} 回合  /  {self.tr(PHASES[g.phase])}',64,18,MUTED)
        self.draw_battle_score()
        self.button('主選單',(1130,25,110,42),lambda:self.set_scene('menu'))
        if self.online:self.online.banner()
        if self.lab_mode: self.lab_mode.banner()
        self.text(timing,timing_x,432,19,GOLD)
        self.text(deck,deck_x,432,19,GOLD)
        if viewer==1:
            badge=self.slap_badge_rect()
            if self.lab_mode and self.lab_mode.kind=='replay':
                badge.right=1235
            face=self.draw_arcade_button(badge,(45,35,53),(202,123,118),(43,27,62),False)
            label=self.fitted_text(f'巴掌剩餘 {g.slaps_left} 次',21,face.width-12,CORAL)
            self.canvas.blit(label,label.get_rect(center=face.center))
        if self.online and not self.online.my_turn():
            self.online.controls()
        elif self.lab_mode and self.lab_mode.kind=='replay':
            self.lab_mode.controls()
        elif (self.camera_moving() or (self.lab_mode and self.lab_mode.is_bot_turn())
              or (self.tutorial and self.tutorial.hidden_opponent())):
            self.draw_opponent_waiting()
        elif g.phase=='landing':
            self.text('從上一個位置前進，再取得波形上的落點。',48,480,20)
            self.button('落點',(1010,472,225,50),lambda:self.command('land'),accent=True)
        elif g.phase=='action':
            if g.active==0:
                self.button('取得分數',(45,475,150,46),lambda:self.command('score'),g.eligible(),True)
                selected=next((c for c in g.players[0].hand if c.uid==self.selected),None)
                can_exchange=g.eligible() and selected is not None and not g.card_locked(0,selected.uid)
                self.button('棄 1 抽 2',(205,475,150,46),lambda:self.command('action_exchange'),can_exchange,
                            accent=True,disabled_ready=g.eligible())
            else:
                self.button('打巴掌！',(45,475,225,46),lambda:self.command('slap'),g.eligible(),True)
            self.button('前往出牌階段',(1010,475,225,46),self.request_cards_phase,accent=True)
        elif g.phase=='cards':
            selected=next((c for c in g.players[g.active].hand if c.uid==self.selected),None)
            can_play=selected is not None and not g.card_locked(g.active,selected.uid)
            self.button('出牌並補滿',CARD_ACTION_RECTS['play'],lambda:self.command('play'),can_play,True)
            self.button('棄 1 抽 2',CARD_ACTION_RECTS['discard'],lambda:self.command('discard'),can_play)
            self.button('略過出牌',CARD_ACTION_RECTS['skip'],lambda:self.command('skip'))
        elif g.phase=='handoff':
            self.text(f'交給 {ROLES[g.active]} 操作；不遮手牌。',45,482,20,color)
            self.button('開始此回合',(1010,475,225,46),lambda:self.command('next'),accent=True)
        elif g.phase=='ended':
            a,b=[p.score for p in g.players]
            result='平手' if a==b else ROLES[0 if a>b else 1]+' 獲勝'
            self.text('對局結束：'+result,48,480,27,GOLD)
            self.button('再玩一場',(1010,475,225,46),self.restart_match,accent=True)
        hidden_tutorial=bool(self.tutorial and self.tutorial.hidden_opponent())
        if self.card_anim is not None and self.card_anim.after_play:
            self.draw_hand()  # 已換對手行動，但補牌動畫要畫在出牌方看得到的手牌上
        elif hidden_tutorial:
            self._card_visual_hover=None
        else:
            self.draw_hand()
        if not hidden_tutorial:self.draw_details()
        if self.lab_mode and self.lab_mode.kind=='pve':
            computer=1-self.lab_mode.human_role
            if g.stat('blackout',computer):
                avatar_x=105 if computer==0 else 1175
                hint='摸黑中...'
                hint_width=self.assets.font(14,bold=True).size(self.tr(hint))[0]
                self.text(hint,avatar_x-hint_width//2,542,14,(142,213,181))

    def draw_opponent_waiting(self):
        self.text('對手思考中...',48,480,21,CYAN)

    def draw_battle_score(self):
        score=self.tr(f'巴掌 {self.game.players[1].score}  :  {self.displayed_snore_score()} 打呼')
        size=36
        while size>18 and self.assets.font(size,bold=True).size(score)[0]>280:
            size-=1
        width=self.assets.font(size,bold=True).size(score)[0]
        self.text(score,(WIDTH-width)//2,30,size,(255,240,169),bold=True)

    @staticmethod
    def slap_badge_rect():
        return pygame.Rect(365,475,186,46)

    def draw_player_avatar(self,role,expression='idle',*,center=None,transition=None,
                           head_angle=0,head_offset=(0,0)):
        cx,cy=center if center is not None else (116,732)
        depth=(8,9,17)
        now=pygame.time.get_ticks()
        game_id=self.game.id if self.game is not None else None
        state=self._avatar_expression_state
        if center is not None:
            previous,elapsed=transition if transition is not None else (expression,340)
            state=(game_id,expression,previous,now-max(0,elapsed))
        elif state is None or state[0]!=game_id:
            state=(game_id,expression,expression,now-340)
            self._avatar_sway_start=now+random.randint(800,1400)
        elif state[1]!=expression:
            state=(game_id,expression,state[1],now)
        if center is None:
            self._avatar_expression_state=state
        elapsed=now-state[3]
        face=self.player_avatar_expression(state[2] if elapsed<140 else expression)
        stretch=0
        drop=0
        if elapsed<140:
            progress=elapsed/140
            stretch=-.15*math.sin(math.pi*progress)
            face=face.copy()
            face.set_alpha(round(255*(1-progress)))
            drop=round(30*progress**2)
        elif elapsed<340:
            progress=(elapsed-140)/200
            stretch=.23*math.sin(2*math.pi*progress)*(1-progress)**.6
            scale=.55+.45*progress+.39*math.sin(math.pi*progress)
            face=pygame.transform.smoothscale(face,(max(1,round(face.get_width()*scale)),
                                                   max(1,round(face.get_height()*scale))))
            face.set_alpha(round(255*min(1,.3+4*progress)))

        if role==1:
            bottom=cy+26
            half_width=round(37*(1-stretch*.55))
            body=[(cx,bottom-round(59*(1+stretch))),
                  (cx+half_width,bottom),(cx-half_width,bottom)]
            pygame.draw.polygon(self.canvas,depth,[(x+8,y+10) for x,y in body])
            pygame.draw.polygon(self.canvas,(144,72,85),[(x+4,y+6) for x,y in body])
            pygame.draw.polygon(self.canvas,(252,144,85),body)
            pygame.draw.lines(self.canvas,(255,185,158),True,body,2)
        else:
            body=pygame.Rect(0,0,round(62*(1-stretch*.55)),round(62*(1+stretch)))
            body.midbottom=(cx,cy+31)
            if not stretch:
                pygame.draw.circle(self.canvas,depth,(cx+8,cy+10),31)
                pygame.draw.circle(self.canvas,(36,108,111),(cx+4,cy+6),31)
                pygame.draw.circle(self.canvas,(72,216,170),(cx,cy),31)
                pygame.draw.circle(self.canvas,(151,240,205),(cx,cy),31,2)
            else:
                pygame.draw.ellipse(self.canvas,depth,body.move(8,10))
                pygame.draw.ellipse(self.canvas,(36,108,111),body.move(4,6))
                pygame.draw.ellipse(self.canvas,(72,216,170),body)
                pygame.draw.ellipse(self.canvas,(151,240,205),body,2)

        layer=pygame.Surface((126,70),pygame.SRCALPHA)
        bubble=[(1,7),(9,1),(113,1),(119,7),(119,42),(113,48),
                (70,48),(61,59),(52,48),(9,48),(1,42)]
        for dx,dy,color in ((6,10,depth),(4,6,(164,125,106)),(0,0,(255,226,195))):
            pygame.draw.polygon(layer,color,[(x+dx,y+dy) for x,y in bubble])
        pygame.draw.lines(layer,(255,243,222),True,bubble,2)
        layer.set_clip(pygame.Rect(3,3,114,44))
        layer.blit(face,face.get_rect(center=(61,24+drop)))
        layer.set_clip(None)
        layer_rect=layer.get_rect(topleft=(cx-61,cy-114+round(3*math.sin(now/470))))
        sway=(now-self._avatar_sway_start)/830 if center is None else 0
        if sway>=1:
            self._avatar_sway_start=now+random.randint(6400,7800)
        if 0<sway<1:
            head_angle+=8*math.sin(math.tau*sway)*math.sin(math.pi*sway)
        if head_angle:
            pivot=pygame.Vector2(cx,cy)
            head_center=pivot+(pygame.Vector2(layer_rect.center)-pivot).rotate(-head_angle)
            layer=pygame.transform.rotate(layer,head_angle)
            layer_rect=layer.get_rect(center=head_center)
        layer_rect.move_ip(round(head_offset[0]),round(head_offset[1]))
        self.canvas.blit(layer,layer_rect)

    def player_avatar_expression(self,expression):
        face=self.assets.images.get(f'avatar_{expression}')
        if face is None:
            fallback={'idle':'(´_ゝ`)','snorer_idle':'( º﹃º )',
                      'sleep':'(ᴗ˳ᴗ)','score':'(ﾟ3ﾟ)～♪','surprised':'Σ(°Д°;',
                      'cards':'( ｰ̀εｰ́ )','mischief':'(｀▽´)',
                      'glitch_0':'（呼……嚕）','glitch_1':'（噗呼呼！）',
                      'glitch_2':'（再睡一下）','glitch_3':'（ㄚㄚ喔喔）',
                      'opening_angry':'(#｀皿´)'}
            size=17 if expression.startswith('glitch_') else 21
            face=self.assets.font(size,bold=True).render(self.tr(fallback[expression]),True,(49,32,43))
            if expression in ('surprised','cards'):
                face=pygame.transform.flip(face,True,False)
        return face

    def card_details_rect(self):
        return pygame.Rect(970,540,225,275)

    @staticmethod
    def hand_viewport():
        return pygame.Rect(295,566,610,195)

    def draw_hand(self):
        g=self.game
        viewer=self.view_player()
        if self._hand_viewer is not None and viewer!=self._hand_viewer:
            self._hand_offsets[self._hand_viewer]=self.hand_offset
            self.hand_offset=self._hand_offsets.get(viewer,0)
        self._hand_viewer=viewer
        hand=g.players[viewer].hand
        bold=True
        viewport=self.hand_viewport()
        self.text(f'{ROLES[viewer]} 手牌 {len(hand)} / 上限 {g.stat("hand_limit",viewer)}',
                  viewport.left,540,19,bold=bold)
        self.text('滾輪／左右箭頭捲動',viewport.left+410,542,15,MUTED,bold=bold)
        self.hand_offset=min(self.hand_offset,max(0,len(hand)-4))
        self.button('‹',(viewport.left-40,625,30,56),lambda:self.scroll_hand(-1),self.hand_offset>0)
        self.button('›',(viewport.right+15,625,30,56),lambda:self.scroll_hand(1),self.hand_offset+4<len(hand))
        # 四張完整手牌；前後仍有牌時，在左右邊界各露出局部。
        selected_lift=10
        previous_clip=self.canvas.get_clip()
        mouse=self.mouse()
        hovered_card=None
        self.canvas.set_clip(viewport.clip(previous_clip))
        try:
            first=max(0,self.hand_offset-1)
            last=min(len(hand),self.hand_offset+5)
            for index in range(first,last):
                card=hand[index]
                i=index-self.hand_offset
                anim=self.card_anim
                if anim is not None and anim.hide_card and card.uid==anim.card_uid:
                    continue  # 出牌動畫期間藏起被打出的牌，其他牌位置不變
                definition=g.catalog[card.definition]
                selected=card.uid==self.selected
                rect=pygame.Rect(viewport.left+44+i*134,576-(selected_lift if selected else 0),120,185)
                hit_rect=rect.clip(viewport)
                self.panel(rect,(43,62,82) if selected else PANEL)
                accent=CATEGORIES[definition['category']]
                upcoming=(self.lab_mode is not None and self.lab_mode.kind=='replay'
                          and self.lab_mode.upcoming_uid==card.uid)
                border=GOLD if upcoming else accent if selected else LINE
                pygame.draw.rect(self.canvas,border,rect,3 if upcoming else 2,border_radius=14)
                title=self.fitted_text(definition['name'],22,104,minimum=13)
                if has_card_visual(card.definition):
                    hover_elapsed=None
                    if hit_rect.collidepoint(mouse):
                        now=pygame.time.get_ticks()
                        previous=self._card_visual_hover
                        started=previous[1] if previous and previous[0]==card.uid else now
                        hovered_card=(card.uid,started)
                        hover_elapsed=(now-started)*.001
                    title_rect,icon_rect=compute_card_visual_layout(
                        rect,title.get_size())
                    render_card_visual(
                        self.canvas,
                        card.definition,
                        icon_rect,
                        accent,
                        hover_elapsed=hover_elapsed,
                        landing_height=g.y,
                    )
                else:
                    title_rect=title.get_rect(center=rect.center)
                self.canvas.blit(title,title_rect)
                locked=g.card_locked(self.view_player(),card.uid)
                if locked:
                    cover=pygame.Surface(rect.size,pygame.SRCALPHA)
                    cover.fill((85,8,18,145))
                    self.canvas.blit(cover,rect)
                    red=(130,24,36)
                    pygame.draw.line(self.canvas,red,(rect.left+18,rect.top+24),(rect.right-18,rect.bottom-24),8)
                    pygame.draw.line(self.canvas,red,(rect.right-18,rect.top+24),(rect.left+18,rect.bottom-24),8)
                self._hand_card_rects[card.uid]=hit_rect
                if not locked:self.buttons.append((hit_rect,lambda uid=card.uid,index=index:self.select_hand(uid,index)))
        finally:
            self._card_visual_hover=hovered_card
            self.canvas.set_clip(previous_clip)

    def select_hand(self,uid,index):
        if self.game.card_locked(self.view_player(),uid):return
        if self.tutorial and not self.tutorial.allow_selection(uid):return
        if index<self.hand_offset:
            self.hand_offset=index
        elif index>=self.hand_offset+4:
            self.hand_offset=index-3
        self.select(uid)
        if self.selected is not None:
            self.assets.sound('card_select')

    def select(self,uid):
        if self.game.card_locked(self.view_player(),uid):return
        if self.tutorial and not self.tutorial.allow_selection(uid):return
        self.selected=None if self.selected==uid else uid
        self.detail_scroll=0
        if self.tutorial:self.tutorial.after_select()


    def selected_details(self):
        g=self.game
        player=g.players[self.view_player()]
        card=next((c for c in player.hand if c.uid==self.selected),None)
        if card and not g.card_locked(self.view_player(),card.uid):
            return g.catalog[card.definition]
        return None

    def description_lines(self,text,width=193,size=19,*,bold=False):
        text=self.tr(text)
        if self.preferences['language']=='en':
            font=self.assets.font(size,bold=bold)
            lines=[]
            for paragraph in text.split('\n'):
                line=''
                for word in paragraph.split():
                    combined=f'{line} {word}' if line else word
                    if line and font.size(combined)[0]>width:
                        lines.append(line)
                        line=word
                    else:
                        line=combined
                    while line and font.size(line)[0]>width:
                        end=1
                        while end<len(line) and font.size(line[:end+1])[0]<=width:end+=1
                        lines.append(line[:end])
                        line=line[end:]
                if line:lines.append(line)
            return lines
        lines=[]; line=''
        font=self.assets.font(size,bold=bold)
        for char in text:
            if char=='\n' or font.size(line+char)[0]>width:
                lines.append(line); line='' if char=='\n' else char
            else: line+=char
        if line: lines.append(line)
        return lines

    def draw_details(self):
        panel=self.card_details_rect()
        self.panel(panel)
        heading=self.tr('卡牌說明')
        heading_size=20
        bold=True
        heading_width,heading_height=self.assets.font(heading_size,bold=bold).size(heading)
        heading_y=panel.top+12
        self.text(heading,panel.centerx-heading_width//2,heading_y,heading_size,MUTED,bold=bold)
        rows=[]
        definition=self.selected_details()
        if definition is None:
            lines=self.description_lines('點選手牌，查看完整效果。',size=21,bold=bold)
            rows.extend((line,21,MUTED) for line in lines)
        else:
            name=self.tr(definition['name'])
            name_size=24
            while name_size>13 and self.assets.font(name_size,bold=True).size(name)[0]>panel.width-26:
                name_size-=1
            rows.append((name,name_size,CATEGORIES[definition['category']]))
            lines=self.description_lines(definition['description'],bold=bold)
            self.detail_scroll=max(0,min(self.detail_scroll,max(0,len(lines)-6)))
            rows.extend((line,19,TEXT) for line in lines[self.detail_scroll:self.detail_scroll+6])
            if len(lines)>6:
                rows.append((f'滾輪閱讀 {self.detail_scroll+1}/{len(lines)-5}',14,MUTED))
        sizes=[self.assets.font(size,bold=bold).size(text) for text,size,_ in rows]
        gap=5
        block_height=sum(h for _,h in sizes)+gap*(len(rows)-1)
        body_top=heading_y+heading_height+8
        y=body_top+(panel.bottom-12-body_top-block_height)//2
        for (text,size,color),(width,height) in zip(rows,sizes):
            self.text(text,panel.centerx-width//2,y,size,color,bold=bold)
            y+=height+gap

    def draw_blackout_overlay(self):
        if self.blackout_scope() is None:
            return
        g=self.game
        now=pygame.time.get_ticks()

        dark_surf=pygame.Surface((WIDTH,HEIGHT),pygame.SRCALPHA)
        wave_rect=pygame.Rect(32,120,1216,304)
        blackout_color=(3,5,12,250)
        dark_surf.fill(blackout_color)
        mouse_x,mouse_y=self.mouse()
        mx,my=round(mouse_x),round(mouse_y)
        spotlight_pos=self.spotlight_mask.get_rect(center=(mx,my)).topleft
        dark_surf.blit(self.spotlight_mask,spotlight_pos,
                       special_flags=pygame.BLEND_RGBA_SUB)
        pygame.draw.rect(dark_surf,blackout_color,wave_rect)
        self.canvas.blit(dark_surf,(0,0))
        glow=self.spotlight_glow.copy()
        glow_rect=pygame.Rect(spotlight_pos,self.spotlight_glow.get_size())
        overlap=wave_rect.clip(glow_rect)
        if overlap:
            pygame.draw.rect(
                glow,(0,0,0,0),overlap.move(-spotlight_pos[0],
                                             -spotlight_pos[1]))
        self.canvas.blit(glow,spotlight_pos)

        glow_layer=pygame.Surface((WIDTH,HEIGHT),pygame.SRCALPHA)
        pulse=.78+.22*(.5+.5*math.sin(now/420))
        outer_alpha=round(45*pulse)
        center_alpha=round(130*pulse)
        for x,y in self._graph_glow_points:
            pygame.draw.circle(glow_layer,(118,225,190,outer_alpha),(x,y),11)
            pygame.draw.circle(glow_layer,(207,239,157,center_alpha),(x,y),3)
        for rect in self._hand_card_rects.values():
            pygame.draw.rect(glow_layer,(100,210,190,45),rect,1,
                             border_radius=14)
        for rect,_ in self.buttons:
            pygame.draw.rect(glow_layer,(100,210,190,35),rect,1,
                             border_radius=8)
        self.canvas.blit(glow_layer,(0,0))

    def reset_hand_scroll(self):
        self.hand_offset=0
        self._hand_offsets={}
        self._hand_viewer=None

    def keep_hand_selection(self,previous_viewer):
        viewer=self.view_player()
        if (self.selected is not None and viewer==previous_viewer
                and any(card.uid==self.selected for card in self.game.players[viewer].hand)
                and not self.game.card_locked(viewer,self.selected)):
            return
        self.selected=None
        self.detail_scroll=0

    def scroll_hand(self,delta): self.hand_offset=max(0,self.hand_offset+delta)
    def toggle_log(self): self.log_open=not self.log_open

    def log_panel(self):
        # 模態紀錄視窗：開啟時不讓底下按鈕誤觸。
        self.buttons=[]
        shade=pygame.Surface((WIDTH,HEIGHT),pygame.SRCALPHA)
        shade.fill((0,0,0,190)); self.canvas.blit(shade,(0,0))
        self.draw_frame((70,60,1140,725))
        self.text('事件紀錄 / DEBUG',100,83,28,CYAN)
        self.text(f'對局 {self.game.id[:12]}  seed {self.game.seed}  revision {self.game.revision}',100,129,17,MUTED)
        recent=[e for e in self.game.events if e['type'] in EVENT_NAMES][-19:]
        for i,event in enumerate(recent):
            player=ROLES[event['player']]
            name=EVENT_NAMES[event['type']]
            detail=''
            if 'card_id' in event: detail=self.game.catalog[event['card_id']]['name']
            if 'points' in event: detail+=f' +{event["points"]} 分'
            if event['type']=='cards_drawn': detail=f'{len(event["cards"]) if "cards" in event else event["count"]} 張'
            self.text(f'#{event["seq"]:03}  x={event["x"]:5.1f}  {player}  {name}  {detail}',100,175+i*27,17)
        self.text('此處僅顯示公開事件與自己的抽牌結果。' if self.online else '詳細參數與抽牌結果均保存在 saves/logs，可用於追查規則。',100,710,17,MUTED)
        self.button('關閉 F3',(990,724,180,42),self.toggle_log)

    def draw_scene(self):
        self.canvas.fill(BG)
        self.draw_shared_night_background()
        {'menu':self.menu,'setup':self.settings,'settings':self.settings,
         'achievements':self.achievements,'battle':self.battle,'lab':self.lab_menu.draw,'tutorial':self.tutorial_intro,'singleplayer':self.singleplayer,'online':lambda:self.online.draw(),
         'opening':lambda:self.opening.draw(self)}[self.scene]()
        if self.page_guide and self.page_guide.page==self.scene:self.page_guide.draw(self)
        if self.reset_confirmation:self.draw_reset_confirmation()
        if self.scene=='battle': self.draw_blackout_overlay()
        if self.scene=='battle' and self.card_anim is not None:
            self.card_anim.draw(self.canvas,self.card_anim.progress())
            if self.card_anim.finished():self.finish_card_animation()
        overlays=self.scene=='battle' and self.slap_anim is None  # 打巴掌動畫淡出時還不顯示橫幅
        if overlays and self.tutorial:self.tutorial.draw_overlay()
        if overlays and self.online:self.online.draw_turn_notice()
        if overlays and self.lab_mode and self.lab_mode.kind=='pve':self.lab_mode.draw_turn_notice()
        if self.scene=='battle':self.draw_snore_score_animation()
        if self.scene=='battle' and self.log_open: self.log_panel()
        self.draw_cards_confirmation()
        self._battle_frame_id=self.game.id if self.scene=='battle' and self.game else None

    def render(self):
        if self.scene!='battle':
            self._card_visual_hover=None
        if self.online:self.online.tick()
        if self.slap_anim is not None and self.slap_anim.finished(pygame.time.get_ticks()):self.finish_slap_animation()
        animating=self.card_anim is not None or self.slap_anim is not None
        # 動畫播完前，教學劇本與電腦先不行動。
        if self.tutorial and self.scene=='battle' and not animating:self.tutorial.tick()
        if self.scene=='battle' and self.lab_mode and (not animating or getattr(self.lab_mode,'background',None) is not None): self.lab_mode.tick()
        wave_y=self.game.y if self.scene=='battle' and self.game and self.blackout_scope() is None else None
        self.assets.music.set_wave(wave_y)
        self.buttons=[]
        self.button_texts=[]
        if self.slap_anim is None:self.update_camera()
        # 結算演出會蓋滿畫布，不必再畫底下的對局。
        if self.slap_anim is not None:
            now=pygame.time.get_ticks()
            if self.slap_anim.revealing(now):self.draw_scene()
            self.buttons=[]
            self.slap_anim.play(self.canvas,now)
        elif self.sync_match_ending() is None:
            self.draw_scene()
        else:self.card_anim=None
        ending_active=self.draw_match_ending()
        if not ending_active and self.message and pygame.time.get_ticks()<self.message_until:
            top=785 if self.match_ending is not None else 7  # 結算時放在比分下方，不擋標題
            self.draw_frame((300,top,680,46))
            font=self.assets.font(18,bold=True)
            notice=self.tr(self.message)
            if font.size(notice)[0]>644:
                while font.size(notice+'…')[0]>644:notice=notice[:-1]
                notice+='…'
            self.text(notice,318,top+11,18,GOLD)
        sw,sh=self.screen.get_size()
        ratio=min(sw/WIDTH,sh/HEIGHT)
        size=(max(1,int(WIDTH*ratio)),max(1,int(HEIGHT*ratio)))
        self.viewport=pygame.Rect((sw-size[0])//2,(sh-size[1])//2,*size)
        self.screen.fill((8,12,22))
        if self.viewport.x>0:
            left_edge=self.canvas.subsurface((0,0,1,HEIGHT))
            right_edge=self.canvas.subsurface((WIDTH-1,0,1,HEIGHT))
            self.screen.blit(pygame.transform.smoothscale(left_edge,(self.viewport.x,sh)),(0,0))
            right_x=self.viewport.right
            self.screen.blit(pygame.transform.smoothscale(right_edge,(sw-right_x,sh)),(right_x,0))
        elif self.viewport.y>0:
            top_edge=self.canvas.subsurface((0,0,WIDTH,1))
            bottom_edge=self.canvas.subsurface((0,HEIGHT-1,WIDTH,1))
            self.screen.blit(pygame.transform.smoothscale(top_edge,(sw,self.viewport.y)),(0,0))
            bottom_y=self.viewport.bottom
            self.screen.blit(pygame.transform.smoothscale(bottom_edge,(sw,sh-bottom_y)),(0,bottom_y))
        self.screen.blit(pygame.transform.smoothscale(self.canvas,size),self.viewport)
        pygame.display.flip()

    def handle(self,event):
        if self.reset_confirmation:
            if event.type==pygame.KEYDOWN and event.key==pygame.K_ESCAPE:self.cancel_reset()
            if event.type in (pygame.KEYDOWN,pygame.MOUSEWHEEL,pygame.TEXTINPUT):return
        if self.page_guide:
            if event.type==pygame.KEYDOWN and event.key==pygame.K_ESCAPE:
                self.finish_page_guide();return
            if event.type in (pygame.KEYDOWN,pygame.MOUSEWHEEL,pygame.TEXTINPUT):return
        if self.online and self.online.handle(event):return
        ending=self.sync_match_ending()
        if ending is not None and event.type!=pygame.QUIT:
            if ending.playing(pygame.time.get_ticks()):return  # 每次都完整播完，途中不接受操作
            if event.type==pygame.MOUSEWHEEL or (event.type==pygame.KEYDOWN and event.key!=pygame.K_ESCAPE):return
        if self.cards_confirmation is not None:
            if event.type==pygame.KEYDOWN:
                if event.key==pygame.K_ESCAPE:self.close_cards_confirmation()
                return
            if event.type==pygame.MOUSEWHEEL:return
        if self.scene=='battle' and (self.card_anim is not None or self.slap_anim is not None):
            # 出牌動畫期間擋住點擊、捲動與手牌操作；Esc 仍可離開（set_scene 會先打出這張牌）。
            if event.type in (pygame.MOUSEWHEEL,pygame.MOUSEBUTTONDOWN):return
            if event.type==pygame.KEYDOWN and event.key in (pygame.K_LEFT,pygame.K_RIGHT,pygame.K_F3,pygame.K_SPACE):return
        if event.type==pygame.QUIT:
            if self.lab_mode and self.lab_mode.kind in ('bot','pve'): self.lab_mode.save()
            self.running=False
        elif event.type==pygame.KEYDOWN:
            mods=getattr(event,'mod',0)
            if self.scene in ('settings','setup') and event.key==pygame.K_F10 and mods & pygame.KMOD_CTRL and mods & pygame.KMOD_SHIFT:
                self.request_reset()
                return
            if self.scene=='menu' and mods & pygame.KMOD_CTRL:
                if event.key==pygame.K_F8:
                    self.start_game();return
                if event.key==pygame.K_F9:
                    self.lab_menu.home();self.set_scene('lab');return
            if self.scene=='battle' and self.lab_mode and self.lab_mode.kind=='replay' and event.key in (pygame.K_SPACE,pygame.K_LEFT,pygame.K_RIGHT):
                if event.key==pygame.K_SPACE: self.lab_mode.toggle()
                else: self.lab_mode.move(-1 if event.key==pygame.K_LEFT else 1)
                return
            if event.key==pygame.K_F3 and self.scene=='battle' and self.tutorial is None: self.toggle_log()
            elif event.key==pygame.K_ESCAPE:
                if self.scene=='opening':self.finish_opening()
                elif self.tutorial:self.tutorial.back()
                elif self.log_open: self.log_open=False
                else: self.set_scene('menu')
            elif event.key in (pygame.K_LEFT,pygame.K_RIGHT) and self.scene=='battle':
                self.scroll_hand(-1 if event.key==pygame.K_LEFT else 1)
        elif event.type==pygame.MOUSEWHEEL and not self.log_open:
            if self.scene=='battle':
                if self.card_details_rect().collidepoint(self.mouse()):
                    self.detail_scroll=max(0,self.detail_scroll-event.y)
                else: self.scroll_hand(-event.y)
            elif self.scene=='lab': self.lab_menu.scroll(-event.y)
            elif self.scene in ('setup','settings') and SETTINGS_VIEW.collidepoint(self.mouse()):
                self.scroll_settings(-event.y*48)
        elif event.type==pygame.MOUSEBUTTONDOWN and event.button==1:
            v=self.viewport
            pos=((event.pos[0]-v.x)*WIDTH/v.width,(event.pos[1]-v.y)*HEIGHT/v.height)
            for rect,fn in reversed(self.buttons):
                if rect.collidepoint(pos):
                    self.assets.sound('click')
                    previous_scene=self.scene
                    fn()
                    if previous_scene=='menu' and self.scene in ('singleplayer','online','settings'):
                        self.offer_page_guide()
                    break

    def run(self,smoke_frames=None,screenshot=None):
        try:
            frames=0
            self.render()
            while self.running:
                for event in pygame.event.get(): self.handle(event)
                self.render()
                self.clock.tick(60)
                frames+=1
                if smoke_frames and frames>=smoke_frames: break
            if screenshot:
                Path(screenshot).parent.mkdir(parents=True,exist_ok=True)
                pygame.image.save(self.canvas,str(screenshot))
        finally:
            self.stop_computer()
            if self.online:self.online.close()
            self.assets.music.stop()
            pygame.quit()



