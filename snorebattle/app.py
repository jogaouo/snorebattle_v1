from copy import deepcopy
from pathlib import Path
import json
import math
import os
import random
import pygame
from .assets import Assets
from . import glide
from .ending import MatchEnding
from .core import Game,Command,RuleError,ROLES,load_data
from .scoring import slap_points
from .achievements import Achievements,DEFINITIONS
from .lab_modes import LabMenu
from .tutorial import load_lessons
from . import card_anim

WIDTH,HEIGHT=1280,840
SETTINGS_VIEW=pygame.Rect(20,100,1240,640)
BG=(15,22,40); PANEL=(25,37,60); LINE=(53,70,98)
TEXT=(231,238,249); MUTED=(151,169,194); CYAN=(89,216,211)
CORAL=(255,146,124); GOLD=(247,204,113); PREVIEW=(220,159,255)
MENU_BG_TOP=(11,16,32); MENU_BG_BOTTOM=(22,31,54)
MENU_TEAL=(45,212,191); MENU_BLUE=(56,189,248)
CATEGORIES={'波形':CYAN,'功能':(146,180,255),'特殊':(200,157,247)}
PHASES={'landing':'落點','action':'行動','cards':'出牌','handoff':'換人','ended':'結算'}
SCORE_EVENTS=('snore_scored','slapped')  # 打呼者每回合自動得分不播放得分音效
SCORE_FLIGHT_MS=650
SCORE_FADE_MS=700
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
        pygame.display.set_caption('Snore Battle｜打呼卡牌對戰 · 基礎版')
        self.canvas=pygame.Surface((WIDTH,HEIGHT))
        self.spotlight_mask,self.spotlight_glow=self.build_spotlight_surfaces()
        moon=self.load_menu_moon_asset(self.root/'assets'/'images'/'moon.png')
        moon_scale=min(105/moon.get_width(),105/moon.get_height())
        moon_size=(max(1,round(moon.get_width()*moon_scale)),
                   max(1,round(moon.get_height()*moon_scale)))
        self.menu_moon_image=pygame.transform.smoothscale(moon,moon_size)
        self.battle_moon_image=pygame.transform.smoothscale(moon,(68,68))
        self._unknown_cloud_cache=None
        self._dream_bubble_cache={}
        self._dream_sheep_ground=self._make_dream_sheep(False)
        self._dream_sheep_jumping=self._make_dream_sheep(True)
        self.assets=Assets(root)
        self.preferences={'sfx_volume':.7,'music_volume':.35,'tutorial_done':False,'tutorial_completed':[]}
        try:
            saved_preferences=json.loads((self.root/'saves/preferences.json').read_text(encoding='utf-8'))
            volume=saved_preferences.get('sfx_volume',.7)
            if not isinstance(volume,bool) and isinstance(volume,(int,float)) and math.isfinite(volume):
                self.preferences['sfx_volume']=max(0.0,min(1.0,volume))
            volume=saved_preferences.get('music_volume',.35)
            if not isinstance(volume,bool) and isinstance(volume,(int,float)) and math.isfinite(volume):
                self.preferences['music_volume']=max(0.0,min(1.0,volume))
            self.preferences['tutorial_done']=saved_preferences.get('tutorial_done') is True
            completed=saved_preferences.get('tutorial_completed',[])
            if isinstance(completed,list):
                self.preferences['tutorial_completed']=list(dict.fromkeys(x for x in completed if isinstance(x,str)))
        except (OSError,ValueError,TypeError,AttributeError): pass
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
        self.pve_difficulty='medium'
        self.pve_use_custom_settings=False
        self.config,self.catalog=load_data(root)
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
        self._preview_key=None
        self._preview_wave=None
        self.hand_offset=0
        self.message=''
        self.message_until=0
        self.log_open=False
        self.seen_events=0
        self.cards_confirmation=None
        self.match_ending=None
        self.snore_score_animations=[]
        self.card_anim=None
        self.card_anim_sound=False
        self.graph_rect=None
        self.unknown_rect=None
        self._preview_anim=None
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

    def text(self,text,x,y,size=20,color=TEXT):
        self.canvas.blit(self.assets.font(size).render(str(text),True,color),(x,y))

    def wrap(self,text,x,y,width,size=18,color=TEXT,line_height=None,max_lines=20):
        font=self.assets.font(size)
        line=''; lines=[]
        for char in str(text):
            if char=='\n' or font.size(line+char)[0]>width:
                lines.append(line); line='' if char=='\n' else char
            else: line+=char
        if line: lines.append(line)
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
        color=fill if fill is not None else (48,100,108) if accent else (43,59,85)
        if enabled and rect.collidepoint(mouse): color=tuple(min(255,c+18) for c in color)
        if not enabled: color=(74,83,98) if disabled_ready else (31,41,57)
        self.panel(rect,color,9)
        font=self.assets.font(18)
        rendered=font.render(label,True,TEXT if enabled or disabled_ready else (92,108,131))
        self.canvas.blit(rendered,rendered.get_rect(center=rect.center))
        self.button_texts.append((rendered.copy(),rect.copy()))
        if interactive: self.buttons.append((rect,fn))

    def mouse(self):
        x,y=pygame.mouse.get_pos()
        v=self.viewport
        return ((x-v.x)*WIDTH/max(1,v.width),(y-v.y)*HEIGHT/max(1,v.height))

    def notify(self,message):
        self.message=message
        self.message_until=pygame.time.get_ticks()+6000

    def request_cards_phase(self):
        game=self.game
        if game.active==0 and game.eligible():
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
        self.panel((365,320,550,194))
        self.text('目前可以行動',397,342,29,GOLD)
        self.text('確定要直接前往出牌階段嗎？',397,390,22)
        self.menu_button('取消',(397,447,190,43),self.close_cards_confirmation)
        self.menu_button('直接前往出牌階段',(607,447,276,43),
                         lambda:self.close_cards_confirmation(True),primary=True)

    def command(self,action):
        if self.card_anim is not None:return
        if self.online:
            if not self.camera_moving() and not self.start_card_animation(action):
                self.online.command(action)
            return
        if self.camera_moving():
            return
        if self.lab_mode and (self.lab_mode.kind=='replay' or
                              (self.lab_mode.is_bot_turn() and not self.lab_mode.applying)):
            return
        if self.tutorial and not self.tutorial.allow_command(action,self.selected):return
        if self.start_card_animation(action):return
        self._dispatch_local(action)

    def start_card_animation(self,action):
        """出牌方本機播放出牌動畫；成功回傳True，動畫播完由finish_card_animation真正出牌。"""
        g=self.game
        if action!='play' or g is None or self.card_anim is not None:return False
        if self.lab_mode and self.lab_mode.is_bot_turn():return False
        # 教學劇本的自動操作需要立即生效。
        if self.tutorial and self.tutorial.applying:return False
        if self.online:
            if not self.online.my_turn():return False
            player=self.online.role
        else:player=g.active
        if g.phase!='cards' or player is None:return False
        card=next((c for c in g.players[player].hand if c.uid==self.selected),None)
        if card is None or g.card_locked(player,card.uid):return False
        anim=card_anim.create(self,card,player)
        if anim is None:return False
        anim.revision=g.revision
        self.card_anim=anim
        self.assets.sound('card')
        self.card_anim_sound=True
        return True

    def finish_card_animation(self):
        anim=self.card_anim
        if anim is None:return
        self.card_anim=None
        self.selected=anim.card_uid
        if self.online:
            if not self.online.send_command('play',anim.card_uid,anim.revision):self.card_anim_sound=False
        else:
            revision=self.game.revision
            self._dispatch_local('play')
            if self.game.revision==revision:self.card_anim_sound=False

    def _dispatch_local(self,action):
        g=self.game
        actor,card_uid=g.active,self.selected
        previous_x=g.x
        try:
            g.dispatch(Command(g.active,action,self.selected,g.revision))
            self.selected=None
            self.detail_scroll=0
            self.hand_offset=0
            if g.x != previous_x:
                self.camera_from=self.camera_x
                self.camera_target=g.x
                self.camera_started=pygame.time.get_ticks()
            self.events()
            if self.lab_mode: self.lab_mode.after_command(actor,action,card_uid)
            if self.tutorial:self.tutorial.after_command(actor,action,card_uid)
        except RuleError as error: self.notify(str(error))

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

    def events(self):
        for event in self.game.events[self.seen_events:]:
            if event['type']=='slapped':
                self.assets.sound('slap')
                self.flash_until=pygame.time.get_ticks()+650
            elif event['type']=='card_played':
                if self.card_anim_sound:self.card_anim_sound=False
                else:self.assets.sound('card')
            elif event['type']=='landed':
                if not event.get('stationary') and self.camera_moving() and self.blackout_scope() is None:
                    duration=self.camera_duration/1000
                    heights=glide.camera_path(self.game.wave.value,self.camera_from,self.camera_target,duration)
                    self.assets.play_glide(heights,duration)
            if event['type'] in SCORE_EVENTS and event.get('points',0)>0:
                self.assets.sound('score')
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

    def draw_match_ending(self):
        if (self.scene!='battle' or self.game is None or self.game.phase!='ended'
                or not self.has_match_ending()):
            self.match_ending=None
            return False
        now=pygame.time.get_ticks()
        if self.match_ending is None or self.match_ending.game is not self.game:
            self.match_ending=MatchEnding(self.game,now)
        animated=self.match_ending.draw(self,now,ROLES,(CYAN,CORAL))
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
        return self.game.players[0].score-sum(item['points'] for item in self.snore_score_animations)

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

    def request_online(self):
        from .online import Online
        if self.online:self.online.close()
        self.tutorial=None;self.lab_mode=None;self.game=None
        self.online=Online(self);self.scene='online';self.log_open=False

    def request_start_game(self):
        self.tutorial=None;self.lab_mode=None;self.game=None
        self.set_scene('singleplayer')

    def request_pve(self,human_role):
        self.start_pve(human_role)

    def start_pve(self,human_role,difficulty=None):
        from .pve import start_pve
        self.tutorial=None;self.lab_mode=None;self.game=None
        self.scene='singleplayer'
        try:start_pve(self,human_role,difficulty or self.pve_difficulty)
        except (OSError,ValueError,KeyError) as error:self.notify('無法開始單人模式：'+str(error))

    def start_tutorial(self):
        from .tutorial import Tutorial
        try:self.tutorial=Tutorial(self)
        except (OSError,ValueError,KeyError) as error:self.notify('無法載入教學：'+str(error))

    def set_pve_difficulty(self,difficulty):
        if difficulty in ('beginner','medium'):self.pve_difficulty=difficulty

    def toggle_pve_settings(self):
        self.pve_use_custom_settings=not self.pve_use_custom_settings

    def singleplayer(self):
        from .pve import DIFFICULTIES
        level=DIFFICULTIES[self.pve_difficulty]
        self.text('單人模式',65,55,38,CYAN)
        self.text('選擇難度',68,115,23,GOLD)
        for i,(key,label) in enumerate(DIFFICULTIES.items()):
            self.button(label if key!='expert' else '困難 · 尚未開放',(65+i*390,155,360,56),
                        lambda k=key:self.set_pve_difficulty(k),enabled=key!='expert',accent=self.pve_difficulty==key)
        beginner=self.pve_difficulty=='beginner'
        options=[(0,'我當打呼者','電腦：打巴掌者｜'+level,
                  '在得分區域累積分數，透過出牌安排未來落點。',
                  '對手會在一般高點出手，不刻意等待極高分。' if beginner else '對手會累積波型，等待高點出手。'),
                 (1,'我當打巴掌者','電腦：打呼者｜'+level,
                  '透過出牌創造高點，把握有限的巴掌機會。',
                  '對手以簡單出牌為主，較少連續壓制。' if beginner else '對手會控制危險波型，壓縮出手機會。')]
        for role,title,opponent,description,strategy in options:
            x=65+role*590
            self.panel((x,255,555,370))
            self.text(title,x+25,280,29,CYAN if role==0 else CORAL)
            self.text(opponent,x+25,340,21,GOLD)
            self.wrap(description,x+25,390,505,21)
            self.wrap(strategy,x+25,450,505,18,MUTED)
            self.button('開始單人對戰',(x+25,540,505,55),lambda r=role:self.request_pve(r),accent=True)
        self.button('返回主選單',(65,740,240,48),lambda:self.set_scene('menu'))
        setup='自訂牌組設定' if self.pve_use_custom_settings else '預設牌組設定'
        self.button(f'目前使用：{setup}',(895,740,305,48),self.toggle_pve_settings)

    def tutorial_intro(self):
        self.tutorial.draw_intro()

    def start_game(self):
        self.tutorial=None
        self.lab_mode=None
        self.camera_duration=650
        try:
            self.game=Game(deepcopy(self.config),deepcopy(self.catalog),self.root/'saves')
        except (ValueError,KeyError) as error:
            self.notify('設定有誤：'+str(error)); return
        self._preview_anim=None
        self.scene='battle'
        self.camera_x=self.camera_from=self.camera_target=self.game.x
        self.selected=None
        self.detail_scroll=0
        self._preview_key=None
        self._preview_wave=None
        self.hand_offset=0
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

        panel_width=round(WIDTH*.34)
        panel_height=round(HEIGHT*.50)
        panel_rect=pygame.Rect((WIDTH-panel_width)//2,round(HEIGHT*.39),
                               panel_width,panel_height)
        pygame.draw.rect(self.canvas,(15,23,42),panel_rect,border_radius=6)
        pygame.draw.rect(self.canvas,(51,65,85),panel_rect,2,border_radius=6)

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
        hint_image=self.assets.font(16).render(hint,True,(71,85,105))
        self.canvas.blit(hint_image,hint_image.get_rect(center=(WIDTH//2,round(HEIGHT*.945))))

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
        rect=pygame.Rect(rect)
        hovered=rect.collidepoint(self.mouse())
        if primary:
            color=(38,135,135) if hovered else (30,107,107)
            border=MENU_TEAL
        else:
            color=(40,53,72) if hovered else (30,41,59)
            border=(51,65,85)
        pygame.draw.rect(self.canvas,color,rect,border_radius=6)
        pygame.draw.rect(self.canvas,border,rect,1,border_radius=6)
        rendered=self.assets.font(24).render(label,True,TEXT)
        self.canvas.blit(rendered,rendered.get_rect(center=rect.center))
        self.buttons.append((rect,fn))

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
        for i in range(80):
            x=(i*347+97)%WIDTH
            y=(i*233+61)%HEIGHT
            color=(226,232,240) if i%2==0 else (186,230,253)
            if i<20:
                alpha=55+int(130*(1+math.sin(ticks/1150+i*1.37))/2)
            else:
                alpha=35+int(35*(1+math.sin(ticks/3200+i*1.91))/2)
            alpha=round(alpha*(1-.8*dawn_progress))
            if i%10==0:
                radius=2
            elif i%4==0:
                radius=1.5
            else:
                radius=1
            pygame.draw.circle(stars,(*color,alpha),(x,y),radius)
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
        settings_scenes=('settings','setup')
        if self.scene in settings_scenes and scene not in settings_scenes:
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
        if self.scene=='battle' and scene!='battle' and self.card_anim is not None:
            self.finish_card_animation()
        if self.online and scene not in ('online','battle'):
            self.online.close();self.online=None;self.game=None
        if self.tutorial and scene=='menu':
            self.tutorial=None;self.game=None
        if self.scene=='battle' and self.lab_mode and self.lab_mode.kind in ('bot','pve') and scene!='battle':
            self.lab_mode.save()
        self.scene=scene
        if scene in ('settings','setup'):self.settings_scroll=0

    def adjust(self,key,delta):
        minimum={'duration':3,'interval':.5,'period':1,'amplitude':1,
                 'hand_limit':1,'initial_hand':1,'preview':0,'slaps':1,
                 'snore_score':0,'snore_turn_score':0,'slap_base':1.0}[key]
        value=round(max(minimum,self.config[key]+delta),2)
        self.config[key]=int(value) if key=='snore_turn_score' else value

    def adjust_copies(self,key,delta):
        self.catalog[key]['copies']=max(0,min(99,self.catalog[key]['copies']+delta))

    def set_sfx_volume(self,volume):
        self.preferences['sfx_volume']=round(max(0.0,min(1.0,volume)),2)
        self.assets.set_sfx_volume(self.preferences['sfx_volume'])

    def set_music_volume(self,volume):
        self.preferences['music_volume']=round(max(0.0,min(1.0,volume)),2)
        self.assets.set_music_volume(self.preferences['music_volume'])

    def save_preferences(self):
        folder=self.root/'saves'
        folder.mkdir(parents=True,exist_ok=True)
        (folder/'preferences.json').write_text(json.dumps(self.preferences,ensure_ascii=False,indent=2),encoding='utf-8')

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

    def settings_card_rows(self):
        rows=[]
        for key,card in self.catalog.items():
            lines=self.description_lines(card['description'],680,15)
            rows.append((key,card,lines,max(44,len(lines)*22+16)))
        return rows

    def settings_height(self):
        return 620+72+sum(row[3] for row in self.settings_card_rows())

    def scroll_settings(self,delta):
        self.settings_scroll=max(0,min(max(0,self.settings_height()-SETTINGS_VIEW.height),self.settings_scroll+delta))

    def seek_settings(self,y):
        maximum=max(0,self.settings_height()-SETTINGS_VIEW.height)
        self.settings_scroll=round(maximum*max(0,min(1,(y-SETTINGS_VIEW.top)/SETTINGS_VIEW.height)))

    def settings(self):
        self.text('設定',40,26,32,CYAN)
        view=SETTINGS_VIEW;content_height=max(view.height,self.settings_height())
        self.scroll_settings(0)
        if self._settings_canvas is None or self._settings_canvas.get_height()!=content_height:
            self._settings_canvas=pygame.Surface((WIDTH,content_height))
        screen_canvas=self.canvas;first_button=len(self.buttons)
        try:
            self.canvas=self._settings_canvas;self.canvas.fill(BG)
            self._settings_draw_offset=view.top-self.settings_scroll
            self.audio_settings(0)
            self.rule_settings(290)
            self.card_settings(620)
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
        self.button('儲存設定',(200,770,160,46),self.save_settings)

    def audio_settings(self,y=0):
        self.panel((40,y,1175,270))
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
        self.panel((40,y,1175,310))
        self.text('基礎波型與對局',65,y+18,25,CYAN)
        fields=[('基礎週期','period',1),('落點間隔','interval',.5),
                ('遊戲總長度','duration',1),('初始手牌','initial_hand',1),('手牌上限','hand_limit',1),
                ('預覽長度','preview',1),('巴掌次數','slaps',1),('打呼固定分','snore_score',1),('巴掌底數','slap_base',.01),('打呼回合得分','snore_turn_score',1)]
        for i,(label,key,step) in enumerate(fields):
            col=i%2;row=i//2
            x=65+col*590;yy=y+65+row*44
            self.text(label,x,yy+4,18)
            self.text(f'{self.config[key]:g}',x+250,yy+4,18,GOLD)
            self.button('-',(x+350,yy,42,32),lambda k=key,d=-step:self.adjust(k,d))
            self.button('+',(x+400,yy,42,32),lambda k=key,d=step:self.adjust(k,d))

    def card_settings(self,y=485):
        rows=self.settings_card_rows()
        self.panel((40,y,1175,72+sum(row[3] for row in rows)))
        self.text('卡牌組成',65,y+18,25,CYAN)
        self.text(f'總張數 {sum(c["copies"] for c in self.catalog.values())}',1020,y+22,19,GOLD)
        yy=y+60
        for key,card,lines,height in rows:
            self.panel((60,yy,1135,height-3),(22,33,53),6)
            center=yy+(height-3)//2
            self.text(card['category'],75,center-9,17,CATEGORIES[card['category']])
            self.text(card['name'],165,center-10,18)
            for i,line in enumerate(lines):self.text(line,330,yy+7+i*22,15,MUTED)
            self.text(str(card['copies']),1045,center-10,18,GOLD)
            self.button('-',(1110,center-16,36,32),lambda k=key:self.adjust_copies(k,-1))
            self.button('+',(1155,center-16,36,32),lambda k=key:self.adjust_copies(k,1))
            yy+=height

    def achievements(self):
        self.text('成就紀錄',50,40,34,CYAN)
        self.text('僅限單人對戰解鎖。擊敗對手的成就須使用預設牌組設定。',50,86,18,MUTED)
        progress=Achievements(self.root/'saves/achievements.json').unlocked
        for i,(key,(name,description)) in enumerate(DEFINITIONS.items()):
            y=120+i*77
            self.panel((50,y,1180,69))
            self.text(('已解鎖  ' if key in progress else '未解鎖  ')+name,75,y+8,22,
                      GOLD if key in progress else TEXT)
            self.wrap(description,75,y+38,1110,18,MUTED)
        self.button('返回',(50,765,150,48),lambda:self.set_scene('menu'))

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

    def _blur_dream_surface(self,source,factor,passes=3):
        size=source.get_size()
        reduced_size=(max(1,size[0]//factor),max(1,size[1]//factor))
        blurred=source
        for _ in range(passes):
            blurred=pygame.transform.smoothscale(blurred,reduced_size)
            blurred=pygame.transform.smoothscale(blurred,size)
        return blurred

    def _soften_dream_shape(self,base_surf):
        size=base_surf.get_size()
        softened=pygame.Surface(size,pygame.SRCALPHA)
        layers=(
            (self._blur_dream_surface(base_surf,14,3),.40),
            (self._blur_dream_surface(base_surf,9,3),.52),
        )
        layers+=((self._blur_dream_surface(base_surf,7,3),.55),)
        for layer,opacity in layers:
            layer.fill((255,255,255,round(opacity*255)),
                       special_flags=pygame.BLEND_RGBA_MULT)
            softened.blit(layer,(0,0))
        return softened

    def _soften_dream_bubble(self,base_surf):
        size=base_surf.get_size()
        softened=pygame.Surface(size,pygame.SRCALPHA)
        for factor,passes,opacity in ((12,2,.35),(6,2,.50),(3,1,.65)):
            layer=self._blur_dream_surface(base_surf,factor,passes)
            layer.fill((255,255,255,round(opacity*255)),
                       special_flags=pygame.BLEND_RGBA_MULT)
            softened.blit(layer,(0,0))
        return softened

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
        frame=pygame.Surface((frame_width,frame_height),pygame.SRCALPHA)
        period=5400
        ticks=pygame.time.get_ticks()
        num_sheep=3
        for index in range(num_sheep):
            progress=((ticks/period)+(index/3.0))%1.0
            jump=abs(math.sin(progress*math.tau))
            sheep_x=(ux+uw*.82)-(uw*.64)*progress
            sheep_y=(uy+uh*.54)-22*jump
            angle=math.cos(progress*math.tau)*10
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
        self.canvas.blit(frame,(frame_x,frame_y))

    def draw_unknown_cloud(self,u_rect):
        ux,uy,uw,uh=u_rect
        cloud_key=(uw,uh,135,'multilayer-mist-v2')
        cloud_cache=self._unknown_cloud_cache
        if cloud_cache is None or cloud_cache[0]!=cloud_key:
            pad=135
            surf_size=(uw+pad*2,uh+pad*2)
            shape_surf=pygame.Surface(surf_size,pygame.SRCALPHA)
            lobes=[
                (.10,.62,.13,.24,105,305),
                (.29,.36,.22,.33,30,198),
                (.60,.30,.25,.36,-12,155),
                (.86,.58,.17,.30,-75,82),
                (.64,.76,.24,.21,200,345),
                (.31,.76,.22,.20,195,330),
            ]
            for cx_ratio,cy_ratio,rx_ratio,ry_ratio,_,_ in lobes:
                cx=pad+uw*cx_ratio
                cy=pad+uh*cy_ratio
                rx=uw*rx_ratio
                ry=uh*ry_ratio
                ellipse=pygame.Rect(round(cx-rx),round(cy-ry),
                                    round(rx*2),round(ry*2))
                pygame.draw.ellipse(shape_surf,(255,255,255,255),ellipse)
            center_fill=pygame.Rect(round(pad+.12*uw),round(pad+.32*uh),
                                    round(.74*uw),round(.46*uh))
            pygame.draw.rect(shape_surf,(255,255,255,255),center_fill)
            mask=pygame.mask.from_surface(shape_surf)
            base_surf=mask.to_surface(setcolor=(241,245,249,255),
                                      unsetcolor=(0,0,0,0))
            cloud_cache=(cloud_key,pad,self._soften_dream_shape(base_surf))
            self._unknown_cloud_cache=cloud_cache
        _,pad,cloud_surf=cloud_cache
        self.canvas.blit(cloud_surf,(ux-pad,uy-pad))
        self._draw_dream_sheep(u_rect)
        thought_bubbles=[
            (round(WIDTH*.91-14),round(HEIGHT*.51-14),28),
            (round(WIDTH*.975-10),round(HEIGHT*.56-10),20),
            (round(WIDTH*.975-7),round(HEIGHT*.625-7),14),
        ]
        for bubble_x,bubble_y,diameter in thought_bubbles:
            bubble_key=(diameter,'soft-bubble-v2')
            bubble_cache=self._dream_bubble_cache.get(bubble_key)
            if bubble_cache is None:
                bubble_pad=100
                bubble_size=diameter+bubble_pad*2
                base_bubble=pygame.Surface((bubble_size,bubble_size),
                                           pygame.SRCALPHA)
                bubble_rect=pygame.Rect(bubble_pad,bubble_pad,
                                        diameter,diameter)
                pygame.draw.ellipse(base_bubble,(241,245,249,255),bubble_rect)
                bubble_cache=(bubble_pad,
                              self._soften_dream_bubble(base_bubble))
                self._dream_bubble_cache[bubble_key]=bubble_cache
            bubble_pad,bubble=bubble_cache
            self.canvas.blit(bubble,(bubble_x-bubble_pad,bubble_y-bubble_pad))

    def shown_preview(self,target):
        """畫面上顯示的預知範圍：目標值改變時以 smoothstep 在 400ms 內從目前顯示值過渡過去。"""
        now=pygame.time.get_ticks()
        game_id=getattr(self.game,'id',None)
        anim=self._preview_anim
        if anim is None or anim['game']!=game_id:
            self._preview_anim=dict(game=game_id,start=target,end=target,started=now)
            return target
        k=max(0.0,min(1.0,(now-anim['started'])/400))
        current=anim['start']+(anim['end']-anim['start'])*k*k*(3-2*k)
        if target!=anim['end']:
            anim.update(start=current,end=target,started=now)
            return current
        return current

    def draw_graph(self):
        g=self.game
        viewer=self.view_player()
        wave_blackout=self.blackout_scope() is not None
        rect=pygame.Rect(32,120,1216,304)
        self.graph_rect=rect
        self.unknown_rect=None
        shown_preview=self.shown_preview(g.stat('preview',viewer))
        inner=pygame.Rect(rect.left+18,rect.top+48,rect.width-36,rect.height-72)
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
            visible_end=min(visible_end,self.camera_x+shown_preview)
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
        hidden_start=max(inner.left,min(inner.right,anchor+shown_preview*pps))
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
                        last[:2],(px,py),2)
                last=(px,py,x)
            last=None
            for index,(px,x,y) in enumerate(preview_samples):
                py=cy-y*scale
                if last and px-last[0]<=4 and index%5<3:
                    pygame.draw.line(self.canvas,PREVIEW,last,(px,py),3)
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
            font=self.assets.font(17)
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
            if preview is not None:
                pygame.draw.line(self.canvas,CYAN,(150,134),(177,134),2)
                self.text('目前波形',185,125,15,CYAN)
                pygame.draw.line(self.canvas,PREVIEW,(282,134),(294,134),3)
                pygame.draw.line(self.canvas,PREVIEW,(301,134),(313,134),3)
                card=next(
                    c for c in g.players[viewer].hand if c.uid==self.selected)
                self.text('選牌預覽：'+g.catalog[card.definition]['name'],
                          322,125,15,PREVIEW)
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

    def draw_character(self,x,y,sleeping,awake=False):
        name='snorer' if sleeping else 'slapper'
        if name in self.assets.images:
            image=pygame.transform.smoothscale(self.assets.images[name],(140,170))
            self.canvas.blit(image,(x-70,y-85)); return
        bob=math.sin(pygame.time.get_ticks()/650)*4
        y+=bob
        color=CYAN if sleeping else CORAL
        pygame.draw.ellipse(self.canvas,(37,50,73),(x-65,y+30,130,30))
        pygame.draw.rect(self.canvas,color,(x-35,y-12,70,60),border_radius=20)
        pygame.draw.circle(self.canvas,(241,214,188),(x,y-40),35)
        for dx in (-13,13):
            if awake:
                pygame.draw.circle(self.canvas,(0,0,0),(x+dx,y-44),4)
            else:
                pygame.draw.line(self.canvas,BG,(x+dx-5,y-44),(x+dx+5,y-44),3)
        pygame.draw.circle(self.canvas,BG,(x,y-24),5 if sleeping else 3)
        if not sleeping and pygame.time.get_ticks()<self.flash_until:
            self.text('啪！',x-43,y-116,24,color)

    def battle(self):
        g=self.game
        self._hand_card_rects={}
        self.draw_graph()
        color=CYAN if g.active==0 else CORAL
        self.text(f'{ROLES[g.active]} 的回合',40,22,29,color)
        self.text(f'第 {g.turn} 回合  /  {PHASES[g.phase]}',40,68,18,MUTED)
        self.text(f'巴掌 {g.players[1].score}  :  {self.displayed_snore_score()} 打呼',420,26,26)
        self.text(f'巴掌 {g.slaps_left} 次',790,30,21,CORAL)
        self.button('主選單',(1130,25,110,42),lambda:self.set_scene('menu'))
        if self.online:self.online.banner()
        if self.lab_mode: self.lab_mode.banner()
        self.text(f'x = {g.x:g} / {g.stat("duration"):g}    間隔 {g.stat("interval",g.active):g}',
                  46,432,19,GOLD)
        self.text(f'牌堆 {len(g.draw_pile)}  棄牌 {len(g.discard)}  有效效果 {len(g.effects)}',820,434,17,MUTED)
        if self.online and not self.online.my_turn():
            self.online.controls()
        elif self.lab_mode and self.lab_mode.kind=='replay':
            self.lab_mode.controls()
        elif self.lab_mode and self.lab_mode.is_bot_turn():
            self.text('電腦操作中…' if self.lab_mode.kind=='pve' else 'AI 操作中…',48,480,21,CYAN)
        elif self.tutorial and self.tutorial.hidden_opponent():
            self.text('對手回合，先等一下……',48,480,21,CYAN)
        elif self.camera_moving():
            self.text(f'鏡頭移動中 → {ROLES[g.active]} 行動階段',48,480,21,CYAN)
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
            guided_role=bool(self.tutorial and self.tutorial.uses_story_template)
            self.text('選一張手牌，再按「出牌並補滿」。' if guided_role else '選一張手牌，再出牌或換牌；也可以略過。',45,482,19)
            selected=next((c for c in g.players[g.active].hand if c.uid==self.selected),None)
            can_play=selected is not None and not g.card_locked(g.active,selected.uid)
            self.button('出牌並補滿',(650,475,180,46),lambda:self.command('play'),can_play,True)
            self.button('棄 1 抽 2',(840,475,180,46),lambda:self.command('discard'),can_play)
            self.button('略過出牌',(1030,475,200,46),lambda:self.command('skip'))
        elif g.phase=='handoff':
            self.text(f'交給 {ROLES[g.active]} 操作；不遮手牌。',45,482,20,color)
            self.button('開始此回合',(1010,475,225,46),lambda:self.command('next'),accent=True)
        elif g.phase=='ended':
            a,b=[p.score for p in g.players]
            result='平手' if a==b else ROLES[0 if a>b else 1]+' 獲勝'
            self.text('對局結束：'+result,48,480,27,GOLD)
            self.button('再玩一場',(1010,475,225,46),self.restart_match,accent=True)
        hidden_tutorial=bool(self.tutorial and self.tutorial.hidden_opponent())
        if hidden_tutorial:
            self.text('對手正在行動……稍後就輪到你了。',205,570,23,MUTED)
        elif self.lab_mode and self.lab_mode.kind in ('bot','pve') and self.lab_mode.is_bot_turn():
            self.text('電腦的手牌不公開',205,540,19,MUTED)
        else:
            self.draw_hand()
        if not hidden_tutorial:self.draw_details()
        self.draw_character(105,660,False,awake=g.active==1 and g.phase!='ended')
        self.draw_character(1175,660,True,awake=g.active==0 and g.phase!='ended')
        if self.lab_mode and self.lab_mode.kind=='pve':
            computer=1-self.lab_mode.human_role
            if g.stat('blackout',computer):
                avatar_x=105 if computer==0 else 1175
                hint='摸黑中...'
                hint_width=self.assets.font(14).size(hint)[0]
                self.text(hint,avatar_x-hint_width//2,542,14,(142,213,181))
        self.text('打巴掌者',53,738,18,CORAL)
        self.text('打呼者',1133,738,18,CYAN)

    def draw_hand(self):
        g=self.game
        hand=g.players[self.view_player()].hand
        self.text(f'{ROLES[self.view_player()]} 手牌 {len(hand)} / 上限 {g.stat("hand_limit",self.view_player())}',205,540,19)
        self.text('滾輪／左右箭頭捲動',615,542,15,MUTED)
        self.hand_offset=min(self.hand_offset,max(0,len(hand)-4))
        self.button('‹',(165,625,30,56),lambda:self.scroll_hand(-1),self.hand_offset>0)
        self.button('›',(830,625,30,56),lambda:self.scroll_hand(1),self.hand_offset+4<len(hand))
        # 四張完整手牌；前後仍有牌時，在左右邊界各露出局部。
        selected_lift=10
        viewport=pygame.Rect(205,576-selected_lift,610,185+selected_lift)
        previous_clip=self.canvas.get_clip()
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
                rect=pygame.Rect(249+i*134,576-(selected_lift if selected else 0),120,185)
                self.panel(rect,(43,62,82) if selected else PANEL)
                accent=CATEGORIES[definition['category']]
                upcoming=(self.lab_mode is not None and self.lab_mode.kind=='replay'
                          and self.lab_mode.upcoming_uid==card.uid)
                border=GOLD if upcoming else accent if selected else LINE
                pygame.draw.rect(self.canvas,border,rect,3 if upcoming else 2,border_radius=14)
                size=22
                while size>15 and self.assets.font(size).size(definition['name'])[0]>100:
                    size-=1
                title=self.assets.font(size).render(definition['name'],True,TEXT)
                self.canvas.blit(title,title.get_rect(center=rect.center))
                locked=g.card_locked(self.view_player(),card.uid)
                if locked:
                    cover=pygame.Surface(rect.size,pygame.SRCALPHA)
                    cover.fill((85,8,18,145))
                    self.canvas.blit(cover,rect)
                    red=(130,24,36)
                    pygame.draw.line(self.canvas,red,(rect.left+18,rect.top+24),(rect.right-18,rect.bottom-24),8)
                    pygame.draw.line(self.canvas,red,(rect.right-18,rect.top+24),(rect.left+18,rect.bottom-24),8)
                hit_rect=rect.clip(viewport)
                self._hand_card_rects[card.uid]=hit_rect
                if not locked:self.buttons.append((hit_rect,lambda uid=card.uid,index=index:self.select_hand(uid,index)))
        finally:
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
            definition=g.catalog[card.definition]
            return definition,definition['category']+'牌 · 手牌'
        return None

    def description_lines(self,text,width=193,size=17):
        lines=[]; line=''
        font=self.assets.font(size)
        for char in text:
            if char=='\n' or font.size(line+char)[0]>width:
                lines.append(line); line='' if char=='\n' else char
            else: line+=char
        if line: lines.append(line)
        return lines

    def draw_details(self):
        self.panel((880,540,225,275))
        self.text('卡牌說明',896,552,18,MUTED)
        details=self.selected_details()
        if details is None:
            self.wrap('點選手牌，查看完整效果。',896,604,193,19,MUTED)
            return
        definition,status=details
        self.text(definition['name'],896,584,22,CATEGORIES[definition['category']])
        self.wrap(status,896,622,193,14,MUTED,line_height=18,max_lines=2)
        lines=self.description_lines(definition['description'])
        self.detail_scroll=max(0,min(self.detail_scroll,max(0,len(lines)-6)))
        for i,line in enumerate(lines[self.detail_scroll:self.detail_scroll+6]):
            self.text(line,896,662+i*23,17)
        if len(lines)>6:
            self.text(f'滾輪閱讀 {self.detail_scroll+1}/{len(lines)-5}',896,798,12,MUTED)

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

    def scroll_hand(self,delta): self.hand_offset=max(0,self.hand_offset+delta)
    def toggle_log(self): self.log_open=not self.log_open

    def log_panel(self):
        # 模態紀錄視窗：開啟時不讓底下按鈕誤觸。
        self.buttons=[]
        shade=pygame.Surface((WIDTH,HEIGHT),pygame.SRCALPHA)
        shade.fill((0,0,0,190)); self.canvas.blit(shade,(0,0))
        self.panel((70,60,1140,725))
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

    def render(self):
        if self.online:self.online.tick()
        if self.tutorial and self.scene=='battle':self.tutorial.tick()
        if self.scene=='battle' and self.lab_mode: self.lab_mode.tick()
        wave_y=self.game.y if self.scene=='battle' and self.game and self.blackout_scope() is None else None
        self.assets.music.set_wave(wave_y)
        self.buttons=[]
        self.button_texts=[]
        self.update_camera()
        self.canvas.fill(BG)
        self.draw_shared_night_background()
        {'menu':self.menu,'setup':self.settings,'settings':self.settings,
         'achievements':self.achievements,'battle':self.battle,'lab':self.lab_menu.draw,'tutorial':self.tutorial_intro,'singleplayer':self.singleplayer,'online':lambda:self.online.draw()}[self.scene]()
        if self.scene=='battle': self.draw_blackout_overlay()
        if self.scene=='battle' and self.card_anim is not None:
            self.card_anim.draw(self.canvas,self.card_anim.progress())
            if self.card_anim.finished():self.finish_card_animation()
        if self.scene=='battle' and self.tutorial:self.tutorial.draw_overlay()
        if self.scene=='battle' and self.online:self.online.draw_turn_notice()
        if self.scene=='battle' and self.lab_mode and self.lab_mode.kind=='pve':self.lab_mode.draw_turn_notice()
        if self.scene=='battle':self.draw_snore_score_animation()
        if self.scene=='battle' and self.log_open: self.log_panel()
        self.draw_cards_confirmation()
        ending_active=self.draw_match_ending()
        if not ending_active and self.message and pygame.time.get_ticks()<self.message_until:
            self.panel((300,7,680,46),(66,65,46),9)
            self.text(self.message[:40],318,18,18,GOLD)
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
        if self.online and self.online.handle(event):return
        if self.cards_confirmation is not None:
            if event.type==pygame.KEYDOWN:
                if event.key==pygame.K_ESCAPE:self.close_cards_confirmation()
                return
            if event.type==pygame.MOUSEWHEEL:return
        if self.scene=='battle' and self.card_anim is not None:
            # 出牌動畫期間擋住點擊、捲動與手牌操作；Esc 仍可離開（經由 set_scene 先送出這張牌）。
            if event.type in (pygame.MOUSEWHEEL,pygame.MOUSEBUTTONDOWN):return
            if event.type==pygame.KEYDOWN and event.key in (pygame.K_LEFT,pygame.K_RIGHT,pygame.K_F3):return
        if event.type==pygame.QUIT:
            if self.lab_mode and self.lab_mode.kind in ('bot','pve'): self.lab_mode.save()
            self.running=False
        elif event.type==pygame.KEYDOWN:
            mods=getattr(event,'mod',0)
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
                if self.tutorial:self.tutorial.back()
                elif self.log_open: self.log_open=False
                else: self.set_scene('menu')
            elif event.key in (pygame.K_LEFT,pygame.K_RIGHT) and self.scene=='battle':
                self.scroll_hand(-1 if event.key==pygame.K_LEFT else 1)
        elif event.type==pygame.MOUSEWHEEL and not self.log_open:
            if self.scene=='battle':
                if pygame.Rect(880,540,225,275).collidepoint(self.mouse()):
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
                    fn(); break

    def run(self,smoke_frames=None,screenshot=None):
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
        if self.online:self.online.close()
        self.assets.music.stop()
        pygame.quit()



