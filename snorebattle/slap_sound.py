"""打巴掌蓄力聲：跟著能量條即時合成，音高隨數值往上爬，每跨過一個門檻「叮」一聲。

只用標準函式庫合成（內附執行環境沒有 numpy）；揮砍與命中是 assets/audio 的 WAV。
"""
import math
from array import array

LOW,OCTAVES=130.81,2            # 0 是低音 Do，200 剛好是高兩個八度的 Do
CHIMES=(12,16,19,21,24)         # 五個門檻的叮聲（相對中央 Do 的半音數），比出牌後的嘟嘟聲高
MIDDLE_C=261.63
HUM,CHIME=.30,.26
TAIL=.32                        # 秒；蓄完後嗡聲淡出
TABLE_SIZE=2048
STEP=32                         # 每幾個取樣更新一次音高與音量

_HUM=[sum(math.sin(math.tau*i*n/TABLE_SIZE)/n**1.5 for n in (1,2,3,5))/1.6 for i in range(TABLE_SIZE)]
_BELL=[(math.sin(math.tau*i/TABLE_SIZE)+.35*math.sin(2*math.tau*i/TABLE_SIZE)+.15*math.sin(4*math.tau*i/TABLE_SIZE))/1.5 for i in range(TABLE_SIZE)]


def synthesize(value_at,seconds,crossings,rate=44100,channels=2):
    """value_at(秒) 回傳能量條數值；crossings 是跨過各門檻的秒數。回傳 16-bit PCM bytes。"""
    half=rate/2                 # 以半取樣率計算再內插，省一半時間
    count=int((seconds+.55)*half); out=[0.0]*(count+STEP)
    hum=_HUM; phase=beat=0.0; size=TABLE_SIZE
    for first in range(0,int((seconds+TAIL)*half),STEP):
        t=first/half; k=max(0.0,min(1.0,value_at(min(t,seconds))/200))
        step=size*LOW*2**(OCTAVES*k)/half
        beat+=(8+16*k)*STEP/half    # 越滿抖得越快
        volume=HUM*(.6+.4*k)*(.72+.28*math.sin(math.tau*beat))*min(1.0,t/.06)
        if t>seconds: volume*=(1-(t-seconds)/TAIL)**2
        for n in range(first,first+STEP):
            out[n]=volume*hum[int(phase)%size]; phase+=step
    for index,start in enumerate(crossings):
        final=index==4              # 滿 200：大三和弦、拖得更久
        for delay,semitones in ((0,CHIMES[index]),)+(((.045,28),(.09,31)) if final else ()):
            step=size*MIDDLE_C*2**(semitones/12)/half; first=int((start+delay)*half); decay=(.16 if final else .07)*half
            volume=CHIME*(.75 if final else .7+.08*index); phase=0.0; fade=math.exp(-1/decay)
            for n in range(first,min(count,first+int(decay*5))):
                out[n]+=volume*min(1.0,(n-first)/60)*_BELL[int(phase)%size]; phase+=step; volume*=fade
    pcm=array('h'); previous=0
    data=[]
    for sample in out[:count]:
        sample=int(32767*max(-1.0,min(1.0,sample)))
        middle=(previous+sample)//2; data+=(middle,)*channels+(sample,)*channels; previous=sample
    pcm.extend(data)
    return pcm.tobytes()
