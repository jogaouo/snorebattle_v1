"""背景音樂：無限循環，並依波形高度平滑變速。

變速不改取樣率（那會變調），而是使用預先以保持音高的 time-stretch 產生的
幾個速度版本（assets/audio/music_090.ogg 等）。

所有版本都由這裡自己串流到同一個保留聲道：每次產生一段 PCM 交給 mixer 排隊。
換速度時，在同一段音訊裡逐個取樣把舊版本淡出、新版本淡入；新版本的起點由
舊版本「此刻確切播到第幾個取樣」換算，讓兩者在淡入中點落在同一個樂句位置。
因為不靠計時器猜播放位置，不會因為對不準而聽到多一顆音或多一下鼓。
每秒最多升降一級（2.5%），切換點挑在沒有音符或鼓點起音的瞬間，
所以聽起來是自然的漸快／漸慢，音高與和聲都不變。

各版本第一次使用時解碼成原始 PCM 快取（saves/music_cache），之後從檔案分段讀取，
記憶體用量很小。少了變速檔或音效格式不支援時，退回 mixer.music 原速循環。
"""
import json
import math
import os
import subprocess
import sys
import threading
import time
from array import array
from operator import mul
from pathlib import Path

import pygame

# (速度倍率, 檔名)；None 代表原始音樂檔本身。
# 每級只差 2.5%，比一般人能察覺的節拍變化小，一級一級接起來聽起來像自然的漸快／漸慢。
LEVELS=((0.75,'music_0750.ogg'),(0.80,'music_0800.ogg'),(0.85,'music_0850.ogg'),(0.90,'music_0900.ogg'),(0.95,'music_0950.ogg'),
        (1.0,None),
        (1.06,'music_1060.ogg'),(1.12,'music_1120.ogg'),(1.18,'music_1180.ogg'),(1.24,'music_1240.ogg'),(1.30,'music_1300.ogg'))
NORMAL=5
ONSETS_FILE='music_onsets.json'   # 原曲每 10ms 的「起音強度」，用來挑沒有音符／鼓點的地方切換
FAST_THRESHOLD=100     # 波形高於此值：逐步加快到最快一級
SLOW_THRESHOLD=-100    # 波形低於此值：逐步放慢到最慢一級
CHUNK_SECONDS=0.6      # 每段長度；每段最多升降一級，約 3 秒就能到最快／最慢
CROSSFADE=0.04         # 接合的交叉淡入秒數：先找到兩版本最同相的位置，再用很短的淡入接上（像剪接），
                       # 不會有兩個速度同時出聲而互相抵消或重音的時間
SPLICE_GUARD=0.06      # 接合點前後這段時間內盡量不要有音符或鼓點的起音
STEP_CHUNKS=1
HOLD_SECONDS=3.0       # 落點回到 ±100 之內後，先維持目前速度這麼久，再慢慢回原速
TICK=0.02
MUSIC_CHANNEL=0        # 保留給背景音樂的聲道，事件音效不會搶用

DECODE_SCRIPT=(
    "import sys,json;sys.path[:0]=json.loads(sys.argv[1]);import pygame;"
    "pygame.mixer.init(int(sys.argv[4]),int(sys.argv[5]),int(sys.argv[6]));"
    "open(sys.argv[3],'wb').write(pygame.mixer.Sound(sys.argv[2]).get_raw())")

def target_level(y):
    if y is None: return NORMAL
    if y>FAST_THRESHOLD: return len(LEVELS)-1
    if y<SLOW_THRESHOLD: return 0
    return NORMAL

def aligned_start(frac,old_tempo,new_tempo,source_seconds,crossfade=CROSSFADE):
    """讓新版本在交叉淡入的中點與舊版本落在同一個樂句位置（以整首比例 0～1 表示）。"""
    half=crossfade/2
    return (frac+half*(old_tempo-new_tempo)/source_seconds)%1.0

def crossfade(old,new,channels,rho=0.0):
    """交叉淡入兩段等長的 16-bit PCM。rho 是兩段的相關係數：
    不相關時用等功率曲線，高度相關（已對齊的同一首曲子）時自動收斂成等增益，
    讓過渡中的音量維持不變，不會鼓起來或凹下去。"""
    a,b=array('h',old),array('h',new)
    out=array('h',bytes(len(a)*2))
    frames=len(a)//channels
    for f in range(frames):
        t=(f+.5)/frames*math.pi/2
        go,gi=math.cos(t),math.sin(t)
        norm=1/math.sqrt(1+2*rho*go*gi)
        go,gi=go*norm,gi*norm
        for c in range(f*channels,(f+1)*channels):
            v=int(a[c]*go+b[c]*gi)
            out[c]=32767 if v>32767 else -32768 if v<-32768 else v
    return out.tobytes()

