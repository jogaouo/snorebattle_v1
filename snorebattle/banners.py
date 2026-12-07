"""對局模式共用的回合／階段橫幅；只繪圖，不修改遊戲或鎖定操作。"""
import pygame
from .core import ROLES

TURN_MS=1000
CYAN=(89,216,211)
CORAL=(255,146,124)
GOLD=(247,204,113)
TEXT=(231,238,249)
PANEL=(25,37,60)


def turn_notice(active,viewer,start=None):
    return dict(start=pygame.time.get_ticks() if start is None else start,
                text='我的回合' if active==viewer else '對方的回合',
                role=active,mine=active==viewer,duration_ms=TURN_MS)


def active(notice):
    return bool(notice and 0<=pygame.time.get_ticks()-notice['start']<notice.get('duration_ms',TURN_MS))


def draw(app,title,subtitle,start,duration_ms=TURN_MS,color=GOLD):
    elapsed=pygame.time.get_ticks()-start
    if not 0<=elapsed<duration_ms:return
    t=elapsed/duration_ms
    x=-1280*(1-t/.18)**3 if t<.18 else 1280*((t-.82)/.18)**3 if t>.82 else 0
    stripe=pygame.Surface((1280,104),pygame.SRCALPHA)
    stripe.fill((*PANEL,235))
    pygame.draw.line(stripe,color,(0,1),(1279,1),3)
    pygame.draw.line(stripe,color,(0,102),(1279,102),3)
    title_image=app.assets.font(40).render(title,True,color)
    subtitle_image=app.assets.font(19).render(subtitle,True,TEXT)
    stripe.blit(title_image,title_image.get_rect(center=(640,37)))
    stripe.blit(subtitle_image,subtitle_image.get_rect(center=(640,81)))
    app.canvas.blit(stripe,(round(x),235))


def draw_turn(app,notice):
    if notice:
        draw(app,notice['text'],ROLES[notice['role']],notice['start'],
             notice.get('duration_ms',TURN_MS),CYAN if notice['mine'] else CORAL)
