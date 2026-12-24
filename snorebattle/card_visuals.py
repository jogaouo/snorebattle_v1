"""卡牌圖示繪製範本。

新增卡牌圖示時，實作一個 ``draw_xxx(canvas, t, theme_color)`` 函式，
使用收到的 2 倍解析度透明畫布繪製本地座標，再將卡牌 id 與函式加入
``CARD_VISUAL_RENDERERS``。設定 ``DEBUG_ICON_BOUNDS = True`` 可查看安全框。
"""

import math
import random
from collections.abc import Callable
from functools import lru_cache, partial

import pygame

DEBUG_ICON_BOUNDS = False

ThemeColor = tuple[int, int, int]
CardVisualRenderer = Callable[[pygame.Surface, float, ThemeColor], None]
DEFAULT_THEME_COLOR: ThemeColor = (89, 216, 211)
BRIGHT_COLOR: ThemeColor = (224, 242, 254)


def compute_card_visual_layout(
    card_rect: pygame.Rect,
    title_surf_size: tuple[int, int],
) -> tuple[pygame.Rect, pygame.Rect]:
    """Return the card-title rectangle and the safely inset icon rectangle."""
    title_rect = pygame.Rect((0, 0), title_surf_size)
    title_rect.center = (
        card_rect.centerx,
        card_rect.top + int(card_rect.height * 0.18),
    )
    if title_rect.top < card_rect.top + 10:
        title_rect.top = card_rect.top + 10

    pad_x = max(10, int(card_rect.width * 0.10))
    pad_bottom = max(12, int(card_rect.height * 0.08))
    icon_top = max(
        title_rect.bottom + 8,
        card_rect.top + int(card_rect.height * 0.29),
    )
    icon_bottom = card_rect.bottom - pad_bottom
    if icon_bottom <= icon_top:
        raise ValueError("card rectangle is too small for a title and card visual")

    icon_rect = pygame.Rect(
        card_rect.left + pad_x,
        icon_top,
        card_rect.width - pad_x * 2,
        icon_bottom - icon_top,
    )
    return title_rect, icon_rect


