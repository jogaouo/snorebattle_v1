import json,re,unittest
from pathlib import Path
from snorebattle.localization import Translator
from snorebattle.achievements import DEFINITIONS
ROOT=Path(__file__).resolve().parents[1]
HAN=re.compile('[\u3400-\u9fff]')
class LocalizationTests(unittest.TestCase):
    def setUp(self):self.tr=Translator(ROOT)
    def assert_english(self,source):
        result=self.tr.english_text(source)
        self.assertFalse(HAN.search(result),(source,result))
        return result
    def test_every_card_name_description_and_category_is_translated(self):
        for card in json.loads((ROOT/'data/cards.json').read_text(encoding='utf-8')):
            for key in ('name','description','category'):
                with self.subTest(card=card['id'],field=key):self.assert_english(card[key])
    def test_every_achievement_title_description_and_unlock_notice(self):
        achievements=list(DEFINITIONS.values())+[('夢境終結者','在困難難度擊敗打呼者。')]
        for title,description in achievements:
            self.assert_english(title);self.assert_english(description)
            self.assert_english('成就解鎖：'+title)
        self.assertEqual(self.tr.english_text('夢境掌控者'),'Dream Master')
        self.assertEqual(self.tr.english_text('夢境終結者'),'Dream Breaker')
    def test_hard_descriptions_and_composed_thinking_banner(self):
        for text in ('對手會先濾牌養成，再尋找高分出手機會。','對手會濾牌累積收入，依比分調整剩餘時間。',
                     '單人模式 · 困難｜你：打呼者｜電腦：打巴掌者｜思考中…'):
            self.assert_english(text)
    def test_tutorial_text_and_format_fields(self):
        def walk(v):
            if isinstance(v,dict):
                for item in v.values():yield from walk(item)
            elif isinstance(v,list):
                for item in v:yield from walk(item)
            elif isinstance(v,str) and HAN.search(v):yield v
        for text in walk(json.loads((ROOT/'data/tutorial/lessons.json').read_text(encoding='utf-8'))):
            with self.subTest(text=text):
                translated=self.assert_english(text)
                # Existing translations may summarize text; retained fields must remain valid.
                self.assertNotIn('{{',translated)
        self.assert_english('不對喔，+25.0 還在兩條閾值線之間。')
    def test_nested_replay_reason_and_debug_event_labels(self):
        source='下一步 | 打呼者 棄牌：預知夢 | 經濟策略v2：濾牌累積落點收入；5秒配對搜尋：214次／108輪，策略保底：配對證據不足；選discard forecast'
        translated=self.assert_english(source)
        self.assertIn('214 simulations / 108 rounds',translated)
        self.assertIn('Prophetic Dream',translated)
        self.assert_english('#023  x=38.5  打呼者  抽牌  2 張')
        self.assert_english('#024  x=38.5  打呼者  打呼得分  +10 分')
    def test_network_and_error_prefixes_preserve_details(self):
        result=self.assert_english('無法開始單人模式：房間已滿。')
        self.assertIn('Room is full',result)
        self.assertEqual(self.tr.english_text('房間搜尋已停止：socket 10061'),'Room discovery stopped: socket 10061')
        self.assert_english('config: amplitude 必須為正數')
        self.assertEqual(self.tr.english_text('連線位址: 127.0.0.1:47851'),'連線位址: 127.0.0.1:47851') # unknown labels are retained, not hidden
    def test_ascii_identifiers_and_unrecognized_user_names_are_not_rewritten(self):
        for text in ('expert_snorer_economy_v2','ripple_reverse uid=42','localhost:47851'):
            self.assertEqual(self.tr.english_text(text),text)
        self.assertEqual(self.tr.english_text('小明 的房間'),'小明’s room')
if __name__=='__main__':unittest.main()
