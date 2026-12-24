"""首次進入模式與設定頁時，由打呼者介紹操作。"""
import math

import pygame

from .app import SETTINGS_CARDS_Y, SETTINGS_RULES_Y, SETTINGS_VIEW


GUIDES={
    'singleplayer':(
        ((105,155,1060,56),'簡單／中等／困難','先選難度。簡單適合熟悉規則，中等開始跟你搶落點，困難就試試看誰能把下一手想得更遠！'),
        ((895,740,305,48),'標準牌組／自訂牌組','標準牌組用固定的對局數值和卡牌張數。自訂牌組就用你在設定裡調好的那一套。'),
    ),
    'online':(
        ((65,130,195,52),'建立房間','想當房主就按這裡。選好角色後，等同個網路上的朋友加入。'),
        ((65,216,1150,118),'同網路可加入的房間','如果朋友先開房，這裡會列出可加入的房間。看到他的房名就點進去。'),
        ((1020,130,195,52),'重新搜尋','朋友開好房後，可以按這顆刷新房間列表。'),
        ((280,130,195,52),'手動加入','手上有朋友給你的主機位址和房間密碼？也能走這個入口加入。'),
    ),
    'settings':(
        ((40,0,1175,270),'音量','覺得我打呼太吵？這裡可以分開調音效跟背景音樂。'),
        ((65,SETTINGS_RULES_Y-35,296,42),'切換牌組','自訂牌組可以改對局數值和卡牌張數。標準牌組可以拿來對照。'),
        ((40,SETTINGS_RULES_Y,1175,310),'基礎波型與對局','想讓一局打短一點，或改變落點間隔，就用這裡的加減按鈕。'),
        ((40,SETTINGS_CARDS_Y,1175,220),'卡牌組成','往下就是共用牌堆。想讓哪張牌更常出現，就加它的張數。'),
        ((200,770,160,46),'儲存設定','都調好了就按儲存。下次進來，你調好的設定還會在。'),
    ),
}


class PageGuide:
    def __init__(self,page):
        self.page=page
        self.steps=GUIDES[page]
        self.index=0
        self.started=pygame.time.get_ticks()

    def advance(self,app):
        if self.index+1==len(self.steps):
            app.finish_page_guide()
            return
        self.index+=1
        self.started=pygame.time.get_ticks()
        app.buttons.clear()
        if self.page=='settings':
            target=self.steps[self.index][0]
            app.settings_scroll=max(0,target[1]-100) if self.index==3 else 0
            app.scroll_settings(0)

    def draw(self,app):
        rect,title,line=self.steps[self.index]
        target=pygame.Rect(rect)
        if self.page=='settings' and self.index<len(self.steps)-1:
            target.move_ip(0,SETTINGS_VIEW.top-app.settings_scroll)
            target=target.clip(SETTINGS_VIEW)
        focus=target.inflate(10,10).clip(app.canvas.get_rect()) if target else None
        lit=app.canvas.subsurface(focus).copy() if focus else None
        app.buttons.clear()
        app.translucent_rect(app.canvas.get_rect(),(4,7,16),192)
        if focus:app.canvas.blit(lit,focus)
        elapsed=pygame.time.get_ticks()-self.started
        glow=round(18*math.sin(elapsed/155))
        if focus:pygame.draw.rect(app.canvas,(255,221+glow,148),focus,3,border_radius=10)

        bob=round(14*math.sin(math.pi*min(1,elapsed/420)))
        expression=('snorer_idle','mischief','cards','snorer_idle','score')[self.index]
        app.draw_player_avatar(0,expression,center=(116,740-bob),head_angle=6*math.sin(elapsed/300))
        y=max(105,target.top-185) if target.bottom>585 else 615
        app.draw_frame((208,y,1024,171))
        app.text(f'打呼者  {self.index+1}/{len(self.steps)}',231,y+13,16,(89,216,211))
        app.text(title,231,y+39,26,(255,232,154))
        app.wrap(line,231,y+84,729,21,line_height=26,max_lines=2)
        app.button('略過',(1056,y+28,146,42),app.finish_page_guide)
        label='完成導覽' if self.index+1==len(self.steps) else '下一個'
        app.button(label,(1056,y+99,146,47),lambda:self.advance(app),accent=True)
