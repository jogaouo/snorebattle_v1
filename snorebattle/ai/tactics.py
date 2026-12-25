"""可選的分況、濾牌與保留價值；只使用遮罩後觀察，不改中等策略。"""
import math

DEFAULTS=dict(filter=2.4,investment=2.0,tempo=1.8,reserve=1.4,risk=2.0,target_hand=9.0,slap_setup=0)
BOUNDS=dict(filter=(.3,6),investment=(0,5),tempo=(0,5),reserve=(0,4),risk=(.5,5),target_hand=(4,16),slap_setup=(0,1))

def validate_tactics(data):
    if data is None:return None
    if not isinstance(data,dict) or set(data)-set(DEFAULTS):raise ValueError('戰術參數格式錯誤')
    values=dict(DEFAULTS,**data)
    for key,(lo,hi) in BOUNDS.items():
        x=values[key]
        if isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or not lo<=x<=hi:
            raise ValueError('戰術參數錯誤：'+key)
    return values

def effects(o,card):
    return [e for e in card['definition']['effects'] if e.get('when','always')=='always' or
            (not o['blind'] and ((e.get('when')=='landing_negative')==(o['y']<0)))]

def context(agent,o):
    turns=max(0,o['duration']-o['x'])/max(.5,2*o['interval'])
    elapsed=o.get('own_turns',o['x']/max(.5,2*o['interval']))
    build=max(0,min(1,(turns-3)/8))*max(0,1-elapsed/20)
    horizon=turns/(turns+4)
    role=o['role'];income0=o['turn_score']+(o['bonus'] if role==0 else o['opponent_bonus'])
    projected0=o['scores'][0]+turns*(income0+.25*(o['snore_score']+(o['bonus'] if role==0 else o['opponent_bonus'])))
    margin=o['scores'][role]-o['scores'][1-role]
    if role==0:
        pace=.25*build-(1-build)*math.tanh(margin/max(20,min(8,turns)*max(1,income0)))
    else:
        pace=-math.tanh((o['scores'][1]-projected0)/max(30,projected0*.15)) if o['slaps_left'] else -1
    target=min(agent.tactics['target_hand'],3+turns/2)
    hand_need=max(0,target-o.get('own_hand_count',len(o['hand'])))/max(1,target)
    cap_need=max(0,min(9,3+turns/3)-o['hand_limit'])/max(3,min(9,3+turns/3))
    bonus_need=1/(1+max(0,o['bonus'])/8) if role==0 else 0
    return dict(turns=turns,build=build,horizon=horizon,pace=pace,hand_need=hand_need,
                cap_need=cap_need,bonus_need=bonus_need,mode='養成' if build>.65 else '收尾' if pace<-.25 else '追分' if role==0 else '進攻')

def reserve_value(agent,o,card,c):
    if not o['slaps_left']:return 0
    defensive=any(e['kind']=='hold_landing' or (e['kind']=='scale' and e['factor']<1) for e in effects(o,card))
    if not defensive:return 0
    copies=sum(other['id']==card['id'] for other in o['hand'])
    return agent.tactics['reserve']*min(1,c['turns']/3)*(1 if o['role']==0 else .55)/max(1,copies)

def plan_for(o,card=None):
    plans=o.get('plans',{});current=plans.get('current',dict(o.get('landings',{}),duration=o['duration'],interval=o['interval']))
    return plans.get(card['id'],current) if card else current

def danger(agent,o,plan):
    if o['role']!=0 or not o['slaps_left'] or o['blind']:return 0
    y=plan.get('opponent')
    if y is None:return 0
    points=agent.points(y,o,o['opponent_bonus'])
    budget=max(100,o['scores'][0]-o['scores'][1]+50)
    return agent.tactics['risk']*math.log1p(points/budget)*2

def harvest_threshold(agent,o,x,duration,interval):
    visits=max(0,duration-x)/max(.5,2*interval)
    target=max(o['scores'][0],agent.projected_threat(o))*agent.expert['safety']-o['scores'][1]+1
    floor=agent.expert['harvest']*min(1,max(0,visits/2))
    rebuild=o['slaps_left']>1 and duration-x>=agent.expert['rebuild'] and x<duration*2/3
    return max(floor,min(target,agent.expert['harvest']) if rebuild else target),visits

def critical_setup(agent,o,card):
    """可見自己落點的收割機會；不把對手尚未出的牌當作已知。"""
    es=effects(o,card)
    critical=any(e['kind']=='hold_landing' or (e['kind']=='scale' and (e['factor']<0 or e['factor']>1)) for e in es)
    if not critical:return True
    if o['blind'] or not o['slaps_left']:return False
    plan=plan_for(o,card);base=plan_for(o)
    baseline={round(p['x'],8):p['y'] for p in base.get('own_landings',[])}
    for p in plan.get('own_landings',[]):
        points=agent.points(p['y'],o,o['bonus'])
        threshold,visits=harvest_threshold(agent,o,p['x'],plan['duration'],plan['interval'])
        if points<=0 or (visits>=1 and points<threshold):continue
        old=agent.points(baseline.get(round(p['x'],8)),o,o['bonus'])
        # 已經能打的同一落點，也需要實質增益才值得花掉關鍵牌。
        if points>=max(old+10,old*1.25) or (old==0 and points>0):return True
    return False

