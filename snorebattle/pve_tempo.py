"""困難經濟策略v2：先濾牌養成，依實際比分控制節奏。"""
from copy import deepcopy
from .ai.factory import make_agent
from .ai.tactics import effects,plan_for

def turns(o):return max(0,o['duration']-o['x'])/max(.5,2*o['interval'])
def tempo_delta(o,card):
    interval=o['interval'];duration=o['duration']
    for e in effects(o,card):
        if e['kind']=='interval':interval=max(.5,interval+e['amount'])
        if e['kind']=='duration':duration+=e['amount']
    return max(0,duration-o['x'])/(2*interval)-turns(o)
def protected(o,card):
    es=effects(o,card)
    if o['role']==1 and any(e['kind']=='duration' and e['amount']<0 for e in es):return True
    if any(e['kind'] in ('hand_limit','score_bonus') for e in es):return o['role']==0 or not any(e['kind']=='score_bonus' for e in es)
    if o['slaps_left'] and any(e['kind']=='hold_landing' or e['kind']=='scale' for e in es):return True
    return False

class TempoPolicy:
    def __init__(self,agent):
        self.agent=agent;self.last_reason='';self.last_search=None
    def __getattr__(self,key):return getattr(self.agent,key)
    def choices(self,o):
        legal=list(o['legal']);cards={c['uid']:c for c in o['hand']};margin=o['scores'][o['role']]-o['scores'][1-o['role']]
        left=turns(o);early=o.get('own_turns',0)<=8 and o['x']<o['duration']*.5 and left>3
        if o['phase']=='action':
            if o['role']==0 and ('score',None) in legal:
                exchanges=[m for m in legal if m[0]=='action_exchange' and not protected(o,cards[m[1]])]
                if early and o['bonus']==0 and o.get('own_hand_count',len(cards))<o['hand_limit']+4 and exchanges:
                    return exchanges,'前期行動濾牌'
                return [('score',None)],'取得落點分數'
            return legal,'保留收割判斷'
        permitted=[]
        for move in legal:
            action,uid=move;card=cards.get(uid)
            if card is None:permitted.append(move);continue
            es=effects(o,card)
            if action=='discard':
                # 天亮留在手上，不能透過棄牌或正值重整把它洗回牌堆。
                if o['role']==1 and any(e['kind']=='duration' and e['amount']<0 for e in es):continue
                permitted.append(move);continue
            delta=tempo_delta(o,card)
            time_card=any(e['kind'] in ('interval','duration') for e in es)
            if time_card and (abs(delta)<1e-8 or (margin>0 and delta>0) or (margin<0 and delta<0) or margin==0):continue
            if o['role']==1:
                if any(e['kind']=='score_bonus' for e in es):continue
                if any(e['kind']=='duration' and e['amount']<0 for e in es) and margin<=0:continue
                if any(e['kind']=='reshuffle' for e in es) and any(c['id']=='short' for c in cards.values()):continue
            permitted.append(move)
        discards=[m for m in permitted if m[0]=='discard']
        cheap=[m for m in discards if not protected(o,cards[m[1]])]
        if cheap:permitted=[m for m in permitted if m[0]!='discard' or m in cheap]
        # 打呼僅在眼前巴掌有威脅時使用波型牌，優先降低可見下一次對手得分。
        if o['role']==0:
            base=plan_for(o);current=base.get('opponent');points=self._points(o,current)
            threat=max(50,o['scores'][0]-o['scores'][1]+25)
            defensive=[]
            for m in permitted:
                if m[0]!='play':continue
                card=cards[m[1]];p=plan_for(o,card)
                if o['slaps_left'] and not o['blind'] and current is not None and points>=threat:
                    y=p.get('opponent');after=self._points(o,y)
                    if y is not None and (after<points*.65 or p.get('opponent_x',0)>p['duration']):defensive.append((after,m))
            if defensive:
                best=min(p for p,m in defensive)
                return [m for p,m in defensive if p<=max(best*1.1,best+5)],'壓制眼前巴掌威脅'
            investments=[];economy=[];tempo=[]
            for m in permitted:
                if m[0]!='play':continue
                es=effects(o,cards[m[1]])
                if any(e['kind'] in ('score_bonus','hand_limit') for e in es) and left>=1:investments.append(m)
                if any(e['kind'] in ('interval','duration') for e in es):tempo.append(m)
                if any(e['kind']=='reshuffle' for e in es) and len(cards)>=4 and not any(c['id']=='bonus' for c in cards.values()):economy.append(m)
            # 已領先先壓縮時間；落後時先疊收入、手牌，再拖長對局。
            if margin>0 and tempo:return tempo,'領先壓縮時間'
            if investments:return investments,'投資收入與手牌上限'
            if margin<0 and tempo:return tempo,'落後延長追分時間'
            filters=[m for m in permitted if m[0]=='discard']+economy
            if filters:return filters,'濾牌累積落點收入'
            return [('skip',None)],'保留對策牌'
        if early:
            investments=[]
            for m in permitted:
                if m[0]!='play':continue
                es=effects(o,cards[m[1]])
                if any(e['kind'] in ('hand_limit','preview','base_amplitude') or (e['kind']=='interval' and e['amount']<0) for e in es):investments.append(m)
                if margin>0 and any(e['kind'] in ('interval','duration') for e in es):investments.append(m)
            if investments:return list(dict.fromkeys(investments)),'前期投資手牌、視野與攻勢'
            filters=[m for m in permitted if m[0]=='discard']
            if filters:return filters,'前期濾牌，扣住天快亮了'
        return permitted or [('skip',None)],'尋找收割機會，依比分控制時間'
    def _points(self,o,y):
        base=self.agent.short_policy.baseline if getattr(self.agent,'short_policy',None) else self.agent
        return base.points(y,o,o['opponent_bonus'])
    def choose(self,o):
        allowed,reason=self.choices(o)
        if not allowed or any(m not in o['legal'] for m in allowed):raise ValueError('經濟策略產生非法操作')
        filtered=dict(o,legal=allowed)
        if '_position' in o:
            position=deepcopy(o['_position']);position.root_legal=list(allowed);filtered['_position']=position
        move=self.agent.choose(filtered)
        self.last_search=deepcopy(getattr(self.agent,'last_search',None))
        if self.last_search:self.last_search['economy_strategy']=reason
        self.last_reason='經濟策略v2：'+reason+'；'+self.agent.last_reason
        return move

