"""公開資訊抽樣的短期UCT先導；隱藏牌/未來波形用假設，非真實答案。"""
from copy import deepcopy
from dataclasses import asdict,dataclass,field
import bisect,json,math,random,time
from pathlib import Path
from .environment import observe as simple_observe
from .expert import observe as expert_observe,ExpertPolicy,DEFAULTS as EXP_DEFAULTS,BOUNDS as EXP_BOUNDS
from .policy import Policy,DEFAULTS as BASE_DEFAULTS,BOUNDS as BASE_BOUNDS
from .learning import Model,state_features,action_features
from .tactics import validate_tactics,critical_setup,effects as tactical_effects
from .formula import FormulaPolicy,FormulaObserver,validate as validate_formula
from snorebattle.core import Game,Player,Card,Command
from snorebattle.effects import Effect,WAVE_KINDS
from snorebattle.wave import Wave

OPTIONS=dict(iterations=32,tree_depth=8,rollout_commands=12,c=1.0,random_rollout=.15,prior=.3,max_seconds=.35)

class NoAchievements:
    new=()
    def consume(self,event):pass

class ForecastWave(Wave):
    """保留可見樣本及額外兩秒公開公式推算；其後用隨機諧波外推。

    既有波形視為整體基線，後續新效果沿用正式波形計算。
    兩秒內含既有效果到期；更遠的未知部分仍近似，非權威對局的複製。
    """
    def __init__(self,config,samples,rng):
        super().__init__(config.get('wave_amplitude',config['amplitude']),config['period'],config.get('wave_fade',.5))
        self.samples=sorted(samples);self.xs=[p[0] for p in self.samples]
        self.omega=math.tau/max(.1,self.period*rng.uniform(.65,1.4))
        self.unknown_slope=rng.uniform(-1,1)*self.amplitude*self.omega
        self.reset_index=None
    def baseline(self,x):
        if x<=self.xs[-1]:
            i=bisect.bisect_right(self.xs,x)
            if i==0:return self.samples[0][1]
            if i==len(self.samples):return self.samples[-1][1]
            a,b=self.samples[i-1],self.samples[i]
            return a[1]+(b[1]-a[1])*(x-a[0])/max(1e-9,b[0]-a[0])
        end,y=self.samples[-1];d=x-end
        slope=self.unknown_slope
        if len(self.samples)>1:
            a=self.samples[-2];slope=(y-a[1])/max(1e-9,end-a[0])
        return y*math.cos(self.omega*d)+slope/self.omega*math.sin(self.omega*d)
    def publish(self,x,effects):
        operations=[e for e in effects if e.kind in WAVE_KINDS]
        if not operations and self.reset_index is None:self.reset_index=len(self.versions)
        super().publish(x,operations)
    def _baseline(self,x,index):
        if self.reset_index is None or index is None or index<self.reset_index:
            return self.baseline(x)
        return super()._baseline(x,index)

