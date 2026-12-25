"""以成功結算事件更新，與卡牌、畫面互相獨立。"""
import json
from pathlib import Path

DEFINITIONS = {
    'first_game': ('初次入夢', '打完一場對局，走到結算畫面。'),
    'triple_card': ('同一個夢', '自己連續打出三張同名卡牌。棄牌或略過會中斷連續紀錄。'),
    'both_sides': ('翻來覆去', '扮演打呼者，在同一場對局的正、負兩側各使用一次「取得分數」。'),
    'three_slaps': ('叫醒服務', '扮演打巴掌者，在同一場對局用完所有巴掌機會。'),
    'win_beginner_snorer': ('初次叫醒', '在簡單難度擊敗打呼者。'),
    'win_beginner_slapper': ('安睡一晚', '在簡單難度擊敗打巴掌者。'),
    'win_medium_snorer': ('今晚別想睡', '在中等難度擊敗打呼者。'),
    'win_medium_slapper': ('雷打不醒', '在中等難度擊敗打巴掌者。'),
    'win_expert_slapper': ('夢境掌控者', '在困難難度擊敗打巴掌者。'),
}

class Achievements:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.unlocked = {}
        if self.path and self.path.exists():
            try:
                self.unlocked = json.loads(self.path.read_text(encoding='utf-8'))
            except (ValueError, OSError):
                pass
        self.streak = {0:(None,0), 1:(None,0)}
        self.sides = set()
        self.new = []

    def unlock(self, key, event):
        if key in self.unlocked:
            return
        self.unlocked[key] = event['timestamp']
        self.new.append(DEFINITIONS[key][0])
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix('.tmp')
            temp.write_text(json.dumps(self.unlocked,ensure_ascii=False,indent=2), encoding='utf-8')
            temp.replace(self.path)

    def consume(self, event):
        kind, player = event['type'], event.get('player')
        if kind == 'card_played':
            previous, count = self.streak[player]
            card = event['card_id']
            count = count+1 if previous == card else 1
            self.streak[player] = (card,count)
            if count >= 3:
                self.unlock('triple_card', event)
        elif kind in ('card_discarded','card_skipped'):
            self.streak[player] = (None,0)
        elif kind == 'snore_scored':
            self.sides.add(1 if event['y'] >= 0 else -1)
            if len(self.sides)==2:
                self.unlock('both_sides',event)
        elif kind == 'slapped':
            # 保留舊成就 ID 相容既有解鎖存檔，判定改用實際剩餘次數。
            if event.get('remaining') == 0:
                self.unlock('three_slaps',event)
        elif kind == 'game_ended':
            self.unlock('first_game',event)
