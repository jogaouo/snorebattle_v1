"""遊戲結束後的結算動畫（純 pygame）。配合新美術風格：切角色塊、亮描邊、右下偏移的實心厚度。

第一個畫面 SunriseScene：接續對戰終局的黎明背景，兩座山推上來，太陽從兩山之間升起，天色轉亮。
用法：scene=SunriseScene(); 每幀 scene.draw(canvas, 開始後經過的毫秒)
升起後畫面停住，雲與光芒持續微動，可接後續的結算畫面。
"""
import math
import random
import pygame

W,H=1280,840


def clamp(v): return max(0.0,min(1.0,v))
def smooth(t):
    t=clamp(t); return t*t*(3-2*t)
def mix(a,b,k): return tuple(int(x+(y-x)*k) for x,y in zip(a,b))
def back_out(t):
    t=clamp(t)-1; return 1+t*t*(2.1*t+1.1)


def layer(size,paint,scale=2):
    """放大畫再縮小，斜線邊緣較平滑。paint(surface, 座標轉換, 線寬轉換)。"""
    big=pygame.Surface((size[0]*scale,size[1]*scale),pygame.SRCALPHA)
    paint(big,lambda pts:[(x*scale,y*scale) for x,y in pts],lambda w:max(1,round(w*scale)))
    return pygame.transform.smoothscale(big,size)