@dataclass
class Position:
    """不含對手牌、牌堆順序、真實RNG、事件或真實Wave的資料傳輸物件。"""
    config:dict
    catalog:dict
    own:list
    discard:list
    players:list
    stats:list
    samples:list
    public:dict
    root_legal:list
    formula:dict|None=None
    def sample(self,rng):
        d=self.public;role=d['active'];g=object.__new__(Game)
        g.config=deepcopy(self.config);g.catalog=deepcopy(self.catalog)
        g.seed=rng.randrange(2**63);g.rng=random.Random(rng.randrange(2**63));g.id='simulation'
        g.save_dir=None;g.events=[];g.achievements=NoAchievements()
        for key in ('active','turn','phase','x','revision','role_used','slaps_left','first_landing'):setattr(g,key,d[key])
        g.players=[Player(score=p['score'],turns=p['turns'],blocked_names=list(p['blocked_names']),stay_next=p['stay_next']) for p in self.players]
        g.players[role].pending_locked_discards=list(self.players[role].get('pending_locked_discards',[]))
        all_cards=[];uid=0
        for definition,spec in g.catalog.items():
            for _ in range(spec['copies']):all_cards.append(Card(uid,definition));uid+=1
        g.card_count=uid;g.players[role].hand=[Card(**c) for c in self.own];g.discard=[Card(**c) for c in self.discard]
        excluded={c.uid for c in g.players[role].hand+g.discard}
        pool=[c for c in all_cards if c.uid not in excluded];rng.shuffle(pool)
        count=d['opponent_hand_count']
        if count>len(pool):raise ValueError('公開牌數與牌組不一致')
        g.players[1-role].hand=pool[:count];g.draw_pile=pool[count:]
        g.effects=[Effect(**e) for e in self.stats]
        samples=list(self.samples)
        if d['blind']:
            height=samples[0][1]+rng.uniform(-self.config['amplitude']*.4,self.config['amplitude']*.4)
            legal={a for a,_ in self.root_legal}
            if g.phase=='action' and not g.role_used:
                if role==1 and g.slaps_left:height=max(.01,height) if 'slap' in legal else min(0,height)
                elif role==0:
                    threshold=g.config['amplitude']
                    if 'score' in legal and abs(height)<threshold:height=threshold if height>=0 else -threshold
                    elif 'score' not in legal:height=max(-threshold+.001,min(threshold-.001,height))
            samples=[(g.x,height)]
        g.y=samples[0][1];g.points=[]
        if self.formula is not None and not d['blind']:
            model=self.formula;g.wave=Wave(model['amplitude'],model['period'],model['fade'])
            for publication in model['publications']:
                g.wave.publish(publication['x'],[Effect(**deepcopy(e)) for e in publication['effects']])
            g.effects.extend(Effect(**deepcopy(e)) for e in model['effects'])
            g._public_formula_snapshot=deepcopy(model)
            g.y=g.wave.value(g.x)
        else:g.wave=ForecastWave(g.config,samples,rng)
        return g

def capture(g,o):
    role=g.active
    players=[]
    for i,p in enumerate(g.players):
        names=p.blocked_names
        if i==role:
            own_names={g.catalog[c.definition]['name'] for c in p.hand}
            names=[n for n in names if n in own_names]
        players.append(dict(score=p.score,turns=p.turns,blocked_names=list(names),stay_next=p.stay_next))
        if i==role:
            players[-1]['pending_locked_discards']=list(p.pending_locked_discards)
    config=dict(g.config);config.pop('seed',None)
    samples=[(g.x,o['y'])]+list(o['future'])
    # 用公開效果重建公式，而非向真實 Wave 查詢不可見的未來。
    # 只延伸兩秒；未知對手操作仍由抽樣處理。關燈不提供此推算。
    if not o['blind'] and o['future']:
        model=Wave(config.get('wave_amplitude',config['amplitude']),config['period'],config.get('wave_fade',.5))
        operations=[deepcopy(e) for e in g.effects if e.kind in WAVE_KINDS]
        end=samples[-1][0];limit=min(g.stat('duration'),end+2)
        for i in range(1,11):
            x=end+(limit-end)*i/10
            if x>end+1e-9:samples.append((x,model._pipeline(operations,x)))
    # 只有當前統計效果帶入；過去波形整體由可見樣本表示。
    stats=[asdict(e) for e in g.effects if e.kind not in WAVE_KINDS]
    public={k:getattr(g,k) for k in ('active','turn','phase','x','revision','role_used','slaps_left','first_landing')}
    public.update(opponent_hand_count=len(g.players[1-role].hand),blind=o['blind'])
    return Position(config,deepcopy(g.catalog),[asdict(c) for c in g.players[role].hand],
                    [asdict(c) for c in g.discard],players,stats,samples,public,list(o['legal']))

def observe(g):
    o=expert_observe(g);o['_position']=capture(g,o);return o

class FormulaSearchObserver:
    def __init__(self,horizon=24,discount=.88):self.formula=FormulaObserver(horizon,discount)
    def __call__(self,g):
        o=self.formula(g);position=capture(g,o)
        if o.get('formula_status')=='ready':position.formula=self.formula.public_snapshot(g.x)
        o['_position']=position;return o

