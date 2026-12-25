"""JSON行協定：只收遮罩後觀察和公開公式快照，回傳操作而非遊戲狀態。"""
from copy import deepcopy
from dataclasses import asdict
import json,random,sys,time
from .factory import make_agent
from .search import Position,FormulaSearchObserver

def encode_observation(o):
    result={k:deepcopy(v) for k,v in o.items() if k not in ('_position','_turn_budget_start')}
    if '_position' in o:result['_position']=asdict(o['_position'])
    return result

def decode_observation(data):
    o=deepcopy(data);o['legal']=[tuple(m) for m in o['legal']]
    if o.get('_position') is not None:
        p=o['_position'];p['root_legal']=[tuple(m) for m in p['root_legal']]
        o['_position']=Position(**p)
    return o

def card_phase_observation(o):
    """to_cards不抽牌、不改波；可先規劃下一步，不必等待畫面切階段。"""
    next_o=deepcopy(o);next_o['phase']='cards'
    next_o['legal']=[('skip',None)]+[(action,c['uid']) for c in o['hand'] for action in ('discard','play')]
    position=deepcopy(o['_position']);position.public['phase']='cards';position.public['revision']+=1
    position.root_legal=list(next_o['legal']);next_o['_position']=position
    if position.formula is not None and not o['blind']:
        # 隱藏牌雖被抽樣，觀察只使用自己的原手牌和公開資訊；to_cards不消耗它們。
        sample=position.sample(random.Random(0));computed=FormulaSearchObserver(o.get('formula_horizon',24),o.get('formula_discount',.88))(sample)
        for key in ('formula_status','formula_plans','formula_pairs','formula_delayed','formula_horizon','formula_discount','plans','landings'):
            if key in computed:next_o[key]=computed[key]
    return next_o

def decisions(agent,o):
    """巴掌者最多兩步；兩步在同一程序共享已驗證的5秒預算。"""
    o['_turn_budget_start']=time.perf_counter()
    action,uid=agent.choose(o)
    yield dict(action=action,card_uid=uid,revision=o['_position'].public['revision'],
        decision=agent.last_reason,search=deepcopy(getattr(agent,'last_search',None)))
    if action=='to_cards' and o['phase']=='action':
        next_o=card_phase_observation(o);action,uid=agent.choose(next_o)
        yield dict(action=action,card_uid=uid,revision=next_o['_position'].public['revision'],
            decision=agent.last_reason,search=deepcopy(getattr(agent,'last_search',None)))

def emit(data):
    print(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')),flush=True)

def main():
    agent=None
    for line in sys.stdin:
        request=None
        try:
            message=json.loads(line);kind=message['type'];request=message.get('request')
            if kind=='init':
                agent,_=make_agent(message['profile'],message['seed']);emit(dict(type='ready'));continue
            if kind=='close':return
            if kind!='turn' or agent is None:raise ValueError('背景程序尚未初始化')
            observation=decode_observation(message['observation'])
            for result in decisions(agent,observation):
                emit(dict(result,type='decision',request=request,game_id=message['game_id'],turn=message['turn']))
            emit(dict(type='done',request=request))
        except Exception as error:
            emit(dict(type='error',request=request,error=type(error).__name__+': '+str(error)))
