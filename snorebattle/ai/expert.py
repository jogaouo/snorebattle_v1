"""困難候選：只讀公開觀察，評估落點、長期成長及有限巴掌機會。"""
from copy import deepcopy
import json
import math
from pathlib import Path
from .policy import Policy,load_profile
from .environment import observe as medium_observe
from snorebattle.scoring import slap_points
from .tactics import validate_tactics,choose_tactical

BOUNDS=dict(risk=(.5,5),next=(.5,5),potential=(0,3),economy=(0,3),growth=(0,5),
            burst_height=(35,120),reserve=(0,4),lock=(0,2),exchange=(0,2),
            harvest=(60,320),safety=(1,2.5),rebuild=(6,24),tempo=(0,2))
DEFAULTS=dict(risk=2.5,next=2,potential=.7,economy=1.5,growth=2,
              burst_height=65,reserve=2,lock=.6,exchange=.9,
              harvest=160,safety=1.25,rebuild=10,tempo=.7)

def load_expert(path):
    d=json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if d.get('schema')!=1 or d.get('kind')!='expert' or d.get('role') not in (0,1):
        raise ValueError('困難策略格式錯誤')
    weights=dict(DEFAULTS);weights.update(d.get('expert',{}))
    for k,(lo,hi) in BOUNDS.items():
        v=weights[k]
        if isinstance(v,bool) or not isinstance(v,(float,int)) or not math.isfinite(v) or not lo<=v<=hi:
            raise ValueError('困難策略參數錯誤：'+k)
    d['expert']=weights
    # 同時使用既有的參數驗證，不接受無效基礎策略。
    base=dict(d,kind='peak');base.pop('expert',None)
    from .policy import DEFAULTS as BASE,BOUNDS as LIMITS
    merged=dict(BASE);merged.update(base.get('weights',{}))
    for k,(lo,hi) in LIMITS.items():
        v=merged[k]
        if isinstance(v,bool) or not isinstance(v,(float,int)) or not math.isfinite(v) or not lo<=v<=hi:
            raise ValueError('基礎策略參數錯誤：'+k)
    d['weights']=merged
    if 'tactics' in d:d['tactics']=validate_tactics(d['tactics'])
    return d

def observe(g):
    # 同一個決策只建立一次各牌名的預覽；不改Game或中等策略。
    class CachedPreview:
        def __init__(self,source):self.source=source;self.cache={}
        def __getattr__(self,key):return getattr(self.source,key)
        def preview_wave(self,uid):
            c=next(c for c in self.source.players[self.source.active].hand if c.uid==uid)
            if c.definition not in self.cache:self.cache[c.definition]=self.source.preview_wave(uid)
            return self.cache[c.definition]
    g=CachedPreview(g)
    o=medium_observe(g)
    o.update(draw_count=len(g.draw_pile),discard_count=len(g.discard),own_hand_count=len(g.players[g.active].hand),own_turns=g.players[g.active].turns)
    o['plans']={}
    # 關燈時不額外提供真實高度、條件分支或出牌後波形。
    if o['blind'] or o['phase']!='cards':return o
    end=min(g.stat('duration'),g.x+g.stat('preview',g.active))
    def make(effects,wave):
        intervals=[g.stat('interval',i) for i in (0,1)]
        duration=g.stat('duration');hold=False
        for e in effects:
            target=e.get('target','all')
            targets=(0,1) if target=='all' else (g.active,) if target=='self' else (1-g.active,)
            if e['kind']=='interval':
                for who in targets:intervals[who]+=e['amount']
            elif e['kind']=='duration':duration+=e['amount']
            elif e['kind']=='hold_landing' and target=='opponent':hold=True
        intervals=[max(.5,v) for v in intervals];duration=max(0,duration)
        opponent_x=g.x if hold else g.x+intervals[1-g.active]
        own_x=opponent_x+intervals[g.active]
        def value(x):return wave.value(x) if x<=min(end,duration)+1e-9 else None
        # 只列出目前可見範圍內的自己回合；假設對手沒有再出牌。
        own_landings=[];future_x=own_x
        while future_x<=min(end,duration)+1e-9:
            own_landings.append(dict(x=future_x,y=value(future_x)))
            future_x+=sum(intervals)
        return dict(opponent=value(opponent_x),self=value(own_x),opponent_x=opponent_x,
                    self_x=own_x,interval=intervals[g.active],duration=duration,
                    own_landings=own_landings)
    o['plans']['current']=make([],g.wave)
    for c in g.players[g.active].hand:
        if g.card_locked(g.active,c.uid) or c.definition in o['plans']:continue
        o['plans'][c.definition]=make(g.card_effects(g.catalog[c.definition]),g.preview_wave(c.uid) or g.wave)
    return o

