"""同網路UDP房間探索：只交換加入資訊，不執行遊戲規則。"""
from copy import deepcopy
import ipaddress
import json
import secrets
import select
import socket
import threading
import time

DISCOVERY_PORT=47852
MAGIC='snorebattle-lan'
DISCOVERY_VERSION=1
INTERVAL=1.5
TTL=5.0
MAX_PACKET=2048


def udp_socket():
    sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    # Windows會把尚未開房時的UDP埠不可達回報成下次recv錯誤；搜尋應持續。
    if hasattr(socket,'SIO_UDP_CONNRESET'):
        try:sock.ioctl(socket.SIO_UDP_CONNRESET,False)
        except OSError:pass
    return sock


def packet(message):
    raw=json.dumps(message,ensure_ascii=False,separators=(',',':')).encode('utf-8')
    if len(raw)>MAX_PACKET:raise ValueError('探索資料過大')
    return raw


def parse(raw):
    if len(raw)>MAX_PACKET:raise ValueError('探索資料過大')
    data=json.loads(raw)
    if (not isinstance(data,dict) or data.get('magic')!=MAGIC
            or type(data.get('discovery')) is not int or data['discovery']!=DISCOVERY_VERSION):
        raise ValueError('不是支援的房間探索訊息')
    return data


class RoomAnnouncer:
    def __init__(self,room,port=DISCOVERY_PORT,bind='0.0.0.0'):
        self.room=room;self.stop=threading.Event();self.error=''
        self.socket=udp_socket()
        try:
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            self.socket.bind((bind,port));self.socket.setblocking(False)
        except OSError:
            self.socket.close();raise
        self.port=self.socket.getsockname()[1]
        self.thread=threading.Thread(target=self._run,name='snore-lan-room',daemon=True);self.thread.start()

    def _run(self):
        try:
            while not self.stop.is_set():
                ready,_,_=select.select([self.socket],[],[],.1)
                if not ready:continue
                try:raw,source=self.socket.recvfrom(MAX_PACKET+1)
                except ConnectionResetError:continue
                try:
                    data=parse(raw)
                    nonce=data.get('nonce')
                    if data.get('type')!='discover' or not isinstance(nonce,str) or len(nonce)!=32:continue
                    info=self.room.lan_info()
                    if info is None:continue
                    self.socket.sendto(packet(dict(magic=MAGIC,discovery=DISCOVERY_VERSION,
                                                  type='room',nonce=nonce,**info)),source)
                except (ValueError,TypeError,UnicodeError,OSError):continue
        except OSError as error:
            if not self.stop.is_set():self.error=str(error)
        finally:self.socket.close()

    def close(self):
        self.stop.set();self.thread.join(timeout=.3)


class RoomBrowser:
    def __init__(self,rules,protocol,targets=None):
        self.rules=rules;self.protocol=protocol;self.nonce=secrets.token_hex(16)
        self.targets=targets if targets is not None else [('255.255.255.255',DISCOVERY_PORT),('127.0.0.1',DISCOVERY_PORT)]
        self.stop=threading.Event();self.wake=threading.Event();self.lock=threading.Lock()
        self.rooms={};self.error=''
        self.socket=udp_socket()
        try:
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
            self.socket.bind(('',0));self.socket.setblocking(False)
        except OSError:
            self.socket.close();raise
        self.thread=threading.Thread(target=self._run,name='snore-lan-browser',daemon=True);self.thread.start()

    def accept(self,data,source,now=None):
        """來源位址取自UDP封包，絕不採用封包自行指定的host。"""
        if data.get('nonce')!=self.nonce or data.get('type')!='room':return
        room_id=data.get('room_id');token=data.get('lan_token');name=data.get('name')
        port=data.get('port');role=data.get('host_role');rules=data.get('rules')
        if not isinstance(room_id,str) or len(room_id)!=24 or any(c not in '0123456789abcdef' for c in room_id):return
        if not isinstance(token,str) or len(token)!=48 or any(c not in '0123456789abcdef' for c in token):return
        if not isinstance(name,str) or not 1<=len(name)<=60:return
        if type(port) is not int or not 1<=port<=65535 or type(role) is not int or role not in (0,1):return
        if not isinstance(rules,str) or len(rules)!=64 or type(data.get('protocol')) is not int:return
        try:ipaddress.IPv4Address(source[0])
        except ipaddress.AddressValueError:return
        now=time.monotonic() if now is None else now
        name=''.join(c for c in name if c.isprintable()).strip()
        if not name:return
        entry=dict(room_id=room_id,name=name,
                   address=source[0],port=port,host_role=role,lan_token=token,last_seen=now,
                   compatible=rules==self.rules and data['protocol']==self.protocol)
        with self.lock:
            # 同一房間可能由廣播與loopback各回覆一次，保留一筆。
            self.rooms[room_id]=entry
            if len(self.rooms)>128:
                oldest=min(self.rooms,key=lambda key:self.rooms[key]['last_seen'])
                del self.rooms[oldest]

    def listing(self,now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            self.rooms={key:value for key,value in self.rooms.items() if now-value['last_seen']<TTL}
            return deepcopy(sorted(self.rooms.values(),key=lambda room:(not room['compatible'],room['name'],room['room_id'])))

    def refresh(self):self.wake.set()

    def _run(self):
        next_scan=0
        try:
            while not self.stop.is_set():
                now=time.monotonic()
                if now>=next_scan or self.wake.is_set():
                    self.wake.clear();sent=False
                    request=packet(dict(magic=MAGIC,discovery=DISCOVERY_VERSION,type='discover',nonce=self.nonce))
                    for target in self.targets:
                        try:self.socket.sendto(request,target);sent=True
                        except OSError:pass
                    self.error='' if sent else '無法搜尋同網路房間，仍可手動加入。'
                    next_scan=now+INTERVAL
                ready,_,_=select.select([self.socket],[],[],.1)
                if ready:
                    try:raw,source=self.socket.recvfrom(MAX_PACKET+1)
                    except ConnectionResetError:continue
                    try:self.accept(parse(raw),source)
                    except (ValueError,TypeError,UnicodeError):pass
        except OSError as error:
            if not self.stop.is_set():self.error='房間搜尋已停止：'+str(error)
        finally:self.socket.close()

    def close(self):
        self.stop.set();self.thread.join(timeout=.3)
