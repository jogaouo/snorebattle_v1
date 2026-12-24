"""清單式、資料驅動的固定劇本教學；沿用正式Game與對戰畫面。"""
from copy import deepcopy
import json
import math
import re
import pygame
from .core import Game,Command
from .scoring import slap_points
from . import banners

GOLD=(247,204,113)
CYAN=(89,216,211)
TEXT=(231,238,249)
MUTED=(151,169,194)
PANEL=(25,37,60)
GREEN=(141,205,153)
ACTION_LABELS={'score':'取得分數','slap':'打巴掌！','to_cards':'前往出牌階段','play':'出牌並補滿'}


def load_lessons(root):
    data=json.loads((root/'data/tutorial/lessons.json').read_text(encoding='utf-8-sig'))
    if data.get('schema')!=1:raise ValueError('教學劇本版本不支援')
    lessons={}
    for lesson in data['lessons']:
        for step in lesson['steps']:
            if step['kind']=='info':step.setdefault('presentation','story')
        if lesson['id'] in lessons:raise ValueError('教學關卡ID重複')
        if not lesson['steps'] or lesson['steps'][-1]['kind']!='finish':raise ValueError('教學缺少完成步驟')
        if any(s['kind'] not in ('info','command','select','auto','observe','finish','showcase') for s in lesson['steps']):raise ValueError('未知的教學步驟')
        lessons[lesson['id']]=lesson
    return lessons


def build_game(app,lesson):
    config=dict(amplitude=50,period=12,interval=1.5,duration=30,initial_hand=3,
                hand_limit=3,preview=9,slaps=2,snore_score=10,snore_turn_score=0,
                slap_base=1.05,wave_fade=.5)
    config.update(lesson['scenario'].get('config',{}))
    catalog=deepcopy(app.catalog)
    if 'blackout_duration' in lesson['scenario']:
        card=catalog['blackout']
        effect=next(effect for effect in card['effects'] if effect['kind']=='blackout')
        duration=lesson['scenario']['blackout_duration']
        card['description']=card['description'].replace(f'{effect["duration"]:g} 秒',f'{duration:g} 秒',1)
        effect['duration']=duration
    for card in catalog.values():card['copies']=6
    game=Game(config,catalog,seed=20261125)
    pool=sorted(game.draw_pile+game.discard+sum([p.hand for p in game.players],[]),key=lambda c:c.uid)
    def take(kind):
        card=next((c for c in pool if c.definition==kind),None)
        if card is None:raise ValueError('教學缺少卡牌：'+kind)
        pool.remove(card);return card
    for player in (0,1):game.players[player].hand=[take(kind) for kind in lesson['scenario']['hands'][str(player)]]
    next_draws=[take(kind) for kind in lesson['scenario'].get('draw_order',[])]
    game.draw_pile=pool+list(reversed(next_draws));game.discard=[]
    return game


