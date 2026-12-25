"""整回合共用時間的配對Monte Carlo搜尋；逐輪淘汰，證據不足保留精算。"""
from copy import deepcopy
import math,random,time
from .search import make_rollout,legal,perspective,heuristic
from .formula import FormulaObserver,FormulaPolicy
from .expert import observe as expert_observe
from .environment import observe as simple_observe,stable_seed
from .learning import state_features,action_features
from .tactics import effects,critical_setup,harvest_threshold

DEFAULTS=dict(turn_seconds=5,max_candidates=4,min_pairs=6,confidence=1.0,min_gain=.04,action_fraction=.3,prune_rounds=3)

def validate_options(data):
    if not isinstance(data,dict) or set(data)-set(DEFAULTS):raise ValueError('短搜尋參數格式錯誤')
    out=dict(DEFAULTS,**data)
    for key,(lo,hi) in dict(turn_seconds=(.05,10),max_candidates=(2,8),min_pairs=(2,50),confidence=(0,4),min_gain=(0,.5),action_fraction=(.05,.8),prune_rounds=(2,20)).items():
        value=out[key]
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not lo<=value<=hi:raise ValueError('短搜尋參數錯誤：'+key)
        if key in ('max_candidates','min_pairs','prune_rounds') and type(value) is not int:raise ValueError('短搜尋次數必須為整數')
    return out

