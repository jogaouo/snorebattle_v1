"""由公開出牌重建公式，精算已知手牌的單牌與兩牌疊波機會。"""
from copy import copy,deepcopy
import json,math
from pathlib import Path
from .expert import ExpertPolicy,observe as expert_observe
from .tactics import context,play_value,exchange_value,critical_setup,effects,harvest_threshold
from dataclasses import asdict
from snorebattle.effects import Effect,WAVE_KINDS
from snorebattle.wave import Wave

DEFAULTS=dict(horizon=24,single=1.0,combo=.8,discount=.88,combo_cost=.5)

def clone_wave(wave):
    result=copy(wave);result.versions=list(wave.versions);return result

def stat(config,stats,kind,who,x):
    value=config[kind]
    for e in stats:
        if e.kind==kind and e.active(x) and (e.target is None or e.target==who):value+=e.params.get('amount',1)
    return max(.5,value) if kind=='interval' else max(0,value)

def selected(card,y):
    return [e for e in card['definition']['effects'] if e.get('when','always')=='always' or
            (e.get('when')=='landing_negative' and y<0) or (e.get('when')=='landing_nonnegative' and y>=0)]

def apply_known(wave,waves,stats,stays,card,who,x,y):
    waves=[e for e in waves if e.active(x)];stats=list(stats);stays=list(stays);new=[]
    for spec in selected(card,y):
        target=spec.get('target','all');target=None if target=='all' else who if target=='self' else 1-who
        kind=spec['kind']
        if kind=='hold_landing':stays[target]=True;continue
        if kind not in WAVE_KINDS and kind not in ('interval','duration'):continue
        params={k:v for k,v in spec.items() if k not in ('kind','target','duration','clear_on_slap','when')}
        effect=Effect(kind,x,x+spec['duration'] if 'duration' in spec else None,target,params,spec.get('clear_on_slap',True))
        if kind in WAVE_KINDS:waves.append(effect);new.append(effect)
        else:stats.append(effect)
    if new:
        wave=clone_wave(wave);wave.publish(x,waves)
    return wave,waves,stats,stays

def project(wave,config,stats,stays,who,x,horizon,discount):
    start=x;actor=1-who;stays=list(stays);own=[];opponent=None;first_opponent_x=None
    for _ in range(int(horizon/.5)+4):
        nxt=x if stays[actor] else x+stat(config,stats,'interval',actor,x)
        stays[actor]=False
        if nxt>min(start+horizon,stat(config,stats,'duration',None,x))+1e-9:break
        if actor==who:
            y=wave.value(nxt)
            own.append(dict(x=nxt,y=y,utility=max(0,y)*math.log(config['slap_base'])*discount**len(own)))
        elif opponent is None:
            opponent=wave.value(nxt);first_opponent_x=nxt
        x=nxt;actor=1-actor
    best=max(own,key=lambda p:p['utility'],default=None)
    return dict(self=own[0]['y'] if own else None,self_x=own[0]['x'] if own else None,
        opponent=opponent,opponent_x=first_opponent_x if first_opponent_x is not None else start+stat(config,stats,'interval',1-who,start),
        own_landings=own,interval=stat(config,stats,'interval',who,start),duration=stat(config,stats,'duration',None,start),
        best=best,utility=best['utility'] if best else 0,prediction_source='public_formula')

def peaks(wave,start,end,own):
    """先網格取樣再局部細化；峰值只供診斷，評分使用精確自己落點。"""
    if end<=start:return []
    count=max(2,min(480,math.ceil((end-start)/.125)))
    xs=[start+(end-start)*i/count for i in range(count+1)];ys=[wave.value(x) for x in xs]
    candidates=[i for i in range(1,count) if ys[i]>=ys[i-1] and ys[i]>ys[i+1]]
    result=[]
    for i in sorted(candidates,key=lambda j:ys[j],reverse=True)[:3]:
        lo,hi=xs[i-1],xs[i+1]
        for _ in range(8):
            a=lo+(hi-lo)/3;b=hi-(hi-lo)/3
            if wave.value(a)<wave.value(b):lo=a
            else:hi=b
        x=(lo+hi)/2;y=wave.value(x);nearest=min(own,key=lambda p:abs(p['x']-x),default=None)
        result.append(dict(x=x,y=y,nearest_own=deepcopy(nearest),approximate=True))
    return result

