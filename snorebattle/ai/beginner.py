"""簡單對手：正常規則、簡單得分與隨機出牌，不規劃連續壓制組合。"""
import random


class BeginnerPolicy:
    def __init__(self,role,seed=0):
        self.role=role;self.rng=random.Random(seed);self.last_reason=''

    def choose(self,o):
        legal=o['legal']
        if not legal:raise ValueError('目前沒有可用操作')
        if o['phase']=='action':
            if ('score',None) in legal:
                action=('bonus_draw',None) if self.rng.random()<.15 else ('score',None)
            elif ('slap',None) in legal:
                # 一般高點就願意出手，不追求數百分的收割或多回合養波。
                visible_high=o['y'] is not None and o['y']>=o['threshold']*.8
                near_end=o['duration']-o['x']<=o['interval']*4
                action=('slap',None) if visible_high or near_end or self.rng.random()<.5 else ('to_cards',None)
            elif ('use_tool',None) in legal and self.rng.random()<.6:
                action=('use_tool',None)
            else:action=('to_cards',None)
            self.last_reason='簡單：簡單得分或準備出牌'
            return action
        hand={c['uid']:c for c in o['hand']}
        weights=[]
        for action,uid in legal:
            weight=.12 if action=='skip' else .2 if action=='discard' else 1.0
            if action=='play':
                card=hand[uid]['definition'];kinds={e['kind'] for e in card['effects']}
                if kinds & {'blackout','reshuffle'}:weight=.2
                elif 'base_amplitude' in kinds:weight=.3
                elif kinds & {'duration','interval'}:weight=.5
                elif kinds & {'sin_add','scale'}:weight=1.2
                # 偶爾看懂眼前的波形，但不挑選最佳組合或讀取看不見的落點。
                future=o.get('landing_previews',{}).get(hand[uid]['id'],{}).get('self')
                if future is not None and self.rng.random()<.3:
                    if (abs(future)>=o['threshold'] if self.role==0 else future>0):weight*=1.4
            weights.append(weight)
        self.last_reason='簡單：嘗試手牌，不規劃連續壓制'
        return self.rng.choices(legal,weights=weights,k=1)[0]