def make_demo_agent(profile,seed=0):
    agent,observer=make_agent(profile,seed)
    extra=profile.get('expert_future_bonus',0)
    if extra:
        observer=FutureObserver(observer,extra)
    return (TempoPolicy(agent) if profile.get('demo_tempo')=='economy_v2' else agent),observer

class FutureView:
    """僅觀察邊界加長視野；不修改對局、畫面或任何Effect。"""
    def __init__(self,game,extra):self.game=game;self.extra=extra
    def __getattr__(self,key):return getattr(self.game,key)
    def stat(self,kind,*args,**kwargs):
        value=self.game.stat(kind,*args,**kwargs)
        return value+self.extra if kind=='preview' else value

class FutureObserver:
    def __init__(self,observer,extra):
        if isinstance(extra,bool) or not isinstance(extra,(int,float)) or not 0<=extra<=2:raise ValueError('高手預測範圍必須介於0到2秒')
        self.observer=observer;self.extra=extra
    def __call__(self,game):
        # 關燈沿用摸黑估計，不藉加長觀察取得精確未來。
        blind=bool(game.stat('blackout',game.active))
        o=self.observer(game if blind else FutureView(game,self.extra))
        o['expert_future_bonus']=self.extra
        if '_position' in o:
            # 後續模擬也保留此預測能力；只改獨立快照的config。
            o['_position'].config['preview']+=self.extra
        return o
