"""連線模式的Pygame介面與控制器；規則僅由network.RoomServer執行。"""
from copy import copy
import queue
import pygame
from .core import ROLES
from .network import RoomServer, RoomClient, PORT, PROTOCOL, restore_view
from .discovery import RoomBrowser
from .replay import rules_fingerprint

CYAN=(89,216,211); GOLD=(247,204,113); MUTED=(151,169,194); TEXT=(231,238,249)
PANEL=(25,37,60)


class Online:
    def __init__(self,app):
        self.app=app; self.server=None; self.client=None; self.role=None
        self.connected=False; self.pending=False; self.page='home'; self.status=''
        self.address=f'127.0.0.1:{PORT}'; self.code=''; self.port=str(PORT); self.host_role=0
        self.focus=None; self.select_all=False; self.last_revision=-1
        self.browser=None;self.room_offset=0
        self.turn_notice=None
        self.start_browser()

    def start_browser(self):
        try:self.browser=RoomBrowser(rules_fingerprint(),PROTOCOL)
        except OSError:self.status='無法搜尋同網路房間，仍可手動加入。'

    def close(self):
        if self.client: self.client.close(); self.client=None
        if self.server: self.server.close(); self.server=None
        if self.browser:self.browser.close();self.browser=None
        self.connected=False; self.pending=False
        self.turn_notice=None

    def home(self):
        self.close(); self.app.game=None; self.app.scene='online'
        self.page='home'; self.focus=None; self.status=''; self.role=None
        self.room_offset=0;self.start_browser()

    def host(self):
        self.close(); self.app.game=None
        try:
            port=int(self.port)
            if not 1<=port<=65535: raise ValueError('連接埠須介於 1 到 65535。')
            self.server=RoomServer(self.app.config,self.app.catalog,self.host_role,port,
                                   replay_dir=self.app.root/'saves/replays')
            self.client=RoomClient(('127.0.0.1',self.server.port),host_token=self.server.token)
            self.page='waiting'; self.focus=None; self.status='正在建立房間……'; self.last_revision=-1
        except (OSError,ValueError,KeyError) as error:
            self.close(); self.status='建立失敗：'+str(error)

    def join(self):
        self.close(); self.app.game=None
        try:
            host,sep,port=self.address.strip().rpartition(':')
            if not sep: host=self.address.strip(); port=str(PORT)
            if not host or not port.isdecimal() or not 1<=int(port)<=65535:
                raise ValueError('請輸入有效的主機位址，例如 192.168.1.20:47851。')
            if len(self.code)!=6 or not self.code.isascii() or not self.code.isdecimal():
                raise ValueError('請輸入六位房間密碼。')
            self.client=RoomClient((host,int(port)),self.code)
            self.page='waiting'; self.focus=None; self.status='正在連線……'; self.last_revision=-1
        except (OSError,ValueError) as error: self.status=str(error)

    def join_room(self,room):
        if not room['compatible']:
            self.status='遊戲版本不同，請雙方更新至相同版本。';return
        self.close();self.app.game=None
        self.address=f'{room["address"]}:{room["port"]}'
        self.client=RoomClient((room['address'],room['port']),lan_token=room['lan_token'])
        self.page='waiting';self.focus=None;self.status='正在加入 '+room['name']+'……'
        self.last_revision=-1

    def refresh_rooms(self):
        self.room_offset=0
        if self.browser:self.browser.refresh()
        else:self.start_browser()

    def my_turn(self):
        g=self.app.game
        return bool(self.connected and not self.pending and g and g.active==self.role and g.phase!='ended')

    def command(self,action):
        if not self.my_turn(): return
        g=self.app.game
        self.pending=self.client.send(dict(type='command',action=action,card_uid=self.app.selected,revision=g.revision))
        if not self.pending: self.app.notify('連線忙碌，請稍後再試。')

    def preview(self):
        if self.role is None: return None
        g=copy(self.app.game); g.active=self.role
        return g.preview_wave(self.app.selected)

    def tick(self):
        if not self.client: return
        for _ in range(16):
            try: msg=self.client.incoming.get_nowait()
            except queue.Empty: break
            kind=msg.get('type')
            if kind=='welcome': self.role=msg['role']; self.connected=True
            elif kind=='waiting': self.status=msg['message']
            elif kind=='state':
                try: game=restore_view(msg['state'])
                except (KeyError,ValueError,TypeError) as error:
                    self.connected=False; self.status='主機資料無法讀取：'+str(error); continue
                if game.revision<=self.last_revision: continue
                a=self.app; old=a.game; self.last_revision=game.revision
                self.pending=False; self.status='已連線'
                if old is None:
                    a.game=game; a.scene='battle'; a.seen_events=len(game.events)
                    a.camera_x=a.camera_from=a.camera_target=game.x
                else:
                    a.game=game
                    if game.x!=old.x:
                        a.camera_from=a.camera_x; a.camera_target=game.x; a.camera_started=pygame.time.get_ticks()
                    a.events()
                if game.phase=='ended':self.turn_notice=None
                elif old is None or game.turn!=old.turn:
                    self.turn_notice=dict(start=pygame.time.get_ticks(),
                        text='我的回合' if game.active==self.role else '對方的回合',
                        role=game.active,mine=game.active==self.role)
                a.selected=None; a.inspect_tool=False; a.hand_offset=0; a.detail_scroll=0
                a._preview_key=None; a._preview_wave=None
            elif kind=='rejected':
                self.pending=False; self.app.notify(msg['message'])
            elif kind in ('error','disconnected'):
                self.connected=False; self.pending=False; self.status=msg.get('message','連線已中斷。')
                self.turn_notice=None
                # EOF常接在明確拒絕訊息之後，保留第一個有意義的原因。
                self.client.close(); break

    def _set(self,name,value): setattr(self,name,value)

    def _focus(self,name):
        self.focus=name; self.select_all=False

    def field(self,name,label,rect):
        a=self.app; rect=pygame.Rect(rect)
        a.text(label,rect.x,rect.y-32,21)
        a.panel(rect,PANEL)
        pygame.draw.rect(a.canvas,CYAN if self.focus==name else MUTED,rect,2,border_radius=8)
        value=getattr(self,name)
        if self.focus==name and self.select_all:
            width=a.assets.font(23).size(value)[0]
            a.panel((rect.x+10,rect.y+9,width+8,36),(48,100,108),3)
        a.text(value+('|' if self.focus==name and pygame.time.get_ticks()%1000<500 else ''),rect.x+14,rect.y+13,23)
        a.buttons.append((rect,lambda n=name:self._focus(n)))

    def handle(self,event):
        if self.app.scene!='online' or self.page not in ('host','join') or not self.focus: return False
        if event.type==pygame.KEYDOWN:
            if event.key==pygame.K_BACKSPACE:
                self._set(self.focus,'' if self.select_all else getattr(self,self.focus)[:-1])
                self.select_all=False; return True
            if event.key==pygame.K_a and getattr(event,'mod',0)&pygame.KMOD_CTRL:
                self.select_all=True; return True
            if event.key==pygame.K_TAB:
                self._focus('code' if self.focus=='address' else 'address' if self.focus=='code' else 'port'); return True
            if event.key==pygame.K_RETURN:
                self.join() if self.page=='join' else self.host(); return True
            if event.key==pygame.K_v and getattr(event,'mod',0)&pygame.KMOD_CTRL:
                try:
                    if not pygame.scrap.get_init(): pygame.scrap.init()
                    raw=pygame.scrap.get(pygame.SCRAP_TEXT) or b''
                    self._input(raw.replace(b'\0',b'').decode('utf-8',errors='ignore'))
                except pygame.error: pass
                return True
        if event.type==pygame.TEXTINPUT:
            self._input(event.text); return True
        return False

    def _input(self,text):
        allowed='0123456789' if self.focus in ('code','port') else 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-:'
        limit=6 if self.focus=='code' else 5 if self.focus=='port' else 120
        prefix='' if self.select_all else getattr(self,self.focus)
        self._set(self.focus,(prefix+''.join(c for c in text if c in allowed))[:limit])
        self.select_all=False

    def draw(self):
        a=self.app
        a.text('連線對戰',65,55,38,CYAN)
        if self.page=='home':
            a.button('建立房間',(65,130,270,52),lambda:self._set('page','host'),accent=True)
            a.button('手動加入',(355,130,270,52),lambda:self._set('page','join'))
            a.button('重新搜尋',(965,130,250,52),self.refresh_rooms)
            a.text('同網路可加入的房間',65,220,26,GOLD)
            rooms=self.browser.listing() if self.browser else []
            last_page=((len(rooms)-1)//4)*4 if rooms else 0
            self.room_offset=max(0,min(self.room_offset,last_page))
            for i,room in enumerate(rooms[self.room_offset:self.room_offset+4]):
                rect=pygame.Rect(65,270+i*80,1150,68)
                a.panel(rect,PANEL)
                a.text(room['name'][:30],rect.x+20,rect.y+9,24,CYAN if room['compatible'] else MUTED)
                label='點選加入 · 你將擔任'+ROLES[1-room['host_role']] if room['compatible'] else '版本不同，無法加入'
                a.text(label,rect.x+20,rect.y+41,17,GOLD)
                if room['compatible']:a.buttons.append((rect,lambda r=room:self.join_room(r)))
            if not rooms:
                a.text('正在搜尋房間……',65,300,27,CYAN)
                a.text('讓另一位玩家建立房間並留在等待畫面。',65,355,23)
            if len(rooms)>4:
                a.button('上一頁',(895,600,150,42),lambda:self._set('room_offset',max(0,self.room_offset-4)),self.room_offset>0)
                a.button('下一頁',(1065,600,150,42),lambda:self._set('room_offset',self.room_offset+4),self.room_offset+4<len(rooms))
            if self.browser and self.browser.error:a.wrap(self.browser.error,65,600,800,20,GOLD)
        elif self.page=='host':
            a.text('選擇你的角色',65,170,27,GOLD)
            for role in (0,1):
                a.button(ROLES[role],(65+role*310,225,280,60),lambda r=role:self._set('host_role',r),accent=self.host_role==role)
            self.field('port','連接埠',(65,355,450,58))
            a.button('建立房間',(65,465,450,60),self.host,accent=True)
            a.text('使用主機目前的對局設定與牌堆',65,565,22)
        elif self.page=='join':
            self.field('address','主機位址',(65,230,900,58))
            self.field('code','房間密碼',(65,360,450,58))
            a.button('加入房間',(65,465,450,60),self.join,accent=True)
        elif self.page=='waiting':
            if self.server:
                a.wrap(self.server.room_name,65,175,1100,30,GOLD,max_lines=1)
                a.text(f'你的角色：{ROLES[self.server.role]}',65,240,25,CYAN)
                a.text('另一位玩家可從同網路房間列表點選加入。',65,295,23)
                a.text(f'手動加入密碼：{self.server.code}',65,370,23)
                for i,host in enumerate(self.server.addresses[:3]):
                    a.text(f'{host}:{self.server.port}',65,420+i*40,23)
                if self.server.discovery_error:a.wrap(self.server.discovery_error,65,565,1100,20,GOLD)
            else: a.text(self.address,65,200,30,GOLD)
        if self.status:a.wrap(self.status,65,660,1100,23,GOLD,line_height=32,max_lines=2)
        a.button('返回主選單' if self.page=='home' else '返回',(65,750,230,48),
                 (lambda:a.set_scene('menu')) if self.page=='home' else self.home)

    def banner(self):
        a=self.app
        text=f'你是{ROLES[self.role]} · '+('等待主機確認……' if self.pending else self.status)
        a.text(text,420,75,17,CYAN if self.connected else GOLD)

    def draw_turn_notice(self):
        notice=self.turn_notice
        if not notice or not self.connected:return
        elapsed=pygame.time.get_ticks()-notice['start']
        if elapsed>=1000:
            self.turn_notice=None;return
        t=max(0,elapsed)/1000
        x=-1280*(1-t/.18)**3 if t<.18 else 1280*((t-.82)/.18)**3 if t>.82 else 0
        color=CYAN if notice['mine'] else (255,146,124)
        stripe=pygame.Surface((1280,104),pygame.SRCALPHA)
        stripe.fill((*PANEL,235))
        pygame.draw.line(stripe,color,(0,1),(1279,1),3)
        pygame.draw.line(stripe,color,(0,102),(1279,102),3)
        title=self.app.assets.font(40).render(notice['text'],True,color)
        role=self.app.assets.font(19).render(ROLES[notice['role']],True,TEXT)
        stripe.blit(title,title.get_rect(center=(640,37)))
        stripe.blit(role,role.get_rect(center=(640,81)))
        self.app.canvas.blit(stripe,(round(x),235))

    def controls(self):
        a=self.app
        if not self.connected:
            a.wrap(self.status,48,477,950,22,GOLD,line_height=30,max_lines=2)
            a.button('返回連線大廳',(1010,475,225,46),self.home,accent=True)
        elif a.game.phase=='ended':
            p,q=[p.score for p in a.game.players]
            result='平手' if p==q else ROLES[0 if p>q else 1]+' 獲勝'
            a.text('對局結束：'+result,48,480,27,GOLD)
            a.button('返回連線大廳',(1010,475,225,46),self.home,accent=True)
        else: a.text('等待對方行動……' if not self.pending else '等待主機確認……',48,480,22,CYAN)