def play_value(agent,o,card,c):
    w=agent.tactics;p=plan_for(o,card);value=agent.evaluate(o,card)
    # 移除舊版的節奏項，改用當下領先/落後及剩餘回合的連續偏好。
    delta=max(0,(p['duration']-o['x'])/(2*p['interval']))-c['turns']
    old_factor=(o['turn_score']+o['bonus'])/10-.35*bool(o['slaps_left']) if o['role']==0 else (.12 if o['slaps_left'] and o['scores'][0]>=o['scores'][1] else -.2)
    value-=agent.expert['tempo']*delta*old_factor
    value+=w['tempo']*delta*c['pace']
    for e in effects(o,card):
        if e['kind']=='hand_limit':value+=w['investment']*e['amount']*c['cap_need']*c['horizon']
        elif e['kind']=='score_bonus' and o['role']==0:
            value+=w['investment']*math.log1p(max(0,e['amount'])*c['turns'])/3
        elif e['kind']=='base_amplitude' and o['role']==1 and o['slaps_left']:
            value+=w['investment']*math.log2(e['factor'])*c['horizon']
        elif e['kind']=='reshuffle':
            # 重整的價值取決於有多少低價牌；也扣除洗掉保留牌的代價。
            others=[x for x in o['hand'] if x['uid']!=card['uid']]
            cheap=sum(agent.evaluate(o,x)<1 for x in others)
            held=sum(reserve_value(agent,o,x,c) for x in others)
            value+=w['filter']*c['horizon']*cheap/max(1,len(others))-.5*held
        elif e['kind']=='sin_add' and o['role']==1 and o['slaps_left']:
            waves=sum(any(x['kind']=='sin_add' for x in effects(o,other)) for other in o['hand'])
            value+=(1-c['build'])*min(2,waves)*.5
    value-=reserve_value(agent,o,card,c)
    if agent.reserve_burst(o,card) and c['turns']<=4:value+=agent.expert['reserve']
    refill=max(0,o['hand_limit']-(o.get('own_hand_count',len(o['hand']))-1))
    value+=min(3,refill)*w['filter']*.12*c['horizon']
    value-=danger(agent,o,p)
    # 遊戲在下一落點前就會結束時，用已知比分評價，不能落後還主動結束。
    if p.get('opponent_x',o['x']+o['interval'])>p['duration']+1e-8:
        margin=o['scores'][o['role']]-o['scores'][1-o['role']]
        value+=1000 if margin>0 else -1000 if margin<0 else 0
    return value

def exchange_value(agent,o,card,c):
    w=agent.tactics
    over=max(0,o.get('own_hand_count',len(o['hand']))-w['target_hand'])
    # 棄一抽二淨增一張；飽和時逐漸降低價值，不做無限囤牌。
    gain=w['filter']*c['horizon']*(.35+c['hand_need']+.45*c['bonus_need']+.35*c['cap_need'])/(1+over/3)
    available=o.get('draw_count',2)+o.get('discard_count',0)+1
    gain*=min(1,max(0,available-1))
    cost=.45*max(0,agent.evaluate(o,card))+reserve_value(agent,o,card,c)
    return gain-cost-danger(agent,o,plan_for(o))

def choose_tactical(agent,o):
    c=context(agent,o)
    if o['phase']=='action' and o['role']==1:
        # 沿用既有巴掌收割條件，但領先且可鎖定預期終局時也能提前收割。
        if ('slap',None) in o['legal']:
            p=agent.points(o['y'],o,o['bonus']);visits=c['turns']
            threshold,visits=harvest_threshold(agent,o,o['x'],o['duration'],o['interval'])
            next_y=o.get('landings',{}).get('self')
            last_chance=visits<1 or (visits<2 and next_y is not None and next_y<=0)
            if p>0 and (last_chance or p>=threshold):
                agent.last_reason=f'戰術收割：{p}分，門檻{max(0,threshold):.0f}';return ('slap',None)
        agent.last_reason='戰術：保留巴掌，進入出牌';return ('to_cards',None)
    candidates=[];seen=set()
    for action,uid in o['legal']:
        card=next((x for x in o['hand'] if x['uid']==uid),None)
        key=(action,card['id'] if card else None)
        if key in seen:continue
        seen.add(key)
        if action=='score':value=(o['snore_score']+o['bonus'])/10*(1+2*(1-c['horizon']))
        elif action in ('discard','action_exchange'):value=exchange_value(agent,o,card,c)
        elif action=='play':value=play_value(agent,o,card,c)
        elif action=='skip':value=-.2-danger(agent,o,plan_for(o))
        else:value=-1
        if action=='play' and o['role']==1 and agent.tactics['slap_setup']:
            if any(e['kind']=='score_bonus' for e in effects(o,card)) or not critical_setup(agent,o,card):
                continue
        candidates.append((value,action,uid,card))
    agent.rng.shuffle(candidates);value,action,uid,card=max(candidates,key=lambda item:item[0])
    agent.last_reason=f'戰術{c["mode"]}：{action} {card["definition"]["name"] if card else ""}，評價{value:.2f}，剩餘自己回合約{c["turns"]:.1f}'
    return action,uid
