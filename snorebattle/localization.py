"""Translate display strings while keeping game IDs and rules language-neutral."""
import json
import re


PATTERNS=(
    (r'第 (.+?) 回合\s*/\s*(.+)',r'Turn \1 / \2'),
    (r'([^ ]+) 的回合',r"\1's Turn"),
    (r'(\S+) 手牌 (.+?)\s*/\s*上限 (.+)',r'\1 hand: \2 / \3'),
    (r'巴掌剩餘 (.+?) 次',r'Slaps left: \1'),
    (r'([+-]?\d+) 分',r'\1 pts'),
    (r'(\d+) 張',r'\1 cards'),
    (r'(\d+) 個檔案',r'\1 files'),
    (r'交給 (.+) 操作；不遮手牌。',r'\1 takes over.'),
    (r'不對喔，(.+?) 還在兩條閾值線之間。',r'\1 is still between the thresholds. Try another card.'),
    (r'(.+?) 已完成',r'\1 complete'),
    (r'已完成 (.+)',r'Complete: \1'),
)

FRAGMENTS=(
    '等待主機確認……','電腦：打巴掌者｜','電腦：打呼者｜','目前使用：',
    '點選加入 · 你將擔任','你的角色：','手動加入密碼：','對局結束：','巴掌 ',
    ' 打呼','總張數 ','間隔 ','牌堆 ','棄牌 ','下次輪到你：','選牌後預覽：',
    '下次輪到你 x=','效果結束位置 x=','同一個落點時間 x=','原落點 ','新落點 ',
    '可見範圍 ','終點','滾輪閱讀 ','速度 ','操作 ','打巴掌者','打呼者',
    '簡單','中等','困難',' 獲勝','你是','下一步','出牌','棄牌','已解鎖','未解鎖',
    '標準牌組','自訂牌組','單人模式 · ','｜你：','｜電腦：','｜AI：','回放：',
    '｜空白鍵播放／暫停，左右鍵逐步｜不影響成就','人機測試（不影響正式成就）｜你：',
    '評分中','對局 ','成就解鎖：','儲存失敗：',
)


EMBEDDED_PATTERNS=(
    (r'5秒配對搜尋：(\d+)次／(\d+)輪，',r'5s paired search: \1 simulations / \2 rounds, '),
    (r'公開資訊搜尋：(\d+)次，完整結束(\d+)次／截斷估計(\d+)次',r'Public-information search: \1 simulations, \2 terminal / \3 cutoff evaluations'),
    (r'([+\-]?\d[\d,.]*)\s*分',r'\1 pts'),
    (r'(\d+)\s*張',r'\1 cards'),
    (r'(\d+(?:\.\d+)?) 秒',r'\1s'),
)


class Translator:
    def __init__(self,root):
        try:
            self.english=json.loads((root/'data/en.json').read_text(encoding='utf-8'))
        except FileNotFoundError:
            self.english={}
        # Translate known phrases inside composed labels without changing IDs or stored text.
        keys=sorted((k for k in self.english if re.search(r'[\u3400-\u9fff]',k)),key=len,reverse=True)
        self.phrases=keys

    def english_text(self,text):
        if text in self.english:return self.english[text]
        if not re.search(r'[\u3400-\u9fff]',text):return text
        for pattern,replacement in PATTERNS:
            if re.fullmatch(pattern,text):
                text=re.sub(pattern,replacement,text)
                break
        for pattern,replacement in EMBEDDED_PATTERNS:
            text=re.sub(pattern,replacement,text)
        # Long phrases must win globally: a leading-space score label such as
        # ' 打呼' must not consume the start of the longer role name '打呼者'.
        for phrase in self.phrases:
            text=text.replace(phrase,self.english[phrase])
        return text.translate(str.maketrans({'，':', ','；':'; ','：':': ','｜':' | '}))
