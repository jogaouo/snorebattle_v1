"""搜尋決策蒸餾：公開特徵的線性排序器，保留原策略作為預設選擇。"""
from copy import deepcopy
import json,math,random
from pathlib import Path
from .expert import ExpertPolicy
from .learning import ACTIONS,KINDS,STATE_NAMES,POLICY_SIZE,action_features,state_features,clip
from .tactics import effects,critical_setup,plan_for

VERSION=1

def action_keys(agent,o):
    moves={}
    for action,uid in o['legal']:
        card=next((c for c in o['hand'] if c['uid']==uid),None)
        if action=='play' and o['role']==1 and agent.tactics and agent.tactics['slap_setup']:
            if any(e['kind']=='score_bonus' for e in effects(o,card)) or not critical_setup(agent,o,card):continue
        moves.setdefault((action,card['id'] if card else None),(action,uid))
    return moves

def key_of(o,move):
    action,uid=move
    return action,next((c['id'] for c in o['hand'] if c['uid']==uid),None)

def feature_size(card_ids):
    return POLICY_SIZE+1+len(STATE_NAMES)+len(ACTIONS)*10+len(KINDS)*6+len(card_ids)*4+len(ACTIONS)*12

def features(o,key,baseline,card_ids):
    """只讀遮罩後observation；包含所有可見自己落點，不讀真實未來。"""
    action,definition=key;s=state_features(o);same=key==baseline
    out=action_features(o,key)+[float(same)]+[v if same else 0 for v in s]
    context=[1,s[1],s[2],s[3],s[6],s[7],s[9],s[13],s[14],s[12]]
    out += [v if action==a else 0 for a in ACTIONS for v in context]
    card=next((c for c in o['hand'] if c['id']==definition),None)
    kinds=set()
    if card:
        for e in effects(o,card):
            k=e['kind']
            if k=='wave_period':k='base_period'
            if k in ('duration','interval'):k+='_up' if e.get('amount',0)>0 else '_down'
            if k=='scale':k='scale_up' if e['factor']>1 else 'scale_down'
            kinds.add(k)
    sign=1 if action=='play' else -1 if action in ('discard','action_exchange') else 0
    effect_context=[1,s[1],s[3],s[6],s[13],s[2]]
    out += [sign*v if k in kinds else 0 for k in KINDS for v in effect_context]
    out += [sign*v if definition==id else 0 for id in card_ids for v in (1,s[1],s[3],s[13])]
    plan=plan_for(o,card if action=='play' else None);base=plan_for(o)
    own=None if o['blind'] else plan.get('self');opp=None if o['blind'] else plan.get('opponent')
    visible=[] if o['blind'] else [p['y'] for p in plan.get('own_landings',[])]
    best=max(visible) if visible else None
    def points_log(y):
        return min(3,max(0,y or 0)*math.log(o['slap_base'])/10) if y is not None and y>0 else 0
    details=[float(own is not None),clip((own or 0)/100),points_log(own),float(opp is not None),
        clip((opp or 0)/100),float(best is not None),clip((best or 0)/100),points_log(best),
        clip((plan['duration']-o['duration'])/12),clip((plan['interval']-o['interval'])/.5),
        clip((plan.get('self_x',o['x'])-base.get('self_x',o['x']))/3),
        clip(max(0,o['hand_limit']-len(o['hand'])+1)/3)]
    out += [v if action==a else 0 for a in ACTIONS for v in details]
    return [(i,float(v)) for i,v in enumerate(out) if v]

class StudentModel:
    def __init__(self,card_ids,data=None):
        self.card_ids=tuple(card_ids);self.size=feature_size(card_ids)
        if len(set(card_ids))!=len(card_ids) or not all(isinstance(x,str) for x in card_ids):raise ValueError('蒸餾卡牌索引錯誤')
        self.weights=[0.0]*self.size;self.weights[POLICY_SIZE]=2.5;self.samples=0
        if data is not None:
            if data.get('feature_version')!=VERSION or data.get('card_ids')!=list(card_ids):raise ValueError('蒸餾特徵版本不符')
            self.weights=list(data['weights']);self.samples=data['samples']
            if len(self.weights)!=self.size or type(self.samples) is not int or self.samples<0:raise ValueError('蒸餾模型維度錯誤')
            if any(isinstance(x,bool) or not isinstance(x,(float,int)) or not math.isfinite(x) or abs(x)>30 for x in self.weights):raise ValueError('蒸餾權重錯誤')
    def data(self):return dict(feature_version=VERSION,card_ids=list(self.card_ids),weights=list(self.weights),samples=self.samples)
    def scores(self,fs):return [sum(self.weights[i]*v for i,v in f) for f in fs]
    def probabilities(self,fs):
        scores=self.scores(fs);top=max(scores);exps=[math.exp(max(-60,s-top)) for s in scores];total=sum(exps)
        return [x/total for x in exps]
    def select(self,fs,baseline,margin=0):
        scores=self.scores(fs);best=max(range(len(scores)),key=lambda i:(scores[i],i==baseline))
        return best if scores[best]-scores[baseline]>margin else baseline

