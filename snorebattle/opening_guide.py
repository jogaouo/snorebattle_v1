"""開頭動畫後的主選單導覽。"""
import math

import pygame

ENTRANCE_MS=1530
GOLD=(255,232,154)
STEPS=(
    ('單人模式','好啦，先帶你逛一圈。想自己打幾場，就在這裡選難度和角色，找電腦練練手。','idle'),
    ('連線對戰','朋友也在同個網路？那就開個房間等他，或直接加入他開的房。','mischief'),
    ('新手教學','想先搞懂怎麼出牌？來這裡練兩個角色和各種卡牌。剛才那段也能在這裡重看。','cards'),
    ('成就頁面','打出一場漂亮的對局，記得回來看看解鎖了什麼。剩下的挑戰也都在這裡。','score'),
    ('設定','最後是設定。覺得太吵就把音量轉小，想換個打法也能在這裡自訂牌組。','idle'),
)


class OpeningGuide:
    def __init__(self,app):
        self.started=self.step_started=pygame.time.get_ticks()
        self.step=0
        self.screen=None
        self.targets=[]
        self.avatar=pygame.Surface((254,195),pygame.SRCALPHA)

    def advance(self,app):
        if self.step==len(STEPS)-1:
            app.finish_opening()
        else:
            self.step+=1
            self.step_started=pygame.time.get_ticks()
            app.buttons.clear()

    def draw(self,app):
        elapsed=pygame.time.get_ticks()-self.started
        if elapsed<ENTRANCE_MS:
            self.draw_entrance(app,elapsed)
        else:
            title,description,face=STEPS[self.step]
            screen=self.menu_screen(app)
            app.canvas.blit(screen,(0,0))
            app.translucent_rect(app.canvas.get_rect(),(4,7,16),190)
            highlight=self.targets[self.step].inflate(12,12)
            app.canvas.blit(screen,highlight,highlight)
            pulse=(1+math.sin((pygame.time.get_ticks()-self.step_started)/155))/2
            pygame.draw.rect(app.canvas,(255,211+round(20*pulse),125+round(30*pulse)),highlight,3,border_radius=9)
            previous=STEPS[self.step-1][2] if self.step else 'idle'
            self.draw_avatar(app,116,766,1,7*math.sin(pygame.time.get_ticks()/330),face=face,
                             transition=(previous,pygame.time.get_ticks()-self.step_started))
            app.draw_frame((865,534,380,268))
            app.text(f'打巴掌者  {self.step+1}/{len(STEPS)}',885,552,16,(255,146,124))
            app.text(title,885,582,26,GOLD)
            app.wrap(description,885,627,340,21,line_height=27,max_lines=4)
            label='完成導覽' if self.step==len(STEPS)-1 else '下一個'
            app.button(label,(1043,746,160,48),lambda:self.advance(app),accent=True)
        app.button('略過導覽',(1034,74,192,42),app.finish_opening)
        app.draw_language_buttons()

    def draw_entrance(self,app,elapsed):
        app.canvas.fill((8,10,23))
        if elapsed<650:
            jump=1-(1-elapsed/650)**3
            x=640
            y=1260-646*jump
            size=1.9+.27*math.sin(math.pi*jump)
        else:
            travel=(elapsed-650)/(ENTRANCE_MS-650)
            ease=travel*travel*(3-2*travel)
            screen=self.menu_screen(app)
            screen.set_alpha(round(125*ease))
            app.canvas.blit(screen,(0,0))
            screen.set_alpha(None)
            x=640+(116-640)*ease
            y=614+(766-614)*ease-56*math.sin(math.pi*ease)
            size=1.9-.9*ease
        face='opening_angry' if elapsed<650 else 'idle'
        transition=('opening_angry',elapsed-650) if elapsed>=650 else None
        self.draw_avatar(app,x,y,size,14*math.sin(elapsed/135),face=face,transition=transition)

    def draw_avatar(self,app,x,y,size,angle,*,face,transition):
        screen=app.canvas
        self.avatar.fill((0,0,0,0))
        try:
            app.canvas=self.avatar
            app.draw_player_avatar(1,face,center=(127,151),head_angle=angle,transition=transition)
        finally:
            app.canvas=screen
        image=pygame.transform.rotozoom(self.avatar,0,size) if size!=1 else self.avatar
        screen.blit(image,image.get_rect(midbottom=(round(x),round(y))))

    def menu_screen(self,app):
        if self.screen is None:
            snapshot=pygame.Surface(app.canvas.get_size())
            canvas,buttons,labels=app.canvas,app.buttons,app.button_texts
            try:
                app.canvas=snapshot
                app.buttons=[]
                app.button_texts=[]
                app.draw_shared_night_background()
                app.menu()
                self.targets=[rect.copy() for rect,_ in app.buttons]
            finally:
                app.canvas,app.buttons,app.button_texts=canvas,buttons,labels
            self.screen=snapshot
        return self.screen