class Tutorial:
    def __init__(self,app):
        self.app=app;self.lessons=load_lessons(app.root)
        self.page='home';self.lesson=None;self.role=0;self.step_index=0
        self.applying=False;self.drawing_controls=False
        self.block_until=0;self.next_action=0;self.animation=None;self.phase_banner=None;self.pending_step_until=0
        self.feedback_animation=None
        self.auto_index=0;self.announced=False;self.auto_label='';self.feedback='';self.error='';self.focus_started=0;self.graph_geometry=None;self.turn_notice=None;self.notice_turn=None
        app.lab_mode=None;app.scene='tutorial';app.game=None
        app.message='';app.message_until=0;app.log_open=False

    @property
    def current(self):
        if self.lesson is None:return None
        return self.lesson['steps'][self.step_index]

    @property
    def completed(self):
        return set(self.app.preferences.get('tutorial_completed',[])) & set(self.lessons)

    @property
    def uses_story_template(self):
        return bool(self.lesson and self.lesson.get('template')=='story')

    def start_lesson(self,lesson_id):
        lesson=self.lessons[lesson_id]
        try:game=build_game(self.app,lesson)
        except (ValueError,KeyError) as error:
            self.app.notify('教學資料有誤：'+str(error));return
        self.lesson=lesson;self.role=lesson['role']
        self.return_page='cards' if lesson['group']=='cards' else 'home'
        self.step_index=0;self.block_until=0;self.animation=None;self.error='';self.phase_banner=None;self.pending_step_until=0
        self.turn_notice=None;self.notice_turn=None
        a=self.app;a.reset_card_animation();a.game=game;a.scene='battle';a.lab_mode=None
        a.selected=None;a.detail_scroll=0;a.reset_hand_scroll()
        a._preview_key=None;a._preview_wave=None;a.log_open=False
        a.seen_events=len(game.events);a.message='';a.message_until=0
        a.snore_score_animations.clear()
        a.camera_duration=650;a.camera_x=a.camera_from=a.camera_target=game.x
        self.enter_step()

    def hidden_opponent(self):
        return bool(self.uses_story_template and self.app.game.active!=self.role and not self.current.get('show_opponent'))

    def banner_active(self):
        return bool(self.phase_banner and pygame.time.get_ticks()<self.phase_banner['start']+self.phase_banner['duration_ms'])

    def ready(self):
        return not banners.active(self.turn_notice) and not self.pending_step_until and not self.banner_active() and not self.app.camera_moving() and pygame.time.get_ticks()>=self.block_until and not self.error

    def card_uid(self,kind):
        return next(c.uid for c in self.app.game.players[self.app.game.active].hand if c.definition==kind)

    def enter_step(self):
        self.focus_started=pygame.time.get_ticks()
        self.feedback='';self.auto_index=0;self.announced=False;self.auto_label=''
        self.feedback_animation=None
        self.next_action=pygame.time.get_ticks()+700
        if (self.current['kind'] in ('command','auto') or self.current.get('presentation')=='action_banner') and self.notice_turn!=self.app.game.turn:
            self.notice_turn=self.app.game.turn
            self.turn_notice=banners.turn_notice(self.app.game.active,self.role)
            self.focus_started+=banners.TURN_MS
        if self.current['kind']=='select':
            self.app.selected=None
            if not self.current.get('quiz'):
                uid=self.card_uid(self.current['card'])
                index=next(i for i,c in enumerate(self.app.game.players[self.role].hand) if c.uid==uid)
                self.app.hand_offset=max(0,index-3)

    def advance(self):
        self.step_index+=1;self.enter_step()

    def illustrate_button(self,label):
        # 顯示真正的規則資格；教學步驟是否接受點擊仍由 button_enabled 控制。
        return bool(label=='打巴掌！' and self.lesson and self.lesson['id']=='slapper'
                    and self.app.game.active==self.role and self.app.game.eligible())

    def button_enabled(self,label):
        if self.drawing_controls:return True
        step=self.current
        if step and step.get('confirm_on_play') and label==ACTION_LABELS['play']:return self.ready()
        return bool(self.ready() and step and step['kind']=='command' and label==ACTION_LABELS.get(step['action']))

    def allow_command(self,action,uid):
        if self.applying:return True
        step=self.current
        if self.ready() and step and step.get('confirm_on_play') and action=='play':
            if uid is None:return False
            if uid!=self.card_uid(step['card']):
                feedback='不對喔，再想想吧！'
                if self.lesson['id']=='snorer':
                    _,height=self.next_landing()
                    if abs(height)<self.app.game.config['amplitude']:
                        feedback=f'不對喔，{height:+.1f} 還在兩條閾值線之間。'
                self.show_feedback(feedback)
                return False
            self.advance()
            return True
        if not self.ready() or not step or step['kind']!='command' or self.app.game.active!=self.role:return False
        return action==step['action'] and (action!='play' or uid==self.card_uid(step['card']))

    def allow_selection(self,uid):
        step=self.current
        if not self.ready() or not step or self.app.game.active!=self.role:return False
        if step['kind']!='select' and not (step['kind']=='command' and step['action']=='play'):return False
        card=next((c for c in self.app.game.players[self.role].hand if c.uid==uid),None)
        if card is None:return False
        return bool(step.get('quiz') or card.definition==step['card'])

    def after_select(self):
        step=self.current
        if step['kind']=='select':
            if step.get('confirm_on_play'):
                self.feedback='';self.feedback_animation=None;return
            if self.app.selected==self.card_uid(step['card']):self.advance()
            elif self.app.selected is not None:
                self.show_feedback('不對喔，再想想吧！')
        elif step['kind']=='command' and step['action']=='play' and self.app.selected is None:
            self.step_index-=1;self.enter_step()

    def after_command(self,actor,action,uid):
        now=pygame.time.get_ticks();game=self.app.game
        if action in ('score','slap') and not (self.uses_story_template and actor!=self.role):
            self.animation=None
            if action=='slap':
                event=next(e for e in reversed(game.events) if e['type']=='slapped')
                self.animation=dict(kind='score',text=f'+{event["points"]} 分',start=now)
            self.block_until=now+650
        elif action=='play' and not (self.uses_story_template and actor!=self.role):
            event=next(e for e in reversed(game.events) if e['type']=='card_played' and e['card_uid']==uid)
            self.animation=dict(kind='card',text=game.catalog[event['card_id']]['name'],start=now)
            self.block_until=now+750
        if action=='play' and self.uses_story_template and actor!=self.role:self.animation=None
        if game.phase=='ended':self.turn_notice=None
        elif game.turn!=self.notice_turn:
            self.notice_turn=game.turn
            self.turn_notice=banners.turn_notice(game.active,self.role,now+3500 if action=='slap' and not self.applying else now)
        if action=='slap' and not self.applying:
            self.pending_step_until=now+3500
            return
        if not self.applying:self.advance()
        if game.active==self.role and (action=='to_cards' or actor!=self.role):
            title='出牌階段' if game.phase=='cards' else '行動階段'
            hint=self.phase_hint(game.phase)
            phase_start=max(now+650 if self.app.camera_moving() else now,(self.turn_notice['start']+banners.TURN_MS) if banners.active(self.turn_notice) else now)
            self.phase_banner=dict(title=title,hint=hint,start=phase_start,duration_ms=2400)

    def after_slap_animation(self,now):
        """得分已在動畫裡演過，不再重複顯示；鏡頭到位後就接著說明。"""
        self.animation=None
        self.block_until=now
        if self.pending_step_until:self.pending_step_until=now+1200
        if self.turn_notice:self.turn_notice['start']=now+1200 if self.pending_step_until else now
        if self.phase_banner:self.phase_banner['start']=max(self.phase_banner['start'],now)

    def phase_hint(self,phase):
        custom=self.lesson.get('phase_hints',{}).get(phase)
        if custom:return custom
        if self.lesson['group']=='cards':
            return '選擇本關要演示的牌，先看效果再出牌。' if phase=='cards' else '回到你的回合，觀察剛才的卡牌效果。'
        if phase=='cards':return '換你出牌了。試著替下一次落點創造機會吧！'
        return '輪到你了！看看這次落點，能不能打巴掌？' if self.role==1 else '又輪到你了！看看這次的落點，能不能取得分數？'


    def tick(self):
        if self.pending_step_until:
            if pygame.time.get_ticks()>=self.pending_step_until:
                self.pending_step_until=0;self.advance()
            return
        if self.current and self.current['kind']=='showcase':
            if self.ready() and pygame.time.get_ticks()-self.focus_started>=self.current['duration_ms']:
                self.advance()
            return
        if not self.current or self.current['kind']!='auto' or not self.ready() or pygame.time.get_ticks()<self.next_action:return
        actions=self.current['actions']
        if self.auto_index>=len(actions):self.advance();return
        item=actions[self.auto_index]
        try:
            uid=self.card_uid(item['card']) if item.get('card') else None
            if uid is not None and not self.announced and not self.hidden_opponent():
                self.app.selected=uid;self.announced=True
                self.auto_label='示範出牌：'+self.app.game.catalog[item['card']]['name']
                self.next_action=pygame.time.get_ticks()+700;return
            self.app.selected=uid;self.applying=True
            revision=self.app.game.revision
            self.app.command(item['action'])
            if self.app.game.revision==revision:raise ValueError('劇本操作沒有成功：'+item['action'])
            self.auto_index+=1;self.announced=False;self.auto_label=''
            self.next_action=pygame.time.get_ticks()+650
        except (ValueError,KeyError,StopIteration) as error:
            self.error=str(error)
        finally:self.applying=False

    def acknowledge(self):
        if self.ready() and self.current['kind'] in ('info','observe'):self.advance()

    def return_to_list(self):
        a=self.app;a.reset_card_animation()
        self.page=self.return_page;self.lesson=None
        a.game=None;a.scene='tutorial';a.selected=None;a.log_open=False
        a.camera_x=a.camera_from=a.camera_target=0
        self.animation=None;self.error='';self.feedback='';self.pending_step_until=0

    def complete(self):
        if not self.ready() or self.current['kind']!='finish':return
        done=list(self.app.preferences.get('tutorial_completed',[]))
        if self.lesson['id'] not in done:done.append(self.lesson['id'])
        self.app.preferences['tutorial_completed']=done
        self.app.preferences['tutorial_done']=True
        try:self.app.save_preferences()
        except OSError as error:self.app.notify('完成標記無法儲存：'+str(error))
        self.return_to_list()

    def back(self):
        if self.lesson is not None:self.return_to_list()
        elif self.page=='cards':self.page='home'
        else:
            a=self.app;a.tutorial=None;a.game=None
            a.set_scene('menu')

    def text_context(self):
        g=self.app.game
        return dict(height=f'{g.y:+.1f}',slap_points=slap_points(g.y,g.config['slap_base'],g.stat('score_bonus',self.role)) if g.y>0 else 0,
                    slaps_left=g.slaps_left,slap_base=f'{g.config["slap_base"]:g}',
                    hand_limit=g.stat('hand_limit',self.role),preview=f'{g.stat("preview",self.role):g}',
                    interval=f'{g.stat("interval",self.role):g}',duration=f'{g.stat("duration"):g}',position=f'{g.x:g}')

    def format_text(self,text):
        return self.app.tr(text).format(**self.text_context())

    def next_landing(self):
        a=self.app;g=a.game;interval=g.stat('interval',self.role)
        card=next((c for c in g.players[g.active].hand if c.uid==a.selected),None)
        if card:
            for effect in g.card_effects(g.catalog[card.definition]):
                if effect['kind']=='interval' and effect.get('target','all') in ('self','all'):
                    interval=max(.5,interval+effect['amount'])
        x=g.x+2*interval
        if card and any(e['kind']=='hold_landing' for e in g.card_effects(g.catalog[card.definition])):
            x=g.x+interval
        wave=a.selected_wave_preview() if a.selected is not None else None
        return x,(wave or g.wave).value(x)

    def draw_intro(self):
        a=self.app;done=self.completed
        a.page_heading('新手教學' if self.page=='home' else '關於卡牌',65,39,38)
        a.wrap('重看開頭動畫，或選一關練習角色與卡牌。' if self.page=='home' else
               '挑一關親自試牌，看看效果如何改變對局。',68,115,1120,20,MUTED)
        if self.page=='home':
            entries=[('opening','開頭動畫','從半夜的呼聲，看兩個室友如何開始今晚的對決。'),
                     ('snorer','關於打呼者','用出牌替下一次落點創造得分機會。'),
                     ('slapper','關於打巴掌者','先保留低分機會，出牌創造高點，再挑戰第二次出手。'),
                     ('cards','關於卡牌','分關體驗波型、建立優勢、時間與特殊效果。')]
        else:entries=[(l['id'],l['title'],l.get('summary','點選開始演示，依序認識卡牌效果。')) for l in self.lessons.values() if l['group']=='cards']
        for i,(id,title,description) in enumerate(entries):
            y=175+i*125
            a.draw_frame((65,y,1150,108))
            a.text(title,90,y+16,26)
            a.text(description,92,y+62,18,MUTED)
            if id=='opening':
                a.button('重看開頭動畫',(950,y+27,240,48),a.start_opening,accent=True)
                continue
            if id=='cards':
                total=sum(l['group']=='cards' for l in self.lessons.values())
                count=sum(l['group']=='cards' and l['id'] in done for l in self.lessons.values())
                finished=count==total
                badge=f'已完成 {count}/{total}' if finished else f'{count}/{total} 已完成'
            else:
                finished=id in done;badge='已完成' if finished else '未完成'
            if finished:
                pygame.draw.circle(a.canvas,GREEN,(766,y+31),11,2)
                pygame.draw.lines(a.canvas,GREEN,False,[(760,y+31),(765,y+36),(773,y+25)],2)
            a.text(badge,788 if finished else 755,y+22,18,GREEN if finished else MUTED)
            fn=(lambda:self.show_cards()) if id=='cards' else (lambda key=id:self.start_lesson(key))
            a.button('選擇教學' if id=='cards' else '重玩' if id in done else '開始演示',(950,y+27,240,48),fn,accent=True)
        a.button('返回上頁',(65,740,210,48),self.back)

    def show_cards(self):self.page='cards'

    def draw_overlay(self):
        a=self.app;step=self.current
        if self.pending_step_until:
            self.draw_lesson_header()
            self.draw_avatar_narration('啪！波形重置。接著換打呼者行動。')
            self.draw_animation()
            return
        if banners.active(self.turn_notice):
            self.draw_lesson_header()
            banners.draw_turn(a,self.turn_notice)
            return
        if self.banner_active():
            self.draw_lesson_header()
            self.draw_phase_banner(self.phase_banner)
            return
        focus=step.get('focus','')
        spotlight=bool(focus)
        presentation=step.get('presentation')
        if focus.startswith('special_') and focus!='special_flashlight':
            self.draw_special_focus(a.canvas.copy())
        elif focus in ('hand_limit','preview_range','interval','duration'):self.draw_stat_focus(a.canvas.copy())
        elif focus.startswith('wave_'):self.draw_wave_comparison()
        elif spotlight and focus not in ('special_flashlight','scoreboard'):self.draw_spotlight(a.canvas.copy())
        elif presentation=='role_intro' and focus!='scoreboard':a.translucent_rect(a.canvas.get_rect(),(0,0,0),155)
        elif presentation=='locate_chances':self.draw_chance_location()
        elif presentation=='action_banner':self.draw_phase_banner()
        elif presentation in ('locate_score','locate_slap'):self.draw_score_location()
        self.draw_lesson_header()
        if focus=='scoreboard':self.draw_scoreboard_focus()
        self.drawing_controls=True
        try:
            if step['kind']!='info':
                a.button('返回清單',(1060,20,165,36),self.return_to_list)
            if step['kind'] in ('observe','finish'):
                label='完成教學' if step['kind']=='finish' else '下一步'
                rect=(1020,752,200,50) if spotlight or presentation=='role_intro' else (995,475,235,46)
                a.button(label,rect,self.complete if step['kind']=='finish' else self.acknowledge,enabled=self.ready(),accent=True)
        finally:self.drawing_controls=False
        if not spotlight:self.draw_focus()
        self.draw_animation()
        if step['kind']=='info':self.draw_info_card()
        elif presentation!='action_banner':
            self.draw_avatar_narration()
        self.draw_feedback()
        if step['kind']=='showcase' and not self.error:
            a.draw_frame((970,752,250,62))
            a.text('展示中…',990,760,19,GOLD)
            a.text('稍後自動繼續',990,787,17,TEXT)

    def draw_lesson_header(self):
        a=self.app
        header=pygame.Rect(24,7,1226,112)
        a.draw_frame(header,(22,35,58))
        title=a.tr(self.lesson['title'])
        a.text(f'{title} · {self.step_index+1}/{len(self.lesson["steps"])}',48,17,22,GOLD)
        a.draw_battle_score()
        phase={'action':'行動階段','cards':'出牌階段'}.get(a.game.phase)
        if phase:a.text(phase,48,54,18,MUTED)

    def draw_scoreboard_focus(self):
        a=self.app
        rect=pygame.Rect(a.canvas.get_width()//2-166,18,332,66)
        score=a.canvas.subsurface(rect).copy()
        a.translucent_rect(a.canvas.get_rect(),(0,0,0),157)
        a.canvas.blit(score,rect)
        pygame.draw.rect(a.canvas,GOLD,rect,3,border_radius=8)

    def draw_avatar_narration(self,message=None,*,started=None):
        a=self.app;step=self.current
        compact=message is not None or step['kind'] in ('command','select','auto') or step.get('presentation')=='preview_hold'
        controls_at_bottom=step.get('focus')=='special_flashlight'
        compact=compact or controls_at_bottom
        elapsed=max(0,pygame.time.get_ticks()-(self.focus_started if started is None else started))
        if started is None and self.phase_banner:
            elapsed=min(elapsed,max(0,pygame.time.get_ticks()-self.phase_banner['start']-self.phase_banner['duration_ms']))

        focus=step.get('focus')
        expression='snorer_idle' if self.role==0 else 'idle'
        if step['kind']=='finish' or step.get('action') in ('score','slap'):expression='score'
        elif focus in ('score_button','next_landing') or (
                self.feedback_animation and pygame.time.get_ticks()-self.feedback_animation['start']<self.feedback_animation['duration']):
            expression='surprised'
        elif step['kind']=='select':expression='cards'
        elif step.get('action')=='play':expression='mischief'
        elif step['kind']=='auto':expression='sleep'
        bounce=round(12*math.sin(math.pi*min(1,elapsed/360)))
        a.draw_player_avatar(self.role,expression,center=(116,732-bounce))

        text=a.tr(message) if message else (a.tr('示範暫停，請返回清單重試。') if self.error else self.format_text(
            step.get('hint',step.get('body',''))))
        clauses=[part.strip() for part in re.split(r'(?<=[。！？；])|(?<=[.!?])\s+|\n',text) if part.strip()]
        if message is None and step.get('footer'):clauses.append(self.format_text(step['footer']))
        left=198
        right=948 if controls_at_bottom or not compact else 1208
        panel=pygame.Rect(left,762 if compact else 565,right-left,72 if compact else 180)
        a.draw_frame(panel,PANEL)
        y=panel.top+8
        if not compact and step.get('title'):
            title=a.fitted_text(step['title'],25,panel.width-36,GOLD)
            a.canvas.blit(title,(panel.left+18,y))
            y+=36
        size=17 if compact else 20
        if a.preferences['language']=='en':
            max_rows=3 if compact else 5
            while size>13 and sum(len(a.description_lines(clause,panel.width-36,size,bold=True))
                                  for clause in clauses)>max_rows:
                size-=1
        font=a.assets.font(size,bold=True)
        for index,clause in enumerate(clauses):
            progress=max(0,min(1,(elapsed+90-index*440)/230))
            if progress==0:break
            rise=round(9*(1-progress)**2)
            for line in a.description_lines(clause,panel.width-36,size,bold=True):
                picture=font.render(line,True,CYAN if clause==step.get('footer') else TEXT)
                picture.set_alpha(round(255*progress))
                a.canvas.blit(picture,(panel.left+18,y+rise))
                y+=size+(3 if compact else 4)

    def show_feedback(self,text):
        self.feedback=text
        self.feedback_animation=dict(text=text,start=pygame.time.get_ticks(),
                                     duration=2200)

    def draw_feedback(self):
        notice=self.feedback_animation
        if not notice:return
        elapsed=pygame.time.get_ticks()-notice['start']
        duration=notice['duration']
        if elapsed>=duration:return
        # 類似得分浮字，彈起後稍留再淡出；不鎖定選牌，也不改對局狀態。
        rise=18*(1-(1-min(1,elapsed/220))**3)+8*min(1,elapsed/duration)
        alpha=round(255*min(1,(duration-elapsed)/350))
        text=self.app.fitted_text(notice['text'],27,680,(255,146,124))
        panel=pygame.Surface((text.get_width()+36,54),pygame.SRCALPHA)
        pygame.draw.rect(panel,(*PANEL,240),panel.get_rect(),border_radius=10)
        panel.blit(text,text.get_rect(center=panel.get_rect().center));panel.set_alpha(alpha)
        self.app.canvas.blit(panel,panel.get_rect(center=(525,558-round(rise))))

    def draw_phase_banner(self,banner=None):
        step=banner or self.current
        started=step.get('start',self.focus_started)
        banners.draw(self.app,step.get('title','行動階段'),'',
                     started,step['duration_ms'])
        if step.get('hint'):
            self.draw_avatar_narration(step['hint'],started=started)

    def draw_chance_location(self):
        a=self.app
        rect=a.slap_badge_rect()
        border=GOLD if math.sin((pygame.time.get_ticks()-self.focus_started)/180)>0 else CYAN
        pygame.draw.rect(a.canvas,border,rect.inflate(12,12),4,border_radius=12)

    def draw_special_focus(self,background):
        a=self.app;step=self.current
        hand=step['focus']=='special_hand'
        target=self.hand_focus_rect() if hand else pygame.Rect(40,119,1200,300)
        dest=pygame.Rect(140,145,1000,400) if hand else pygame.Rect(100,150,1080,330)
        shade=pygame.Surface((1280,840),pygame.SRCALPHA);shade.fill((0,0,0,185));a.canvas.blit(shade,(0,0))
        elapsed=max(0,pygame.time.get_ticks()-self.focus_started)
        t=min(1,elapsed/650);ease=t*t*(3-2*t)
        wide=target.inflate(round(target.width*.15),round(target.height*.15))
        crop=pygame.Rect(*(round(v+(end-v)*ease) for v,end in zip(wide,target))).clip(background.get_rect())
        a.canvas.blit(pygame.transform.smoothscale(background.subsurface(crop),dest.size),dest)
        pygame.draw.rect(a.canvas,GOLD,dest.inflate(8,8),3,border_radius=12)
    def draw_stat_focus(self,background):
        a=self.app;g=a.game;step=self.current;focus=step['focus']
        elapsed=max(0,pygame.time.get_ticks()-self.focus_started)
        ease=min(1,elapsed/650);ease=ease*ease*(3-2*ease)
        shade=pygame.Surface((1280,840),pygame.SRCALPHA);shade.fill((0,0,0,185));a.canvas.blit(shade,(0,0))
        if focus=='hand_limit':target=self.hand_focus_rect();dest=pygame.Rect(140,145,1000,400)
        elif focus=='preview_range':target=pygame.Rect(340,149,600,240);dest=pygame.Rect(140,145,1000,400)
        elif focus=='interval':target=pygame.Rect(36,425,480,42);dest=pygame.Rect(180,220,900,100)
        else:target=pygame.Rect(40,119,1200,340);dest=pygame.Rect(100,145,1080,306)
        wide=target.inflate(round(target.width*.2),round(target.height*.2))
        crop=pygame.Rect(*(round(v+(end-v)*ease) for v,end in zip(wide,target))).clip(background.get_rect())
        a.canvas.blit(pygame.transform.smoothscale(background.subsurface(crop),dest.size),dest)
        pygame.draw.rect(a.canvas,GOLD,dest.inflate(8,8),3,border_radius=12)
        def screen(x,y):return dest.x+(x-crop.x)*dest.width/crop.width,dest.y+(y-crop.y)*dest.height/crop.height
        if focus=='hand_limit':
            px,py=screen(a.hand_viewport().left-5,534)
            w=330*dest.width/crop.width;h=30*dest.height/crop.height
            pygame.draw.rect(a.canvas,GOLD,(px,py,w,h),3,border_radius=8)
        elif focus=='preview_range':
            inner,left_x,pps,scale,cy=self.graph_geometry
            x=inner.centerx+g.stat('preview',self.role)*pps
            mx,_=screen(x,inner.top)
            if 'baseline' in step:
                old=screen(inner.centerx+step['baseline']*pps,inner.top)[0]
                glow=pygame.Surface(dest.size,pygame.SRCALPHA)
                pygame.draw.rect(glow,(*CYAN,75),(max(0,old-dest.x),0,max(0,min(dest.right,mx)-max(dest.left,old)),dest.height))
                a.canvas.blit(glow,dest)
                pygame.draw.line(a.canvas,MUTED,(round(old),dest.top),(round(old),dest.bottom),2)
            pygame.draw.line(a.canvas,GOLD,(round(mx),dest.top),(round(mx),dest.bottom),3)
            a.text(f'可見範圍 {g.stat("preview",self.role):g}',dest.left+18,dest.top+15,24,GOLD)
        elif focus=='duration':
            inner,left_x,pps,scale,cy=self.graph_geometry
            end=g.stat('duration');end_x=inner.left+(end-left_x)*pps
            if inner.left<=end_x<=inner.right:
                mx,my=screen(end_x,inner.top)
                bottom=screen(end_x,inner.bottom)[1]
                pygame.draw.line(a.canvas,GOLD,(round(mx),round(my)),(round(mx),round(bottom)),4)
                a.text(f'終點 {end:g}',max(dest.left+15,min(dest.right-115,mx-100)),dest.top+14,24,GOLD)
            if 'baseline' in step:
                old_x=inner.left+(step['baseline']-left_x)*pps
                if inner.left<=old_x<=inner.right:
                    mx,my=screen(old_x,inner.top);bottom=screen(old_x,inner.bottom)[1]
                    for yy in range(round(my),round(bottom),16):pygame.draw.line(a.canvas,MUTED,(round(mx),yy),(round(mx),min(yy+8,round(bottom))),2)
    def draw_score_location(self):
        a=self.app
        elapsed=pygame.time.get_ticks()-self.focus_started
        rect=pygame.Rect(45,475,150 if self.role==0 else 225,46)
        border=GOLD if math.sin(elapsed/180)>0 else CYAN
        pygame.draw.rect(a.canvas,border,rect.inflate(12,12),4,border_radius=12)
    def wave_comparison(self):
        g=self.app.game;focus=self.current['focus']
        card=next(c for c in g.players[g.active].hand if c.uid==self.app.selected)
        preview=self.app.selected_wave_preview()
        if focus=='wave_expiry':
            duration=next(e['duration'] for e in g.catalog[card.definition]['effects'] if 'duration' in e)
            x=g.x+duration
        else:
            interval=g.stat('interval',g.active)
            x=g.x+interval if focus=='wave_opponent' else g.x+interval+g.stat('interval',1-g.active)
        return x,g.wave.value(x),preview.value(x),preview

    def draw_wave_comparison(self):
        a=self.app;g=a.game;step=self.current
        x,old,new,preview=self.wave_comparison()
        elapsed=max(0,pygame.time.get_ticks()-self.focus_started)
        t=min(1,elapsed/650);ease=t*t*(3-2*t)
        # 由完整未來範圍收近至同一時間位置，不改真實對局與鏡頭座標。
        span=10-4*ease;left=x-span/2
        rect=pygame.Rect(140,150,1000,390)
        shade=pygame.Surface((1280,840),pygame.SRCALPHA);shade.fill((0,0,0,185));a.canvas.blit(shade,(0,0))
        a.panel(rect,PANEL)
        samples=[]
        for px in range(rect.left,rect.right+1,2):
            at=left+(px-rect.left)*span/rect.width
            if at>=0:samples.append((px,at,g.wave.value(at),preview.value(at)))
        scale=145/max([50]+[abs(v) for row in samples for v in row[2:]])
        cy=rect.centery
        pygame.draw.line(a.canvas,MUTED,(rect.left,cy),(rect.right,cy),1)
        colors=(CYAN,(220,159,255))
        for col,color in enumerate(colors,2):
            points=[(px,cy-row[col]*scale) for row in samples for px in [row[0]]]
            if len(points)>1:pygame.draw.lines(a.canvas,color,False,points,3)
        mx=round(rect.centerx)
        pygame.draw.line(a.canvas,GOLD,(mx,rect.top+45),(mx,rect.bottom-10),1)
        if step['focus']=='wave_expiry':
            a.text(f'效果結束位置 x={x:g}',rect.left+20,rect.top+15,24,GOLD)
            a.text('目前波形',rect.left+20,rect.bottom-35,20,CYAN)
            a.text('選牌後的預覽',rect.left+175,rect.bottom-35,20,colors[1])
        else:
            py_old=round(cy-old*scale);py_new=round(cy-new*scale)
            pygame.draw.circle(a.canvas,CYAN,(mx,py_old),10,3)
            pygame.draw.circle(a.canvas,colors[1],(mx,py_new),8)
            if abs(py_new-py_old)>20:self.draw_arrow((mx+18,py_old),(mx+18,py_new))
            a.text(f'同一個落點時間 x={x:g}',rect.left+20,rect.top+15,24,GOLD)
            a.text(f'原落點 {old:+.1f}',rect.left+20,rect.bottom-35,22,CYAN)
            a.text(f'新落點 {new:+.1f}',rect.left+300,rect.bottom-35,22,colors[1])
        pygame.draw.rect(a.canvas,GOLD,rect,3,border_radius=12)
    def draw_spotlight(self,background):
        """只放大正式畫面截圖，不改遊戲座標、落點或操作範圍。"""
        a=self.app;step=self.current;focus=step['focus']
        elapsed=max(0,pygame.time.get_ticks()-self.focus_started)
        t=min(1,elapsed/650);ease=t*t*(3-2*t)
        shade=pygame.Surface((1280,840),pygame.SRCALPHA)
        shade.fill((0,0,0,int(165+25*ease)));a.canvas.blit(shade,(0,0))
        if focus in ('score_button','slap_button','slap_chances'):
            target=a.slap_badge_rect().inflate(20,20) if focus=='slap_chances' else pygame.Rect(35,465,170 if focus=='score_button' else 245,66)
            dest=pygame.Rect(95,235,560,217)
        else:
            inner=self.graph_geometry[0]
            target=pygame.Rect(inner.centerx-300,inner.top,600,inner.height)
            dest=pygame.Rect(140,145,1000,400)
        wide=target.inflate(int(target.width*.35),int(target.height*.35))
        crop=pygame.Rect(*(round(v+(end-v)*ease) for v,end in zip(wide,target))).clip(background.get_rect())
        picture=pygame.transform.smoothscale(background.subsurface(crop),dest.size)
        a.canvas.blit(picture,dest)
        pygame.draw.rect(a.canvas,GOLD,dest.inflate(8,8),3,border_radius=12)
        if focus in ('score_button','slap_button','slap_chances'):
            self.draw_symbol('？' if focus=='score_button' else '！',590,175+int(math.sin(elapsed/170)*5))
            a.text('灰色：現在還不能按' if focus=='score_button' else '剩餘的出手機會' if focus=='slap_chances' else '亮起來：現在可以打！',175,485,24,GOLD)
        else:
            inner,left_x,pps,scale,cy=self.graph_geometry
            marker_y=a.game.wave.value(a.camera_x) if a.camera_moving() else a.game.y
            def screen(x,y):return (dest.x+(x-crop.x)*dest.width/crop.width,dest.y+(y-crop.y)*dest.height/crop.height)
            mx,my=screen(inner.centerx,cy-marker_y*scale)
            upper=screen(inner.left,cy-a.game.config['amplitude']*scale)[1]
            lower=screen(inner.left,cy+a.game.config['amplitude']*scale)[1]
            if self.role==1:
                zero=screen(inner.left,cy)[1]
                if focus=='positive_landing':
                    glow=pygame.Surface(dest.size,pygame.SRCALPHA)
                    alpha=int(40+60*(.5+.5*math.sin(elapsed/240)))
                    pygame.draw.rect(glow,(*GOLD,alpha),(0,0,dest.width,max(0,min(dest.height,int(zero-dest.y)))))
                    a.canvas.blit(glow,dest)
                pygame.draw.line(a.canvas,GOLD,(dest.left,round(zero)),(dest.right,round(zero)),2)
                a.text('0：上方是正值',dest.left+20,round(zero)+8,22,GOLD)
                pygame.draw.circle(a.canvas,GOLD,(round(mx),round(my)),int(24+3*math.sin(elapsed/180)),3)
                self.draw_arrow((round(mx)-100,round(my)-80),(round(mx)-25,round(my)-20))
            elif focus=='next_landing':
                nx,ny=self.next_landing()
                px=inner.left+(nx-left_x)*pps
                mx,my=screen(px,cy-ny*scale)
                pygame.draw.circle(a.canvas,GOLD,(round(mx),round(my)),int(24+3*math.sin(elapsed/180)),3)
                self.draw_arrow((round(mx)-100,round(my)-90),(round(mx)-20,round(my)-20))
                a.text(f'下次輪到你：{ny:+.1f}',dest.x+25,dest.y+18,25,GOLD)
            elif focus=='landing':
                pygame.draw.circle(a.canvas,GOLD,(int(mx),int(my)),int(24+3*math.sin(elapsed/180)),3)
                self.draw_arrow((400,205),(int(mx)-45,int(my)-40))
                a.text('看這個數字',225,170,25,GOLD)
            else:
                glow=pygame.Surface(dest.size,pygame.SRCALPHA)
                alpha=int(35+85*(.5+.5*math.sin(elapsed/240)))
                up=max(0,min(dest.height,int(upper-dest.y)))
                down=max(0,min(dest.height,int(lower-dest.y)))
                pygame.draw.rect(glow,(*GOLD,alpha),(0,0,dest.width,up))
                pygame.draw.rect(glow,(*GOLD,alpha),(0,down,dest.width,dest.height-down))
                a.canvas.blit(glow,dest)
                a.text('可以得分！',dest.x+30,dest.y+18,25,GOLD)
                a.text('這裡也可以！',dest.x+30,int(lower)+25,25,GOLD)
            for y,label in (() if self.role==1 else ((upper,'+50'),(lower,'-50'))):
                pygame.draw.line(a.canvas,GOLD,(dest.left,int(y)),(dest.right,int(y)),2)
                a.panel((dest.right-82,int(y)-27,74,25),(15,22,40),4)
                a.text(label,dest.right-70,int(y)-27,20,GOLD)
    def draw_symbol(self,symbol,x,y):
        font=self.app.assets.font(55)
        previous=font.get_bold()
        try:
            font.set_bold(True)
            picture=font.render(symbol,True,GOLD)
        finally:font.set_bold(previous)
        for dx,dy in ((0,0),(1,0),(0,1),(1,1)):
            self.app.canvas.blit(picture,(x+dx,y+dy))

    def draw_arrow(self,start,end):
        pygame.draw.line(self.app.canvas,GOLD,start,end,4)
        angle=math.atan2(end[1]-start[1],end[0]-start[0])
        points=[end]+[(end[0]-18*math.cos(angle+offset),end[1]-18*math.sin(angle+offset)) for offset in (-.5,.5)]
        pygame.draw.polygon(self.app.canvas,GOLD,points)

    def hand_focus_rect(self):
        viewport=self.app.hand_viewport()
        return pygame.Rect(viewport.left-10,530,viewport.width+30,240)

    def draw_focus(self):
        if not self.ready():return
        step=self.current;a=self.app;focus=[]
        if step['kind']=='command':
            rects={'score':(45,475,150,46),'slap':(45,475,225,46),'to_cards':(1010,475,225,46),'play':(650,475,180,46)}
            focus=[rects[step['action']]]
        elif step['kind']=='select':
            if step.get('quiz'):focus=[a.hand_viewport()]
            else:
                rect=a._hand_card_rects.get(self.card_uid(step['card']))
                if rect:focus=[rect]
        for rect in focus:pygame.draw.rect(a.canvas,GOLD,pygame.Rect(rect).inflate(8,8),3,border_radius=10)

    def draw_info_card(self):
        a=self.app;step=self.current
        shade=pygame.Surface((1280,840),pygame.SRCALPHA);shade.fill((0,0,0,150));a.canvas.blit(shade,(0,0))
        a.buttons=[]
        if step.get('presentation')!='story':self.draw_info_artwork(step)
        self.draw_avatar_narration()
        self.drawing_controls=True
        try:a.button('下一步',(1020,752,200,50),self.acknowledge,enabled=self.ready(),accent=True)
        finally:self.drawing_controls=False

    def draw_info_artwork(self,step):
        a=self.app
        a.draw_frame((190,145,900,390))
        image=a.assets.tutorial_image(step.get('image'))
        if image is not None:
            ratio=min(840/image.get_width(),180/image.get_height())
            picture=pygame.transform.smoothscale(image,(max(1,int(image.get_width()*ratio)),max(1,int(image.get_height()*ratio))))
            a.canvas.blit(picture,picture.get_rect(center=(640,320)))
        else:
            a.panel((220,235,840,165),(34,48,72))
            a.wrap(step.get('emphasis',''),250,290,780,28,GOLD,line_height=36,max_lines=2)

    def draw_graph_hint(self,inner,left_x,pps,scale,cy,preview):
        self.graph_geometry=(inner.copy(),left_x,pps,scale,cy)
        if self.error or self.current['kind'] not in ('select','command') or self.app.game.active!=self.role:return
        a=self.app;g=a.game;x,y=self.next_landing()
        if x>min(g.stat('duration'),a.camera_x+g.stat('preview',self.role)):return
        px=inner.left+(x-left_x)*pps;py=cy-y*scale
        if not inner.collidepoint(px,py):return
        for top in range(inner.top,inner.bottom,12):pygame.draw.line(a.canvas,GOLD,(px,top),(px,min(top+6,inner.bottom)),1)
        pygame.draw.circle(a.canvas,GOLD,(int(px),int(py)),6)
        label='選牌後預覽：' if a.selected is not None else ''
        text=a.tr(f'{label}下次輪到你 x={x:g}  {y:+.1f}')
        width,height=a.assets.font(15,bold=True).size(text)
        lx=min(inner.right-width-8,max(inner.left+8,px+12));ly=max(inner.top+5,py-height-14)
        a.panel((lx-6,ly-3,width+12,height+6),(15,22,40),4);a.text(text,lx,ly,15,GOLD)

    def draw_animation(self):
        if not self.animation:return
        elapsed=pygame.time.get_ticks()-self.animation['start']
        if elapsed>=750:return
        t=elapsed/750
        if self.animation['kind']=='score':self.app.text(self.animation['text'],555,215-int(t*45),32,GOLD)
        else:
            t=t*t*(3-2*t);center=(int(310+330*t),int(660-360*t));size=(int(120-35*t),int(185-85*t))
            ghost=pygame.Surface(size,pygame.SRCALPHA);ghost.fill((*PANEL,int(220*(1-t))))
            pygame.draw.rect(ghost,(*GOLD,int(255*(1-t))),ghost.get_rect(),2,border_radius=10)
            title=self.app.fitted_text(self.animation['text'],16,size[0]-8,GOLD);title.set_alpha(int(255*(1-t)))
            ghost.blit(title,title.get_rect(center=(size[0]//2,size[1]//2)));self.app.canvas.blit(ghost,ghost.get_rect(center=center))