def legal(g):
    if g.phase=='ended':return []
    if g.phase=='action':
        result=[('to_cards',None)]
        if g.eligible():
            result.append(('score',None) if g.active==0 else ('slap',None))
            if g.active==0:result += [('action_exchange',c.uid) for c in g.players[0].hand if not g.card_locked(0,c.uid)]
        return result
    if g.phase=='cards':return [('skip',None)]+[(a,c.uid) for c in g.players[g.active].hand if not g.card_locked(g.active,c.uid) for a in ('play','discard')]
    raise ValueError('搜尋遇到不支援的階段')

def keyed(g):
    out={}
    for action,uid in legal(g):
        definition=next((c.definition for c in g.players[g.active].hand if c.uid==uid),None)
        out.setdefault((action,definition),(action,uid))
    return out

def info_key(g,root):
    # 開放動作歷史加根玩家的私有觀察；高度5單位分桶以限制連續狀態分支。
    height=None if g.stat('blackout',root) else round(g.y/5)
    return (g.active,g.phase,round(g.x,6),height,tuple(sorted(c.definition for c in g.players[root].hand)),
            tuple(p.score for p in g.players),g.slaps_left,g.role_used)

def make_rollout(profile,seed):
    if profile['kind']=='formula':return FormulaPolicy(profile,seed)
    return ExpertPolicy(profile,seed) if profile['kind']=='expert' else Policy(profile,seed)

def heuristic(o):
    role=o['role'];scores=list(o['scores']);turns=max(0,o['duration']-o['x'])/max(.5,2*o['interval'])
    bonus0=o['bonus'] if role==0 else o['opponent_bonus']
    scores[0]+=turns*(o['turn_score']+bonus0+.25*(o['snore_score']+bonus0))
    # 只看巴掌者可能落下的位置；負向高度沒有額外得分價值。
    peak=max(0,o.get('landings',{}).get('self' if role==1 else 'opponent') or 0)
    if o['slaps_left'] and peak>0:
        from snorebattle.scoring import slap_points
        try:scores[1]+=min(1000000,slap_points(peak,o['slap_base']))*.35
        except ValueError:scores[1]+=1000000
    return (scores[role]+25)/(sum(scores)+50)

def guarded_choice(o,proposed,baseline):
    """眼前公開可計算的致命威脅，不交給少量隨機 rollout 推翻。"""
    if o['role']!=0 or o['phase']!='cards' or o['blind'] or not o['slaps_left']:
        return proposed,None
    plans=o.get('plans',{});current=plans.get('current')
    if current is None:return proposed,None
    from snorebattle.scoring import slap_points
    def risk(move):
        action,uid=move
        card=next((c for c in o['hand'] if c['uid']==uid),None)
        plan=plans.get(card['id'],current) if action=='play' and card else current
        y=plan.get('opponent')
        if y is None:return None
        if plan.get('opponent_x',o['x'])>plan['duration']+1e-9:return 0
        try:return slap_points(y,o['slap_base'],o['opponent_bonus']) if y>0 else 0
        except (ValueError,OverflowError):return 10**100
    known=[(risk(m),m) for m in o['legal'] if m[0] in ('play','discard','skip')]
    known=[(r,m) for r,m in known if r is not None]
    if not known:return proposed,None
    minimum=min(r for r,_ in known);chosen=risk(proposed)
    turns=max(0,o['duration']-o['x'])/max(.5,2*o['interval'])
    budget=max(200,o['scores'][0]+turns*(o['turn_score']+o['snore_score']+2*o['bonus'])-o['scores'][1])
    if chosen is not None and chosen>budget and chosen>2*minimum+100:
        safe=[m for r,m in known if r==minimum]
        selected=baseline if baseline in safe else safe[0]
        return selected,dict(reason='避免下一手致命巴掌',before=chosen,after=minimum)
    return proposed,None

def perspective(g,role):
    active=g.active
    try:g.active=role;return simple_observe(g)
    finally:g.active=active

@dataclass
class Edge:
    visits:int=0
    total:float=0
    available:int=0
    outcomes:dict=field(default_factory=dict)