class ExpertPolicy(Policy):
    def __init__(self,data,seed=0):
        super().__init__(dict(data,kind='peak'),seed)
        self.expert=dict(DEFAULTS);self.expert.update(data.get('expert',{}))
        self.tactics=validate_tactics(data.get('tactics'))
        self.last_reason=''

    @staticmethod
    def points(y,o,bonus=0):
        if y is None or y<=0:return 0
        try:return slap_points(y,o['slap_base'],bonus)
        except (ValueError,OverflowError):return 10**100

    def choose(self,o):
        if not o['legal']:raise ValueError('沒有合法操作')
        self.remember(o);w=self.expert
        if self.tactics is not None:return choose_tactical(self,o)
        if o['phase']=='action':
            if ('score',None) in o['legal']:
                self.last_reason='困難：先取得目前可得的分數';return ('score',None)
            if ('slap',None) in o['legal']:
                points=self.points(o['y'],o,o['bonus'])
                left=max(0,o['duration']-o['x']);visits=left/max(.5,2*o['interval'])
                projected=max(o['scores'][0],self.projected_threat(o))
                need=max(1,projected*w['safety']-o['scores'][1]+1)
                floor=w['harvest']*min(1,max(0,visits/2))
                can_rebuild=o['slaps_left']>1 and left>=w['rebuild'] and o['x']<o['duration']*2/3
                next_y=o.get('landings',{}).get('self')
                next_points=self.points(next_y,o,o['bonus'])
                last_chance=visits<1 or (visits<2 and next_y is not None and next_points==0)
                target=max(floor,min(need,w['harvest']) if can_rebuild else need)
                if points and (last_chance or points>=target):
                    self.last_reason=f'困難收割：估計{points:,}分，目標{math.ceil(target):,}，剩餘自己回合約{visits:.1f}'
                    return ('slap',None)
            self.last_reason='困難：保留行動機會，準備出牌';return ('to_cards',None)
        candidates=[];seen=set()
        for action,uid in o['legal']:
            if action=='skip':candidates.append((-.15,action,uid));continue
            card=next(c for c in o['hand'] if c['uid']==uid)
            if (action,card['id']) in seen:continue
            seen.add((action,card['id']))
            value=self.evaluate(o,card)
            if action=='discard':
                value=w['exchange']/(1+len(o['hand'])/4)-max(0,value)*.7
                if self.reserve_burst(o,card):value-=w['reserve']
            candidates.append((value,action,uid))
        self.rng.shuffle(candidates)
        value,action,uid=max(candidates,key=lambda c:c[0])
        card=next((c for c in o['hand'] if c['uid']==uid),None)
        self.last_reason=f'困難評估：{action} {card["definition"]["name"] if card else ""}，價值{value:.2f}'
        return action,uid

    def reserve_burst(self,o,card):
        return (o['role']==1 and o['slaps_left'] and o['duration']-o['x']>2*o['interval']
                and any(e['kind']=='scale' and e.get('factor',1)>1 for e in card['definition']['effects'])
                and (o.get('landings',{}).get('self') or 0)<self.expert['burst_height'])

    def evaluate(self,o,card):
        w=self.expert;left=max(0,o['duration']-o['x']);turns=left/max(.5,2*o['interval'])
        growth_time=min(1,turns/5)
        value=.2*self.card_value(o,card,self.data['weights'])
        base=o.get('plans',{}).get('current',dict(o['landings'],duration=o['duration'],interval=o['interval']))
        plan=o.get('plans',{}).get(card['id'],dict(o.get('landing_previews',{}).get(card['id'],o['landings']),duration=o['duration'],interval=o['interval']))
        def utility(p):
            own,opponent=p.get('self'),p.get('opponent')
            if o['role']==0:
                reward=float(own is not None and abs(own)+1e-8>=o['threshold'])
                risk=math.log1p(self.points(opponent,o,o['opponent_bonus']))/4 if o['slaps_left'] else 0
                return reward*w['next']-risk*w['risk']
            return math.log1p(self.points(own,o,o['bonus']))/3*w['next'] if o['slaps_left'] else 0
        value+=utility(plan)-utility(base)
        after=o['previews'].get(card['id'])
        if after and o['future'] and o['slaps_left']:
            def potential(ys):
                peak=max((max(0,y) for x,y in ys),default=0)
                return math.log1p(self.points(peak,o))/4
            delta=potential(after)-potential(o['future'])
            value+=w['potential']*delta*(1 if o['role']==1 else -1)
        for e in card['definition']['effects']:
            condition=e.get('when','always')
            if condition!='always':
                if o['blind']:continue
                if (condition=='landing_negative')!=(o['y']<0):continue
            k=e['kind'];amount=e.get('amount',0);own=e.get('target','all')!='opponent'
            if k=='score_bonus':
                opportunities=turns*(1.6 if o['role']==0 else .12)
                value+=(1 if own else -1)*w['economy']*math.log1p(max(0,amount*opportunities))
            elif k=='base_amplitude' and o['role']==1 and o['slaps_left']:
                value+=w['growth']*math.log2(e['factor'])*growth_time
            elif k=='hand_limit':value+=(1 if own else -1)*amount*w['economy']*growth_time/max(1,o['hand_limit']/4)
            elif k=='preview':
                useful=max(0,min(left,4*o['interval'])-o['preview_length'])
                value+=w['economy']*min(max(0,amount),useful)*growth_time
            elif k=='lock_matching':
                names={c['definition']['name'] for c in o['hand'] if c['uid']!=card['uid']}
                value+=w['lock']*min(3,len(names))*min(1,o['opponent_hand_count']/4)
        if self.reserve_burst(o,card):value-=w['reserve']
        delta_turns=max(0,(plan['duration']-o['x'])/(2*plan['interval']))-turns
        if o['role']==0:
            # 被動分已成長時多走回合有價值；有危險時則更偏好壓縮。
            value+=w['tempo']*delta_turns*((o['turn_score']+o['bonus'])/10-.35*bool(o['slaps_left']))
        else:
            need=o['scores'][0]-o['scores'][1]
            value+=w['tempo']*delta_turns*(.12 if o['slaps_left'] and need>=0 else -.2)
        if not o['slaps_left'] and o['role']==1:
            value-=sum(1 for e in card['definition']['effects'] if e['kind'] in ('scale','sin_add','base_amplitude','preview'))
        return value
