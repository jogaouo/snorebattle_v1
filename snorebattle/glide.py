"""出牌後的「嘟嘟嘟」：用和諧的五聲音階，表達兩個落點之間波形整體往上或往下的趨勢。

規則：
1. 把鏡頭這次走過的波形拆成「往上」「往下」的段落，記下每段的高度變化。
2. 某段的變化不到全部變化的 20%（IGNORE_SHARE）就忽略：只往上一下下、接著大往下，聽起來就是往下；
   往下一點點再往上也一樣，聽起來就是往上。
3. 剩下的段落依高度比例分配 5 步（共 6 聲），每聲在音階上往上或往下走一格。
4. 音高固定在中央 Do 到高八度 Do 之間，不跟著波峰的高度變高。

只用標準函式庫即時合成（內附執行環境沒有 numpy）。
"""
import math
from array import array

BASE_FREQ=261.63                # 中央 Do
SCALE=(0,2,4,7,9,12)            # Do Re Mi Sol La 高Do（半音數）
MOVES=len(SCALE)-1              # 5 步＝6 聲
IGNORE_SHARE=.2                 # 小於全部變化 20% 的段落忽略
BEEP_INTERVAL=.11               # 秒；每隔多久一聲
BEEP_LENGTH=.08                 # 秒；每聲長度
ATTACK,DECAY=.005,.035          # 每聲輕敲式的起音與衰減
LEVEL=.35
MIN_CHANGE=1e-6
TABLE_SIZE=4096

def smoothstep(t):
    t=max(0.0,min(1.0,t))
    return t*t*(3-2*t)

def camera_path(height_at,x_from,x_to,duration,steps=240):
    """依鏡頭的 smoothstep 時間曲線，取鏡頭所在位置的波形高度（等時間間隔）。"""
    return [height_at(x_from+(x_to-x_from)*smoothstep(i/steps)) for i in range(steps+1)]

def has_motion(heights):
    return bool(heights) and max(heights)-min(heights)>MIN_CHANGE

def segments(heights):
    """把路徑拆成 [(方向, 變化量)]，方向 1 往上、-1 往下，相鄰同方向合併。"""
    result=[]
    for a,b in zip(heights,heights[1:]):
        change=b-a
        if abs(change)<=MIN_CHANGE*1e-3: continue
        direction=1 if change>0 else -1
        if result and result[-1][0]==direction: result[-1][1]+=abs(change)
        else: result.append([direction,abs(change)])
    return [tuple(s) for s in result]

def trend_moves(heights):
    """回傳每一步的方向（共 MOVES 步）；路徑平坦時回傳空串列。"""
    parts=segments(heights)
    total=sum(a for _,a in parts)
    if total<=MIN_CHANGE: return []
    kept=[]
    for d,a in parts:
        if a/total<IGNORE_SHARE: continue
        if kept and kept[-1][0]==d: kept[-1][1]+=a   # 忽略掉中間的小段後，前後同方向就接起來
        else: kept.append([d,a])
    if not kept:  # 全是零碎小段：看整體淨變化
        net=heights[-1]-heights[0]
        if abs(net)<=MIN_CHANGE: return []
        kept=[[1 if net>0 else -1,abs(net)]]
    if len(kept)>MOVES:  # 段落太多時保留變化最大的幾段（維持原順序），再合併同方向
        top=sorted(range(len(kept)),key=lambda i:-kept[i][1])[:MOVES]
        merged=[]
        for i in sorted(top):
            if merged and merged[-1][0]==kept[i][0]: merged[-1][1]+=kept[i][1]
            else: merged.append(list(kept[i]))
        kept=merged
    amount=sum(a for _,a in kept)
    # 最大餘數法分配步數，每段至少 1 步
    raw=[MOVES*a/amount for _,a in kept]
    counts=[max(1,int(r)) for r in raw]
    while sum(counts)<MOVES:
        i=max(range(len(kept)),key=lambda i:raw[i]-counts[i]); counts[i]+=1
    while sum(counts)>MOVES:
        i=max((i for i in range(len(kept)) if counts[i]>1),key=lambda i:counts[i]-raw[i]); counts[i]-=1
    moves=[]
    for (d,_),c in zip(kept,counts): moves+=[d]*c
    return moves

def trend_notes(heights):
    """每一聲的半音數（相對中央 Do）。"""
    moves=trend_moves(heights)
    if not moves: return []
    positions=[0]
    for d in moves: positions.append(positions[-1]+d)
    low=min(positions)
    return [SCALE[p-low] for p in positions]

def _wave_table():
    return [(math.sin(math.tau*i/TABLE_SIZE)+.25*math.sin(2*math.tau*i/TABLE_SIZE))/1.25 for i in range(TABLE_SIZE)]

_TABLE=None

def synthesize(heights,duration=None,rate=44100,channels=2):
    """合成整串嘟嘟聲，回傳 16-bit PCM bytes；路徑平坦時回傳空 bytes。duration 保留給呼叫端相容，未使用。"""
    global _TABLE
    if _TABLE is None: _TABLE=_wave_table()
    table=_TABLE
    notes=trend_notes(heights)
    if not notes: return b''
    length=int(BEEP_LENGTH*rate)
    total=int(BEEP_INTERVAL*(len(notes)-1)*rate)+length
    out=array('h',bytes(2*total*channels))
    envelope=[min(1.0,n/(ATTACK*rate))*math.exp(-n/(DECAY*rate)) for n in range(length)]
    gain=LEVEL*32767
    for k,semitones in enumerate(notes):
        step=TABLE_SIZE*BASE_FREQ*2**(semitones/12)/rate
        first=int(k*BEEP_INTERVAL*rate); phase=0.0
        for n in range(length):
            sample=int(gain*envelope[n]*table[int(phase)])
            phase=(phase+step)%TABLE_SIZE
            j=(first+n)*channels
            for c in range(channels): out[j+c]=max(-32768,min(32767,out[j+c]+sample))
    return out.tobytes()

def demo_path(shape,steps=240):
    """設定頁試聽用的示範路徑：'up' 一路上升；'up_down' 先升後降；'dip_up' 往下一點點再大往上。"""
    if shape=='up': return [100*smoothstep(i/steps) for i in range(steps+1)]
    if shape=='dip_up': return [-10*math.sin(math.pi*min(1,2*i/steps)) if i<steps/2 else 60*smoothstep(2*i/steps-1) for i in range(steps+1)]
    return [80*math.sin(math.pi*i/steps) for i in range(steps+1)]