class FormulaObserver:
    """邊界只取已公開效果與出牌事件，不傳seed、抽牌或對手手牌。"""
    def __init__(self,horizon=24,discount=.88,*,diagnostics=True,combinations=True):
        self.horizon=horizon;self.discount=discount;self.game_id=None;self.processed=0
        self.diagnostics=diagnostics;self.combinations=combinations
    def public_snapshot(self,x):
        # 各版本已包含完整FIFO效果表；只保留從現在起仍可能參與漸變的歷史。
        versions=self.wave.versions;first=len(versions)-1
        while first>1 and (versions[first][0]>=x or x<versions[first][0]+self.wave.fade):first-=1
        return dict(amplitude=self.wave.amplitude,period=self.wave.period,fade=self.wave.fade,
            valid_from=x,publications=[dict(x=start,effects=[asdict(e) for e in es]) for start,es in versions[max(1,first):]],
            effects=[asdict(e) for e in self.waves if e.active(x)])
    def __call__(self,g):
        o=expert_observe(g)
        if self.game_id!=g.id or self.processed>len(g.events):
            self.game_id=g.id;self.processed=0;self.waves=[]
            self.wave=Wave(g.config.get('wave_amplitude',g.config['amplitude']),g.config['period'],g.config.get('wave_fade',.5))
            # 模擬對局的根歷史只來自公開事件重建的快照，不是權威Wave。
            snapshot=getattr(g,'_public_formula_snapshot',None)
            if snapshot:
                self.wave=Wave(snapshot['amplitude'],snapshot['period'],snapshot['fade'])
                for publication in snapshot['publications']:
                    self.wave.publish(publication['x'],[Effect(**e) for e in publication['effects']])
                self.waves=[Effect(**deepcopy(e)) for e in snapshot['effects']]
        for event in g.events[self.processed:]:
            kind=event['type']
            if kind=='effect_added' and event['effect']['kind'] in WAVE_KINDS:
                self.waves.append(Effect(**deepcopy(event['effect'])))
            elif kind=='card_played' and any(e['kind'] in WAVE_KINDS for e in event['selected_effects']):
                self.waves=[e for e in self.waves if e.active(event['x'])]
                self.wave.publish(event['x'],self.waves)
            elif kind=='effects_cleared':
                self.waves=[Effect(**deepcopy(e)) for e in event['retained'] if e['kind'] in WAVE_KINDS]
                self.wave.publish(event['x'],self.waves)
        self.processed=len(g.events)
        o['formula_status']='disabled'
        if o['role']!=1 or o['blind'] or not o['slaps_left']:return o
        # 只用已可見的點驗證重建；無法重現時回退，不查詢真實不可見波形。
        known=[(o['x'],o['y'])]+o['future']
        if any(abs(self.wave.value(x)-y)>1e-6*max(1,abs(y)) for x,y in known):
            o['formula_status']='public_history_mismatch';return o
        config={k:g.config[k] for k in ('interval','duration','slap_base')}
        stats=[deepcopy(e) for e in g.effects if e.kind in ('interval','duration')]
        stays=[bool(p.stay_next) for p in g.players]
        root=self.wave,self.waves,stats,stays
        current=project(self.wave,config,stats,stays,g.active,g.x,self.horizon,self.discount)
        if self.diagnostics:current['wave_peaks']=peaks(self.wave,g.x,min(g.x+self.horizon,current['duration']),current['own_landings'])
        plans={'current':current};pairs={};delayed={};unique={}
        for card in o['hand']:unique.setdefault(card['id'],card)
        states={}
        if o['phase']=='cards':
            for id,card in unique.items():
                state=apply_known(*root,card,g.active,g.x,o['y']);states[id]=state
                plans[id]=project(state[0],config,state[2],state[3],g.active,g.x,self.horizon,self.discount)
                if self.diagnostics:plans[id]['wave_peaks']=peaks(state[0],g.x,min(g.x+self.horizon,plans[id]['duration']),plans[id]['own_landings'])
            # 已有的手牌才可規劃下一張；不把之後可能抽到的牌當成已知。
            waves={id:c for id,c in unique.items() if self.combinations and any(e['kind'] in WAVE_KINDS for e in c['definition']['effects'])}
            for id,card in waves.items():
                for first,state,plan in [('current',root,current)]+[(k,states[k],plans[k]) for k in states if k in waves]:
                    if first==id and sum(c['id']==id for c in o['hand'])<2:continue
                    if plan['self_x'] is None:continue
                    x=plan['self_x'];y=state[0].value(x)
                    # 推進到下一個自己回合後，當前對手停留已消耗。
                    future_stays=[False,False]
                    next_state=apply_known(state[0],state[1],state[2],future_stays,card,g.active,x,y)
                    after=project(next_state[0],config,next_state[2],next_state[3],g.active,x,
                        max(0,self.horizon-(x-g.x)),self.discount)
                    after['utility']*=self.discount
                    after['first']=first;after['second']=id;after['second_x']=x
                    if first=='current':delayed[id]=after
                    else:pairs.setdefault(first,[]).append(after)
        o.update(formula_status='ready',formula_plans=plans,formula_pairs=pairs,formula_delayed=delayed,
                 formula_horizon=self.horizon,formula_discount=self.discount,plans=plans)
        o['landings']=dict(self=current['self'],opponent=current['opponent'])
        return o

