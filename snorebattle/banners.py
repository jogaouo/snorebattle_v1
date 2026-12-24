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
    title,subtitle=app.tr(title),app.tr(subtitle)
    elapsed=pygame.time.get_ticks()-start
    if not 0<=elapsed<duration_ms:return
    t=elapsed/duration_ms
    x=-1280*(1-t/.18)**3 if t<.18 else 1280*((t-.82)/.18)**3 if t>.82 else 0
    width,height=848,104
    stripe=pygame.Surface((width+8,height+8),pygame.SRCALPHA)
    right,bottom=width-1,height-1
    rim=[(14,0),(right-14,0),(right,14),(right,bottom-14),
         (right-14,bottom),(14,bottom),(0,bottom-14),(0,14)]
    for offset,ink in ((7,(24,14,43)),(4,(74,48,111)),(0,(22,33,56))):
        pygame.draw.polygon(stripe,ink,[(px+offset,py+offset) for px,py in rim])
    pygame.draw.lines(stripe,(105,124,152),True,rim,2)
    center=width//2
    for px in (42,width-43):
        pygame.draw.polygon(stripe,color,[(px-6,52),(px,46),(px+6,52),(px,58)],2)
    for py in (1,bottom-1):
        pygame.draw.line(stripe,color,(center-61,py),(center+61,py),3)
    title_image=app.assets.font(38,bold=True).render(title,True,color)
    stripe.blit(title_image,title_image.get_rect(center=(center,34 if subtitle else 52)))
    if subtitle:
        size=19
        font=app.assets.font(size,bold=True)
        while size>12 and font.size(subtitle)[0]>width-112:
            size-=1
            font=app.assets.font(size,bold=True)
        subtitle_image=font.render(subtitle,True,TEXT)
        stripe.blit(subtitle_image,subtitle_image.get_rect(center=(center,75)))
    app.canvas.blit(stripe,(round(x)+(app.canvas.get_width()-width)//2,235))


def draw_turn(app,notice):
    if notice:
        draw(app,notice['text'],ROLES[notice['role']],notice['start'],
             notice.get('duration_ms',TURN_MS),CYAN if notice['mine'] else CORAL)
