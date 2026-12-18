"""小型線性策略/局面模型：標準函式庫實作，可保存、續訓；非神經網路。"""
from copy import deepcopy
import math,random

VERSION=1
STATE_NAMES=('bias','progress','remaining','score_adv','my_score','opp_score','slaps','hand','limit','bonus','opp_bonus','interval','preview','height','known','own_height','own_known','opp_height','opp_known','future_max','future_min','blind','opp_hand','passive')
ACTIONS=('to_cards','score','slap','action_exchange','play','discard','skip')
KINDS=('sin_add','scale_up','scale_down','base_amplitude','base_period','preview','hand_limit','score_bonus','duration_up','duration_down','interval_up','interval_down','blackout','reshuffle','lock_matching','hold_landing')
POLICY_SIZE=len(ACTIONS)*9+len(KINDS)+6

def clip(x,limit=3):return max(-limit,min(limit,float(x)))
def sigmoid(x):return 1/(1+math.exp(-clip(x,30)))
def dot(a,b):return sum(x*y for x,y in zip(a,b))

def state_features(o):
    role=o['role'];mine=o['scores'][role];other=o['scores'][1-role];future=[y for _,y in o['future']]
    own=o.get('landings',{}).get('self');opponent=o.get('landings',{}).get('opponent')
    return [1,clip(o['x']/max(1,o['duration'])),clip((o['duration']-o['x'])/60),
            (mine-other)/(mine+other+100),clip(math.log1p(mine)/10),clip(math.log1p(other)/10),
            clip(o['slaps_left']/3),clip(len(o['hand'])/8),clip(o['hand_limit']/8),clip(o['bonus']/10),
            clip(o.get('opponent_bonus',0)/10),clip(o['interval']/3),clip(o.get('preview_length',0)/10),
            clip((o['y'] or 0)/100),float(not o['blind']),clip((own or 0)/100),float(own is not None),
            clip((opponent or 0)/100),float(opponent is not None),clip(max(future,default=0)/100),
            clip(min(future,default=0)/100),float(o['blind']),clip(o['opponent_hand_count']/8),clip(o['turn_score']/10)]

def action_features(o,key):
    action,definition=key;s=state_features(o)
    context=[1,s[1],s[2],s[3],s[6],s[7],s[9],s[13],s[12]]
    result=[v if action==a else 0 for a in ACTIONS for v in context]
    card=next((c for c in o['hand'] if c['id']==definition),None)
    kinds=set()
    if card:
        for e in card['definition']['effects']:
            k=e['kind']
            if k=='wave_period':k='base_period'
            if k in ('duration','interval'):k += '_up' if e.get('amount',0)>0 else '_down'
            if k=='scale':k='scale_up' if e.get('factor',1)>1 else 'scale_down'
            kinds.add(k)
    indicators=[float(k in kinds) if action=='play' else -float(k in kinds) if action in ('discard','action_exchange') else 0 for k in KINDS]
    result+=indicators
    after=o.get('landing_previews',{}).get(definition,{})
    own=after.get('self');opp=after.get('opponent')
    before=o.get('landings',{})
    result += [float('hand_limit' in kinds)*s[2],float('score_bonus' in kinds)*s[2],
               clip(((own or 0)-(before.get('self') or 0))/100) if own is not None else 0,
               clip(((opp or 0)-(before.get('opponent') or 0))/100) if opp is not None else 0,
               float(own is not None),float(opp is not None)]
    return result

class Model:
    def __init__(self,data=None):
        data=data or {}
        if data and data.get('feature_version')!=VERSION:raise ValueError('搜尋模型特徵版本不符')
        self.value=list(data.get('value',[0.0]*len(STATE_NAMES)))
        self.policy=list(data.get('policy',[0.0]*POLICY_SIZE))
        self.samples=int(data.get('samples',0))
        if len(self.value)!=len(STATE_NAMES) or len(self.policy)!=POLICY_SIZE:raise ValueError('搜尋模型維度不符')
        if self.samples<0 or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or abs(x)>30 for x in self.value+self.policy):
            raise ValueError('搜尋模型參數不合法')
    def data(self):return dict(feature_version=VERSION,value=self.value,policy=self.policy,samples=self.samples)
    def value_of(self,features):return sigmoid(dot(self.value,features))
    def probabilities(self,features):
        if not features:return []
        logits=[clip(dot(self.policy,f),30) for f in features];top=max(logits)
        values=[math.exp(v-top) for v in logits];total=sum(values)
        return [v/total for v in values]

