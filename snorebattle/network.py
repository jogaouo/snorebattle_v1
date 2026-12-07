"""TCP房間：單一權威規則執行緒、JSON訊框、每位玩家獨立視圖。無pygame依賴。"""
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import json
import queue
import secrets
import select
import socket
import threading
import time
from .core import Game, Command, Card, Player, RuleError
from .effects import Effect
from .wave import Wave
from .achievements import Achievements
from .replay import Recorder, rules_fingerprint
from .discovery import RoomAnnouncer

PROTOCOL = 5
PORT = 47851
MAX_FRAME = 8*1024*1024
ACTIONS = {'score','action_exchange','slap','to_cards','play','discard','skip'}
STATE_FIELDS = ('id','revision','active','phase','x','y','turn','role_used',
                'slaps_left','first_landing','card_count')


def encode(message):
    data = json.dumps(message,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')+b'\n'
    if len(data)>MAX_FRAME: raise ValueError('連線資料超出大小限制')
    return data


def frames(buffer,chunk,limit=MAX_FRAME):
    buffer += chunk
    result = []
    while b'\n' in buffer:
        line,buffer = buffer.split(b'\n',1)
        if len(line)>limit: raise ValueError('連線資料過大')
        message = json.loads(line)
        if not isinstance(message,dict): raise ValueError('連線資料格式錯誤')
        result.append(message)
    if len(buffer)>limit: raise ValueError('連線資料過大')
    return buffer,result


def public_events(events,player):
    result = []
    for event in events:
        if event['type']=='game_started': continue
        event = deepcopy(event)
        if event['type']=='deck_shuffled':event.pop('order',None)
        # 玩家可先選牌預覽再得分／跳階段，選中但未出的UID仍屬私人資訊。
        if event['type']=='command_applied':event.pop('card_uid',None)
        if event['type']=='hand_locked':event.pop('names',None)
        if event['type']=='cards_drawn' and event['player']!=player:
            event['count'] = len(event.pop('cards'))
        result.append(event)
    return result


def snapshot(game,player):
    data = {key:getattr(game,key) for key in STATE_FIELDS}
    data.update(config={k:v for k,v in game.config.items() if k!='seed'},catalog=game.catalog,
        players=[dict(score=p.score,turns=p.turns,stay_next=p.stay_next,
                      blocked_names=game.view(i)['blocked_names'] if i==player else [],
                      hand=[asdict(c) for c in p.hand] if i==player else [],hand_count=len(p.hand))
                 for i,p in enumerate(game.players)],
        draw_count=len(game.draw_pile),discard=[asdict(c) for c in game.discard],
        effects=[asdict(e) for e in game.effects],points=game.points,
        wave=dict(amplitude=game.wave.amplitude,period=game.wave.period,fade=game.wave.fade,
                  versions=[(None if i==0 else x,[asdict(e) for e in effects])
                            for i,(x,effects) in enumerate(game.wave.versions)]),
        events=public_events(game.events,player))
    return data


class NetworkView(Game):
    def dispatch(self,command):
        raise RuleError('連線視圖不可在本機執行命令。')

    def view(self,player):
        result=super().view(player)
        result['opponent_hand_count']=self.hand_counts[1-player]
        return result


def restore_view(data):
    """只供讀取／預覽的Game視圖，不包含真實牌堆或對手手牌。"""
    g = NetworkView.__new__(NetworkView)
    for key in STATE_FIELDS: setattr(g,key,data[key])
    g.config=data['config']; g.catalog=data['catalog']; g.seed=None; g.save_dir=None
    g.players=[]; g.hand_counts=[]
    for p in data['players']:
        g.players.append(Player(hand=[Card(**c) for c in p['hand']],score=p['score'],turns=p['turns'],blocked_names=p['blocked_names'],stay_next=p['stay_next']))
        g.hand_counts.append(p['hand_count'])
    if type(data['draw_count']) is not int or not 0<=data['draw_count']<=100000:raise ValueError('牌堆大小不合法')
    g.draw_pile=[None]*data['draw_count']; g.discard=[Card(**c) for c in data['discard']]
    g.effects=[Effect(**e) for e in data['effects']]; g.points=data['points']; g.events=data['events']
    g.achievements=Achievements()
    w=data['wave']; g.wave=Wave(w['amplitude'],w['period'],w['fade'])
    g.wave.versions=[(float('-inf') if x is None else x,[Effect(**e) for e in es]) for x,es in w['versions']]
    return g


class RoomServer:
    def __init__(self,config,catalog,role=0,port=PORT,bind='0.0.0.0',replay_dir=None,discovery=True):
        if role not in (0,1): raise ValueError('角色不合法')
        self.config=deepcopy(config); self.catalog=deepcopy(catalog); self.role=role
        Game(self.config,self.catalog,seed=0)
        self.code=f'{secrets.randbelow(1000000):06}'
        self.token=secrets.token_hex(24); self.rules=rules_fingerprint()
        self.room_id=secrets.token_hex(12);self.lan_token=secrets.token_hex(24)
        self.room_name=(socket.gethostname()[:40] or 'Snore Battle')+' 的房間'
        self.announcer=None;self.discovery_error=''
        self.listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        try:
            option=getattr(socket,'SO_EXCLUSIVEADDRUSE',socket.SO_REUSEADDR)
            self.listener.setsockopt(socket.SOL_SOCKET,option,1)
            self.listener.bind((bind,port)); self.listener.listen(4); self.listener.setblocking(False)
        except OSError:
            self.listener.close(); raise
        self.port=self.listener.getsockname()[1]; self.stop=threading.Event()
        self.peers={}; self.game=None; self.recorder=None; self.terminal=False
        self.error=''; self.replay_path=None; self.replay_dir=Path(replay_dir) if replay_dir else None
        self.addresses=['127.0.0.1']
        self.thread=threading.Thread(target=self._run,name='snore-room',daemon=True); self.thread.start()
        threading.Thread(target=self._addresses,name='snore-addresses',daemon=True).start()
        if discovery:
            try:self.announcer=RoomAnnouncer(self)
            except OSError:self.discovery_error='無法公開至同網路列表，仍可手動加入。'

    def lan_info(self):
        if self.stop.is_set() or self.terminal or self.game is not None:return None
        if not any(p['role']==self.role for p in list(self.peers.values())):return None
        return dict(room_id=self.room_id,name=self.room_name,port=self.port,host_role=self.role,
                    protocol=PROTOCOL,rules=self.rules,lan_token=self.lan_token)

    def _addresses(self):
        # 位址探索不可阻塞接受連線，即使系統DNS回應很慢仍可用已知IP加入。
        try: self.addresses=list(dict.fromkeys(socket.gethostbyname_ex(socket.gethostname())[2]+['127.0.0.1']))
        except OSError: pass

    def _send(self,sock,message):
        if sock not in self.peers: return
        p=self.peers[sock]; p['out']+=encode(message)
        if len(p['out'])>MAX_FRAME*2: raise ValueError('對方無法接收連線資料')

    def _broadcast(self,message):
        for sock,p in list(self.peers.items()):
            if p['role'] is not None: self._send(sock,message)

    def _state(self):
        for sock,p in list(self.peers.items()):
            if p['role'] is not None:
                self._send(sock,dict(type='state',state=snapshot(self.game,p['role'])))

    def _disconnect(self,sock):
        p=self.peers.pop(sock,None)
        try: sock.close()
        except OSError: pass
        if p and p['role'] is not None:
            self.terminal=True
            self._broadcast(dict(type='disconnected',message='對方已離開，這場連線已結束。'))

    def _hello(self,sock,msg):
        p=self.peers[sock]
        if msg.get('protocol')!=PROTOCOL or msg.get('rules')!=self.rules:
            raise ValueError('遊戲版本不同，請雙方更新至相同版本再加入。')
        if self.terminal: raise ValueError('房間已結束，請重新建立。')
        host=secrets.compare_digest(str(msg.get('host_token','')),self.token)
        lan=secrets.compare_digest(str(msg.get('lan_token','')),self.lan_token)
        if not host and not lan and not secrets.compare_digest(str(msg.get('code','')),self.code):
            raise ValueError('房間密碼不正確。')
        role=self.role if host else 1-self.role
        if any(v['role']==role for v in self.peers.values()): raise ValueError('房間已滿。')
        p['role']=role
        self._send(sock,dict(type='welcome',role=role))
        if sum(v['role'] is not None for v in self.peers.values())==2:
            self.game=Game(self.config,self.catalog)
            self.recorder=Recorder(self.game,dict(mode='online',host_role=self.role))
            self._state()
        else: self._send(sock,dict(type='waiting',message='等待另一位玩家加入……'))

    def _message(self,sock,msg):
        p=self.peers[sock]
        if p['role'] is None:
            if msg.get('type')!='hello': raise ValueError('請先加入房間。')
            self._hello(sock,msg); return
        kind=msg.get('type')
        if kind=='ping': self._send(sock,dict(type='pong')); return
        if kind!='command': raise ValueError('未知連線訊息。')
        try:
            if self.terminal or self.game is None: raise RuleError('對局尚未開始或連線已結束。')
            action=msg.get('action'); revision=msg.get('revision'); uid=msg.get('card_uid')
            if not isinstance(action,str) or action not in ACTIONS: raise RuleError('不支援的操作。')
            if type(revision) is not int or revision!=self.game.revision: raise RuleError('操作已過期，請重新操作。')
            if uid is not None and type(uid) is not int: raise RuleError('卡牌格式錯誤。')
            if action not in ('play','discard','action_exchange'):uid=None
            command=Command(p['role'],action,uid,revision)
            self.game.dispatch(command); self.recorder.append(self.game,command)
            self._state()
            if self.game.phase=='ended': self._save()
        except RuleError as error: self._send(sock,dict(type='rejected',message=str(error)))

    def _save(self):
        if self.recorder and self.replay_dir:
            try:
                path=self.replay_dir/f'online_{self.game.id}.json'
                self.recorder.save(path,self.game); self.replay_path=path
            except OSError as error: self.error='回放儲存失敗：'+str(error)

    def _run(self):
        try:
            while not self.stop.is_set():
                now=time.monotonic()
                readable,writable,_=select.select([self.listener]+list(self.peers),
                    [s for s,p in self.peers.items() if p['out']],[],.05)
                if self.listener in readable:
                    sock,_=self.listener.accept(); sock.setblocking(False)
                    if len(self.peers)>=4: sock.close()
                    else: self.peers[sock]=dict(role=None,buffer=b'',out=b'',last=now,closing=False)
                    readable.remove(self.listener)
                for sock in readable:
                    if sock not in self.peers or self.peers[sock]['closing']: continue
                    try:
                        data=sock.recv(65536)
                        if not data: self._disconnect(sock); continue
                        p=self.peers[sock]; p['last']=now
                        p['buffer'],messages=frames(p['buffer'],data,4096)
                        for msg in messages: self._message(sock,msg)
                    except (OSError,ValueError,KeyError,TypeError,UnicodeError) as error:
                        if sock in self.peers:
                            self._send(sock,dict(type='error',message=str(error)))
                            self.peers[sock]['closing']=True
                for sock in writable:
                    if sock not in self.peers: continue
                    try:
                        p=self.peers[sock]; sent=sock.send(p['out']); p['out']=p['out'][sent:]
                        if p['closing'] and not p['out']: self._disconnect(sock)
                    except OSError: self._disconnect(sock)
                for sock,p in list(self.peers.items()):
                    if now-p['last']>(20 if p['role'] is not None else 5): self._disconnect(sock)
        except Exception as error:
            self.error='房間已停止：'+str(error)
        finally:
            self._save()
            for sock in list(self.peers): sock.close()
            self.peers.clear(); self.listener.close()

    def close(self):
        self.stop.set()
        if self.announcer:self.announcer.close()
        self.thread.join(timeout=1)


class RoomClient:
    def __init__(self,address,code='',host_token='',lan_token=''):
        self.address=address; self.code=code; self.host_token=host_token;self.lan_token=lan_token
        self.incoming=queue.Queue(maxsize=64); self.outgoing=queue.Queue(maxsize=64)
        self.stop=threading.Event(); self.socket=None
        self.thread=threading.Thread(target=self._run,name='snore-client',daemon=True); self.thread.start()

    def send(self,message):
        try: self.outgoing.put_nowait(message); return True
        except queue.Full: return False

    def _emit(self,message):
        self.incoming.put(message,timeout=1)

    def _run(self):
        try:
            sock=socket.create_connection(self.address,timeout=5); self.socket=sock; sock.setblocking(False)
            pending=encode(dict(type='hello',protocol=PROTOCOL,rules=rules_fingerprint(),code=self.code,host_token=self.host_token,lan_token=self.lan_token))
            buffer=b''; last=time.monotonic(); ping=last
            while not self.stop.is_set():
                now=time.monotonic()
                if now-last>20: raise OSError('連線逾時，請重新加入。')
                if now-ping>=3: pending+=encode(dict(type='ping')); ping=now
                while not self.outgoing.empty(): pending+=encode(self.outgoing.get_nowait())
                read,write,_=select.select([sock],[sock] if pending else [],[],.05)
                if write:
                    sent=sock.send(pending); pending=pending[sent:]
                if read:
                    data=sock.recv(65536)
                    if not data: raise OSError('與主機的連線已中斷。')
                    last=now; buffer,messages=frames(buffer,data)
                    for msg in messages:
                        if msg.get('type')!='pong': self._emit(msg)
        except (OSError,ValueError,UnicodeError,queue.Full) as error:
            if not self.stop.is_set():
                try: self._emit(dict(type='error',message=str(error)))
                except queue.Full: pass
        finally:
            if self.socket: self.socket.close()

    def close(self):
        self.stop.set()
        if self.socket:
            try: self.socket.shutdown(socket.SHUT_RDWR)
            except OSError: pass
        self.thread.join(timeout=.2)
