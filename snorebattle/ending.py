"""對局結束後的結算演出：全畫面播放，依比分呈現打呼者贏、打巴掌者贏或平手。"""
from pathlib import Path

import pygame

from .ending_anim import EndingAnimation


FACE_FONT = Path('C:/Windows/Fonts/msyh.ttc')  # 正黑體缺「д」，會顯示成方塊


class EndingFont:
    """結算動畫用的粗體字型；含「д」的顏文字改用有這個字的字型。"""

    def __init__(self, app, size):
        self.translate=app.tr
        self.main = self.face = app.assets.font(size, bold=True)
        if FACE_FONT.exists():
            self.face = pygame.font.Font(str(FACE_FONT), size)
            self.face.set_bold(True)

    def render(self, text, antialias, color):
        text=self.translate(text)
        return (self.face if 'д' in text else self.main).render(text, antialias, color)

    def size(self, text):
        text=self.translate(text)
        return (self.face if 'д' in text else self.main).size(text)


class MatchEnding:
    def __init__(self, game, now, app):
        """app.canvas 此時仍是對局最後一幀，動畫會從它淡出。"""
        self.game = game
        self.started = now
        fonts = {}

        def font(size):
            if size not in fonts:
                fonts[size] = EndingFont(app, size)
            return fonts[size]

        self.animation = EndingAnimation(
            tuple(player.score for player in game.players), font, app.canvas)

    def playing(self, now):
        return now - self.started < self.animation.TOTAL

    def draw(self, app, now):
        app.buttons.clear()
        self.animation.draw(app.canvas, now - self.started)
        if self.playing(now):
            return True
        app.button('返回主畫面', (60, 682, 250, 52), lambda: app.set_scene('menu'))
        if app.online:
            app.button('返回連線大廳', (970, 682, 250, 52), app.online.home, accent=True)
        else:
            app.button('再玩一場', (970, 682, 250, 52), app.restart_match, accent=True)
        return False
