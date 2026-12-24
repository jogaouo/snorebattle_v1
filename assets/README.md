# 素材替換

不用素材也可執行，預設以 Pygame 繪製角色與介面。

- `images/snorer.png`：打呼者，透明背景建議。
- `images/slapper.png`：打巴掌者。
- `images/background.png`：整體背景。
- `audio/card_select.wav`：選取手牌的輕短聲，可替換同名WAV。
- `audio/card.wav`、`audio/slap.wav`、`audio/score.wav`：事件音效。
- `audio/music.ogg`：循環背景音樂。
- `audio/click.wav`：按鈕點擊聲，音量為音效設定的一半。
- `audio/music.mp3`：背景音樂備援音源，與 `music.ogg` 同時存在時優先使用 OGG。
- `fonts/font.ttf`：非 Windows 環境的中文字型備援。

新增／替換後重開遊戲。資源載入與預設繪圖集中在 assets.py、app.py，不影響規則核心。

設定頁可分開調整音效與背景音樂。鏡頭滑向新落點時，遊戲會依路徑的波形升降合成嘟聲，關燈時略過。背景音樂可依目前落點變速，變速音檔與起音資料須與原曲配對；解碼快取放在 `saves/music_cache/`。

目前提供原創程序合成的短促出牌刷聲 `audio/card.wav`（0.22秒、44.1kHz、16-bit mono PCM），可直接替換同名WAV。設定→音效可調整音量；音量對所有事件音效統一生效，背景音樂獨立。

選牌聲只在手動點選手牌、切換到另一張手牌時播放；再次點同張取消、單純重畫、程式自動預選不播放。`card_select.wav` 為原創65毫秒輕短聲，跟隨音效音量與靜音設定。

得分音效 `audio/score.wav`（1.56秒、44.1kHz、16-bit mono PCM，由使用者提供的MP3轉檔）：打巴掌得分時播放，得分為0時不播放；打巴掌時與 `slap.wav` 同時播放。跟隨音效音量與靜音設定，可替換同名WAV。

打巴掌動畫的音效皆為原創程序合成：蓄力聲由 `slap_sound.py` 依能量條即時合成（音高隨數值上升，每過一個門檻叮一聲）；`audio/slap_swing.wav` 是破風聲，`audio/slap.wav` 是帶金屬尾音的斬擊聲，`audio/slap_boom.wav` 是落點 40 以上疊加的低音，蓄力越高越大聲。三個 WAV 可替換同名檔案，全部跟隨音效音量與靜音設定。

打呼得分音效 `audio/snore.wav`（0.82秒、44.1kHz、16-bit mono PCM）：打呼者按「取得分數」時播放，每回合自動得分不播放。剪輯自 scarfield 的「Snorking#05.aif」（https://freesound.org/people/scarfield/sounds/52001/），CC0 授權。可替換同名WAV。
