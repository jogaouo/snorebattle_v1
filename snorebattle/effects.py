"""可序列化效果資料；處理器不依賴 pygame。"""
from dataclasses import dataclass, field
from math import sin, tau

@dataclass
class Effect:
    kind: str
    start: float
    end: float | None
    target: int | None
    params: dict = field(default_factory=dict)
    clear_on_slap: bool = True

    def active(self, x):
        return x >= self.start and (self.end is None or x < self.end)

WAVE_HANDLERS = {}

def wave_handler(name):
    def register(fn):
        WAVE_HANDLERS[name] = fn
        return fn
    return register

@wave_handler('sin_add')
def add_sin(c, p, x, start):
    c['value'] += p['amplitude'] * sin(tau * (x-start) / p['period'])

@wave_handler('scale')
def scale(c, p, x, start):
    c['value'] *= p['factor']

def change_base(c, p, x, field, start):
    phase=c.get('phase',0.0)
    old = c['amplitude'] * sin(tau*x/c['period']+phase)
    if field=='period':
        old_period=c['period']
        c['period']*=p['factor']
        # 以出牌位置為錨點保留相位，不因後段出牌而從原點重新壓縮。
        c['phase']=phase+tau*start*(1/old_period-1/c['period'])
    else:
        c[field] *= p['factor']
    new = c['amplitude'] * sin(tau*x/c['period']+c.get('phase',0.0))
    # 依 FIFO 加入基礎分量差值，不回頭改寫較早的運算。
    c['value'] += new-old

@wave_handler('base_amplitude')
def amplitude(c, p, x, start):
    change_base(c, p, x, 'amplitude', start)

@wave_handler('base_period')
def period(c, p, x, start):
    change_base(c, p, x, 'period', start)



# 非波形效果由核心依領域處理，新增種類也需註冊而非依卡名判斷。
WAVE_KINDS = WAVE_HANDLERS.keys() | {'wave_period'}
STAT_KINDS = {'preview', 'hand_limit', 'interval', 'duration', 'score_bonus', 'blackout'}
IMMEDIATE_KINDS = {'reshuffle','lock_matching','hold_landing'}
