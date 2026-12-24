"""可略過與重播的開場演出。"""
import math

import pygame


BEATS=(
    (0,'夜深了。','打呼者','今晚……一定要睡個好覺。'),
    (3900,'呼聲穿過了房間。','打巴掌者','這麼大聲，我今晚還要不要睡啊！'),
    (7900,'兩個室友的睡前對決','打呼者','我的呼聲能得分。你敢追，就挑個高點打巴掌吧！'),
    (12100,'天亮時，比分見分曉。','打巴掌者','那就看天亮時，誰的分數比較高！'),
)
DURATION_MS=16600
CYAN=(89,216,211)
CORAL=(255,146,124)
GOLD=(255,232,154)


class Opening:
    def __init__(self,return_scene,mark_seen):
        self.started=pygame.time.get_ticks()
        self.return_scene=return_scene
        self.mark_seen=mark_seen

    def draw(self,app):
        elapsed=pygame.time.get_ticks()-self.started
        if elapsed>=DURATION_MS:
            app.finish_opening()
            return

        index=max(i for i,beat in enumerate(BEATS) if elapsed>=beat[0])
        start,title,speaker,line=BEATS[index]
        time=elapsed-start
        progress=min(1,time/1800)
        if index==3:
            app.translucent_rect(app.canvas.get_rect(),(209,120,77),round(90*progress))
        stage=pygame.Rect(110,160,1060,480)
        app.draw_frame(stage,(16,25,45))

        color=CORAL if index in (1,3) else CYAN
        title_image=app.assets.font(40,bold=True).render(title,True,GOLD)
        title_image.set_alpha(round(255*min(1,time/360)))
        app.canvas.blit(title_image,title_image.get_rect(center=(640,218)))
        self.draw_wave(app.canvas,elapsed,index,progress)

        bob=round(10*math.sin(math.pi*min(1,time/500)))
        left_face=('sleep','snorer_idle','mischief','score')[index]
        right_face=('sleep','surprised','cards','mischief')[index]
        self.draw_bed(app.canvas,330,(39,93,100))
        self.draw_bed(app.canvas,950,(110,58,76))
        app.draw_player_avatar(0,left_face,center=(330,526-(bob if index in (0,2) else 0)))
        app.draw_player_avatar(1,right_face,center=(950,526-(bob if index in (1,3) else 0)))
        if index==0:
            for i in range(3):
                rise=((time/1050)+i/3)%1
                glyph=app.assets.font(19+round(9*rise),bold=True).render('z',True,CYAN)
                glyph.set_alpha(round(210*math.sin(math.pi*rise)))
                app.canvas.blit(glyph,(400+round(46*rise),493-round(86*rise)))

        if index==3:
            for x,caption,ink in ((330,'打呼',CYAN),(950,'巴掌',CORAL)):
                picture=app.assets.font(27,bold=True).render(caption,True,ink)
                app.canvas.blit(picture,picture.get_rect(center=(x,595)))

        app.draw_frame((210,663,860,103))
        app.text(speaker,234,680,19,color)
        subtitle=app.assets.font(25,bold=True).render(line,True,(232,240,251))
        subtitle.set_alpha(round(255*max(0,min(1,(time-200)/410))))
        app.canvas.blit(subtitle,(234,713+round(7*(1-min(1,time/500)))))
        app.button('略過開頭',(1060,30,170,44),app.finish_opening)

    @staticmethod
    def draw_bed(canvas,x,color):
        pygame.draw.rect(canvas,(9,13,27),(x-130,545,260,30),border_radius=12)
        pygame.draw.rect(canvas,(37,48,72),(x-123,514,246,51),border_radius=14)
        pygame.draw.rect(canvas,color,(x-118,511,236,41),border_radius=13)
        pygame.draw.line(canvas,(119,141,168),(x-101,549),(x+101,549),2)

    @staticmethod
    def draw_wave(canvas,elapsed,index,progress):
        amp=(13,66,83,34)[index]
        offset=elapsed/500
        span=min(960,round(390+570*progress))
        points=[]
        for delta in range(0,span+1,4):
            x=160+delta
            envelope=min(1,delta/155,(span-delta)/120)
            y=335-round(math.sin(delta/63-offset)*amp*envelope)
            points.append((x,y))
        pygame.draw.line(canvas,(44,61,84),(160,335),(1120,335))
        pygame.draw.lines(canvas,CORAL if index==1 else CYAN,False,points,3)
        if index>=2:
            marker=points[len(points)*2//3]
            pygame.draw.circle(canvas,GOLD,marker,7)
        if index==3:
            pygame.draw.line(canvas,CORAL,(1120,257),(1120,404),2)
            pygame.draw.circle(canvas,GOLD,(1120,335),8)