@dataclass
class Node:
    visits:int=0
    edges:dict=field(default_factory=dict)

def validate_profile(data):
    if data.get('schema')!=1 or data.get('kind')!='search' or type(data.get('role')) is not int or data['role'] not in (0,1):raise ValueError('搜尋策略格式錯誤')
    options=dict(OPTIONS);options.update(data.get('search',{}))
    for k,lo,hi in (('iterations',1,2000),('tree_depth',1,100),('rollout_commands',0,200),('c',0,10),('random_rollout',0,1),('prior',0,5),('max_seconds',0,10)):
        v=options[k]
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError('搜尋預算錯誤：'+k)
        if k in ('iterations','tree_depth','rollout_commands') and type(v) is not int:raise ValueError('搜尋次數必須為整數')
    if len(data.get('rollouts',[]))!=2:raise ValueError('需要兩角色的模擬策略')
    for i,p in enumerate(data['rollouts']):
        if p.get('role')!=i or p.get('kind') not in ('peak','heuristic','expert','formula'):raise ValueError('模擬策略角色或種類錯誤')
        base=validate_formula(p)['baseline'] if p['kind']=='formula' else p
        w=dict(BASE_DEFAULTS);w.update(base.get('weights',{}))
        for k,(lo,hi) in BASE_BOUNDS.items():
            v=w[k]
            if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError('模擬策略權重錯誤')
        if base['kind']=='expert':
            validate_tactics(base.get('tactics'))
            e=dict(EXP_DEFAULTS);e.update(base.get('expert',{}))
            for k,(lo,hi) in EXP_BOUNDS.items():
                v=e[k]
                if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError('模擬策略額外權重錯誤')
    if 'persistent_fallback' in data and not isinstance(data['persistent_fallback'],bool):
        raise ValueError('persistent_fallback 必須為布林值')
    if data.get('wave_model','approximate') not in ('approximate','public_formula'):raise ValueError('未知波形模擬模式')
    if 'rollout_formula_combinations' in data and not isinstance(data['rollout_formula_combinations'],bool):raise ValueError('rollout_formula_combinations 必須為布林值')
    for key,lo,hi in (('rollout_formula_horizon',6,60),('root_top_k',0,32)):
        v=data.get(key,24 if key=='rollout_formula_horizon' else 0)
        if type(v) is not int or not lo<=v<=hi:raise ValueError('搜尋精算預算錯誤：'+key)
    if data.get('search_mode','uct') not in ('uct','paired_adaptive'):raise ValueError('未知搜尋模式')
    if data.get('search_mode')=='paired_adaptive':
        from .short_search import validate_options
        validate_options(data.get('short_search',{}))
        if data['rollouts'][data['role']]['kind']!=('expert' if data['role']==0 else 'formula'):raise ValueError('配對搜尋需要打呼Expert或巴掌公式策略')
    Model(data.get('model'));return dict(deepcopy(data),search=options)

def load_search(path):return validate_profile(json.loads(Path(path).read_text(encoding='utf-8-sig')))