def metrics(model,rows,margin=0,correction_weight=1):
    hits=base_hits=overrides=correct_overrides=0;loss=weighted_hits=weighted_total=0
    for r in rows:
        ps=model.probabilities(r['features']);chosen=model.select(r['features'],r['baseline'],margin)
        hits+=chosen==r['target'];base_hits+=r['baseline']==r['target'];overrides+=chosen!=r['baseline']
        correct_overrides+=chosen!=r['baseline'] and chosen==r['target']
        weight=correction_weight if r['target']!=r['baseline'] else 1
        weighted_hits+=weight*(chosen==r['target']);weighted_total+=weight
        loss-=weight*math.log(max(1e-12,ps[r['target']]))
    n=max(1,len(rows))
    return dict(frames=len(rows),agreement=hits/n,baseline_agreement=base_hits/n,policy_loss=loss/max(1,weighted_total),
                weighted_agreement=weighted_hits/max(1,weighted_total),correction_weight=correction_weight,
                overrides=overrides,correct_overrides=correct_overrides,margin=margin)

def fit(rows,card_ids,*,epochs=30,seed=9602501,rate=.015,correction_weight=1):
    if isinstance(correction_weight,bool) or not isinstance(correction_weight,(int,float)) or not math.isfinite(correction_weight) or not 1<=correction_weight<=10:
        raise ValueError('蒸餾修正樣本權重錯誤')
    assignments={}
    for r in rows:
        if r['split'] not in ('train','validation'):raise ValueError('未知資料分組')
        if r['game'] in assignments and assignments[r['game']]!=r['split']:raise ValueError('同一局不能跨資料分組')
        assignments[r['game']]=r['split']
        if not 0<=r['target']<len(r['features']) or not 0<=r['baseline']<len(r['features']):raise ValueError('蒸餾選項索引錯誤')
        for f in r['features']:
            if len({i for i,v in f})!=len(f) or any(type(i) is not int or not 0<=i<feature_size(card_ids) or isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for i,v in f):raise ValueError('蒸餾特徵錯誤')
    train=[r for r in rows if r['split']=='train'];valid=[r for r in rows if r['split']=='validation']
    if len(assignments)<4 or not train or not valid:raise ValueError('蒸餾需要獨立訓練與驗證對局')
    model=StudentModel(card_ids);best=deepcopy(model);before=metrics(model,valid,correction_weight=correction_weight);best_metric=before;history=[]
    rng=random.Random(seed)
    for epoch in range(epochs):
        rng.shuffle(train)
        for r in train:
            ps=model.probabilities(r['features']);gradient={}
            for j,(f,p) in enumerate(zip(r['features'],ps)):
                error=(float(j==r['target'])-p)*(correction_weight if r['target']!=r['baseline'] else 1)
                for i,v in f:gradient[i]=gradient.get(i,0)+error*v
            for i,value in gradient.items():model.weights[i]=clip(model.weights[i]+rate*(value-.002*model.weights[i]),20)
        choices=[metrics(model,valid,m,correction_weight) for m in (0,.25,.5,1,2,4)]
        m=max(choices,key=lambda x:(x['weighted_agreement'],-x['policy_loss'],-x['margin']))
        history.append(dict(epoch=epoch+1,**m))
        if (m['weighted_agreement'],-m['policy_loss'])>(best_metric['weighted_agreement'],-best_metric['policy_loss']):best=deepcopy(model);best_metric=m
    best.samples=len(train)
    return best,dict(before=before,after=best_metric,history=history,training_games=sorted(g for g,s in assignments.items() if s=='train'),
        validation_games=sorted(g for g,s in assignments.items() if s=='validation'))

class DistilledPolicy:
    def __init__(self,data,seed=0):
        if data.get('schema')!=1 or data.get('kind')!='distilled' or type(data.get('role')) is not int or data['role']!=1:raise ValueError('蒸餾策略格式錯誤')
        self.data=deepcopy(data);self.baseline=ExpertPolicy(data['baseline'],seed)
        if data['baseline']['role']!=data['role']:raise ValueError('蒸餾基礎策略角色不符')
        self.model=StudentModel(data['model']['card_ids'],data['model']);self.margin=data.get('margin',0)
        if isinstance(self.margin,bool) or not isinstance(self.margin,(int,float)) or not math.isfinite(self.margin) or not 0<=self.margin<=10:raise ValueError('蒸餾信心門檻錯誤')
        self.last_reason='';self.last_distillation=None
    def choose(self,o):
        if o['role']!=self.data['role']:raise ValueError('蒸餾策略角色不符')
        move=self.baseline.choose(o);baseline=key_of(o,move);moves=action_keys(self.baseline,o);keys=list(moves)
        fs=[features(o,k,baseline,self.model.card_ids) for k in keys]
        chosen=self.model.select(fs,keys.index(baseline),self.margin)
        key=keys[chosen];scores=self.model.scores(fs)
        self.last_distillation=dict(chosen=list(key),baseline=list(baseline),override=key!=baseline,
            margin=scores[chosen]-scores[keys.index(baseline)])
        self.last_reason=('蒸餾修正' if key!=baseline else '蒸餾保留策略')+f'：{key[0]} {key[1] or ""}'
        return moves[key]

def load_distilled(path):
    data=json.loads(Path(path).read_text(encoding='utf-8-sig'));DistilledPolicy(data);return data