ALIGN_SEARCH=0.005     # 接合點微調範圍 ±5ms：只修正低音的相位，不會把節拍拉偏
ALIGN_WINDOW=0.04

def best_shift(old,new,channels,search,window):
    """old：舊版本淡入中段的一小段 PCM；new：新版本同位置前後各多 search 個取樣框。
    回傳 (新版本要往後挪幾個取樣框 0～2*search, 兩段的相關係數)。先粗搜再細修。"""
    a,b=array('h',old),array('h',new)
    am=[a[i]+a[i+channels-1] for i in range(0,len(a),channels)][:window]
    bm=[b[i]+b[i+channels-1] for i in range(0,len(b),channels)]
    def score(shift,step):
        x,y=am[::step],bm[shift:shift+window:step]
        energy=sum(map(mul,y,y))
        return sum(map(mul,x,y))/math.sqrt(energy) if energy else 0.0
    coarse=max(range(0,2*search+1,2),key=lambda s:score(s,8))
    shift=max(range(max(0,coarse-2),min(2*search,coarse+2)+1),key=lambda s:score(s,1))
    y=bm[shift:shift+window]
    denom=math.sqrt(sum(map(mul,am,am))*sum(map(mul,y,y)))
    rho=sum(map(mul,am,y))/denom if denom else 0.0
    return shift,max(0.0,min(1.0,rho))

class Track:
    """一個速度版本的 PCM 快取檔，可從任意取樣位置循環讀取。"""
    def __init__(self,path,tempo,frame_bytes):
        self.tempo,self.frame_bytes=tempo,frame_bytes
        self.file=open(path,'rb')
        self.total=os.path.getsize(path)//frame_bytes*frame_bytes
        if self.total<=0: raise ValueError('空的音樂快取')

    def read(self,offset,size):
        data=bytearray()
        offset%=self.total
        while len(data)<size:
            self.file.seek(offset)
            part=self.file.read(min(size-len(data),self.total-offset))
            if not part: raise ValueError('音樂快取讀取失敗')
            data+=part
            offset=(offset+len(part))%self.total
        return bytes(data),offset

    def close(self): self.file.close()

