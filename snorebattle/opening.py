"""可略過與重播的開場演出。"""
import math
import random

import pygame


CYAN=(89,216,211)
CORAL=(255,146,124)
GOLD=(255,232,154)
SNORER_X=330
SLAPPER_X=950
SNORE_SPEED=.72  # 像素／毫秒
WAKE_MS=math.ceil((SLAPPER_X-SNORER_X)/SNORE_SPEED)
SLAPPER_ENTRANCE_MS=1600
BURST_MS=2350
DUO_SETTLE_MS=1050
TEXT_DELAY_MS=200
TEXT_FADE_MS=410
FINALE_IMPACT_MS=1080
TITLE_COLLISION_MS=630
FINALE_FADE_MS=2200
FINALE_BLACK_MS=2750
FINALE_DURATION_MS=3550
ROOM_COLOR=(16,25,45)
ROOM_VIEW=pygame.Rect(113,244,1054,382)
BEATS=(
    ('夜深了……',SLAPPER_ENTRANCE_MS,(
        ('打巴掌者','明天就是期末上機考了，趕緊睡覺好了。'),
        ('打巴掌者','好，閉眼。這次一定能睡到鬧鐘響。'),
    )),
    ('呼聲穿過了房間。',WAKE_MS,(
        ('打巴掌者','挖靠，誰打呼這麼大聲啊！'),
        ('打巴掌者','我還以為有人在床底下發動摩托車！'),
    )),
    ('',BURST_MS+1050,(
        ('打呼者','老師……這題可不可以用打呼作答……'),
    )),
    ('',DUO_SETTLE_MS,(
        ('打巴掌者','你連夢裡都在考，我現在連鬧鐘都用不上了！'),
        ('打巴掌者','看來要用我的巴掌治治這個傢伙了。'),
    )),
)