class ShortSearchPolicy:
    def __init__(self,data,seed=0):
        self.data=data;self.options=data['search'];self.short=validate_options(data.get('short_search',{}))
        self.rng=random.Random(seed);self.clock=time.perf_counter
        self.baseline=make_rollout(data['rollouts'][data['role']],seed)
        self.turn_key=None;self.turn_deadline=0;self.turn_started=0;self.last_search=None;self.last_reason=''
    def _simulate(self,position,move,world_seed,deadline):
        g=position.sample(random.Random(world_seed))
        agents=[make_rollout(p,stable_seed(world_seed,i,'policy')) for i,p in enumerate(self.data['rollouts'])]
        observers=[FormulaObserver(self.data.get('rollout_formula_horizon',6),p.get('formula',{}).get('discount',.88),diagnostics=False,
            combinations=self.data.get('rollout_formula_combinations',False)) if p['kind']=='formula' else None for p in self.data['rollouts']]
        from snorebattle.core import Command
        g.dispatch(Command(g.active,move[0],move[1],g.revision))
        for _ in range(self.options['rollout_commands']):
            if g.phase=='ended':break
            if self.clock()>=deadline:return None,False,False
            moves=legal(g);who=g.active
            coupled=random.Random(stable_seed(world_seed,who,g.players[who].turns,g.phase,'explore'))
            if coupled.random()<self.options['random_rollout']:action,uid=coupled.choice(moves)
            else:
                observer=observers[who]
                o=observer(g) if observer else expert_observe(g) if self.data['rollouts'][who]['kind']=='expert' else simple_observe(g)
                action,uid=agents[who].choose(o)
            g.dispatch(Command(who,action,uid,g.revision))
        if g.phase=='ended':
            a,b=g.players[self.data['role']].score,g.players[1-self.data['role']].score
            return .5 if a==b else float(a>b),True,True
        return heuristic(perspective(g,self.data['role'])),False,True
    def _candidates(self,o,baseline):
        real={}
        for action,uid in o['legal']:
            card=next((c for c in o['hand'] if c['uid']==uid),None);key=(action,card['id'] if card else None)
            if action=='play' and o['role']==1:
                if any(e['kind']=='score_bonus' for e in effects(o,card)):continue
                if isinstance(self.baseline,FormulaPolicy) and not critical_setup(self.baseline,o,card) and key!=baseline:continue
            real.setdefault(key,(action,uid))
        if baseline not in real:raise ValueError('短搜尋保底不是合法候選')
        ranking={(r['action'],r['card']):r['value'] for r in getattr(self.baseline,'last_formula_candidates',[])}
        if o['role']==0:
            from .tactics import context,play_value,exchange_value,danger,plan_for
            c=context(self.baseline,o)
            for key,(action,uid) in real.items():
                card=next((v for v in o['hand'] if v['uid']==uid),None)
                if action=='score':value=(o['snore_score']+o['bonus'])/10*(1+2*(1-c['horizon']))
                elif action in ('discard','action_exchange'):value=exchange_value(self.baseline,o,card,c)
                elif action=='play':value=play_value(self.baseline,o,card,c)
                elif action=='skip':value=-.2-danger(self.baseline,o,plan_for(o))
                else:value=-1
                ranking[key]=value
        self.root_ranking=ranking
        ordered=sorted(real,key=lambda k:ranking.get(k,-math.inf),reverse=True)
        selected=[baseline]
        # 先取精算排名最高的兩個挑戰者，再給不同類型一個競爭位置。
        for key in ordered:
            if key not in selected and len(selected)<min(3,self.short['max_candidates']):selected.append(key)
        def category(k):
            if k[0]!='play':return k[0]
            c=next(c for c in o['hand'] if c['id']==k[1]);kinds={e['kind'] for e in effects(o,c)}
            if kinds&{'lock_matching','blackout'}:return 'interference'
            if kinds&{'interval','duration','hold_landing'}:return 'tempo'
            if kinds&{'sin_add','scale','base_amplitude','wave_period','base_period'}:return 'wave'
            return 'economy'
        used={category(k) for k in selected}
        extra=next((k for k in ordered if k not in selected and category(k) not in used),None)
        if extra is not None and len(selected)<self.short['max_candidates']:selected.append(extra)
        for key in ordered:
            if key not in selected and len(selected)<self.short['max_candidates']:selected.append(key)
        return {k:real[k] for k in selected},[list(k) for k in real if k not in selected]
    def choose(self,o):
        if o['role']!=self.data['role']:raise ValueError('短搜尋角色不符')
        position=o.get('_position')
        if position is None:raise ValueError('缺少公開搜尋快照')
        started=self.clock();turn=(o['role'],o.get('own_turns'),o['x'])
        budget=self.short['turn_seconds']
        if self.options['max_seconds']>0:budget=min(budget,self.options['max_seconds'])
        if turn!=self.turn_key:
            self.turn_key=turn;self.turn_started=o.get('_turn_budget_start',started);self.turn_deadline=self.turn_started+budget
        base_move=self.baseline.choose(o)
        base=(base_move[0],next((c['id'] for c in o['hand'] if c['uid']==base_move[1]),None))
        moves,pruned=self._candidates(o,base);keys=list(moves);base_move=moves[base]
        local_deadline=self.turn_deadline
        if o['phase']=='action':local_deadline=min(local_deadline,started+budget*self.short['action_fraction'])
        skipped=None
        if o['phase']=='action' and o['role']==1 and base[0]=='to_cards' and ('slap',None) in o['legal']:
            threshold,visits=harvest_threshold(self.baseline,o,o['x'],o['duration'],o['interval'])
            if visits>=2 and self.baseline.points(o['y'],o,o['bonus'])<min(50,max(0,threshold*.25)):
                skipped='保留低收益巴掌，把預算留給出牌'
        rewards={k:[] for k in keys};paired={k:[] for k in keys if k!=base};active=list(keys)
        terminal=cutoffs=iterations=rounds=interrupted=0;errors=[]
        while len(keys)>1 and not skipped and self.clock()<local_deadline and iterations<self.options['iterations']:
            world_seed=self.rng.randrange(2**63);round_rewards={};rounds+=1
            for key in [base]+[k for k in active if k!=base]:
                if self.clock()>=local_deadline or iterations>=self.options['iterations']:break
                try:reward,ended,complete=self._simulate(position,moves[key],world_seed,local_deadline)
                except (ValueError,OverflowError) as exc:
                    errors.append(type(exc).__name__+': '+str(exc));break
                if not complete:interrupted+=1;break
                rewards[key].append(reward);round_rewards[key]=reward;iterations+=1
                terminal+=int(ended);cutoffs+=int(not ended)
                if key!=base and base in round_rewards:paired[key].append(reward-round_rewards[base])
            if base not in round_rewards:break
            if rounds%self.short['prune_rounds']==0 and len(active)>2:
                challengers=sorted([k for k in active if k!=base],key=lambda k:(sum(paired[k])/max(1,len(paired[k])),self.root_ranking.get(k,-math.inf)),reverse=True)
                keep=max(1,math.ceil(len(challengers)/2));active=[base]+challengers[:keep]
        stats=[];eligible=[]
        for key,ds in paired.items():
            n=len(ds);mean=sum(ds)/n if n else 0
            variance=sum((d-mean)**2 for d in ds)/(n-1) if n>1 else 1
            se=math.sqrt((variance+.05)/max(1,n));lower=mean-self.short['confidence']*se
            minimum=self.short['min_pairs']
            if key[0]=='slap' and base[0]!='slap':minimum=max(12,minimum)
            row=dict(action=list(key),pairs=n,mean_delta=mean,lower_bound=lower,required_pairs=minimum);stats.append(row)
            if n>=minimum and lower>self.short['min_gain']:eligible.append((lower,mean,key))
        chosen=max(eligible,key=lambda r:(r[0],r[1]))[2] if eligible else base
        decision='search' if chosen!=base else '策略保底：配對證據不足'
        if skipped:decision=skipped
        visits=[len(rewards[k]) for k in keys]
        self.last_search=dict(role=o['role'],state_features=state_features(o),actions=[list(k) for k in keys],
            action_features=[action_features(o,k) for k in keys],visits=visits,
            values=[sum(rewards[k])/len(rewards[k]) if rewards[k] else None for k in keys],
            chosen=list(chosen),search_choice=list(chosen),baseline=list(base_move),baseline_key=list(base),decision=decision,guard=None,
            evaluation_version=2,feature_version=1,prediction_seconds=None if position.formula else 0 if o['blind'] else 2,
            wave_model='public_formula' if position.formula else 'approximate',algorithm='paired_adaptive',paired_stats=stats,
            policy_targets=[max(1,iterations) if k==chosen else 0 for k in keys],iterations=iterations,terminal=terminal,cutoffs=cutoffs,
            errors=errors,seconds=self.clock()-started,forced=len(keys)==1,filtered_actions=[],pruned_actions=pruned,
            rounds=rounds,interrupted_rollouts=interrupted,skipped=skipped,turn_budget=budget,
            turn_id=list(turn),turn_elapsed=self.clock()-self.turn_started,turn_remaining=max(0,self.turn_deadline-self.clock()))
        self.last_reason=f'5秒配對搜尋：{iterations}次／{rounds}輪，{decision}；選{chosen[0]} {chosen[1] or ""}'
        return moves[chosen]