class MusicEngine:
    _active=None

    def __init__(self,audio_dir,cache_dir,volume=.35,start_thread=True):
        self.audio_dir,self.cache_dir=Path(audio_dir),Path(cache_dir)
        self.volume,self.wave=volume,None
        self.level,self.offset=NORMAL,0
        self.since_step=STEP_CHUNKS
        self.tracks={}
        self.channel=None
        self.streaming=False     # True：由本引擎串流；False：mixer.music 原速循環
        self.stopped=False
        self.thread=None
        self.status='no_device'   # 給設定頁顯示：no_device／missing／starting／streaming／fallback
        self.source=next((self.audio_dir/name for name in ('music.ogg','music.mp3')
                          if (self.audio_dir/name).exists()),None)
        if not pygame.mixer.get_init(): return
        if self.source is None:
            self.status='missing'
            return
        previous=MusicEngine._active
        if previous is not None: previous.stop()
        MusicEngine._active=self
        # pygame.quit() 前先停下背景執行緒，避免 mixer 關閉時它還在操作聲道
        pygame.register_quit(self.stop)
        variants=all((self.audio_dir/name).exists() for _,name in LEVELS if name)
        if start_thread and variants and pygame.mixer.get_init()[1]==-16:
            self.status='starting'
            self.thread=threading.Thread(target=self._run,name='music-engine',daemon=True)
            self.thread.start()
        else:
            self._play_fallback()

    def _play_fallback(self):
        self.status='fallback'
        # 背景音樂由 mixer.music 全域串流播放，切換畫面不會中斷；-1 代表無限循環。
        try:
            pygame.mixer.music.load(str(self.source))
            pygame.mixer.music.set_volume(self.volume)
            pygame.mixer.music.play(-1)
        except pygame.error: pass

    # ---- 主執行緒呼叫 ----
    def set_wave(self,y):
        self.wave=y

    def set_volume(self,volume):
        self.volume=volume
        if not pygame.mixer.get_init(): return
        if self.streaming and self.channel is not None: self.channel.set_volume(volume)
        elif not self.streaming: pygame.mixer.music.set_volume(volume)

    def stop(self):
        self.stopped=True
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(timeout=2.0)
        if MusicEngine._active is self: MusicEngine._active=None

    # ---- 背景執行緒 ----
    def prepare(self,levels=None):
        """解碼指定速度版本到 PCM 快取並開啟（預設全部）。"""
        freq,fmt,channels=pygame.mixer.get_init()
        self.freq,self.channels_count=freq,channels
        self.frame_bytes=abs(fmt)//8*channels
        self.chunk_bytes=int(CHUNK_SECONDS*freq)*self.frame_bytes
        self.fade_bytes=int(CROSSFADE*freq)*self.frame_bytes
        for level in (range(len(LEVELS)) if levels is None else levels):
            if level in self.tracks: continue
            tempo,name=LEVELS[level]
            path=self._cache(self.audio_dir/name if name else self.source,freq,fmt,channels)
            self.tracks[level]=Track(path,tempo,self.frame_bytes)
        self.source_seconds=self.tracks[NORMAL].total/(freq*self.frame_bytes)
        if not hasattr(self,'onsets'): self._load_onsets()

    def _remove_stale_cache(self):
        keep={Path(t.file.name).name for t in self.tracks.values()}
        for old in self.cache_dir.glob('*.pcm'):
            if old.name not in keep:
                try: old.unlink()
                except OSError: pass

    def _cache(self,path,freq,fmt,channels):
        out=self.cache_dir/f'{path.stem}-{path.stat().st_size}-{freq}-{fmt}-{channels}.pcm'
        if out.exists() and out.stat().st_size>0: return out
        self.cache_dir.mkdir(parents=True,exist_ok=True)
        tmp=out.with_name(f'{out.name}.{os.getpid()}.{threading.get_ident()}.tmp')
        try:
            # 在另一個行程解碼：解碼時會占住 Python 直譯器，放在遊戲行程裡會讓正在播的音樂卡頓。
            flags=0x08000000 if sys.platform=='win32' else 0   # CREATE_NO_WINDOW
            subprocess.run([sys.executable,'-c',DECODE_SCRIPT,json.dumps(sys.path),str(path),str(tmp),
                            str(freq),str(fmt),str(channels)],
                           env=dict(os.environ,SDL_AUDIODRIVER='dummy',PYGAME_HIDE_SUPPORT_PROMPT='1'),
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                           timeout=120,check=True,creationflags=flags)
            if not tmp.exists() or tmp.stat().st_size==0: raise OSError('解碼結果是空的')
        except (OSError,subprocess.SubprocessError):
            tmp.write_bytes(pygame.mixer.Sound(str(path)).get_raw())
        os.replace(tmp,out)
        return out

    def _load_onsets(self):
        self.onsets,self.onset_hop=None,.01
        try:
            data=json.loads((self.audio_dir/ONSETS_FILE).read_text(encoding='utf-8'))
            text=data['values']
            self.onsets=[int(text[i:i+2]) for i in range(0,len(text),2)]
            text=data.get('loudness','')
            self.loudness=[int(text[i:i+2]) for i in range(0,len(text),2)] or [0]*len(self.onsets)
            self.onset_hop=float(data['hop_seconds'])
        except (OSError,ValueError,KeyError,TypeError): self.onsets=None

    def fade_start(self,source_seconds_now,tempo):
        """在這一段裡挑接合點：前後都沒有音符或鼓點的起音，而且是這段裡最小聲的瞬間。"""
        if not self.onsets: return 0
        hop,n=self.onset_hop,len(self.onsets)
        best,best_k=None,int(SPLICE_GUARD/hop)+1
        steps=int((CHUNK_SECONDS-CROSSFADE)/hop)
        for k in range(steps+1):
            if k*hop<SPLICE_GUARD: continue   # 太靠段落開頭的話，前面的保護區間落在上一段
            a=source_seconds_now+(k*hop-SPLICE_GUARD)*tempo
            b=source_seconds_now+(k*hop+CROSSFADE+SPLICE_GUARD)*tempo
            span=range(int(a/hop),int(b/hop)+1)
            score=(3*max(self.onsets[i%n] for i in span)
                   +sum(self.loudness[i%n] for i in span)/len(span))
            if best is None or score<best: best,best_k=score,k
        return int(best_k*hop*self.freq)*self.frame_bytes

    def _align(self,old,new,fade_at,new_offset):
        fb=self.frame_bytes
        search,window=int(ALIGN_SEARCH*self.freq),int(ALIGN_WINDOW*self.freq)
        mid=(self.fade_bytes//fb-window)//2*fb
        old_mid,_=old.read(fade_at+mid,window*fb)
        start=new_offset+mid-search*fb
        new_ext,_=new.read(start,(window+2*search)*fb)
        shift,self.last_rho=best_shift(old_mid,new_ext,self.channels_count,search,window)
        return (new_offset+(shift-search)*fb)%new.total

    def next_chunk(self):
        """產生下一段要播放的 PCM；必要時在這段裡交叉淡入到相鄰速度。"""
        target=target_level(self.wave)
        if target!=NORMAL:
            self.held,self.hold_left=target,HOLD_SECONDS
        elif getattr(self,'hold_left',0)>0:
            self.hold_left-=CHUNK_SECONDS
            target=self.held
        step=0 if target==self.level else (1 if target>self.level else -1)
        new_level=self.level+step
        if step and self.since_step>=STEP_CHUNKS and new_level in self.tracks:
            old,new=self.tracks[self.level],self.tracks[new_level]
            k=self.fade_start(self.offset/old.total*self.source_seconds,old.tempo)
            before,fade_at=old.read(self.offset,k) if k else (b'',self.offset)
            frac=fade_at/old.total
            start=aligned_start(frac,old.tempo,new.tempo,self.source_seconds)
            new_offset=int(start*new.total)//self.frame_bytes*self.frame_bytes
            fade_old,_=old.read(fade_at,self.fade_bytes)
            new_offset=self._align(old,new,fade_at,new_offset)
            fade_new,new_offset=new.read(new_offset,self.fade_bytes)
            rest,new_offset=new.read(new_offset,self.chunk_bytes-self.fade_bytes-k)
            self.level,self.offset,self.since_step=new_level,new_offset,1
            return before+crossfade(fade_old,fade_new,self.channels_count,self.last_rho)+rest
        data,self.offset=self.tracks[self.level].read(self.offset,self.chunk_bytes)
        self.since_step+=1
        return data

    def _sound(self):
        return pygame.mixer.Sound(buffer=self.next_chunk())

    def _run(self):
        try:
            self.prepare([NORMAL])   # 先備好原速版本立刻開始播放，其餘版本在背景準備
            if self.stopped: return
            if pygame.mixer.get_num_channels()<MUSIC_CHANNEL+5:
                pygame.mixer.set_num_channels(MUSIC_CHANNEL+5)
            pygame.mixer.set_reserved(MUSIC_CHANNEL+1)
            self.channel=pygame.mixer.Channel(MUSIC_CHANNEL)
            self.channel.set_volume(self.volume)
            self.channel.play(self._sound())
            self.channel.queue(self._sound())
            self.streaming=True
            self.status='streaming'
            pending=sorted((l for l in range(len(LEVELS)) if l!=NORMAL),key=lambda l:abs(l-NORMAL))
            while not self.stopped:
                if pending:
                    try: self.prepare([pending.pop(0)])
                    except Exception: pass   # 某一級準備失敗：只是不會變速到那一級，音樂照常播放
                    if not pending and len(self.tracks)==len(LEVELS): self._remove_stale_cache()
                # 段落交接時音訊執行緒可能還在等 GIL：此刻 get_busy() 為 False 但排隊的段落還在，
                # 這時重新 play() 會把排好的那段丟掉而跳拍，所以要確定佇列也是空的才重播。
                if not self.channel.get_busy() and self.channel.get_queue() is None:
                    self.channel.play(self._sound())
                    self.channel.queue(self._sound())
                elif self.channel.get_queue() is None:
                    self.channel.queue(self._sound())
                time.sleep(TICK)
        except Exception:
            # 變速失敗也不影響遊戲：回到 mixer.music 原速循環。
            if not self.stopped and pygame.mixer.get_init():
                self.streaming=False
                if self.channel is not None: self.channel.stop()
                self._play_fallback()
            return
        finally:
            for track in self.tracks.values(): track.close()
        if self.channel is not None and pygame.mixer.get_init(): self.channel.stop()
