"""對局結束後的畫面演出，使用已結算的真實比分。"""
import math
import random

import pygame


DARKEN_MS = 650
COUNT_MS = 3600
COUNT_TICK_MS = 120
FINAL_SCORE_HOLD_MS = 600
REVEAL_MS = 1650
TOTAL_MS = DARKEN_MS + COUNT_MS + FINAL_SCORE_HOLD_MS + REVEAL_MS


def count_score(highest, progress):
    if progress >= 1:
        return highest
    return min(highest, int(math.expm1(math.log1p(highest) * max(0, progress)**1.75)))


class MatchEnding:
    def __init__(self, game, now):
        self.game = game
        self.started = now
        self.scores = tuple(player.score for player in game.players)
        self.winner = None if self.scores[0] == self.scores[1] else int(self.scores[1] > self.scores[0])
        self.last_counts = [0, 0]
        self.count_pop_at = [None, None]
        rng = random.Random()
        self.particles = [
            (rng.uniform(0, math.tau), rng.uniform(100, 320), rng.randint(3, 8))
            for _ in range(64)
        ] if self.winner is not None else []

    def draw(self, app, now, roles, colors):
        elapsed = now - self.started
        playing = elapsed < TOTAL_MS
        app.buttons.clear()
        app.translucent_rect(app.canvas.get_rect(), (0, 0, 0),
                            round(225 * min(1, elapsed / DARKEN_MS)))
        if elapsed < DARKEN_MS:
            return True

        width = app.canvas.get_width()
        positions = (round(width * .68), round(width * .32))
        center = width // 2
        count_time = elapsed - DARKEN_MS
        reveal_start = COUNT_MS + FINAL_SCORE_HOLD_MS
        reveal = max(0, count_time - reveal_start)
        sampled_time = count_time // COUNT_TICK_MS * COUNT_TICK_MS
        count = count_score(max(self.scores), sampled_time / COUNT_MS)

        def centered_text(label, x, y, size, color):
            surface = app.assets.font(size,bold=True).render(label, True, color)
            app.canvas.blit(surface, surface.get_rect(center=(x, y)))

        if self.winner is not None and count_time >= reveal_start:
            role = self.winner
            travel = min(1, reveal / 550)
            ease = travel * travel * (3 - 2 * travel)
            x = round(positions[role] + (center - positions[role]) * ease)
            self.draw_particles(app.canvas, positions[role], colors[role], reveal)
            app.draw_player_avatar(role, 'snorer_idle' if role==0 else 'idle', center=(x,420))
            if travel >= 1:
                centered_text(roles[role] + '獲勝', center, 565, 46, colors[role])
                centered_text(f'巴掌 {self.scores[1]}  :  {self.scores[0]} 打呼',
                              center, 630, 30, (255, 255, 255))
        else:
            for role, x in enumerate(positions):
                shown = min(self.scores[role], count)
                app.draw_player_avatar(role, 'snorer_idle' if role==0 else 'idle', center=(x,420))
                centered_text(roles[role], x, 515, 24, colors[role])
                size = min(80, round(30 + 12 * math.log10(shown + 1)))
                if shown != self.last_counts[role]:
                    self.last_counts[role] = shown
                    self.count_pop_at[role] = now
                pop_at = self.count_pop_at[role]
                if pop_at is not None:
                    pop = min(1, (now - pop_at) / COUNT_TICK_MS)
                    size = round(size * (1 + .24 * (1 - pop)**2))
                centered_text(str(shown), x, 584, size, colors[role])
            if count_time >= reveal_start:
                centered_text('平手', center, 680, 43, (255, 255, 255))
        if not playing:
            app.menu_button('返回主畫面', (1055, 25, 185, 46), lambda: app.set_scene('menu'))
        return playing

    def draw_particles(self, canvas, x, color, elapsed):
        t = elapsed / 1000
        alpha = round(235 * max(0, 1 - t / 1.4))
        if not alpha:
            return
        layer = pygame.Surface(canvas.get_size(), pygame.SRCALPHA)
        for angle, speed, size in self.particles:
            px = x + math.cos(angle) * speed * t
            py = 400 + math.sin(angle) * speed * t + 100 * t * t
            pygame.draw.circle(layer, (*color, alpha), (round(px), round(py)), size)
        canvas.blit(layer, (0, 0))
