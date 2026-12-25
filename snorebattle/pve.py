"""正式單人對戰：固定中等模型、玩家成就、本機事件紀錄與回放。"""
from copy import deepcopy
from pathlib import Path
import json
from .achievements import Achievements,DEFINITIONS
from .ai.controller import ComputerController
from .ai.environment import observe,stable_seed
from .ai.policy import Policy,load_profile
from .core import Game,Command,load_data
from .lab_modes import install_game
from .replay import Recorder
from . import banners

DIFFICULTIES={'beginner':'簡單','medium':'中等','expert':'困難'}
EXPERT_SLAPPER='expert_slapper_5s.json'
EXPERT_SNORER='expert_snorer_5s.json'
DEFINITIONS.setdefault('win_expert_snorer',('夢境終結者','在困難難度擊敗打呼者。'))


def match_settings(app):
    if app.pve_use_custom_settings:
        return deepcopy(app.config),deepcopy(app.catalog)
    return standard_match_settings(app.root)


def standard_match_settings(root):
    config,catalog=load_data(root)
    preset=json.loads((root/'data/pve_defaults.json').read_text(encoding='utf-8'))
    config.update(preset['config'])
    for card_id,count in preset['copies'].items():
        if card_id in catalog:
            catalog[card_id]['copies']=count
    return config,catalog


class PlayerAchievements(Achievements):
    def __init__(self,path,human_role,difficulty,*,use_custom_settings):
        super().__init__(path);self.human_role=human_role
        opponent='slapper' if human_role==0 else 'snorer'
        self.win_achievement=None if use_custom_settings else f'win_{difficulty}_{opponent}'

    def consume(self,event):
        if event['type']=='game_ended' or event.get('player')==self.human_role:
            super().consume(event)
        if (event['type']=='game_ended' and event['winner']==self.human_role
                and self.win_achievement in DEFINITIONS):
            self.unlock(self.win_achievement,event)


class PvEMode(ComputerController):
    kind='pve'
    def __init__(self,app,human_role,difficulty='medium'):
        if human_role not in (0,1):raise ValueError('請選擇有效角色')
        if difficulty not in DIFFICULTIES:raise ValueError('未知難度')
        self.difficulty=difficulty
        if difficulty=='expert':
            from .ai.search import load_search
            self.profile_path=app.root/'data/ai'/(EXPERT_SLAPPER if human_role==0 else EXPERT_SNORER);self.profile=load_search(self.profile_path)
        elif difficulty=='medium':
            name='loose_1' if human_role==0 else 'tight_0'
            self.profile_path=app.root/'data/ai'/f'{name}.json'
            self.profile=load_profile(self.profile_path)
        else:
            self.profile_path=None
            self.profile=dict(schema=1,name=f'beginner_{1-human_role}',role=1-human_role,kind='beginner')
        if self.profile['role']!=1-human_role:raise ValueError('電腦模型的角色不正確')
        config,catalog=match_settings(app)
        game=Game(config,catalog,app.root/'saves')
        game.achievements=PlayerAchievements(app.root/'saves/achievements.json',human_role,difficulty,
                                             use_custom_settings=app.pve_use_custom_settings)
        if difficulty=='expert':
            from .pve_tempo import make_demo_agent as make_agent
            from .ai.background import BackgroundAgent
            policy_seed=stable_seed(game.seed,1-human_role)
            agent,observer=make_agent(self.profile,policy_seed)
            if human_role==1:
                from .pve_search import SnorerBackground
                background=SnorerBackground(self.profile,policy_seed)
            else:background=BackgroundAgent(self.profile,policy_seed,entry=Path(__file__).resolve().parents[1]/'pve_ai_worker.py')
        elif difficulty=='beginner':
            from .ai.beginner import BeginnerPolicy
            agent=BeginnerPolicy(1-human_role,stable_seed(game.seed,1-human_role,'beginner'))
        else:agent=Policy(self.profile,stable_seed(game.seed,1-human_role))
        super().__init__(app,human_role,agent,observer if difficulty=='expert' else observe,
                         background=background if difficulty=='expert' else None)
        self.recorder=Recorder(game,dict(mode='pve',difficulty=difficulty,human_role=human_role,
                                       profile=deepcopy(self.profile),
                                       setup='custom' if app.pve_use_custom_settings else 'default'))
        self.saved=False
        install_game(app,game)
        self.notice_turn=game.turn
        self.turn_notice=banners.turn_notice(game.active,human_role)

    def after_command(self,player,action,uid):
        self.recorder.append(self.app.game,Command(player,action,uid))
        self.recorder.data['commands'][-1]['decision']=self.agent.last_reason if player!=self.human_role else '玩家操作'
        if player!=self.human_role and getattr(self.agent,'last_search',None):
            self.recorder.data['commands'][-1]['search']=deepcopy(self.agent.last_search)
        super().after_command(player,action,uid)
        game=self.app.game
        if game.phase=='ended':self.turn_notice=None
        elif game.turn!=self.notice_turn:
            self.notice_turn=game.turn
            self.turn_notice=banners.turn_notice(game.active,self.human_role)
        if self.app.game.phase=='ended':self.save()

    def draw_turn_notice(self):
        if not banners.active(self.turn_notice):self.turn_notice=None;return
        banners.draw_turn(self.app,self.turn_notice)

    def save(self):
        if self.saved:return
        game=self.app.game
        scores=[p.score for p in game.players]
        winner=None if scores[0]==scores[1] else int(scores[1]>scores[0])
        self.recorder.data['metadata']['result']=dict(scores=scores,winner=winner if game.phase=='ended' else None,
            human_role=self.human_role,ai=self.profile['name'],
            snorer='玩家' if self.human_role==0 else self.profile['name'],
            slapper='玩家' if self.human_role==1 else self.profile['name'],reason='ended' if game.phase=='ended' else 'interrupted')
        try:self.recorder.save(self.app.root/'saves/replays'/f'{game.id}.json',game)
        except OSError as error:
            self.app.notify('對局回放儲存失敗：'+str(error));return
        self.saved=True
        self.close()

    def banner(self):
        roles=('打呼者','打巴掌者')
        thinking='｜思考中…' if self.background is not None and self.background.busy else ''
        self.app.battle_status_text(f'單人模式 · {DIFFICULTIES[self.difficulty]}｜你：{roles[self.human_role]}｜電腦：{roles[1-self.human_role]}'+thinking,90,14,(151,169,194))


def start_pve(app,human_role,difficulty='medium'):
    mode=PvEMode(app,human_role,difficulty)
    app.lab_mode=mode;app.camera_duration=650