def metrics(model,rows):
    losses=[];errors=[]
    for r in rows:
        total=sum(r['visits'])
        if not total:continue
        ps=model.probabilities(r['action_features'])
        losses.append(-sum(v/total*math.log(max(1e-12,p)) for v,p in zip(r['visits'],ps)))
        if r.get('outcome') is not None:errors.append((model.value_of(r['state_features'])-r['outcome'])**2)
    policy=sum(losses)/max(1,len(losses));value=sum(errors)/max(1,len(errors))
    return dict(policy_loss=policy,value_brier=value,combined=policy+value,frames=len(rows),value_frames=len(errors))

def fit(rows,initial=None,*,seed=1,epochs=15,rate=.025):
    # 保留原始搜尋 visits 供稽核，訓練採用經保底/安全判斷修正的目標。
    rows=[dict(r,visits=r.get('policy_targets',r['visits'])) for r in rows]
    # 整場遊戲分組，避免同一局的相鄰局面同時出現在訓練和驗證。
    for r in rows:
        if len(r.get('state_features',[]))!=len(STATE_NAMES) or not r.get('action_features') or len(r['action_features'])!=len(r.get('visits',[])):
            raise ValueError('經驗資料維度錯誤')
        if any(len(f)!=POLICY_SIZE for f in r['action_features']):raise ValueError('動作特徵維度錯誤')
        values=r['state_features']+[x for f in r['action_features'] for x in f]
        if any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) for x in values):raise ValueError('經驗特徵必須為有限數字')
        if any(type(v) is not int or v<0 for v in r['visits']):raise ValueError('搜尋次數必須為非負整數')
        if r.get('outcome') is not None and (isinstance(r['outcome'],bool) or not isinstance(r['outcome'],(int,float)) or not math.isfinite(r['outcome']) or not 0<=r['outcome']<=1):raise ValueError('勝負標籤錯誤')
    rows=[r for r in rows if sum(r['visits'])>0]
    groups=sorted({r['game'] for r in rows})
    if len(groups)<4:raise ValueError('每角色至少需要4場完整/有搜尋紀錄的遊戲')
    rng=random.Random(seed)
    if all('split' in r for r in rows):
        assignments={}
        for r in rows:
            if r['split'] not in ('train','validation'):raise ValueError('未知資料分組')
            if r['game'] in assignments and assignments[r['game']]!=r['split']:raise ValueError('同一場不可跨資料分組')
            assignments[r['game']]=r['split']
        valid={g for g,s in assignments.items() if s=='validation'}
        if not valid or len(valid)==len(groups):raise ValueError('需要獨立的訓練與驗證遊戲')
    else:
        rng.shuffle(groups);cut=max(1,len(groups)//4);valid=set(groups[:cut])
    train=[r for r in rows if r['game'] not in valid];validation=[r for r in rows if r['game'] in valid]
    current=Model(initial);best=deepcopy(current);before=metrics(best,validation);best_metric=before;history=[]
    for epoch in range(epochs):
        rng.shuffle(train)
        for r in train:
            total=sum(r['visits']);ps=current.probabilities(r['action_features'])
            gradient=[0.0]*POLICY_SIZE
            for f,count,p in zip(r['action_features'],r['visits'],ps):
                for i,x in enumerate(f):gradient[i]+=(count/total-p)*x
            for i,g in enumerate(gradient):current.policy[i]=clip(current.policy[i]+rate*(g-.001*current.policy[i]),20)
            if r.get('outcome') is not None:
                error=r['outcome']-current.value_of(r['state_features'])
                for i,x in enumerate(r['state_features']):current.value[i]=clip(current.value[i]+rate*(error*x-.001*current.value[i]),20)
        m=metrics(current,validation);history.append(dict(epoch=epoch+1,**m))
        if m['combined']<best_metric['combined']-1e-9:best=deepcopy(current);best_metric=m
    if best_metric['combined']<before['combined']-1e-9:best.samples += len(train)
    return best,dict(training_games=sorted(set(groups)-valid),validation_games=sorted(valid),before=before,after=best_metric,history=history,
                     updated=best_metric['combined']<before['combined']-1e-9)