class SunriseScene:
    push_end=900         # 毫秒：山推上來的時間
    rise_start=700       # 毫秒：太陽開始移動
    rise_end=4700        # 毫秒：太陽停在兩山之間上方
    SUN_X,SUN_FROM,SUN_TO,SUN_R=640,790,300,92
    GOLD=(247,204,113); PALE=(255,232,154)
    # 進度 → (上, 58% 處, 下)；起點就是對戰終局的黎明漸層
    SKY=[(0.0,(59,49,84),(200,109,59),(110,59,40)),
         (.5,(74,78,138),(240,142,96),(214,120,84)),
         (1.0,(62,128,176),(255,200,138),(255,226,164))]
    LEFT=dict(peak=(318,232),outer=[(258,330),(214,356),(120,520),(66,560),(-60,760)],
              inner=[(366,318),(408,344),(486,486),(540,524),(690,760)],
              spine=[(338,330),(306,410),(352,510),(318,600),(360,760)],sun=1)
    RIGHT=dict(peak=(972,176),outer=[(1034,284),(1080,312),(1166,470),(1222,506),(1360,760)],
               inner=[(920,276),(876,304),(790,462),(732,508),(580,760)],
               spine=[(950,284),(986,372),(936,480),(974,590),(926,760)],sun=-1)

    def __init__(self):
        self.sky_small=pygame.Surface((1,H//4))
        self.sun=self._make_sun()
        self.ray_layer=pygame.Surface((W,H),pygame.SRCALPHA)
        night=dict(shade=(22,35,58),light=(36,56,88),snow_shade=(88,104,142),snow=(128,146,184),
                   ink=(84,170,173),rim=(132,216,210),depth=(52,32,88))
        day=dict(shade=(58,66,118),light=(214,112,104),snow_shade=(166,184,226),snow=(255,244,222),
                 ink=(125,232,216),rim=(255,232,154),depth=(80,48,128))
        self.mountains=[layer((W,H),lambda s,up,w,c=c:self._paint_mountains(s,up,w,c)) for c in (night,day)]
        self.ground=[layer((W,H),lambda s,up,w,c=c:self._paint_ground(s,up,w,*c)) for c in (
            ((18,32,53),(84,170,173),(13,22,38)),((32,84,96),(151,240,205),(20,56,72)))]
        # (雲, x, y, 每秒位移)
        self.clouds=[(self._make_cloud(1.0),40,120,7),(self._make_cloud(.7),1040,96,-6),
                     (self._make_cloud(.55),690,130,5)]

    # ---- 預先畫好的圖層 ----
    def _make_sun(self):
        r=self.SUN_R; size=r*2+40; c=size/2
        def paint(s,up,w):
            at=lambda dx,dy:up([(c+dx,c+dy)])[0]
            pygame.draw.circle(s,(109,46,100),at(9,11),w(r))
            pygame.draw.circle(s,(226,116,84),at(5,6),w(r))
            pygame.draw.circle(s,self.GOLD,at(0,0),w(r))
            pygame.draw.circle(s,(255,222,136),at(-5,-6),w(r-16))
            pygame.draw.circle(s,(255,248,214),at(0,0),w(r),w(3))
        return layer((size,size),paint)

    def draw_burst(self,canvas,sun,shine,sec):
        """扁平的放射光芒：粗細交錯、延伸到畫面外的色塊，緩慢轉動。"""
        rays=self.ray_layer; rays.fill((0,0,0,0))
        for i in range(18):
            a=i/18*math.tau-sec*.09; half=.075 if i%2==0 else .035
            l=1300*smooth(shine)
            pygame.draw.polygon(rays,(*self.PALE,62),[sun]+[(sun[0]+math.cos(a+d)*l,sun[1]+math.sin(a+d)*l) for d in (-half,half)])
        # 切角光暈，兩圈，帶一點呼吸感
        for radius,alpha in ((186,105),(138,165)):
            radius*=.5+.5*shine+.02*math.sin(sec*2.4)
            pygame.draw.polygon(rays,(255,226,150,alpha),[(sun[0]+math.cos((k+.5)/8*math.tau)*radius,sun[1]+math.sin((k+.5)/8*math.tau)*radius) for k in range(8)])
        rays.set_alpha(int(255*shine)); canvas.blit(rays,(0,0))

    def _paint_mountains(self,s,up,w,c):
        for m in (self.LEFT,self.RIGHT):
            peak,spine,d=m['peak'],m['spine'],m['sun']
            outline=m['outer'][::-1]+[peak]+m['inner']
            pygame.draw.polygon(s,c['depth'],up([(x+10,y+12) for x,y in outline]))
            pygame.draw.polygon(s,c['shade'],up(outline))
            pygame.draw.polygon(s,c['light'],up([peak]+m['inner']+spine[::-1]))
            # 山面的切角色塊
            mid=mix(c['shade'],c['light'],.45)
            for (x,y),side,l in ((spine[1],-d,74),(spine[2],d,92),(spine[3],-d,104)):
                pygame.draw.polygon(s,mid,up([(x,y),(x+side*l*.72,y+l*1.15),(x+side*l*.5,y+l*1.5),(x+side*l*.1,y+l*.8)]))
            # 雪頂：鋸齒下緣，明暗兩面
            i,o=m['inner'],m['outer']
            left=[peak,o[0],o[1],(o[1][0]+d*42,o[1][1]-14),(spine[0][0]-d*22,spine[0][1]+58),spine[0]]
            right=[peak,i[0],i[1],(i[1][0]-d*28,i[1][1]+34),(spine[0][0]+d*30,spine[0][1]+4),(spine[0][0]+d*10,spine[0][1]+44),spine[0]]
            pygame.draw.polygon(s,c['snow_shade'],up(left)); pygame.draw.polygon(s,c['snow'],up(right))
            pygame.draw.lines(s,c['ink'],False,up(m['outer'][::-1]+[peak]),w(3))
            pygame.draw.lines(s,c['rim'],False,up([peak]+m['inner']),w(3))

    @staticmethod
    def _paint_ground(s,up,w,fill,ink,front):
        back=[(-10,700),(120,672),(250,672),(360,706),(520,706),(600,682),(760,682),(850,712),(1010,712),(1120,676),(1290,676)]
        near=[(-10,764),(180,764),(260,784),(980,784),(1070,758),(1290,758)]
        for line,color in ((back,fill),(near,front)):
            pygame.draw.polygon(s,color,up(line+[(W+10,H),(-10,H)]))
            pygame.draw.lines(s,ink if line is back else mix(ink,front,.45),False,up(line),w(2))

    @staticmethod
    def _make_cloud(k):
        """切角雲，配色與對戰畫面的雲相同。"""
        pts=[(12,86),(0,74),(0,58),(14,44),(44,44),(56,20),(76,6),(116,6),(136,24),(146,38),(164,28),(196,28),(214,46),(236,50),(248,62),(248,76),(236,86)]
        def paint(s,up,w):
            at=lambda p,dx=0,dy=0:up([((x+4+dx)*k,(y+4+dy)*k) for x,y in p])
            pygame.draw.polygon(s,(104,114,130),at(pts,6,7))
            pygame.draw.polygon(s,(219,225,236),at(pts))
            pygame.draw.polygon(s,(197,205,220),at([(0,70),(60,70),(74,62),(150,62),(164,72),(248,72),(248,76),(236,86),(12,86),(0,74)]))
            pygame.draw.polygon(s,(233,237,245),at([(60,30),(78,12),(112,12),(124,24),(84,28),(70,42)]))
            pygame.draw.polygon(s,(156,166,181),at(pts),w(2))
        return layer((int(264*k),int(106*k)),paint)

    # ---- 每幀 ----
    def sky_colors(self,p):
        for a,b in zip(self.SKY,self.SKY[1:]):
            if p<=b[0]:
                k=(p-a[0])/(b[0]-a[0]); return [mix(x,y,k) for x,y in zip(a[1:],b[1:])]
        return self.SKY[-1][1:]

    @staticmethod
    def blit(target,sprite,center,alpha=1):
        if alpha<=.004: return
        sprite.set_alpha(int(255*clamp(alpha))); target.blit(sprite,sprite.get_rect(center=(round(center[0]),round(center[1]))))

    @staticmethod
    def crossfade(canvas,pair,k,y):
        if k<1: canvas.blit(pair[0],(0,y))
        if k>0: pair[1].set_alpha(int(255*clamp(k))); canvas.blit(pair[1],(0,y))

    def progress(self,ms):
        t=clamp((ms-self.rise_start)/(self.rise_end-self.rise_start))
        return .45*smooth(t)+.55*(1-(1-t)**1.7)

    def draw(self,canvas,ms,leave=0.0):
        """leave 0→1：銜接上機考時，山與雲退場、太陽移到窗戶左半邊並放大，最後只剩太陽。"""
        p=self.progress(ms); sec=ms/1000
        top,mid,low=self.sky_colors(p); n=self.sky_small.get_height()
        for y in range(n):
            k=y/n
            self.sky_small.set_at((0,y),mix(top,mid,k/.58) if k<.58 else mix(mid,low,(k-.58)/.42))
        pygame.transform.scale(self.sky_small,(W,H),canvas)
        push=ms/self.push_end; rise=round(620*(1-back_out(push))) if push<1 else 0
        # 山還在推上來時太陽跟著一起移動，才不會提早露出來
        sun=(self.SUN_X,max(0,rise)+self.SUN_FROM+(self.SUN_TO-self.SUN_FROM)*p+(math.sin((ms-self.rise_end)/900)*3 if ms>self.rise_end else 0))
        sun=(sun[0]+(320-sun[0])*leave,sun[1]+(310-sun[1])*leave)
        shine=smooth((p-.25)/.45)
        if shine>0: self.draw_burst(canvas,sun,shine,sec)
        for cloud,x,y,speed in self.clouds:
            self.blit(canvas,cloud,(x+cloud.get_width()/2+speed*sec,y),smooth((p-.1)/.5)*(1-leave*1.6))
        self.blit(canvas,self.sun if leave<=0 else pygame.transform.rotozoom(self.sun,0,1+.6*leave),sun)
        light=smooth((p-.15)/.65)
        if leave>=1: return
        self.crossfade(canvas,self.mountains,light,rise+round(700*leave))
        self.crossfade(canvas,self.ground,light,round(190*(1-smooth(push*1.4)))+round(200*leave))


def cut_rect(x,y,w,h,cut=11):
    return [(x+cut,y),(x+w-cut,y),(x+w,y+cut),(x+w,y+h-cut),(x+w-cut,y+h),(x+cut,y+h),(x,y+h-cut),(x,y+cut)]


class ExamScene:
    """第二個畫面：打巴掌者考期末上機考。

    slapper_won=False（打呼者贏）→ 整晚沒睡好，睏到點頭，0/30。
    slapper_won=True（打巴掌者贏）→ 元氣滿滿，30/30，All Accept。
    slapper_won=None（平手）→ 累累的，30 個測資每次隨機通過 15 個，15/30。
    font(size) 回傳粗體字型；sunrise 是第一個畫面、sunrise_ms 是它播到的時間；畫面縮進教室窗戶時山會退場，窗外只剩太陽。
    """
    ZOOM_END=1100         # 日出畫面縮進窗戶
    TICK_START,TICK_END=1900,4400   # 30 個測資逐一判定
    STAMP=4750            # 大字結果
    TOTAL=8000
    WINDOW=pygame.Rect(100,60,372,244)
    PANEL=pygame.Rect(596,84,610,600)
    DESK_Y=640
    HERO=(212,640)
    INK=(84,170,173); SHADOW=(80,48,128)
    GREEN=(39,194,170); RED=(224,92,104)

    def __init__(self,slapper_won,font,sunrise,sunrise_ms):
        self.won=slapper_won is True; self.tie=slapper_won is None; self.font=font
        # 通過的測資編號；平手時每次建立都重新抽
        self.passed=set(random.sample(range(30),15)) if self.tie else set(range(30)) if self.won else set()
        self.sunrise,self.sunrise_ms=sunrise,sunrise_ms
        self.backdrop=pygame.Surface((W,H))
        sunrise.draw(self.backdrop,sunrise_ms+self.ZOOM_END,1.0)
        self.pane=pygame.transform.smoothscale(self.backdrop,self.WINDOW.size)
        self.room=self._make_room(); self.desk=self._make_desk()
        self.hero=self._make_hero(); self.panel=self._make_panel()
        self.faces=[self._make_bubble(t) for t in (('＼(≧▽≦)／','ヽ(≧▽≦)ノ') if self.won else ('(－_－;)','(´-_-`)') if self.tie else ('(´－ω－`)','(´＝ω＝`)'))]
        self.zed=[self._outlined('Z',s,(107,33,168),(168,85,247)) for s in (30,40,52)]
        self.stamp=self._make_stamp('All Accept' if self.won else 'Partial Accept' if self.tie else 'Wrong Answer')
        rng=random.Random(6)
        self.confetti=[(rng.uniform(0,W),rng.uniform(-420,-10),rng.uniform(190,330),rng.uniform(0,6.3),
                        rng.choice(((247,204,113),(89,216,211),(255,146,124),(220,159,255),(155,248,218)))) for _ in range(90)]

    # ---- 預先畫好的圖層 ----
    def _make_room(self):
        # 元氣版牆面較暖亮，愛睏版較暗沉
        wall,line=((44,66,102),(56,82,122)) if self.won else ((35,51,82),(45,64,99)) if self.tie else ((27,37,62),(35,48,78))
        def paint(s,up,w):
            s.fill(wall)
            for x in range(-840,W,160): pygame.draw.polygon(s,mix(wall,line,.5),up([(x,H),(x+70,H),(x+910,0),(x+840,0)]))
            pygame.draw.polygon(s,(18,32,53),up([(0,762),(W,762),(W,H),(0,H)]))
            pygame.draw.lines(s,self.INK,False,up([(0,762),(W,762)]),w(2))
        room=layer((W,H),paint)
        return room.convert(24)

    def _paint_window_frame(self,canvas):
        r=self.WINDOW
        for d,color,width in ((7,self.SHADOW,8),(0,(22,35,58),14),(0,(132,216,210),3)):
            box=r.inflate(14,14) if width==3 else r.inflate(8,8)
            pygame.draw.polygon(canvas,color,cut_rect(box.x+d,box.y+d,box.w,box.h),width)
        # 左右兩扇的窗戶，只有中間一根窗框，太陽落在左邊那扇、不會被擋住
        pygame.draw.line(canvas,(22,35,58),(r.centerx,r.top),(r.centerx,r.bottom),10)
        pygame.draw.line(canvas,self.INK,(r.centerx,r.top),(r.centerx,r.bottom),2)

    def _make_desk(self):
        def paint(s,up,w):
            # 桌面與桌腳
            for x in (70,470):
                pygame.draw.polygon(s,(52,32,88),up([(x+6,42),(x+46,42),(x+46,140),(x+6,140)]))
                pygame.draw.polygon(s,(22,35,58),up([(x,40),(x+40,40),(x+40,136),(x,136)])); pygame.draw.polygon(s,self.INK,up([(x,40),(x+40,40),(x+40,136),(x,136)]),w(2))
            pygame.draw.polygon(s,self.SHADOW,up(cut_rect(26,16,528,42)))
            pygame.draw.polygon(s,(36,58,92),up(cut_rect(20,8,528,42)))
            pygame.draw.polygon(s,(132,216,210),up(cut_rect(20,8,528,42)),w(2))
        return layer((600,150),paint)

    def _paint_laptop(self,canvas,sec):
        """螢幕背面朝向觀眾的筆電，蓋上有打巴掌者的三角標誌。"""
        x,y=452,self.DESK_Y+6
        lid=[(x-64,y-84),(x+64,y-84),(x+72,y-76),(x+78,y),(x-78,y),(x-72,y-76)]
        pygame.draw.polygon(canvas,(42,32,65),[(a+6,b+5) for a,b in lid])
        pygame.draw.polygon(canvas,(53,66,96),lid); pygame.draw.polygon(canvas,(139,154,174),lid,2)
        logo=[(x,y-58),(x+16,y-30),(x-16,y-30)]
        pygame.draw.polygon(canvas,(252,144,85),logo); pygame.draw.polygon(canvas,(255,185,158),logo,2)

    def _make_hero(self):
        w0,h0=262,212
        def paint(s,up,w):
            tri=[(20+w0/2,14),(20+w0,14+h0),(20,14+h0)]
            for dx,dy,c in ((16,18,(8,9,17)),(8,10,(144,72,85)),(0,0,(252,144,85))):
                pygame.draw.polygon(s,c,up([(x+dx,y+dy) for x,y in tri]))
            pygame.draw.polygon(s,(255,185,158),up(tri),w(4))
        return layer((w0+44,h0+34),paint)

    def _outlined(self,text,size,color,edge):
        f=self.font(size); body=f.render(text,True,color); rim=f.render(text,True,edge)
        out=pygame.Surface((body.get_width()+6,body.get_height()+6),pygame.SRCALPHA)
        for dx,dy in ((-2,0),(2,0),(0,-2),(0,2),(-2,-2),(2,2),(-2,2),(2,-2)): out.blit(rim,(3+dx,3+dy))
        out.blit(body,(3,3)); return out

    def _make_bubble(self,text,size=46,extra=0):
        """extra：右側多留的寬度（貼考卷用）。"""
        label=self.font(size).render(text,True,(52,38,60)); w0=label.get_width()+56+extra; h0=round(size*1.9)
        def paint(s,up,w):
            m=w0/2; pts=cut_rect(4,4,w0,h0,16); tail=[(m-16,h0+2),(m+16,h0+2),(m+4,h0+26)]
            for d,c in ((6,(164,125,106)),(0,(255,226,195))):
                pygame.draw.polygon(s,c,up([(x+d,y+d) for x,y in tail])); pygame.draw.polygon(s,c,up([(x+d,y+d) for x,y in pts]))
            pygame.draw.polygon(s,(255,243,222),up(pts),w(3)); pygame.draw.polygon(s,(255,226,195),up(tail))
        out=layer((w0+16,h0+38),paint); out.blit(label,label.get_rect(center=(4+(w0-extra)/2,4+h0/2))); return out

    def _make_panel(self):
        r=self.PANEL
        def paint(s,up,w):
            box=cut_rect(2,2,r.w,r.h,16)
            pygame.draw.polygon(s,self.SHADOW,up([(x+9,y+10) for x,y in box]))
            pygame.draw.polygon(s,(22,35,58),up(box))
            pygame.draw.polygon(s,(39,194,170),up([(18,2),(r.w-14,2),(r.w+2,18),(r.w+2,86),(2,86),(2,18)]))
            pygame.draw.polygon(s,(132,216,210),up(box),w(3))
        out=layer((r.w+16,r.h+16),paint)
        title=self.font(42).render('期末上機考',True,(9,38,44)); out.blit(title,title.get_rect(midleft=(30,44)))
        name=self.font(24).render('考生：打巴掌者',True,(9,38,44)); out.blit(name,name.get_rect(midright=(r.w-24,46)))
        return out

    def _make_stamp(self,text):
        color,edge,depth=((255,232,154),(255,250,226),(109,46,179)) if self.won else ((247,204,113),(255,240,196),(120,66,60)) if self.tie else ((255,146,140),(255,214,206),(92,30,72))
        f=self.font(74); w0,h0=f.size(text); out=pygame.Surface((w0+30,h0+30),pygame.SRCALPHA)
        for d in range(7,0,-1): out.blit(f.render(text,True,depth),(10+d,10+d))
        rim=f.render(text,True,edge)
        for dx,dy in ((-2,0),(2,0),(0,-2),(0,2)): out.blit(rim,(10+dx,10+dy))
        out.blit(f.render(text,True,color),(10,10)); return out

    # ---- 每幀 ----
    def judged(self,ms):
        return int(30*clamp((ms-self.TICK_START)/(self.TICK_END-self.TICK_START))+1e-6)

    def draw_hero(self,canvas,ms):
        sec=ms/1000; x,y=self.HERO
        enter=back_out((ms-700)/500)
        if ms<700: return
        if self.won:
            # 元氣：輕快彈跳，落地時微微壓扁；全過之後跳得更高
            jump=abs(math.sin(sec*5)); height=(16 if ms<self.STAMP else 40)*jump
            squash=1+.07*(1-jump)*(1 if jump<.35 else 0)
            hero=pygame.transform.smoothscale(self.hero,(int(self.hero.get_width()*squash),int(self.hero.get_height()/squash)))
            if ms>=self.STAMP: hero=pygame.transform.rotozoom(hero,5*math.sin(sec*5),1)
            tilt=0; sink=0; face=self.faces[int(ms//520)%2]
        else:
            # 愛睏：慢慢往前倒，突然驚醒彈回，再繼續點頭；成績出來後直接趴下睡著
            cycle=(sec*.55)%1; nod=smooth(cycle/.8)*(1-smooth((cycle-.84)/.1))
            if self.tie: nod*=.35   # 平手：只是累，不會睡著
            elif ms>self.STAMP: nod=max(nod,smooth((ms-self.STAMP)/900)*1.25)
            tilt=-13*nod; sink=20*nod; height=0
            hero=pygame.transform.rotozoom(self.hero,tilt,1); face=self.faces[int(ms//1200)%2 if self.tie else 0 if nod>.35 else 1]
        base=y+30+230*(1-enter)+sink-height
        rect=hero.get_rect(midbottom=(x+tilt*-1.6,base))
        # 桌面以下不畫，進場時像是從桌子後面冒出來
        canvas.set_clip((0,0,W,self.DESK_Y+20)); canvas.blit(hero,rect); canvas.set_clip(None)
        pop=back_out((ms-1200)/320)
        if ms>1200:
            top=rect.top+(12 if self.won else 14)
            bubble=pygame.transform.rotozoom(face,tilt*.35,max(.05,pop))
            canvas.blit(bubble,bubble.get_rect(midbottom=(rect.centerx-tilt*1.2,top+math.sin(sec*(5 if self.won else 1.6))*3)))
        if not self.won and not self.tie and ms>1500:
            for i in range(3):
                k=((sec-1.5)/2.7+i/3)%1
                if sec-1.5<i*.9: continue
                z=self.zed[min(2,int(k*3))]
                z.set_alpha(int(255*smooth(k/.15)*(1-smooth((k-.7)/.3))))
                canvas.blit(z,z.get_rect(center=(rect.right+6+34*math.sin(k*5+i)+k*46,rect.top+36-k*190)))

    def draw_panel(self,canvas,ms):
        slide=back_out((ms-900)/550)
        if ms<900: return
        r=self.PANEL; ox=round(r.x+720*(1-slide)); oy=r.y
        canvas.blit(self.panel,(ox-2,oy-2))
        done=self.judged(ms)
        # 30 個測資格：依序判定，剛判定的格子會彈一下
        for i in range(30):
            cx=ox+35+(i%10)*54+27; cy=oy+140+(i//10)*62
            born=self.TICK_START+(i+1)*(self.TICK_END-self.TICK_START)/30
            pop=1+.28*(1-clamp((ms-born)/180)) if i<done else 1
            w,h=44*pop,48*pop; box=cut_rect(cx-w/2,cy-h/2,w,h,7)
            ok=i in self.passed
            if i<done:
                pygame.draw.polygon(canvas,(109,46,179) if ok else (92,30,72),[(a+4,b+4) for a,b in box])
                pygame.draw.polygon(canvas,self.GREEN if ok else self.RED,box); pygame.draw.polygon(canvas,(155,248,218) if ok else (255,176,176),box,2)
                if ok: pygame.draw.lines(canvas,(240,255,250),False,[(cx-10,cy),(cx-3,cy+8),(cx+11,cy-9)],5)
                else:
                    for s in (-1,1): pygame.draw.line(canvas,(255,238,234),(cx-9*s,cy-9),(cx+9*s,cy+9),5)
            else:
                pygame.draw.polygon(canvas,(18,28,47),box); pygame.draw.polygon(canvas,(53,70,98),box,2)
        # 分數
        score=sum(i<done for i in self.passed)
        color=(255,240,169) if self.won or self.tie else (255,146,140) if done else (231,238,249)
        left=self.font(120).render(str(score),True,color); right=self.font(64).render('/ 30',True,(151,169,194))
        if ms>=self.STAMP: left=pygame.transform.rotozoom(left,0,1+.25*(1-smooth((ms-self.STAMP)/300)))
        mid=ox+r.w/2; base=oy+390
        canvas.blit(left,left.get_rect(midright=(mid+4,base))); canvas.blit(right,right.get_rect(midleft=(mid+26,base+16)))
        if ms>=self.STAMP:
            k=clamp((ms-self.STAMP)/220); stamp=pygame.transform.rotozoom(self.stamp,4 if self.won else -4,2.2-1.2*smooth(k))
            stamp.set_alpha(int(255*smooth(k*1.4))); canvas.blit(stamp,stamp.get_rect(center=(mid,oy+520)))
        elif ms>1500:
            t=self.font(28).render('評分中'+'・'*(1+int(ms//300)%3),True,(151,169,194)); canvas.blit(t,t.get_rect(midleft=(mid-70,oy+520)))

    def draw(self,canvas,ms):
        canvas.blit(self.room,(0,0))
        k=smooth(ms/self.ZOOM_END); w=self.WINDOW
        if k<1:
            rect=pygame.Rect(round(w.x*k),round(w.y*k),round(W+(w.w-W)*k),round(H+(w.h-H)*k))
            self.sunrise.draw(self.backdrop,self.sunrise_ms+ms,smooth(ms/self.ZOOM_END*1.15))
            canvas.blit(pygame.transform.smoothscale(self.backdrop,rect.size),rect)
            pygame.draw.rect(canvas,(132,216,210),rect,3)
        else: canvas.blit(self.pane,w)
        if k>=1: self._paint_window_frame(canvas)
        self.draw_hero(canvas,ms)
        rise=round(260*(1-back_out((ms-550)/500))) if ms<1050 else 0
        if ms>550:
            canvas.blit(self.desk,(6,self.DESK_Y+rise-10))
            if rise<=0 : self._paint_laptop(canvas,ms/1000)
        self.draw_panel(canvas,ms)
        if self.won and ms>self.STAMP:
            t=(ms-self.STAMP)/1000
            for x,y,v,ph,color in self.confetti:
                py=y+v*t
                if not -20<py<H: continue
                px=x+26*math.sin(t*2.4+ph); a=t*5+ph; c,s=math.cos(a)*8,math.sin(a)*8
                pygame.draw.polygon(canvas,color,[(px-c,py-s*.5),(px+s*.4,py-5),(px+c,py+s*.5),(px-s*.4,py+5)])


class ResultScene(ExamScene):
    """第三個畫面：勝負結果。左邊打巴掌者、右邊打呼者（與對戰畫面同側），中間偏下是比分；0 分考卷貼在打巴掌者的顏文字框上。

    打呼者贏：打呼者得意、打巴掌者疲憊，0 分考卷貼在他的顏文字框上。
    打巴掌者贏：打巴掌者得意地舉著 100 分考卷，打呼者的臉被打腫。
    平手（slapper_won=None）：兩個人都累癱，50 分考卷貼在打巴掌者的顏文字框上。
    scores=(打呼者, 打巴掌者)；previous/previous_ms 是上機考畫面與它播到的時間，用來做斜向轉場。
    """
    WIPE=650
    TALK=1150                     # 打巴掌者的顏文字框出現
    PAPER_IN,STICK=1500,2200      # 考卷飛進來、貼上顏文字框
    REACT=2400; SCORE=2750; TITLE=3150
    TOTAL=7000
    LEFT_X,RIGHT_X,FLOOR=292,988,612

    def __init__(self,slapper_won,scores,font,previous,previous_ms):
        self.font=font; self.previous,self.previous_ms=previous,previous_ms
        self.won=slapper_won is True; self.tie=slapper_won is None
        self.room=self._make_stage()
        proud=('(￣▽￣)','(￣ー￣)')
        if slapper_won:
            self.slapper=self._make_proud_slapper(); self.snorer=self._make_beaten()
            self.slapper_faces=[self._make_bubble(t,54) for t in proud]
            self.snorer_faces=[self._make_bubble(t,54) for t in ('(´#)3(#`)','(´#)д(#`)')]
            self.paper=self._make_paper('100'); self.color=(255,160,104)
        else:
            self.tired=self._make_tired()
            self.tired_faces=[self._make_bubble(t,54,150) for t in ('(´д`)','(；´д`)')]
            if self.tie:
                self.worn=self._make_worn()
                self.worn_faces=[self._make_bubble(t,54) for t in ('(×_×)','(´×_×`)')]
                self.paper=self._make_paper('50'); self.color=(247,204,113)
            else:
                self.proud=self._make_proud()
                self.proud_faces=[self._make_bubble(t,54) for t in proud]
                self.paper=self._make_paper('0'); self.color=(72,216,170)
        self.score=self._make_score(scores)
        self.title=self._outlined('平手' if self.tie else ('打巴掌者' if slapper_won else '打呼者')+' 獲勝',84,self.color,(74,28,44) if self.won or self.tie else (9,38,44))
        self.burst=pygame.Surface((W,self.FLOOR),pygame.SRCALPHA)

    def _make_stage(self):
        def paint(s,up,w):
            s.fill((27,37,62))
            for x in range(-840,W,160): pygame.draw.polygon(s,(31,43,70),up([(x,H),(x+70,H),(x+910,0),(x+840,0)]))
            f=self.FLOOR-8
            pygame.draw.polygon(s,(18,32,53),up([(0,f),(W,f),(W,H),(0,H)]))
            pygame.draw.lines(s,self.INK,False,up([(0,f),(W,f)]),w(2))
        return layer((W,H),paint).convert(24)

    def _make_tired(self):
        w0,h0=300,200   # 比平常矮而寬，像整個人垮下來；顏色也沒精神
        def paint(s,up,w):
            tri=[(16+w0/2,10),(16+w0,10+h0),(16,10+h0)]
            for dx,dy,c in ((14,14,(8,9,17)),(8,8,(104,62,80)),(0,0,(196,126,98))):
                pygame.draw.polygon(s,c,up([(x+dx,y+dy) for x,y in tri]))
            pygame.draw.polygon(s,(222,172,152),up(tri),w(4))
        return layer((w0+44,h0+28),paint)

    def _make_worn(self):
        """累癱的打呼者：壓扁的圓，顏色也沒精神。"""
        rx,ry=142,112
        def paint(s,up,w):
            for dx,dy,c in ((16,16,(8,9,17)),(8,9,(40,84,92)),(0,0,(98,168,148))):
                a,b=up([(4+dx,4+dy),(4+dx+rx*2,4+dy+ry*2)]); pygame.draw.ellipse(s,c,(*a,b[0]-a[0],b[1]-a[1]))
            a,b=up([(4,4),(4+rx*2,4+ry*2)]); pygame.draw.ellipse(s,(162,214,194),(*a,b[0]-a[0],b[1]-a[1]),w(4))
        return layer((rx*2+30,ry*2+30),paint)

    def _make_proud(self):
        r=130
        def paint(s,up,w):
            for dx,dy,c in ((18,20,(8,9,17)),(9,11,(36,108,111)),(0,0,(72,216,170))):
                pygame.draw.circle(s,c,up([(r+4+dx,r+4+dy)])[0],w(r))
            pygame.draw.circle(s,(151,240,205),up([(r+4,r+4)])[0],w(r),w(4))
        return layer((r*2+34,r*2+34),paint)

    def _make_proud_slapper(self):
        w0,h0=290,234
        def paint(s,up,w):
            tri=[(16+w0/2,10),(16+w0,10+h0),(16,10+h0)]
            for dx,dy,c in ((16,18,(8,9,17)),(8,10,(144,72,85)),(0,0,(252,144,85))):
                pygame.draw.polygon(s,c,up([(x+dx,y+dy) for x,y in tri]))
            pygame.draw.polygon(s,(255,185,158),up(tri),w(4))
        return layer((w0+44,h0+34),paint)

    def _make_beaten(self):
        """被打腫的打呼者：一邊臉腫起來、留著巴掌印，另一邊貼著 OK 繃。"""
        r=122
        def paint(s,up,w):
            c=(160,140); at=lambda dx,dy:up([(c[0]+dx,c[1]+dy)])[0]
            for dx,dy,body,lump in ((16,18,(8,9,17),(8,9,17)),(8,10,(38,92,98),(132,54,78)),(0,0,(92,186,156),(240,122,122))):
                pygame.draw.circle(s,lump,at(-92+dx,22+dy),w(56)); pygame.draw.circle(s,body,at(dx,dy),w(r))
            pygame.draw.circle(s,(255,190,180),at(-92,22),w(56),w(4))
            pygame.draw.circle(s,(162,226,198),at(0,0),w(r),w(4))
            pygame.draw.circle(s,(240,122,122),at(-86,22),w(52))   # 腫起的臉頰蓋在身體上
            # 巴掌印：掌心加五根手指
            red=(206,62,84); ox,oy=-62,20
            pygame.draw.polygon(s,red,up([(c[0]+ox+x,c[1]+oy+y) for x,y in ((-20,-8),(18,-12),(24,16),(8,32),(-14,28))]))
            for x0,y0,x1,y1 in ((-15,-6,-24,-40),(-4,-10,-6,-50),(8,-10,12,-48),(17,-6,29,-36),(20,14,42,-2)):
                pygame.draw.line(s,red,at(ox+x0,oy+y0),at(ox+x1,oy+y1),w(10))
                pygame.draw.circle(s,red,at(ox+x1,oy+y1),w(5))
            for ang in (.65,-.65):   # 交叉的 OK 繃
                u=(math.cos(ang),math.sin(ang)); n=(-u[1],u[0])
                pts=[(c[0]+64+u[0]*a+n[0]*b,c[1]-36+u[1]*a+n[1]*b) for a,b in ((-34,-10),(34,-10),(34,10),(-34,10))]
                pygame.draw.polygon(s,(244,208,160),up(pts)); pygame.draw.polygon(s,(172,124,96),up(pts),w(2))
        return layer((r*2+60,r*2+50),paint)

    def _make_paper(self,mark):
        """小張考卷，紅筆寫著大大的分數；貼在框上的（0、50 分）上緣有膠帶。"""
        w0,h0=146,184; red=(224,62,78)
        def paint(s,up,w):
            box=[(8,18),(w0-16,18),(w0+8,42),(w0+8,h0+18),(8,h0+18)]
            pygame.draw.polygon(s,(120,92,96),up([(x+6,y+7) for x,y in box]))
            pygame.draw.polygon(s,(250,247,238),up(box))
            pygame.draw.polygon(s,(204,198,190),up([(w0-16,18),(w0-16,42),(w0+8,42)]))   # 折角
            for y in range(78,h0+10,22): pygame.draw.line(s,(206,212,222),*up([(22,y),(w0-8,y)]),w(2))
            pygame.draw.polygon(s,(156,166,181),up(box),w(2))
            # 手寫數字；0 的收筆稍微超過起筆
            def zero(cx,rx,ry):
                pts=[]
                for i in range(80):
                    a=-2.0-i/74*math.tau; k=i/79
                    pts.append((cx+math.cos(a)*(rx+4*k),122+math.sin(a)*(ry-3*k)))
                for p in up(pts): pygame.draw.circle(s,red,p,w(6))
            if mark=='0': zero(80,36,50)
            elif mark=='50':
                pts=[(66,80),(36,82),(32,116)]+[(43+22*math.cos(a),136+25*math.sin(a)) for a in [-1.9+i*.2 for i in range(23)]]
                for (x0,y0),(x1,y1) in zip(pts,pts[1:]):
                    for i in range(24): pygame.draw.circle(s,red,up([(x0+(x1-x0)*i/23,y0+(y1-y0)*i/23)])[0],w(6))
                zero(108,20,40)
            else:
                for (x0,y0),(x1,y1) in (((24,96),(37,80)),((37,80),(34,164))):
                    for i in range(40): pygame.draw.circle(s,red,up([(x0+(x1-x0)*i/39,y0+(y1-y0)*i/39)])[0],w(6))
                zero(70,16,40); zero(120,16,40)
            pygame.draw.line(s,red,*up([(30,186),(130,180)]),w(6))
            if mark=='100': return   # 拿在手上的考卷不用膠帶
            pygame.draw.polygon(s,(247,204,113),up([(50,6),(104,2),(108,28),(54,32)]))   # 膠帶
        out=layer((w0+20,h0+32),paint,3)
        size=20
        while size>10 and self.font(size).size('期末上機考')[0]>w0-26:size-=1
        t=self.font(size).render('期末上機考',True,(52,58,84))
        out.blit(t,t.get_rect(midtop=(w0//2+5,36)))
        return out

    def _make_score(self,scores):
        w0,h0=560,132
        def paint(s,up,w):
            box=cut_rect(3,3,w0,h0,14)
            pygame.draw.polygon(s,self.SHADOW,up([(x+8,y+9) for x,y in box]))
            pygame.draw.polygon(s,(22,35,58),up(box)); pygame.draw.polygon(s,(132,216,210),up(box),w(3))
        out=layer((w0+16,h0+16),paint); cx=w0/2+3
        for x,name,value,color in ((cx-140,'打巴掌者',scores[1],(255,146,124)),(cx+140,'打呼者',scores[0],(89,216,211))):
            t=self.font(22).render(name,True,color); out.blit(t,t.get_rect(center=(x,28)))
            size=76
            while self.font(size).size(str(value))[0]>220 and size>24: size-=6
            t=self.font(size).render(str(value),True,(255,240,169)); out.blit(t,t.get_rect(center=(x,82)))
        t=self.font(60).render(':',True,(151,169,194)); out.blit(t,t.get_rect(center=(cx,76)))
        return out

    def draw(self,canvas,ms):
        if ms<self.WIPE:
            # 斜向色帶掃過，後面露出新畫面
            self.previous.draw(canvas,self.previous_ms+ms)
            edge=-420+(W+840)*smooth(ms/self.WIPE)
            canvas.set_clip((0,0,max(0,int(edge)),H)); canvas.blit(self.room,(0,0)); canvas.set_clip(None)
            for off,width,color in ((-40,470,self.SHADOW),(30,330,(39,194,170))):
                x=edge+off-width/2
                pygame.draw.polygon(canvas,color,[(x+110,0),(x+110+width,0),(x-110+width,H),(x-110,H)])
            return
        sec=ms/1000; canvas.blit(self.room,(0,0))
        # 贏家身後的放射色塊
        glow=smooth((ms-self.REACT)/500)
        if glow>0 and not self.tie:
            self.burst.fill((0,0,0,0)); c=(self.LEFT_X if self.won else self.RIGHT_X,self.FLOOR-120)
            for i in range(16):
                a=i/16*math.tau+sec*.12; l=1300*glow
                pygame.draw.polygon(self.burst,(*self.color,46),[c]+[(c[0]+math.cos(a+d)*l,c[1]+math.sin(a+d)*l) for d in (-.1,.1)])
            canvas.blit(self.burst,(0,0))
        if self.won: self.draw_beaten(canvas,ms,sec); self.draw_proud_slapper(canvas,ms,sec)
        elif self.tie: self.draw_worn(canvas,ms,sec); self.draw_tired(canvas,ms,sec)
        else: self.draw_tired(canvas,ms,sec); self.draw_proud(canvas,ms,sec)
        if ms>self.SCORE:
            y=706+260*(1-back_out((ms-self.SCORE)/420)); canvas.blit(self.score,self.score.get_rect(center=(W/2,y)))
        if ms>self.TITLE:
            k=clamp((ms-self.TITLE)/220); t=pygame.transform.rotozoom(self.title,0,1.9-.9*smooth(k))
            t.set_alpha(int(255*smooth(k*1.4))); canvas.blit(t,t.get_rect(center=(W/2,92)))

    def _bubble(self,canvas,face,ms,start,pos,tilt=0):
        if ms<start: return
        b=pygame.transform.rotozoom(face,tilt,max(.05,back_out((ms-start)/300))); canvas.blit(b,b.get_rect(midbottom=pos))

    def draw_tired(self,canvas,ms,sec):
        """疲憊：沉重地喘氣，看到分數後整個人垮得更低，冒汗。"""
        enter=smooth((ms-self.WIPE+150)/550); drop=smooth((ms-self.REACT)/600)
        breath=math.sin(sec*2.3); k=1-.10*drop+.022*breath
        body=pygame.transform.smoothscale(self.tired,(int(self.tired.get_width()*(1+.06*drop-.012*breath)),int(self.tired.get_height()*k)))
        x=self.LEFT_X-520*(1-enter)
        body=pygame.transform.rotozoom(body,3*drop,1)
        rect=body.get_rect(midbottom=(x,self.FLOOR+22)); canvas.blit(body,rect)
        self._sweat(canvas,rect,ms,sec)
        # 顏文字框和考卷畫在同一層，貼上後一起晃動；貼上的瞬間框會震一下
        if ms<self.TALK: return
        face=self.tired_faces[int(ms//900)%2]; hit=ms-self.STICK
        shake=math.exp(-hit/150) if hit>0 else 0
        layer_=pygame.Surface((face.get_width()+60,face.get_height()+120),pygame.SRCALPHA)
        layer_.blit(face,(10,60)); spot=(10+face.get_width()-92,60+face.get_height()/2-20)
        if hit>=0:
            p=pygame.transform.rotozoom(self.paper,-7,1); layer_.blit(p,p.get_rect(center=spot))
        tilt=3*drop*(1 if hit>0 else 0)+9*shake*math.sin(hit/28)
        b=pygame.transform.rotozoom(layer_,tilt,max(.05,back_out((ms-self.TALK)/300)))
        pos=(rect.centerx+7*shake*math.sin(ms/13),rect.top+64+3*math.sin(sec*1.4)+10*shake); r_=b.get_rect(midbottom=pos); canvas.blit(b,r_)
        if self.PAPER_IN<=ms<self.STICK:
            # 從右上方翻飛過來，貼上前由大變小
            t=(ms-self.PAPER_IN)/(self.STICK-self.PAPER_IN); k=t*t
            tx,ty=r_.x+spot[0],r_.y+spot[1]
            p=pygame.transform.rotozoom(self.paper,-7+300*(1-t)**1.4,1+1.1*(1-k))
            canvas.blit(p,p.get_rect(center=(900+(tx-900)*k,-160+(ty+160)*t)))

    def _sweat(self,canvas,rect,ms,sec):
        for i in range(2):
            if ms<self.REACT+400: break
            t=(sec*.6+i*.5)%1; px=rect.centerx+(52 if i else -46)+(14 if i else -14)*t; py=rect.top+34+80*t*t
            r=8*(1-smooth((t-.75)/.25))
            if r>1:
                pts=[(px,py-r*1.9),(px+r,py),(px+r*.6,py+r),(px-r*.6,py+r),(px-r,py)]
                pygame.draw.polygon(canvas,(126,200,248),pts); pygame.draw.polygon(canvas,(214,240,255),pts,2)

    def draw_worn(self,canvas,ms,sec):
        """累癱的打呼者：跟著喘氣一起一伏，慢慢往下垮，冒汗。"""
        enter=smooth((ms-self.WIPE+150)/550); drop=smooth((ms-self.REACT)/600); breath=math.sin(sec*2.0+1.4)
        w0,h0=self.worn.get_size()
        body=pygame.transform.smoothscale(self.worn,(int(w0*(1+.05*drop-.012*breath)),int(h0*(1-.12*drop+.025*breath))))
        rect=body.get_rect(midbottom=(self.RIGHT_X+520*(1-enter),self.FLOOR+30)); canvas.blit(body,rect)
        self._sweat(canvas,rect,ms,sec+.3)
        self._bubble(canvas,self.worn_faces[int(ms//1000)%2],ms,self.TALK+150,(rect.centerx,rect.top+2+3*math.sin(sec*1.4)),-4*drop)

    def draw_proud(self,canvas,ms,sec):
        """得意：挺起身體左右晃，臉上帶笑，旁邊閃著亮光。"""
        enter=smooth((ms-self.WIPE+150)/550); glow=smooth((ms-self.REACT)/400)
        sway=math.sin(sec*3.1); size=1+.08*glow
        body=pygame.transform.rotozoom(self.proud,0,size)
        x=self.RIGHT_X+520*(1-enter)+14*sway*glow
        rect=body.get_rect(midbottom=(x,self.FLOOR+30-abs(math.cos(sec*3.1))*12*glow)); canvas.blit(body,rect)
        self._bubble(canvas,self.proud_faces[int(ms//1100)%2],ms,self.REACT,(rect.centerx-6,rect.top+4),-5*sway)
        self._sparkles(canvas,self.RIGHT_X,sec,glow)

    def _sparkles(self,canvas,x,sec,glow):
        for i,(dx,dy) in enumerate(((-172,-40),(164,-80),(182,50),(-160,72))):
            a=max(0,math.sin(sec*3+i*1.7))*glow; r=20*a
            if r<2: continue
            px,py=x+dx,self.FLOOR-120+dy; q=r*.26
            pygame.draw.polygon(canvas,(255,240,169),[(px,py-r),(px+q,py-q),(px+r,py),(px+q,py+q),(px,py+r),(px-q,py+q),(px-r,py),(px-q,py-q)])

    def draw_proud_slapper(self,canvas,ms,sec):
        """得意：左右晃動，從身後舉出 100 分考卷，舉到頂時彈一下。"""
        enter=smooth((ms-self.WIPE+150)/550); glow=smooth((ms-self.REACT)/400); sway=math.sin(sec*3.1)
        x=self.LEFT_X-520*(1-enter)+12*sway*glow; bottom=self.FLOOR+28-abs(math.cos(sec*3.1))*12*glow
        lift=back_out((ms-self.PAPER_IN)/(self.STICK-self.PAPER_IN)) if ms>self.PAPER_IN else 0
        body=pygame.transform.rotozoom(self.slapper,-2.5*sway*glow,1); rect=body.get_rect(midbottom=(x,bottom))
        hand=(x+66+104*lift,bottom-60-128*lift+5*sway*glow)
        if lift>0:   # 手臂（先畫，會被身體遮住根部）
            shoulder=(x+50,bottom-104)
            pygame.draw.line(canvas,(144,72,85),(shoulder[0]+4,shoulder[1]+6),(hand[0]+4,hand[1]+6),22)
            pygame.draw.line(canvas,(252,144,85),shoulder,hand,20)
            p=pygame.transform.rotozoom(self.paper,-10+5*sway*glow,.55+.75*lift)
            if lift>.05: canvas.blit(p,p.get_rect(center=(hand[0]+22,hand[1]-92*lift)))
        canvas.blit(body,rect)
        if lift>0:
            pygame.draw.circle(canvas,(144,72,85),(hand[0]+3,hand[1]+5),19)
            pygame.draw.circle(canvas,(252,144,85),hand,19); pygame.draw.circle(canvas,(255,185,158),hand,19,3)
        self._bubble(canvas,self.slapper_faces[int(ms//1100)%2],ms,self.REACT,(rect.centerx-46,rect.top+6),4*sway)
        self._sparkles(canvas,self.LEFT_X,sec,glow)

    def draw_beaten(self,canvas,ms,sec):
        """臉被打腫：身體發抖，頭上轉著小星星。"""
        enter=smooth((ms-self.WIPE+150)/550); glow=smooth((ms-self.REACT)/400)
        breath=math.sin(sec*2.3); w0,h0=self.snorer.get_size()
        body=pygame.transform.smoothscale(self.snorer,(int(w0*(1+.012*breath)),int(h0*(1-.02*breath-.05*glow))))
        x=self.RIGHT_X+520*(1-enter)+2.5*math.sin(ms/28)*glow
        rect=body.get_rect(midbottom=(x,self.FLOOR+32)); canvas.blit(body,rect)
        self._bubble(canvas,self.snorer_faces[int(ms//900)%2],ms,self.TALK,(rect.centerx,rect.top-14+3*breath),-3)
        for i in range(3):   # 暈頭轉向的星星，沿橢圓繞圈
            a=sec*3.4+i*math.tau/3; px,py=rect.centerx+104*math.cos(a),rect.top+16+20*math.sin(a); r=12*enter
            pts=[(px+math.cos(k*math.pi/5-math.pi/2+a*.4)*r*(1 if k%2==0 else .45),py+math.sin(k*math.pi/5-math.pi/2+a*.4)*r*(1 if k%2==0 else .45)) for k in range(10)]
            pygame.draw.polygon(canvas,(255,224,120),pts); pygame.draw.polygon(canvas,(176,112,64),pts,2)


class EndingAnimation:
    """把三個畫面串起來的完整結算動畫，依比分自動選擇打呼者贏、打巴掌者贏或平手。

    scores=(打呼者, 打巴掌者)；font(size) 回傳粗體字型；snapshot 是對局最後一幀，會淡出到日出。
    每幀呼叫 draw(canvas, elapsed)；elapsed 超過 TOTAL 後停在結果畫面並持續微動。
    """
    SUN_MS,EXAM_MS,FADE_MS=5600,6900,450
    TOTAL=SUN_MS+EXAM_MS+5000

    def __init__(self,scores,font,snapshot):
        self.won=None if scores[0]==scores[1] else scores[1]>scores[0]; self.scores=tuple(scores); self.font=font
        self.snapshot=snapshot.copy()
        self.sunrise=SunriseScene()
        self.exam=self.result=None

    def _prepare(self):
        """後兩個畫面用到時才準備，避免對局結束的瞬間卡住。"""
        if self.exam is None: self.exam=ExamScene(self.won,self.font,self.sunrise,self.SUN_MS)
        elif self.result is None: self.result=ResultScene(self.won,self.scores,self.font,self.exam,self.EXAM_MS)

    def draw(self,canvas,elapsed):
        # 太陽升起後的平緩段落各準備一個畫面
        if elapsed>=self.rest_at(0) and self.exam is None: self._prepare()
        elif elapsed>=self.rest_at(1) and self.result is None: self._prepare()
        if elapsed<self.SUN_MS:
            self.sunrise.draw(canvas,elapsed)
            if elapsed<self.FADE_MS:
                self.snapshot.set_alpha(int(255*(1-smooth(elapsed/self.FADE_MS)))); canvas.blit(self.snapshot,(0,0))
        elif elapsed<self.SUN_MS+self.EXAM_MS: self.exam.draw(canvas,elapsed-self.SUN_MS)
        else:
            if self.result is None: self._prepare()
            self.result.draw(canvas,elapsed-self.SUN_MS-self.EXAM_MS)

    def rest_at(self,index):
        return (4900,5250)[index]