class SearchPolicy:
    def __init__(self,data,seed=0):
        self.data=validate_profile(data);self.options=self.data['search'];self.model=Model(data.get('model'))
        self.rng=random.Random(seed);self.last_reason='';self.last_search=None
        # 新比較組保留跨回合的公開比分觀察，避免每次搜尋重建策略而遺忘。
        self.fallback=make_rollout(self.data['rollouts'][self.data['role']],seed) if self.data.get('persistent_fallback') else None
        self.short_policy=None
        if self.data.get('search_mode')=='paired_adaptive':
            from .short_search import ShortSearchPolicy
            self.short_policy=ShortSearchPolicy(self.data,seed)
    def choose(self,o):
        if self.short_policy is not None:
            move=self.short_policy.choose(o);self.last_search=self.short_policy.last_search;self.last_reason=self.short_policy.last_reason;return move
        if o['role']!=self.data['role']:raise ValueError('搜尋策略角色不符')
        position=o.get('_position')
        if position is None:raise ValueError('缺少公開搜尋快照')
        if self.data.get('wave_model')=='public_formula' and not o['blind'] and o.get('formula_status')=='ready' and position.formula is None:
            raise ValueError('缺少公開公式重建快照')
        root_role=o['role'];root=Node();started=time.perf_counter();terminal=0;cutoffs=0;errors=[];iterations=0
        real={}
        for action,uid in o['legal']:
            definition=next((c['id'] for c in o['hand'] if c['uid']==uid),None)
            real.setdefault((action,definition),(action,uid))
        if not real:raise ValueError('沒有合法動作')
        fallback=self.fallback or make_rollout(self.data['rollouts'][root_role],0)
        baseline=fallback.choose(o)
        filtered=[]
        if (o['role']==1 and o['phase']=='cards' and isinstance(fallback,ExpertPolicy)
                and fallback.tactics and fallback.tactics['slap_setup']):
            for key in list(real):
                if key[0]!='play':continue
                card=next(c for c in o['hand'] if c['id']==key[1])
                baseline_key=(baseline[0],next((c['id'] for c in o['hand'] if c['uid']==baseline[1]),None))
                if any(e['kind']=='score_bonus' for e in tactical_effects(o,card)) or (not critical_setup(fallback,o,card) and key!=baseline_key):
                    filtered.append(list(key));del real[key]
        pruned=[];limit=self.data.get('root_top_k',0)
        if limit and isinstance(fallback,FormulaPolicy) and o['phase']=='cards' and fallback.last_formula_candidates and len(real)>limit:
            ranking={(r['action'],r['card']):r['value'] for r in fallback.last_formula_candidates}
            ordered=sorted(real,key=lambda k:ranking.get(k,-math.inf),reverse=True)
            selected=[(baseline[0],next((c['id'] for c in o['hand'] if c['uid']==baseline[1]),None))]
            def group(key):
                if key[0]=='discard':return 'discard'
                if key[0]!='play':return 'other'
                card=next(c for c in o['hand'] if c['id']==key[1]);kinds={e['kind'] for e in tactical_effects(o,card)}
                if kinds & WAVE_KINDS:return 'wave'
                if kinds & {'blackout','lock_matching'}:return 'interference'
                if kinds & {'duration','interval','hold_landing'}:return 'tempo'
                return 'economy'
            for name in ('discard','wave','interference','tempo','economy'):
                key=next((k for k in ordered if group(k)==name),None)
                if key is not None and key not in selected and len(selected)<limit:selected.append(key)
            for key in ordered:
                if key not in selected and len(selected)<limit:selected.append(key)
            pruned=[list(k) for k in real if k not in selected];real={k:v for k,v in real.items() if k in selected}
        root_keys=list(real);features=[action_features(o,k) for k in root_keys]
        priors=dict(zip(root_keys,self.model.probabilities(features))) if self.data.get('evaluation_version')==2 else dict.fromkeys(root_keys,1/len(root_keys))
        # 搜尋按牌名合併同名副本；策略可能選另一張 UID，須映回同一合法選項。
        action,uid=baseline
        definition=next((c['id'] for c in o['hand'] if c['uid']==uid),None)
        baseline=real[(action,definition)]
        for it in range(0 if len(real)==1 else self.options['iterations']):
            if it and self.options['max_seconds'] and time.perf_counter()-started>=self.options['max_seconds']:break
            g=position.sample(self.rng);agents=[make_rollout(p,self.rng.randrange(2**63)) for p in self.data['rollouts']]
            observers=[FormulaObserver(self.data.get('rollout_formula_horizon',24),p.get('formula',{}).get('discount',.88),
                diagnostics=False,combinations=self.data.get('rollout_formula_combinations',False)) if p['kind']=='formula' else None for p in self.data['rollouts']]
            node=root;nodes=[root];edges=[];depth=0
            try:
                for depth in range(self.options['tree_depth']):
                    if g.phase=='ended':break
                    moves=keyed(g)
                    if node is root:moves={k:v for k,v in moves.items() if k in real}
                    for key in moves:node.edges.setdefault(key,Edge()).available+=1
                    new=[k for k in moves if node.edges[k].visits==0]
                    if new:key=self.rng.choice(new)
                    else:
                        direction=1 if g.active==root_role else -1
                        def score(k):
                            e=node.edges[k];q=e.total/e.visits
                            return (q if direction==1 else 1-q)+self.options['c']*math.sqrt(math.log(max(1,e.available))/e.visits)+(self.options['prior']*priors.get(k,0)/(1+e.visits) if node is root else 0)
                        key=max(moves,key=score)
                    edge=node.edges[key];action,uid=moves[key]
                    g.dispatch(Command(g.active,action,uid,g.revision));edges.append(edge)
                    node=edge.outcomes.setdefault(info_key(g,root_role),Node());nodes.append(node)
                    if new:break
                for _ in range(self.options['rollout_commands']):
                    if g.phase=='ended':break
                    moves=legal(g)
                    if self.rng.random()<self.options['random_rollout']:action,uid=self.rng.choice(moves)
                    else:
                        observer=observers[g.active]
                        view=observer(g) if observer else expert_observe(g) if self.data['rollouts'][g.active]['kind']=='expert' else simple_observe(g)
                        action,uid=agents[g.active].choose(view)
                    g.dispatch(Command(g.active,action,uid,g.revision))
                if g.phase=='ended':
                    a,b=g.players[root_role].score,g.players[1-root_role].score
                    reward=.5 if a==b else float(a>b);terminal+=1
                else:
                    view=perspective(g,root_role);f=state_features(view)
                    # 舊模型以舊預測/估分學成，須重新驗證後才能參與新版局面估值。
                    mix=min(.75,self.model.samples/(self.model.samples+200)) if self.data.get('evaluation_version')==2 else 0
                    reward=(1-mix)*heuristic(view)+mix*self.model.value_of(f);cutoffs+=1
                for n in nodes:n.visits+=1
                for e in edges:e.visits+=1;e.total+=reward
                iterations+=1
            except (ValueError,OverflowError) as exc:
                errors.append(type(exc).__name__+': '+str(exc))
        visits=[root.edges.get(k,Edge()).visits for k in root_keys]
        if len(real)==1:key=root_keys[0]
        elif sum(visits):key=max(root_keys,key=lambda k:(root.edges[k].visits,root.edges[k].total/max(1,root.edges[k].visits)))
        else:
            key=next(k for k,v in real.items() if v==baseline)
        search_key=key;decision='search'
        if len(real)>1:
            winner=root.edges.get(key,Edge())
            others=[e for k,e in root.edges.items() if k!=key and e.visits]
            gap=winner.total/max(1,winner.visits)-max((e.total/e.visits for e in others),default=0)
            if winner.visits<8 or gap<.15*math.sqrt(math.log(max(2,iterations))/max(1,winner.visits)):
                key=next(k for k,v in real.items() if v==baseline);decision='策略保底：搜尋證據不足'
        selected,guard=guarded_choice(o,real[key],baseline)
        if guard:
            key=next(k for k,v in real.items() if v==selected);decision=guard['reason']
        targets=visits if decision=='search' else [max(1,sum(visits)) if k==key else 0 for k in root_keys]
        self.last_search=dict(role=root_role,state_features=state_features(o),actions=[list(k) for k in root_keys],
            action_features=features,visits=visits,values=[root.edges[k].total/max(1,root.edges[k].visits) if k in root.edges else None for k in root_keys],
            chosen=list(key),search_choice=list(search_key),baseline=list(baseline),decision=decision,guard=guard,
            evaluation_version=2,prediction_seconds=None if position.formula else 0 if o['blind'] else 2,policy_targets=targets,
            wave_model='public_formula' if position.formula else 'approximate',
            iterations=iterations,terminal=terminal,cutoffs=cutoffs,errors=errors,
            seconds=time.perf_counter()-started,feature_version=1,forced=len(real)==1,filtered_actions=filtered,pruned_actions=pruned)
        self.last_reason=f'公開資訊搜尋：{iterations}次，完整結束{terminal}次／截斷估計{cutoffs}次；{decision}；選{key[0]} {key[1] or ""}'
        return real[key]