def draw_ripple(
    canvas: pygame.Surface,
    t: float,
    theme_color: ThemeColor,
    *,
    hover_elapsed: float | None = None,
    direction: int = 1,
) -> None:
    """範本：使用本地 2x 座標與傳入時間繪製夢中漣漪。"""
    scale = 2
    # w、h 是 2x 畫布尺寸；呼叫端以 pygame.time.get_ticks() * 0.001 提供 t。
    w, h = canvas.get_size()
    width_1x = w / scale
    height_1x = h / scale
    center_x = width_1x / 2
    center_y = height_1x * 0.5
    # 圖示框約為卡高 63%，以 0.17 倍圖示框高度維持原卡高約 11% 的波幅。
    amplitude = min(height_1x * 0.17, width_1x * 0.22)
    start_x = round(w * 0.14)
    period_width = w * 0.74
    k = math.tau / period_width
    phase = 4.0 * (hover_elapsed or 0)
    points = []
    sample_y = []
    for x in range(start_x, w):
        y = center_y - direction * amplitude * math.sin(
            k * (x - start_x) + phase
        )
        points.append((x, round(y * scale)))
        sample_y.append(y)

    wave = pygame.Surface((w, h), pygame.SRCALPHA)
    glow = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.lines(glow, (*theme_color, 32), False, points, 12)
    wave.blit(glow, (0, 0))
    pygame.draw.lines(wave, (*theme_color, 230), False, points, 8)

    wave.fill((0, 0, 0, 0), (0, 0, start_x, h))
    fade_width = width_1x * 0.12
    for x, y in enumerate(sample_y, start=start_x):
        nx = x / scale
        edge_fade = max(
            0.0,
            min(1.0, (width_1x - nx) / fade_width),
        )
        edge_fade = edge_fade * edge_fade * (3 - 2 * edge_fade)
        distance = math.hypot(nx - center_x, y - center_y)
        center_fade = 1.0
        if distance < 18:
            ratio = distance / 18
            center_fade = 0.2 + 0.8 * ratio * ratio * (3 - 2 * ratio)
        alpha = round(edge_fade * center_fade * 255)
        wave.fill(
            (255, 255, 255, alpha),
            (x, 0, 1, h),
            special_flags=pygame.BLEND_RGBA_MULT,
        )
    canvas.blit(wave, (0, 0))

    pulse = 0.5 + 0.5 * math.sin(t * 3.6)
    color = tuple(
        round(dim + (bright - dim) * pulse)
        for dim, bright in zip(theme_color, BRIGHT_COLOR)
    )
    main_alpha = round(65 + 185 * pulse)
    cx, cy = w // 2, h // 2
    radius = round(6.5 * scale)
    endpoints = (
        ((cx, cy), (cx - radius, cy)),
        ((cx, cy), (cx + radius, cy)),
        ((cx, cy), (cx, cy - radius)),
        ((cx, cy), (cx, cy + radius)),
    )

    glow_alpha = round(85 * pulse)
    glow_width = round((3.6 + 4) * scale)
    for start, end in endpoints:
        pygame.draw.line(canvas, (*color, glow_alpha), start, end, glow_width)
        pygame.draw.circle(
            canvas, (*color, glow_alpha), end, round(glow_width / 2)
        )

    line_width = round(4.5 * scale)
    cap_radius = max(1, line_width // 2)
    for start, end in endpoints:
        pygame.draw.line(canvas, (*color, main_alpha), start, end, line_width)
        pygame.draw.circle(canvas, (*color, main_alpha), end, cap_radius)


def draw_volume(
    canvas: pygame.Surface,
    t: float,
    theme_color: ThemeColor,
    *,
    hover_elapsed: float | None = None,
    quiet: bool = False,
) -> None:
    """Draw the speaker and four narrow volume bars."""
    w, h = canvas.get_size()
    scale = w / 96
    cy = h / 2
    speaker = [(round(x * scale), round(cy + y * scale)) for x, y in (
        (8, -7), (17, -7), (34, -19), (34, 19), (17, 7), (8, 7)
    )]
    pygame.draw.polygon(canvas, (*theme_color, 230), speaker, max(1, round(4 * scale)))

    if hover_elapsed is None:
        lit = 1 if quiet else 4
    else:
        step_seconds = .14
        hold_seconds = .49
        cycle_seconds = 4 * step_seconds + hold_seconds
        step = min(4, int((hover_elapsed % cycle_seconds) / step_seconds))
        lit = 4 - step if quiet else step
    for index in range(4):
        bar = pygame.Rect(round((44 + 11 * index) * scale), round(cy - 10 * scale),
                          max(1, round(6 * scale)), max(1, round(20 * scale)))
        pygame.draw.rect(canvas, (*theme_color, 240 if index < lit else 12), bar)
        pygame.draw.rect(canvas, (*theme_color, 110), bar, max(1, round(scale)))


def draw_turtle(
    canvas: pygame.Surface,
    t: float,
    theme_color: ThemeColor,
    *,
    hover_elapsed: float | None = None,
) -> None:
    w, h = canvas.get_size()
    unit = min(w / 96, h / 96)
    turtle = pygame.Surface((round(90 * unit), round(90 * unit)), pygame.SRCALPHA)
    center = turtle.get_width() / 2

    def shape(x, y, width, height):
        return pygame.Rect(round(center + x * unit), round(center + y * unit),
                           round(width * unit), round(height * unit))

    stroke = max(1, round(4 * unit))
    shell = shape(-33, -15, 48, 48)
    pygame.draw.arc(turtle, theme_color, shell, 0, math.pi, stroke)
    pygame.draw.line(turtle, theme_color, shell.midleft, shell.midright, stroke)
    pygame.draw.ellipse(turtle, theme_color, shape(17, -8, 18, 18), stroke)
    pygame.draw.rect(turtle, theme_color, shape(-24, 9, 9, 7), stroke)
    pygame.draw.rect(turtle, theme_color, shape(0, 9, 9, 7), stroke)

    lift = 0
    if hover_elapsed is None:
        rock = max(0.0, (t % 3 - 2.4) / .6)
        angle = 180 - 10 * math.sin(4 * math.pi * rock) * math.sin(math.pi * rock)
    else:
        turn_seconds = .28
        progress = max(0.0, 1 - hover_elapsed / turn_seconds)
        angle = 180 * progress * progress * (3 - 2 * progress)
        jump_seconds = .26
        second_jump = jump_seconds + .04
        rest_seconds = 1.55
        jump_cycle = second_jump + jump_seconds + rest_seconds
        since_first_jump = hover_elapsed - turn_seconds
        if since_first_jump >= 0:
            jump_time = since_first_jump % jump_cycle
            if jump_time >= second_jump:
                jump_time -= second_jump
            if jump_time < jump_seconds:
                phase = jump_time / jump_seconds
                lift = round(40 * unit * phase * (1 - phase))
    rotated = pygame.transform.rotate(turtle, angle)
    cx, cy = canvas.get_rect().center
    canvas.blit(rotated, rotated.get_rect(center=(cx, cy - lift)))


def draw_forecast(
    canvas: pygame.Surface,
    t: float,
    theme_color: ThemeColor,
    *,
    hover_elapsed: float | None = None,
) -> None:
    w, h = canvas.get_size()
    unit = min(w / 96, h / 96)
    cx, cy = w / 2, h / 2
    openness = 1.0
    if hover_elapsed is not None:
        blink_time = hover_elapsed % 3
        blink_seconds = .14
        second_blink = blink_seconds + .04
        if blink_time >= second_blink:
            blink_time -= second_blink
        if blink_time < blink_seconds:
            openness = abs(math.cos(math.pi * blink_time / blink_seconds))
    stroke = max(1, round(4 * unit))
    for side in (-1, 1):
        points = []
        for sample in range(33):
            p = sample / 32
            inverse = 1 - p
            x = -36 * inverse**3 - 45 * inverse**2 * p + 45 * inverse * p**2 + 36 * p**3
            y = side * 75 * inverse * p * openness
            points.append((round(cx + x * unit), round(cy + y * unit)))
        pygame.draw.lines(canvas, theme_color, False, points, stroke)
    if openness >= .3:
        pulse = .5 - .5 * math.cos(math.tau * t / 1.2)
        width = round(26 * unit)
        height = round(26 * unit * openness)
        pupil = pygame.Rect(0, 0, width, height)
        pupil.center = (round(cx), round(cy))
        pygame.draw.ellipse(canvas, (*theme_color, round(55 + 200 * pulse)), pupil, stroke)


def _mini_card(unit: float, theme_color: ThemeColor) -> pygame.Surface:
    card = pygame.Surface((round(22 * unit), round(34 * unit)), pygame.SRCALPHA)
    face = card.get_rect().inflate(-round(2 * unit), -round(2 * unit))
    radius = max(1, round(3 * unit))
    pygame.draw.rect(card, (25, 37, 60), face, border_radius=radius)
    pygame.draw.rect(card, theme_color, face, max(1, round(4 * unit)), border_radius=radius)
    return card


def draw_pocket(
    canvas: pygame.Surface,
    t: float,
    theme_color: ThemeColor,
    *,
    hover_elapsed: float | None = None,
) -> None:
    w, h = canvas.get_size()
    unit = min(w / 96, h / 96)
    cx, cy = w / 2, h / 2
    card = _mini_card(unit, theme_color)
    stroke = max(1, round(4 * unit))

    idle_positions = ((-16, 1, -23), (-2, -5, 1), (11, -3, 21), (31, -36, 13))
    open_positions = ((-20, 2, -29), (-7, -4, -10), (7, -4, 10), (20, 2, 29))
    progress = 0.0
    wave_time = -1.0
    count = 3
    if hover_elapsed is not None:
        count = 4
        flight_seconds = .39
        progress = 1 - (1 - min(1.0, hover_elapsed / flight_seconds)) ** 3
        since_wave = hover_elapsed - flight_seconds - .5
        if since_wave >= 0:
            wave_time = since_wave % 3
    for index in range(count):
        x, y, angle = idle_positions[index]
        end_x, end_y, end_angle = open_positions[index]
        phase = max(0.0, min(1.0, (wave_time - index * .19) / .49))
        lift = 9 * math.sin(math.pi * phase)
        rotated = pygame.transform.rotate(card, -(angle + (end_angle - angle) * progress))
        center = (round(cx + unit * (x + (end_x - x) * progress)),
                  round(cy + unit * (y + (end_y - y) * progress - lift)))
        canvas.blit(rotated, rotated.get_rect(center=center))

    if hover_elapsed is None:
        pulse = .5 - .5 * math.cos(math.tau * t / 1.2)
        color = (*theme_color, round(55 + 200 * pulse))
        x, y = round(cx + 31 * unit), round(cy - 21 * unit)
        arm = round(6 * unit)
        pygame.draw.line(canvas, color, (x - arm, y), (x + arm, y), stroke)
        pygame.draw.line(canvas, color, (x, y - arm), (x, y + arm), stroke)


def draw_tempo(
    canvas: pygame.Surface,
    t: float,
    theme_color: ThemeColor,
    *,
    direction: int = 1,
) -> None:
    w, h = canvas.get_size()
    unit = min(w / 96, h / 96)
    cy = h / 2
    stroke = max(1, round(4 * unit))
    for index in range(2):
        cx = w / 2 + direction * (-13 + 26 * index) * unit
        rear = round(cx - 12 * direction * unit)
        tip = round(cx + 12 * direction * unit)
        points = [(rear, round(cy - 17 * unit)), (tip, round(cy)),
                  (rear, round(cy + 17 * unit))]
        pulse = .5 + .5 * math.sin(math.tau * t / 1.2 - index * 1.7)
        pygame.draw.polygon(canvas, (*theme_color, round(65 + 190 * pulse)), points, stroke)


def draw_long_night(
    canvas: pygame.Surface,
    t: float,
    theme_color: ThemeColor,
    *,
    hover_elapsed: float | None = None,
) -> None:
    w, h = canvas.get_size()
    unit = min(w / 112, h / 96)
    cx, cy = w / 2, h / 2 - 37 * unit
    stroke = max(1, round(4.5 * unit))
    outline = []
    for start, first, second, end in (
        ((4, -16), (-14, -17), (-22, 2), (-12, 13)),
        ((-12, 13), (-4, 22), (11, 22), (18, 10)),
        ((18, 10), (0, 17), (-11, -4), (4, -16)),
    ):
        a, b, c, d = map(pygame.Vector2, (start, first, second, end))
        for step in range(12):
            p = step / 12
            q = 1 - p
            outline.append(a*q**3 + b*(3*q*q*p) + c*(3*q*p*p) + d*p**3)

    def pendulum(shape, anchor, length, size, alpha, angle, top):
        color = (*theme_color, alpha)
        anchor_x = cx + anchor * unit
        tip = pygame.Vector2(0, length - top * size).rotate(angle) * unit
        visible_top = 8 * unit
        if tip.y > visible_top:
            start_x = anchor_x + tip.x * visible_top / tip.y
            pygame.draw.line(canvas, color, (start_x, cy + visible_top),
                             (anchor_x + tip.x, cy + tip.y), stroke)
        points = []
        for vertex in shape:
            point = (vertex * size + (0, length)).rotate(angle) * unit
            points.append((round(anchor_x + point.x), round(cy + point.y)))
        pygame.draw.polygon(canvas, (25, 37, 60), points)
        pygame.draw.lines(canvas, color, True, points, stroke)

    if hover_elapsed is not None:
        star = [
            pygame.Vector2(0, -(10 if point % 2 == 0 else 4.4)).rotate(36 * point)
            for point in range(10)
        ]
        for anchor, length, size, alpha, direction, delay, period in (
            (10, 43, .74, 160, -1, .13, 2.22),
            (-10, 25, .90, 205, 1, 0, 1.96),
        ):
            age = hover_elapsed - delay
            if age >= 0:
                amplitude = 12 + 38 * math.exp(-age / 2.65)
                pendulum(star, anchor, length, size, alpha,
                         direction * amplitude * math.cos(math.tau * age / period), 8)
    pendulum(outline, 0, 53, 1.10, 245, 12 * math.sin(math.tau * t / 2.46), 13)


def draw_daybreak(
    canvas: pygame.Surface,
    t: float,
    theme_color: ThemeColor,
    *,
    hover_elapsed: float | None = None,
) -> None:
    w, h = canvas.get_size()
    unit = min(w / 96, h / 96)
    center = pygame.Vector2(w / 2, h / 2)
    pygame.draw.circle(canvas, theme_color, center, round(12 * unit),
                       max(1, round(4 * unit)))
    reach = 20 if hover_elapsed is None else 23 + 3 * min(1.0, hover_elapsed / .15)
    stroke = max(1, round(4 * unit))
    for index in range(6):
        offset = math.tau * index / 6
        angle = math.degrees(t * 1.2 + offset)
        alpha = 220
        if hover_elapsed is not None:
            pulse = .5 + .5 * math.sin(6 * hover_elapsed + offset)
            alpha = round(75 + 180 * pulse)
        points = [
            center + pygame.Vector2(x, y).rotate(angle) * unit
            for x, y in ((reach + 8, 0), (reach, -5), (reach, 5))
        ]
        pygame.draw.polygon(canvas, (*theme_color, alpha), points, stroke)


def draw_reshuffle(canvas: pygame.Surface, t: float, theme_color: ThemeColor) -> None:
    w, h = canvas.get_size()
    unit = min(w / 96, h / 108)
    cx, cy = w / 2, h / 2
    card = _mini_card(unit, theme_color)
    elapsed = t % 3
    for index in range(3):
        side = index - 1
        x, y, angle = 16 * side, 6 * abs(side), 23 * side
        if .65 <= elapsed < 1.55:
            flight = max(0.0, (elapsed - .65 - index * .04) / .72)
            if flight > 1:
                continue
            x += 25 * side * flight
            y += 136 * flight**2 - 70 * flight
            angle += (78 * side + 20) * flight
        elif elapsed >= 1.55:
            flight = (elapsed - 1.55 - index * .15) / .20
            if flight < 0:
                continue
            remaining = max(0.0, 1 - flight)
            y -= 82 * remaining**2
            angle += 21 * side * remaining
        rotated = pygame.transform.rotate(card, -angle)
        center = (round(cx + x * unit), round(cy + y * unit))
        canvas.blit(rotated, rotated.get_rect(center=center))


@lru_cache(maxsize=32)
def _bonus_text(size: int, theme_color: ThemeColor) -> pygame.Surface:
    font = pygame.font.Font(None, size)
    font.set_bold(True)
    return font.render("+5", True, theme_color)


def draw_bonus(
    canvas: pygame.Surface,
    t: float,
    theme_color: ThemeColor,
    *,
    hover_elapsed: float | None = None,
) -> None:
    w, h = canvas.get_size()
    unit = min(w / 96, h / 103)
    cx, cy = w // 2, round(h / 2 + 5 * unit)
    main = _bonus_text(max(1, round(35 * unit)), theme_color)
    if hover_elapsed is None:
        pulse = .5 + .5 * math.sin(math.tau * t / 1.2)
        main = main.copy()
        main.set_alpha(round(90 + 165 * pulse))
        canvas.blit(main, main.get_rect(center=(cx, cy)))
        return

    period = 1.05
    cycle = int(hover_elapsed / period)
    age = hover_elapsed % period
    pulse = math.sin(math.pi * min(1.0, age / .30))
    scale = 1 + .24 * pulse
    main = pygame.transform.smoothscale(main, (round(main.get_width() * scale),
                                              round(main.get_height() * scale)))
    canvas.blit(main, main.get_rect(center=(cx, cy)))

    # Keep each burst's trajectories stable between frames.
    rng = random.Random(round((t - hover_elapsed) * 1000) * 31 + cycle)
    small = _bonus_text(max(1, round(17 * unit)), theme_color)
    for index in range(3):
        spread = 26 if rng.random() < .68 else 55
        lean = math.radians(rng.uniform(-spread, spread))
        vx = 73 * math.sin(lean)
        vy = rng.uniform(154, 178) * math.cos(lean)**.35
        tilt = rng.choice((-1, 1)) * rng.uniform(12, 34)
        flight = age - .075 - index * .038
        if not 0 <= flight < .74:
            continue
        popup = pygame.transform.rotate(small, tilt)
        popup.set_alpha(round(245 * (1 - max(0.0, (flight - .55) / .19))))
        center = (round(cx + unit * vx * (flight + .06)),
                  round(cy + unit * (-2 - vy * flight + 235 * flight**2)))
        canvas.blit(popup, popup.get_rect(center=center))


def draw_blackout_lamp(
    canvas: pygame.Surface,
    t: float,
    theme_color: ThemeColor,
    *,
    hover_elapsed: float | None = None,
) -> None:
    w, h = canvas.get_size()
    unit = min(w / 96, h / 103)
    cx, cy = w / 2, h / 2
    stroke = max(1, round(4 * unit))

    def point(x, y):
        return round(cx + x * unit), round(cy + y * unit)

    phase = None if hover_elapsed is None else hover_elapsed % 2.2
    if phase is None:
        power = .76 + .24 * math.sin(math.tau * t / 1.2)
    else:
        flicker = ((.13, 1), (.19, .16), (.30, .90), (.34, .08),
                   (.48, .72), (.59, .26), (.63, 1), (.68, .04), (.74, 1))
        power = next((brightness for end, brightness in flicker if phase < end), 0)
    if power:
        bulb = [point(12 * math.cos(math.pi * i / 20), 12 * math.sin(math.pi * i / 20))
                for i in range(21)]
        pygame.draw.polygon(canvas, (*theme_color, round(255 * power)), bulb)
    shade = [point(-25, 0), point(-6, -17), point(6, -17), point(25, 0)]
    pygame.draw.polygon(canvas, theme_color, shade, stroke)
    pygame.draw.rect(canvas, theme_color,
                     (*point(-4, -27), round(8 * unit), round(10 * unit)),
                     stroke, border_radius=stroke)

    if phase is not None and .81 <= phase < 1.16:
        age = phase - .81
        alpha = round(240 * (1 - age / .35))
        for vx, vy in ((-48, 39), (-28, 59), (5, 70), (35, 53), (57, 24)):
            x, y = vx * age, 12 + vy * age + 81 * age**2
            pygame.draw.line(canvas, (*theme_color, alpha),
                             point(x - 2, y - 1), point(x + 2, y + 1), stroke)


def draw_stagnation(
    canvas: pygame.Surface,
    t: float,
    theme_color: ThemeColor,
    *,
    hover_elapsed: float | None = None,
) -> None:
    w, h = canvas.get_size()
    unit = min(w / 96, h / 104)
    cx, cy = w / 2, h / 2 - 8 * unit
    turn = 0.0
    if hover_elapsed is not None:
        turn = min(1.0, (hover_elapsed % 1.04) / .54)
    width = max(.075, abs(math.cos(math.pi * turn)))
    points = [
        (round(cx + x * unit * width), round(cy + y * unit))
        for x, y in ((-10, -28), (10, -28), (24, -14), (24, 6),
                     (10, 20), (-10, 20), (-24, 6), (-24, -14))
    ]
    pygame.draw.line(canvas, theme_color, (round(cx), round(cy + 20 * unit)),
                     (round(cx), round(cy + 44 * unit)), max(1, round(5 * unit)))
    pygame.draw.polygon(canvas, theme_color, points, max(1, round(4 * unit)))

    pulse = .5 + .5 * math.sin(math.tau * t / 1.12)
    bar = pygame.Rect(0, 0, max(1, round(23 * unit * width)), max(1, round(5 * unit)))
    bar.center = (round(cx), round(cy - 4 * unit))
    pygame.draw.rect(canvas, (*theme_color, round(65 + 190 * pulse)), bar,
                     border_radius=max(1, round(unit)))


def draw_silence(canvas: pygame.Surface, t: float, theme_color: ThemeColor) -> None:
    w, h = canvas.get_size()
    unit = min(w / 96, h / 106)
    cx, cy = w / 2, h / 2
    elapsed = t % 2.36
    stroke = max(1, round(5 * unit))

    def ease(progress):
        return 1 - (1 - min(1.0, max(0.0, progress)))**3

    for index, direction in enumerate((1, -1)):
        age = elapsed - .10 - index * .09
        if age < 0:
            continue
        flight = 1 - ease(age / .32)
        x = cx - direction * 46 * unit * flight
        y = cy - 51 * unit * flight
        start = (round(x - 14 * direction * unit), round(y - 14 * unit))
        end = (round(x + 14 * direction * unit), round(y + 14 * unit))
        pygame.draw.line(canvas, theme_color, start, end, stroke)
        pygame.draw.circle(canvas, theme_color, start, max(1, stroke // 2))
        pygame.draw.circle(canvas, theme_color, end, max(1, stroke // 2))

    if elapsed >= .53:
        size = round((83 - 35 * ease((elapsed - .53) / .27)) * unit)
        border = pygame.Rect(0, 0, size, size)
        border.center = (round(cx), round(cy))
        pygame.draw.rect(canvas, theme_color, border, max(1, round(3 * unit)),
                         border_radius=max(1, round(6 * unit)))


def draw_metronome(
    canvas: pygame.Surface,
    t: float,
    theme_color: ThemeColor,
    *,
    hover_elapsed: float | None = None,
    landing_height: float = 0,
) -> None:
    w, h = canvas.get_size()
    unit = min(w / 96, h / 106)
    cx, cy = w / 2, h / 2
    stroke = max(1, round(4.5 * unit))

    def point(x, y):
        return round(cx + x * unit), round(cy + y * unit)

    pygame.draw.polygon(canvas, theme_color,
                        [point(-13, -35), point(13, -35), point(24, 36), point(-24, 36)],
                        stroke)
    if hover_elapsed is not None:
        speed = 2 if landing_height >= 0 else .5
        t += hover_elapsed * (speed - 1)
    angle = .36 * math.sin(math.tau * t / 1.6)
    pivot = point(0, 27)
    tip = point(56 * math.sin(angle), 27 - 56 * math.cos(angle))
    pygame.draw.line(canvas, theme_color, pivot, tip, stroke)
    weight = pygame.Rect(0, 0, round(9 * unit), round(10 * unit))
    weight.center = tip
    pygame.draw.rect(canvas, theme_color, weight, border_radius=max(1, round(2 * unit)))
    pygame.draw.circle(canvas, theme_color, pivot, max(1, round(3 * unit)))


def draw_deep_breathing(canvas: pygame.Surface, t: float, theme_color: ThemeColor) -> None:
    w, h = canvas.get_size()
    unit = min(w / 96, h / 106)
    stroke = max(1, round(4.5 * unit))
    center = canvas.get_rect().center
    phase = (t % .6) / .6
    for ring in (2, 1, 0):
        age = (phase + ring) / 3
        radius = round((4 + 35 * age) * unit)
        opacity = min(1, age / .11) * (1 - age**2)
        pygame.draw.circle(canvas, (*theme_color, round(255 * opacity)), center, radius, stroke)


CARD_VISUAL_RENDERERS: dict[str, CardVisualRenderer] = {
    "ripple": draw_ripple,
    "ripple_reverse": partial(draw_ripple, direction=-1),
    "swell": draw_volume,
    "quiet": partial(draw_volume, quiet=True),
    "invert": draw_turtle,
    "forecast": draw_forecast,
    "pocket": draw_pocket,
    "slow": draw_tempo,
    "fast": partial(draw_tempo, direction=-1),
    "long": draw_long_night,
    "short": draw_daybreak,
    "shuffle": draw_reshuffle,
    "bonus": draw_bonus,
    "blackout": draw_blackout_lamp,
    "stagnation": draw_stagnation,
    "silence": draw_silence,
    "period": draw_metronome,
    "amplitude": draw_deep_breathing,
}


def has_card_visual(card_id: str) -> bool:
    return card_id in CARD_VISUAL_RENDERERS


def render_card_visual(
    target_surface: pygame.Surface,
    card_id: str,
    icon_rect: pygame.Rect,
    theme_color: ThemeColor = DEFAULT_THEME_COLOR,
    *,
    hover_elapsed: float | None = None,
    landing_height: float = 0,
) -> None:
    renderer = CARD_VISUAL_RENDERERS.get(card_id)
    if renderer is None:
        raise KeyError(f"no card visual renderer registered for {card_id!r}")
    if icon_rect.width <= 0 or icon_rect.height <= 0:
        raise ValueError("icon rectangle must have a positive width and height")

    canvas_2x = pygame.Surface(
        (icon_rect.width * 2, icon_rect.height * 2),
        pygame.SRCALPHA,
    )
    t = pygame.time.get_ticks() * 0.001
    if card_id == "period":
        draw_metronome(canvas_2x, t, theme_color, hover_elapsed=hover_elapsed,
                       landing_height=landing_height)
    elif card_id in ("ripple", "ripple_reverse", "swell", "quiet", "invert", "forecast",
                   "pocket", "long", "short", "bonus", "blackout", "stagnation"):
        renderer(canvas_2x, t, theme_color, hover_elapsed=hover_elapsed)
    else:
        renderer(canvas_2x, t, theme_color)
    # Full-width paths and flying cards keep their horizontal travel within the inset.
    wider = {"invert", "forecast", "fast", "slow", "short", "blackout",
             "stagnation", "silence", "period", "amplitude", "bonus"}
    width = round(icon_rect.width * 1.1) if card_id in wider else icon_rect.width
    height = round(icon_rect.height * 1.1) if card_id in wider or card_id in (
        "ripple", "ripple_reverse", "swell", "quiet", "pocket", "long", "shuffle",
    ) else icon_rect.height
    scaled = pygame.transform.smoothscale(canvas_2x, (width, height))
    visible = pygame.Rect((width-icon_rect.width)//2, (height-icon_rect.height)//2,
                          icon_rect.width, icon_rect.height)
    target_surface.blit(scaled, icon_rect.topleft, visible)

    if DEBUG_ICON_BOUNDS:
        bounds = pygame.Surface(icon_rect.size, pygame.SRCALPHA)
        debug_color = (255, 96, 96, 72)
        dash, gap = 4, 3
        for x in range(0, icon_rect.width, dash + gap):
            x_end = min(x + dash - 1, icon_rect.width - 1)
            pygame.draw.line(bounds, debug_color, (x, 0), (x_end, 0), 1)
            pygame.draw.line(
                bounds,
                debug_color,
                (x, icon_rect.height - 1),
                (x_end, icon_rect.height - 1),
                1,
            )
        for y in range(0, icon_rect.height, dash + gap):
            y_end = min(y + dash - 1, icon_rect.height - 1)
            pygame.draw.line(bounds, debug_color, (0, y), (0, y_end), 1)
            pygame.draw.line(
                bounds,
                debug_color,
                (icon_rect.width - 1, y),
                (icon_rect.width - 1, y_end),
                1,
            )
        target_surface.blit(bounds, icon_rect.topleft)