def validate(data):
    if data.get('schema')!=1 or data.get('kind')!='formula' or type(data.get('role')) is not int or data['role']!=1:raise ValueError('公式策略格式錯誤')
    options=dict(DEFAULTS,**data.get('formula',{}))
    for key,(lo,hi) in dict(horizon=(6,60),single=(0,5),combo=(0,5),discount=(.5,1),combo_cost=(0,5)).items():
        v=options[key]
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError('公式策略參數錯誤：'+key)
    if data['baseline'].get('kind')!='expert' or data['baseline'].get('role')!=1:raise ValueError('公式策略基礎角色錯誤')
    ExpertPolicy(data['baseline'])
    return dict(deepcopy(data),formula=options)

class FormulaPolicy(ExpertPolicy):
    def __init__(self,data,seed=0):
        self.formula_data=validate(data);self.formula=self.formula_data['formula']
        super().__init__(data['baseline'],seed);self.last_formula=None;self.last_formula_candidates=[]
    def choose(self,o):
        self.last_formula=None
        self.last_formula_candidates=[]
        if o.get('formula_status')!='ready' or o['phase']!='cards':return super().choose(o)
        self.remember(o);c=context(self,o);current=o['formula_plans']['current']['utility'];candidates=[];seen=set()
        for action,uid in o['legal']:
            card=next((k for k in o['hand'] if k['uid']==uid),None);id=card['id'] if card else None
            if (action,id) in seen:continue
            seen.add((action,id));gain=0;combo_gain=0;combo=None;plan=o['formula_plans'].get(id)
            if card and plan:
                gain=plan['utility']-current
                for pair in o['formula_pairs'].get(id,[]):
                    alone=o['formula_delayed'].get(pair['second'],{}).get('utility',current)
                    improvement=pair['utility']-max(current,plan['utility'],alone)-self.formula['combo_cost']
                    if improvement>combo_gain:combo_gain=improvement;combo=pair
            if action=='play':
                if any(e['kind']=='score_bonus' for e in effects(o,card)):continue
                if not critical_setup(self,o,card):
                    best=combo.get('best') if combo else None
                    if best is None:continue
                    threshold,visits=harvest_threshold(self,o,best['x'],combo['duration'],combo['interval'])
                    if self.points(best['y'],o,o['bonus'])<threshold and visits>=1:continue
                value=play_value(self,o,card,c)+self.formula['single']*gain+self.formula['combo']*combo_gain
            elif action in ('discard','action_exchange'):
                value=exchange_value(self,o,card,c)-.2*min(5,max(0,gain,combo_gain))
            elif action=='skip':value=-.2
            else:continue
            candidates.append((value,action,uid,card,combo))
        self.last_formula_candidates=[dict(action=a,card=c['id'] if c else None,value=v) for v,a,u,c,p in candidates]
        self.rng.shuffle(candidates);value,action,uid,card,combo=max(candidates,key=lambda r:r[0])
        plan=o['formula_plans'].get(card['id'] if card else 'current',o['formula_plans']['current']);best=plan['best']
        self.last_formula=dict(action=action,card=card['id'] if card else None,best=best,
            combo_second=combo['second'] if combo and action=='play' else None,
            combo_best=combo['best'] if combo and action=='play' else None,horizon=o['formula_horizon'],wave_peaks=plan.get('wave_peaks',[]))
        target=f"，預算落點x={best['x']:g}、高度{best['y']:.1f}" if best else ''
        follow=f"，規劃接{combo['second']}" if combo and action=='play' else ''
        self.last_reason=f'公開公式精算：{action} {card["definition"]["name"] if card else ""}，評價{value:.2f}'+target+follow
        return action,uid

def load_formula(path):return validate(json.loads(Path(path).read_text(encoding='utf-8-sig')))
