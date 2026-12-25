"""困難打呼背景運算：逐步重讀實際手牌，超時切回Expert。"""
import time
from pathlib import Path
from .ai.background import BackgroundAgent
from .pve_tempo import make_demo_agent as make_agent

class SnorerBackground:
    def __init__(self,profile,seed,*,entry=None):
        entry=entry or Path(__file__).resolve().parents[1]/'pve_ai_worker.py'
        self.client=BackgroundAgent(profile,seed,entry=entry)
        fallback=dict(profile['rollouts'][profile['role']],demo_tempo=profile.get('demo_tempo'))
        self.fallback,_=make_agent(fallback,seed)
        self.closed=False;self.busy=False;self.serial=0;self.request=None
        self.turn_key=None;self.turn_started=0;self.limit=8.;self.clock=time.monotonic
        self.disabled=False;self.pending=None;self.degraded_reason=''
    def submit(self,o,game_id,turn):
        if self.closed or self.busy:raise ValueError('背景狀態不允許提交')
        key=(game_id,turn)
        if key!=self.turn_key:self.turn_key=key;self.turn_started=self.clock()
        self.serial+=1;self.request=self.serial;self.busy=True
        self.pending=(o,game_id,turn,self.request)
        if not self.disabled:
            # 使用相同序號，讓既有控制器繼續檢查遊戲、回合和revision。
            request=self.client.submit(o,game_id,turn)
            if request!=self.request:raise ValueError('背景序號不一致')
        return self.request
    def _fallback(self,reason):
        self.disabled=True;self.degraded_reason=reason;self.client.close()
        o,game_id,turn,request=self.pending
        action,uid=self.fallback.choose(o)
        self.busy=False;self.pending=None
        return [dict(type='decision',request=request,game_id=game_id,turn=turn,
            revision=o['_position'].public['revision'],action=action,card_uid=uid,
            decision='Expert保底：'+reason+'；'+self.fallback.last_reason,search=None),
            dict(type='done',request=request)]
    def poll(self):
        if self.closed:return []
        if self.pending and self.disabled:return self._fallback(self.degraded_reason)
        messages=self.client.poll()
        error=next((m for m in messages if m['type']=='error'),None)
        if self.pending and error:return self._fallback(error['error'])
        if self.pending and self.clock()-self.turn_started>=self.limit:
            return self._fallback('背景運算超時，已切回策略')
        if any(m['type']=='done' and m.get('request')==self.request for m in messages):
            self.busy=False;self.pending=None
        return messages
    def close(self):
        self.closed=True;self.busy=False;self.pending=None;self.client.close()

def main():
    """打呼每次僅回一個動作；抽牌之後由主程序送新的遮罩觀察。"""
    import json,sys
    from copy import deepcopy
    from .ai.worker import decode_observation,emit
    agent=None
    for line in sys.stdin:
        request=None
        try:
            message=json.loads(line);request=message.get('request');kind=message['type']
            if kind=='init':agent,_=make_agent(message['profile'],message['seed']);emit(dict(type='ready'));continue
            if kind=='close':return
            if kind!='turn' or agent is None:raise ValueError('背景程序尚未初始化')
            o=decode_observation(message['observation']);o['_turn_budget_start']=time.perf_counter()
            action,uid=agent.choose(o)
            emit(dict(type='decision',request=request,game_id=message['game_id'],turn=message['turn'],
                revision=o['_position'].public['revision'],action=action,card_uid=uid,
                decision=agent.last_reason,search=deepcopy(getattr(agent,'last_search',None))))
            emit(dict(type='done',request=request))
        except Exception as exc:emit(dict(type='error',request=request,error=type(exc).__name__+': '+str(exc)))
