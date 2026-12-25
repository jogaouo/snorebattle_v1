"""正式PvE與開發測試共用的電腦回合控制，不接觸玩家的操作。"""
import pygame


class ComputerController:
    def __init__(self,app,human_role,agent,observe,background=None):
        self.app=app;self.human_role=int(human_role)
        self.agent=agent;self.observe=observe
        self.applying=False;self.next_action=pygame.time.get_ticks()+1000;self.message=''
        self.background=background;self._background_request=None;self._background_turn=None;self._background_moves=[]

    def is_bot_turn(self):
        return self.app.game.active!=self.human_role and self.app.game.phase!='ended'

    def after_command(self,*args):
        delay=0 if self.background is not None and len(args)>1 and args[1]=='to_cards' else 1450
        self.next_action=pygame.time.get_ticks()+delay

    def close(self):
        if self.background is not None:self.background.close()
        self._background_moves.clear();self._background_request=None

    def _tick_background(self):
        app=self.app;game=app.game
        if self.message or self.background.closed or game is None:return
        try:
            messages=self.background.poll()
            for item in messages:
                if item['type']=='error' and item.get('request') in (None,self._background_request):raise ValueError(item['error'])
                if (item['type']=='decision' and item.get('request')==self._background_request and
                        item.get('game_id')==game.id and item.get('turn')==game.turn):self._background_moves.append(item)
            if not self.is_bot_turn():
                self._background_moves.clear();self._background_request=None;self._background_turn=None;return
            turn=(game.id,game.turn)
            if turn!=self._background_turn:
                self._background_moves.clear();self._background_request=None;self._background_turn=turn
            if self._background_request is None and not self.background.busy:
                self._background_request=self.background.submit(self.observe(game),game.id,game.turn)
            animating=app.card_anim is not None or app.slap_anim is not None
            if animating or app.camera_moving() or app.log_open or pygame.time.get_ticks()<self.next_action:return
            if not self._background_moves:
                if self._background_request is not None and not self.background.busy:self._background_request=None
                return
            item=self._background_moves.pop(0)
            if item['revision']!=game.revision:
                self._background_moves.clear()
                if not self.background.busy:self._background_request=None
                return
            move=item['action'],item['card_uid'];observation_legal=self.observe(game)['legal']
            if move not in observation_legal:raise ValueError('背景電腦回傳非法操作')
            self.agent.last_reason=item['decision'];self.agent.last_search=item.get('search')
            selected,detail_scroll=app.selected,app.detail_scroll
            try:
                app.selected=item['card_uid'];self.applying=True;app.command(item['action'])
            finally:
                self.applying=False;app.selected,app.detail_scroll=selected,detail_scroll;app.keep_hand_selection(self.human_role)
        except Exception as error:
            self.message=str(error);app.notify('電腦已停止：'+str(error));self.close()

    def tick(self):
        if self.background is not None:self._tick_background();return
        app=self.app
        if not self.is_bot_turn() or app.camera_moving() or app.log_open or pygame.time.get_ticks()<self.next_action:return
        selected,detail_scroll=app.selected,app.detail_scroll
        try:
            observation=self.observe(app.game)
            action,uid=self.agent.choose(observation)
            if (action,uid) not in observation['legal']:raise ValueError('電腦回傳非法操作')
            app.selected=uid;self.applying=True
            app.command(action)
        except Exception as error:
            self.message=str(error);app.notify('電腦已停止：'+str(error))
            self.next_action=10**15
        finally:
            self.applying=False
            app.selected,app.detail_scroll=selected,detail_scroll
            app.keep_hand_selection(self.human_role)