class Opening:
    def __init__(self,mark_seen):
        self.started=pygame.time.get_ticks()
        self.index=0
        self.line_index=0
        self.line_started=self.started
        self.finale_frame=None
        self.guide=None
        self.mark_seen=mark_seen
        self.room=pygame.Surface((1280,840))
        rng=random.Random(24)
        self.snore_particles=[
            (i*32+rng.randrange(24),rng.randrange(690,1210),rng.randrange(13,44),
             rng.randrange(78,190),rng.randrange(-45,46),rng.randrange(-32,33))
            for i in range(60)
        ]
        self.burst_particles=[
            ((i%28)*19+(670 if i>=28 else 0),rng.randrange(480,980),
             (i*.618+rng.uniform(-.05,.05))*math.tau,
             rng.randrange(85,290),rng.randrange(20 if i>=28 else 14,43),rng.randrange(-85,86))
            for i in range(56)
        ]

    def advance(self,app):
        now=pygame.time.get_ticks()
        lines=BEATS[self.index][2]
        if self.line_index+1<len(lines):
            self.line_index+=1
            self.line_started=now
        elif self.index==len(BEATS)-1:
            self.finale_frame=app.canvas.copy()
            self.finale_title=(self.title_stamp(app,'打呼',76 if app.preferences['language']=='en' else 105,CYAN),
                               self.title_stamp(app,'大戰',76 if app.preferences['language']=='en' else 105,CORAL),
                               self.title_stamp(app,'一 觸即發',95,GOLD))
            self.started=now
        else:
            self.index+=1
            self.line_index=0
            self.started=self.line_started=now
        app.buttons.clear()

    def draw(self,app):
        time=pygame.time.get_ticks()-self.started
        if self.guide is not None:
            self.guide.draw(app)
            return
        if self.finale_frame is not None:
            if time>=FINALE_DURATION_MS:
                from .opening_guide import OpeningGuide
                self.guide=OpeningGuide(app)
                self.guide.draw(app)
            else:self.draw_finale(app,time)
            return
        index=self.index
        title,dialogue_start,lines=BEATS[index]
        speaker,line=lines[self.line_index]
        stage=pygame.Rect(110,160,1060,480)
        app.draw_frame(stage,ROOM_COLOR)

        if title:
            title_image=app.assets.font(40,bold=True).render(app.tr(title),True,GOLD)
            title_image.set_alpha(round(255*min(1,time/360)))
            app.canvas.blit(title_image,title_image.get_rect(center=(640,218)))
        screen=app.canvas
        self.room.fill(ROOM_COLOR)
        try:
            app.canvas=self.room
            self.draw_room(app,index,time)
        finally:
            app.canvas=screen
        crop=self.camera_crop(index,time)
        screen.blit(pygame.transform.smoothscale(self.room.subsurface(crop),ROOM_VIEW.size),ROOM_VIEW)

        dialogue_time=time-dialogue_start if self.line_index==0 else pygame.time.get_ticks()-self.line_started
        if dialogue_time>=0:
            app.draw_frame((210,663,860,103))
            app.text(speaker,234,680,19,CYAN if speaker=='打呼者' else CORAL)
            reveal=max(0,min(1,(dialogue_time-TEXT_DELAY_MS)/TEXT_FADE_MS))
            subtitle=app.fitted_text(line,25,620,(232,240,251))
            if 0<reveal<1:
                scale=.84+.16*reveal+.18*math.sin(math.pi*reveal)
                subtitle=pygame.transform.rotozoom(subtitle,0,scale)
            subtitle.set_alpha(round(255*reveal))
            app.canvas.blit(subtitle,(234,713+round(10*(1-reveal)**2)))
            if dialogue_time>=TEXT_DELAY_MS+TEXT_FADE_MS:
                app.button('繼續',(916,695,130,47),lambda:self.advance(app),accent=True)
        app.button('略過開頭',(1060,30,170,44),app.finish_opening)
        app.draw_language_buttons(875,30)
        if index==0 and time<1050:
            app.translucent_rect(app.canvas.get_rect(),(0,0,0),round(255*(1-time/1050)))

    @staticmethod
    def title_stamp(app,text,size,color):
        text=app.tr(text)
        font=app.assets.font(size,bold=True)
        face=font.render(text,True,color)
        shadow=font.render(text,True,(57,27,78))
        stamp=pygame.Surface((face.get_width()+18,face.get_height()+20),pygame.SRCALPHA)
        for offset in range(12,0,-2):stamp.blit(shadow,(offset,offset))
        stamp.blit(face,(0,0))
        return stamp

    def draw_finale(self,app,time):
        hit=time-FINALE_IMPACT_MS
        impact=max(0,1-hit/260) if hit>=0 else 0
        collision=time-TITLE_COLLISION_MS
        spark=max(0,1-collision/170) if collision>=0 else 0
        shake=round(15*impact*math.sin(hit/17)+9*spark*math.sin(collision/12))
        if time<340:
            app.canvas.blit(self.finale_frame,(0,0))
            app.button('略過開頭',(1060,30,170,44),app.finish_opening)
        else:
            app.canvas.fill((8,10,23))
            if 0<=hit<260:
                app.canvas.blit(self.finale_frame.subsurface(ROOM_VIEW),ROOM_VIEW.move(shake,-shake//2))
                app.translucent_rect(app.canvas.get_rect(),(8,10,23),round(255-128*impact))

        if time>=340:
            approach=min(1,(time-340)/(TITLE_COLLISION_MS-340))
            gap=round(800*(1-approach)**2+17*spark)
            left,right=self.finale_title[:2]
            seam=640+shake
            app.canvas.blit(left,left.get_rect(midright=(seam-gap,340)))
            app.canvas.blit(right,right.get_rect(midleft=(seam+gap,340)))
            if spark:
                flash=pygame.Surface((120,210),pygame.SRCALPHA)
                pygame.draw.polygon(flash,(*GOLD,round(220*spark)),[(60,0),(68,84),(119,105),
                                    (68,126),(60,210),(52,126),(0,105),(52,84)])
                app.canvas.blit(flash,flash.get_rect(center=(seam,340)))
        if hit>=0:
            zoom=min(1,hit/240)
            scale=.1+.9*zoom+.27*math.sin(math.pi*zoom)
            stamp=pygame.transform.rotozoom(self.finale_title[2],0,scale)
            app.canvas.blit(stamp,stamp.get_rect(center=(640+shake,340+155*zoom)))
        if time>=FINALE_FADE_MS:
            fade=min(1,(time-FINALE_FADE_MS)/(FINALE_BLACK_MS-FINALE_FADE_MS))
            app.translucent_rect(app.canvas.get_rect(),(0,0,0),round(255*fade))

    @staticmethod
    def camera_crop(index,time):
        def ease(value):
            value=max(0,min(1,value))
            return value*value*(3-2*value)

        if index==0:
            zoom,x,y=2.05,SLAPPER_X,490
        elif index==1:
            pull=ease(time/1500)
            zoom,x,y=2.05-.5*pull,SLAPPER_X-130*pull,490-26*pull
        elif index==2:
            pull=ease(time/1250)
            closeup=ease((time-1750)/1000)
            zoom=1.55-.55*pull+.9*closeup
            x=820-180*pull-(640-SNORER_X)*closeup
            y=464-29*pull+35*closeup
        else:
            settle=ease(time/DUO_SETTLE_MS)
            zoom,x,y=1.9-.9*settle,SNORER_X+(640-SNORER_X)*settle,470-35*settle
        crop=pygame.Rect(0,0,round(ROOM_VIEW.width/zoom),round(ROOM_VIEW.height/zoom))
        crop.center=(round(x),round(y))
        return crop.clamp(pygame.Rect(0,0,1280,840))

    def draw_room(self,app,index,time):
        if index==3 and time>=DUO_SETTLE_MS:
            wave_time=time-DUO_SETTLE_MS
            self.draw_wave(app.canvas,wave_time,min(1,wave_time/1160))

        bob=round(10*math.sin(math.pi*min(1,time/500)))
        left_face=('sleep','sleep','mischief','snorer_idle')[index]
        right_face=('sleep','surprised','cards','opening_angry')[index]
        wake_bob=0
        bed_shake=0
        slapper_angle=0
        slapper_lift=0
        if index==1:
            wake_progress=max(0,min(1,(time-WAKE_MS)/420))
            wake_bob=round(34*math.sin(math.pi*wake_progress))
            bed_shake=round(13*(1-wake_progress)*math.sin((time-WAKE_MS)/25)) if time>=WAKE_MS else 0
            if time<WAKE_MS:
                right_face='sleep'
                slapper_angle=-6
            else:
                slapper_angle=10*wake_progress-26*math.sin(math.pi*wake_progress)
                slapper_lift=-13*math.sin(math.pi*wake_progress)
        if index>=2:
            self.draw_bed(app.canvas,SNORER_X,(39,93,100))
            transition=('sleep' if index==2 else 'glitch_0',time)
            snore_angle=3*math.sin(time/260)
            snore_offset=(0,3*math.sin(time/290))
            if index==2 and time>=BURST_MS:
                burst_time=time-BURST_MS
                left_face=f'glitch_{(burst_time//180)%4}'
                transition=('mischief',burst_time)
                intensity=max(.24,1-burst_time/2200)
                snore_angle=19*intensity*math.sin(burst_time/68)
                snore_offset=(8*intensity*math.cos(burst_time/75),-11*intensity*abs(math.sin(burst_time/93)))
            app.draw_player_avatar(0,left_face,center=(SNORER_X,526-(bob if index==2 else 0)),
                                   transition=transition,head_angle=snore_angle,head_offset=snore_offset)
        if index==0 and time>=SLAPPER_ENTRANCE_MS:
            entrance=min(1,(time-SLAPPER_ENTRANCE_MS)/440)
            lift=round(50*(1-entrance)**3)
            self.draw_bed(app.canvas,SLAPPER_X,(110,58,76))
            nod=math.sin((time-SLAPPER_ENTRANCE_MS)/300)
            app.draw_player_avatar(1,'idle',center=(SLAPPER_X,526+lift),
                                   head_angle=-7*nod,head_offset=(0,5*nod))
        elif index>0:
            self.draw_bed(app.canvas,SLAPPER_X+bed_shake,(110,58,76))
            transition=(('surprised' if index==2 else 'cards'),time)
            if index==1:
                transition=('sleep',time-WAKE_MS) if time>=WAKE_MS else ('idle',time)
            elif index==2:
                slapper_angle=8+2*math.sin(time/270)
            else:
                lean=min(1,time/400)
                slapper_angle=13*lean+3*math.sin(time/150)*lean
                slapper_lift=-5*lean
            app.draw_player_avatar(1,right_face,center=(SLAPPER_X+bed_shake,526-wake_bob-(bob if index==3 else 0)),
                                   transition=transition,head_angle=slapper_angle,head_offset=(0,slapper_lift))
        if index==1 and 0<=time-WAKE_MS<440:
            for dx,dy in ((-34,-13),(0,-23),(34,-13)):
                pygame.draw.line(app.canvas,GOLD,(SLAPPER_X+dx,400+dy-wake_bob),
                                 (SLAPPER_X+dx*1.3,390+dy-wake_bob),3)
        if index==1:
            for start_ms,duration,size,height,drift,tilt in self.snore_particles:
                flight=(time-start_ms)/duration
                if 0<=flight<=1:
                    glyph=app.assets.font(size,bold=True).render('z',True,CYAN)
                    glyph=pygame.transform.rotate(glyph,tilt*flight)
                    glyph.set_alpha(round(245*min(1,flight*9,(1-flight)*5)))
                    x=120+(SLAPPER_X-120+drift)*flight
                    y=452-4*height*flight*(1-flight)+10*flight
                    app.canvas.blit(glyph,glyph.get_rect(center=(round(x),round(y))))
            impact=time-WAKE_MS
            if 0<=impact<820:
                progress=impact/820
                radius=round(30+135*progress)
                ring=pygame.Surface((2*radius+4,2*radius+4),pygame.SRCALPHA)
                pygame.draw.circle(ring,(*CORAL,round(220*(1-progress))),ring.get_rect().center,radius,3)
                app.canvas.blit(ring,ring.get_rect(center=(SLAPPER_X-64,406)))
                word=self.title_stamp(app,'轟！',44,GOLD)
                word=pygame.transform.rotozoom(word,12,.7+.5*min(1,impact/130))
                word.set_alpha(round(255*min(1,(820-impact)/260)))
                app.canvas.blit(word,word.get_rect(center=(SLAPPER_X-120,356-round(27*progress))))
        if index==2 and time>=BURST_MS:
            self.draw_snore_burst(app,time-BURST_MS)

        if index==3:
            for x,caption,ink in ((330,'打呼',CYAN),(950,'巴掌',CORAL)):
                picture=app.assets.font(27,bold=True).render(app.tr(caption),True,ink)
                app.canvas.blit(picture,picture.get_rect(center=(x,595)))

    def draw_snore_burst(self,app,time):
        for start_ms,duration,angle,distance,size,spin in self.burst_particles:
            flight=(time-start_ms)/duration
            if 0<=flight<=1:
                radius=30+distance*(1-(1-flight)**2)
                x=SNORER_X+math.cos(angle)*radius
                y=472+math.sin(angle)*radius*.68+35*flight**2
                glyph=app.assets.font(size,bold=True).render('z',True,CYAN)
                glyph=pygame.transform.rotate(glyph,spin*flight)
                glyph.set_alpha(round(245*min(1,flight*10,(1-flight)*4)))
                app.canvas.blit(glyph,glyph.get_rect(center=(round(x),round(y))))

    @staticmethod
    def draw_bed(canvas,x,color):
        pygame.draw.rect(canvas,(9,13,27),(x-130,545,260,30),border_radius=12)
        pygame.draw.rect(canvas,(37,48,72),(x-123,514,246,51),border_radius=14)
        pygame.draw.rect(canvas,color,(x-118,511,236,41),border_radius=13)
        pygame.draw.line(canvas,(119,141,168),(x-101,549),(x+101,549),2)

    @staticmethod
    def draw_wave(canvas,elapsed,progress):
        phase=elapsed/390
        span=round(390+570*progress)
        points=[]
        for delta in range(0,span+1,4):
            x=160+delta
            envelope=min(1,delta/155,(span-delta)/120)
            slow=math.sin(delta/62-phase)
            surge=math.sin(delta/113+phase*.46)
            ripple=math.sin(delta/21-phase*1.65)
            flutter=math.sin(delta/11+phase*2.4)
            height=slow*(32+16*surge)+15*ripple+6*flutter
            y=335-round(height*envelope)
            points.append((x,y))
        pygame.draw.line(canvas,(44,61,84),(160,335),(1120,335))
        pygame.draw.lines(canvas,CYAN,False,points,3)
