"""卡牌圖示繪製範本。

新增卡牌圖示時，實作一個 ``draw_xxx(canvas, t, theme_color)`` 函式，
使用收到的 2 倍解析度透明畫布繪製本地座標，再將卡牌 id 與函式加入
``CARD_VISUAL_RENDERERS``。設定 ``DEBUG_ICON_BOUNDS = True`` 可查看安全框。
"""

import math
from collections.abc import Callable

import pygame

DEBUG_ICON_BOUNDS = False

ThemeColor = tuple[int, int, int]
CardVisualRenderer = Callable[[pygame.Surface, float, ThemeColor], None]
DEFAULT_THEME_COLOR: ThemeColor = (125, 211, 252)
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


def draw_ripple(canvas: pygame.Surface, t: float, theme_color: ThemeColor) -> None:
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
    k = 2 * math.pi * 1.9 / width_1x
    points = []
    sample_y = []
    for x in range(w):
        nx = x / scale
        y = center_y - amplitude * math.sin(k * nx + 4.0 * t)
        points.append((x, round(y * scale)))
        sample_y.append(y)

    wave = pygame.Surface((w, h), pygame.SRCALPHA)
    glow = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.lines(glow, (*theme_color, 32), False, points, 12)
    wave.blit(glow, (0, 0))
    pygame.draw.lines(wave, (*theme_color, 230), False, points, 4)

    fade_width = width_1x * 0.15
    for x in range(w):
        nx = x / scale
        edge_fade = max(
            0.0,
            min(1.0, nx / fade_width, (width_1x - nx) / fade_width),
        )
        edge_fade = edge_fade * edge_fade * (3 - 2 * edge_fade)
        distance = math.hypot(nx - center_x, sample_y[x] - center_y)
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

    line_width = round(3.6 * scale)
    cap_radius = max(1, round(3.6 * scale / 2))
    for start, end in endpoints:
        pygame.draw.line(canvas, (*color, main_alpha), start, end, line_width)
        pygame.draw.circle(canvas, (*color, main_alpha), end, cap_radius)


CARD_VISUAL_RENDERERS: dict[str, CardVisualRenderer] = {
    "ripple": draw_ripple,
}
CARD_VISUAL_THEME_COLORS: dict[str, ThemeColor] = {
    "ripple": DEFAULT_THEME_COLOR,
}


def has_card_visual(card_id: str) -> bool:
    return card_id in CARD_VISUAL_RENDERERS


def render_card_visual(
    target_surface: pygame.Surface,
    card_id: str,
    icon_rect: pygame.Rect,
    theme_color: ThemeColor = DEFAULT_THEME_COLOR,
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
    renderer(canvas_2x, t, theme_color)
    scaled = pygame.transform.smoothscale(canvas_2x, icon_rect.size)
    target_surface.blit(scaled, icon_rect.topleft)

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
