"""打巴掌動畫（純 pygame）：第一幕蓄力、第二幕居合手刀。造型沿用遊戲的切角面板、床、角色與泡泡。

App.events() 收到 slapped 事件時建立，播放期間暫停鏡頭、電腦與後續事件；
每幀呼叫 play(canvas, now)，最後一段淡出時要先把新的對戰畫面畫在 canvas 上（revealing）。
"""
import math
import random
import pygame
from . import slap_sound

W,H=1280,840
FULL=200                       # 蓄力條滿格的落點
STEPS=(40,80,120,160,200)      # 氣場變大的門檻
AURA_H=(0,50,98,146,196,250)   # 各階氣場的大小
# (底色, 內層, 亮描邊)
GOLD_AURA=((140,98,34),(228,174,58),(255,226,140))
BLUE_AURA=((28,62,126),(50,116,206),(140,212,255))
PLAIN=((52,64,90),(98,116,148),(231,238,249))
PURPLE=(80,48,128); SHADOW=(8,9,17); INK=(84,170,173); TEXT=(231,238,249); MUTED=(151,169,194); SCORE=(255,240,169)


def clamp(v): return max(0.0,min(1.0,v))
def smooth(t):
    t=clamp(t); return t*t*(3-2*t)
def lerp(a,b,k): return a+(b-a)*k
def mix(a,b,k): return tuple(int(x+(y-x)*k) for x,y in zip(a,b))
def back_out(t):
    t=clamp(t)-1; return 1+t*t*(2.7*t+1.7)
def octagon(x,y,w,h,cut):
    cut=min(cut,w/2,h/2)
    return [(x+cut,y),(x+w-cut,y),(x+w,y+cut),(x+w,y+h-cut),(x+w-cut,y+h),(x+cut,y+h),(x,y+h-cut),(x,y+cut)]
def moved(pts,dx,dy): return [(x+dx,y+dy) for x,y in pts]
def neon(canvas,pts,fill,ink,width=3):
    """遊戲共用的畫法：實心底色加亮描邊。"""
    pygame.draw.polygon(canvas,fill,pts); pygame.draw.lines(canvas,ink,True,pts,width); pygame.draw.aalines(canvas,ink,True,pts)


class SlapAnimation:
    FADE=200
    STAGE=pygame.Rect(90,118,1100,590)
    S=2.6                                 # 角色相對於對戰畫面頭像的倍率
    BODY_H,HALF=59*S,37*S
    CENTER=(640,548); LEFT=(320,628)      # 打巴掌者腳底中心：第一幕、第二幕
    SNORER=(890,520); R=31*S
    PIVOT=(606,512); REACH=212            # 手掌揮砍的圓心與半徑（到手掌中心）
    BAR=pygame.Rect(260,626,760,34)

    def __init__(self,app,height,points,snapshot,started=0,speed=1):
        """height 是落點、points 是實際得分；snapshot 是出手前的對戰畫面；speed 供回放倍速使用。"""
        self.app,self.height,self.points,self.started,self.speed=app,height,points,started,speed
        self.power=clamp(height/FULL); self.level=sum(height>=s for s in STEPS)
        self.colors=(PLAIN,GOLD_AURA,GOLD_AURA,GOLD_AURA,GOLD_AURA,BLUE_AURA)[self.level]
        self.CHARGE=self.FADE+140
        self.CHARGED=self.CHARGE+int(500+1100*self.power)   # 蓄得越滿播得越久
        self.MOVE=self.CHARGED+380
        self.READY=self.MOVE+380
        self.STRIKE=self.READY+600     # 手掌飄到上方、停住、閃一下
        self.HIT=self.STRIKE+90
        self.RELEASE=self.HIT+170
        self.COUNT=self.RELEASE+60
        self.COUNTED=self.COUNT+int(450+650*self.power)
        self.OUT=self.COUNTED+900
        self.TOTAL=self.OUT+220
        self.sounds=[(0,'prepare'),(self.CHARGE,'charge'),(self.STRIKE-60,'slap_swing'),(self.HIT,'slap'),(self.HIT,'boom')]+([(self.COUNT,'score')] if points>0 else [])
        self.charge_sound=None
        self.base=snapshot.copy()
        veil=pygame.Surface((W,H)); veil.fill((6,9,20)); veil.set_alpha(150); self.base.blit(veil,(0,0))
        self.bright=snapshot.copy()
        self.work=self.base.copy(); self.fx=pygame.Surface((W,H),pygame.SRCALPHA)
        self.bubbles={n:self._make_bubble(n) for n in ('mischief','sleep','surprised')}
        rng=random.Random(5)
        self.shards=[(rng.uniform(-1.4,1.2),rng.uniform(240,560),rng.uniform(8,16)) for _ in range(14)]
        s=self.STAGE; self.stars=[(rng.randrange(s.x+20,s.right-20),rng.randrange(s.y+20,s.bottom-120),rng.choice((1,1,2)),rng.random()*6) for _ in range(34)]

    def elapsed(self,now): return (now-self.started)*self.speed
    def finished(self,now): return self.elapsed(now)>=self.TOTAL
    def revealing(self,now): return self.elapsed(now)>=self.OUT

    def play(self,canvas,now):
        ms=max(0,min(self.TOTAL,self.elapsed(now)))
        while self.sounds and ms>=self.sounds[0][0]: self._sound(self.sounds.pop(0)[1])
        self.draw(canvas,ms)

    def _sound(self,name):
        assets=self.app.assets
        if name=='prepare':   # 合成要幾十毫秒，趁畫面淡入前先做好
            at=lambda ms:(ms-self.CHARGE)/1000/self.speed
            self.charge_sound=assets.synth('slap_charge',lambda rate,channels:slap_sound.synthesize(
                lambda s:self.charge(self.CHARGE+s*1000*self.speed),at(self.CHARGED),
                [at(self.crossed(i)) for i in range(self.level)],rate,channels))
        elif name=='charge':
            if self.charge_sound is not None: self.charge_sound.play()
        elif name=='boom':
            if self.level: assets.sound('slap_boom',.12+.38*self.power)   # 蓄力越高，低音越重
        else: assets.sound(name)

    def silence(self):
        """中途離開對戰時，蓄力聲跟著收掉。"""
        if self.charge_sound is not None: self.charge_sound.fadeout(80)

    def font(self,size): return self.app.assets.font(size,bold=True)

    def _make_bubble(self,expression,k=1.5):
        """與對戰頭像相同的顏文字泡泡，等比放大。"""
        pts=[(1,7),(9,1),(113,1),(119,7),(119,42),(113,48),(70,48),(61,59),(52,48),(9,48),(1,42)]
        out=pygame.Surface((round(128*k),round(72*k)),pygame.SRCALPHA)
        for dx,dy,c in ((6,10,SHADOW),(4,6,(164,125,106)),(0,0,(255,226,195))): pygame.draw.polygon(out,c,[((x+dx)*k,(y+dy)*k) for x,y in pts])
        pygame.draw.lines(out,(255,243,222),True,[(x*k,y*k) for x,y in pts],3)
        face=self.app.player_avatar_expression(expression); face=pygame.transform.smoothscale(face,(round(face.get_width()*k),round(face.get_height()*k)))
        out.blit(face,face.get_rect(center=(61*k,24*k))); return out

    # ---- 時間 → 狀態 ----
    def charge(self,ms):
        t=clamp((ms-self.CHARGE)/(self.CHARGED-self.CHARGE)); return self.height*(1-(1-t)**1.7)

    def crossed(self,index):
        """蓄力通過第 index 個門檻的時間（毫秒）。"""
        k=min(1,STEPS[index]/self.height); return self.CHARGE+(self.CHARGED-self.CHARGE)*(1-(1-k)**(1/1.7))

    def aura_size(self,ms):
        return sum((AURA_H[i+1]-AURA_H[i])*back_out((ms-self.crossed(i))/260) for i in range(self.level))

    def aura_colors(self,ms):
        return BLUE_AURA if self.level==5 and ms>=self.crossed(4) else GOLD_AURA

    # ---- 零件 ----
    def draw_bed(self,canvas,x,foot,color,w=330):
        """開場動畫裡的床，等比放大。"""
        y=foot-68
        pygame.draw.rect(canvas,(9,13,27),(x-w/2-12,y+56,w+24,44),border_radius=18)
        pygame.draw.rect(canvas,(37,48,72),(x-w/2-6,y+6,w+12,80),border_radius=22)
        pygame.draw.rect(canvas,color,(x-w/2,y,w,64),border_radius=20)
        pygame.draw.line(canvas,(119,141,168),(x-w/2+26,y+62),(x+w/2-26,y+62),3)

    def aura_top(self,size): return self.BODY_H+62+size*.74

    def aura_shape(self,foot,sec,size,k,skew):
        """氣場外形（一個多邊形）。k：這一層往內縮的比例。"""
        grow=size/250; top=self.BODY_H*(.55+.45*k)+(self.aura_top(size)-self.BODY_H)*k
        beat=lambda i:1+.035*math.sin(sec*6+i*2.2)
        wide=(self.HALF+38+30*grow)*k; right=[(wide*.86,0)]; tip=5+4*grow
        # 兩側各兩個大角加頭頂一個，尖端削平
        for i,(vx,vy,px,py) in enumerate(((1.34,.50,.82,.38),(.86,.86,.36,.68))):
            x,y=wide*vx*beat(i),top*vy*beat(i); right+=[(x+tip*.3,y-tip),(x-tip,y),(wide*px,top*py)]
        right.append((tip,top*beat(3)))
        place=lambda x,y,side:(foot[0]+side*x+skew*min(1,y/top),foot[1]-y)
        return [place(x,y,-1) for x,y in right]+[place(x,y,1) for x,y in right[::-1]]

    def draw_aura(self,canvas,foot,ms,size,colors,skew):
        if size<2: return
        fill,inner,ink=colors; outer=self.aura_shape(foot,ms/1000,size,1,skew)
        for d in (7,4): pygame.draw.polygon(canvas,PURPLE,moved(outer,d,d+1))
        neon(canvas,outer,fill,ink); pygame.draw.polygon(canvas,inner,self.aura_shape(foot,ms/1000+.12,size,.72,skew))

    def draw_slapper(self,canvas,foot,crouch,skew):
        half,tall=self.HALF*(1+crouch*.55),self.BODY_H*(1-crouch)
        tri=[(foot[0]+skew,foot[1]-tall),(foot[0]+half,foot[1]),(foot[0]-half,foot[1])]
        pygame.draw.polygon(canvas,SHADOW,moved(tri,14,17)); pygame.draw.polygon(canvas,(144,72,85),moved(tri,7,10)); neon(canvas,tri,(252,144,85),(255,185,158))
        return foot[1]-tall

    def draw_snorer(self,canvas,center,squash):
        w,h=self.R*2*(1+squash*.6),self.R*2*(1-squash); body=pygame.Rect(0,0,round(w),round(h)); body.midbottom=(round(center[0]),round(center[1]+self.R))
        for (dx,dy),c in (((14,17),SHADOW),((7,10),(36,108,111)),((0,0),(72,216,170))): pygame.draw.ellipse(canvas,c,body.move(dx,dy))
        pygame.draw.ellipse(canvas,(151,240,205),body,3); return body

    def draw_bump(self,canvas,body,k):
        """被打出的腫包：方角貼片，不另外加新風格。"""
        if k<=0: return
        s=50*k; x,y=body.x+body.w*.42,body.y+body.h*.04; pts=octagon(x-s/2,y-s/2,s,s,s*.3)
        pygame.draw.polygon(canvas,(132,54,78),moved(pts,4,5)); neon(canvas,pts,(240,122,122),(255,190,180))

    def draw_bar(self,canvas,ms):
        """五格切角能量條，一格代表一個門檻。"""
        r=self.BAR; out=smooth((ms-self.MOVE+60)/240)
        if out>=1: return
        oy=round(110*out); value=self.charge(ms); full=self.level==5 and ms>=self.crossed(4)
        ink=BLUE_AURA[2] if full else GOLD_AURA[2]; gap=10; w=(r.w-gap*4)/5
        for i,step in enumerate(STEPS):
            x=r.x+i*(w+gap); y=r.y+oy; k=clamp((value-i*40)/40); pts=octagon(x,y,w,r.h,8)
            for d in (4,2): pygame.draw.polygon(canvas,PURPLE,moved(pts,d,d))
            pygame.draw.polygon(canvas,(18,32,53),pts)
            if k>0:
                old=canvas.get_clip(); canvas.set_clip(pygame.Rect(x,y,round(w*k)+(1 if k>=1 else 0),r.h).clip(old))
                pygame.draw.polygon(canvas,ink if value>=40 or self.level else (128,142,166),pts); canvas.set_clip(old)
            hit=k>=1; flash=clamp(1-(ms-self.crossed(i))/260) if hit and i<self.level else 0
            pygame.draw.lines(canvas,mix(INK if not hit else mix(ink,(255,255,255),.45),(255,255,255),flash),True,pts,2+round(2*flash))
            t=self.font(17).render(str(step),True,SCORE if hit else MUTED); canvas.blit(t,t.get_rect(midtop=(x+w-10,y+r.h+8)))
        t=self.font(24).render(self.app.tr('蓄力'),True,TEXT); canvas.blit(t,t.get_rect(midright=(r.x-22,r.centery+oy)))
        t=self.font(28).render(f'{value:.1f}',True,ink if value>=40 else TEXT); canvas.blit(t,t.get_rect(midleft=(r.right+20,r.centery+oy)))

    def hand_pose(self,ms):
        """漂浮手掌的（中心, 角度, 大小）。角度：0 指尖朝右、90 朝上。"""
        at=lambda deg:(self.PIVOT[0]+math.cos(math.radians(deg))*self.REACH,self.PIVOT[1]-math.sin(math.radians(deg))*self.REACH)
        up,down=84,13; bob=5*math.sin(ms/210)
        if ms<self.STRIKE:
            t=smooth((ms-self.READY+60)/330); (x0,y0),(x1,y1)=(self.LEFT[0]+150,self.LEFT[1]-120),at(up)
            back=smooth((ms-self.STRIKE+130)/130)   # 砍下前再往後拉一點
            return (lerp(x0,x1,t),lerp(y0,y1,t)+bob*(1-back)),lerp(40,up,t)+12*back,back_out((ms-self.READY+160)/240)
        k=clamp((ms-self.STRIKE)/(self.HIT-self.STRIKE))**2; angle=lerp(up+12,down,k); x,y=at(angle)
        rest=smooth((ms-self.RELEASE-230)/300)      # 砍完離開頭頂，飄回半空
        return (lerp(x,652,rest),lerp(y,356,rest)+bob*rest),lerp(angle,34,rest),1

    def draw_hand(self,canvas,pose):
        """手刀姿勢的手掌：四指併攏、拇指收起，切角加描邊。"""
        (cx,cy),angle,k=pose
        if k<=.05: return
        a=math.radians(angle); u=(math.cos(a),-math.sin(a)); n=(-u[1],u[0]); k*=1.22   # n 指向刀刃
        at=lambda pts:[(cx+(u[0]*x+n[0]*y)*k,cy+(u[1]*x+n[1]*y)*k) for x,y in pts]
        palm=at([(-72,-30),(-62,-38),(2,-38),(14,-34),(62,-32),(72,-24),(72,-16),(86,-14),(90,-4),(84,2),(82,14),(76,18),(58,34),(48,38),(-58,38),(-72,26)])
        thumb=at([(-44,-34),(-30,-58),(-16,-62),(26,-52),(32,-42),(24,-34)])
        if self.level:   # 氣場色的外框；轉角補圓點才不會缺角
            for part in (thumb,palm):
                pygame.draw.lines(canvas,self.colors[2],True,part,11)
                for q in part: pygame.draw.circle(canvas,self.colors[2],q,5)
        for d,c in ((10,SHADOW),(6,(144,72,85))):
            for part in (thumb,palm): pygame.draw.polygon(canvas,c,moved(part,d,d+2))
        for part in (thumb,palm): neon(canvas,part,(252,144,85),(255,205,178))
        for x0,x1,y in ((8,66,-15),(4,76,2),(8,66,19)):   # 指縫
            p,q=at([(x0,y),(x1,y)]); pygame.draw.line(canvas,(178,86,72),p,q,4)

    def draw_trail(self,canvas,start,end,alpha):
        """砍擊的月牙，外側再帶一道細的殘影；和氣場同一套顏色。"""
        if start-end<2 or alpha<=0: return
        fx=self.fx; area=self.STAGE; fx.fill((0,0,0,0),area); fx.set_clip(area); fill,inner,ink=self.colors; length=self.REACH+112
        P=lambda deg,r:(self.PIVOT[0]+math.cos(math.radians(deg))*r,self.PIVOT[1]-math.sin(math.radians(deg))*r)
        def moon(outer,tail,lead,late=0):
            n=7; first=lerp(start,end,late)   # 折線而非圓弧，保留切角感
            return [P(lerp(first,end,i/n),outer) for i in range(n+1)]+[P(lerp(first,end,i/n),outer*lerp(tail,lead,i/n)) for i in range(n,-1,-1)]
        neon(fx,moon(length,.97,.36),fill,ink,4); pygame.draw.polygon(fx,inner,moon(length*.985,.985,.60,.12)); pygame.draw.polygon(fx,ink,moon(length*.99,.99,.86,.30))
        pygame.draw.polygon(fx,ink,moon(length+34,.99,.95,.22))
        fx.set_alpha(int(255*alpha)); canvas.blit(fx,area.topleft,area); fx.set_alpha(None)

    def draw_burst(self,canvas,center,t):
        """命中的大爆炸星形：兩層純色、尖端削平。t 是命中後的毫秒。"""
        k=back_out(t/110)*(1-smooth((t-300)/170))
        if k<=.02: return
        fill,inner,ink=self.colors; size=(150+100*self.power)*k
        def star(r,turn):
            pts=[]
            for i in range(9):
                a=i/9*math.tau+turn; out=r*(1 if i%2 else .80); w=.05
                pts+=[(center[0]+math.cos(a-w)*out,center[1]+math.sin(a-w)*out),(center[0]+math.cos(a+w)*out,center[1]+math.sin(a+w)*out)]
                m=a+math.tau/18; pts.append((center[0]+math.cos(m)*r*.50,center[1]+math.sin(m)*r*.50))
            return pts
        outer=star(size,.2); pygame.draw.polygon(canvas,PURPLE,moved(outer,7,9)); neon(canvas,outer,fill,ink,4)
        pygame.draw.polygon(canvas,inner,star(size*.74,.2)); pygame.draw.polygon(canvas,ink,star(size*.46,.2))

    def draw_impact(self,canvas,center,ms):
        """命中後的前景特效：刀光、切角震波、大碎片、狀聲字。"""
        t=ms-self.HIT; after=ms-self.RELEASE; ink=self.colors[2]; force=.35+.65*self.power; hx,hy=center
        a=math.radians(-52); u=(math.cos(a),-math.sin(a)); n=(-u[1],u[0])
        # 一大兩小的平行刀光
        for shift,length,thick,delay in ((0,900,9+9*self.power,0),(-74,330,5+4*self.power,25),(70,270,5+4*self.power,45)):
            grow=smooth((t-delay)/60); thin=1-smooth((t-190-delay)/150)
            if t<delay or thin<=0: continue
            ox,oy=hx+n[0]*shift,hy+n[1]*shift; L=length*grow
            for m,col in ((2.1,ink),(1,(250,252,255))):
                w=thick*thin*m
                if w>1: pygame.draw.polygon(canvas,col,[(ox-u[0]*L,oy-u[1]*L),(ox+n[0]*w,oy+n[1]*w),(ox+u[0]*L,oy+u[1]*L),(ox-n[0]*w,oy-n[1]*w)])
        for i in range(1+(self.level>=2)+(self.level>=4)):   # 切角震波
            p=(after-i*95)/420
            if 0<=p<1:
                q=(70+250*force*(1-(1-p)**2)); pygame.draw.polygon(canvas,ink,octagon(hx-q,hy-q*.62,q*2,q*1.24,q*.42),max(2,round(11*(1-p))))
        if 0<=after<640:
            p=after/640
            for i,(ang,v,r) in enumerate(self.shards[:5+int(9*self.power)]):   # 大塊三角碎片
                d=v*1.15*force*(1-(1-p)**2.2)+40; q=r*2.0*(1-p)
                if q<2: continue
                x,y=hx+math.cos(ang)*d,hy-math.sin(ang)*d+130*p*p; turn=ang+p*5
                pts=[(x+math.cos(turn+j*math.tau/3)*q,y+math.sin(turn+j*math.tau/3)*q) for j in range(3)]
                pygame.draw.polygon(canvas,PURPLE,moved(pts,3,4)); pygame.draw.polygon(canvas,ink if i%2 else self.colors[1],pts)
        if 0<=after<620:   # 狀聲字
            k=back_out(after/150)*(1-smooth((after-470)/150)); f=self.font(64+int(26*self.power))
            label=self.app.tr('啪！')
            body=f.render(label,True,SCORE); s=pygame.Surface((body.get_width()+12,body.get_height()+12),pygame.SRCALPHA); depth=f.render(label,True,(109,46,179))
            for d in range(7,0,-1): s.blit(depth,(d,d))
            s.blit(body,(0,0)); s=pygame.transform.rotozoom(s,10,max(.05,k)); canvas.blit(s,s.get_rect(center=(1070,262)))

    def draw_speed_lines(self,canvas,center):
        """停格瞬間從四周射向命中點的大色塊。"""
        for i in range(12):
            a=i/12*math.tau+.13; w=.035+.02*(i%3); near=250+30*(i%2); far=1100; P=lambda deg,r:(center[0]+math.cos(deg)*r,center[1]+math.sin(deg)*r)
            pygame.draw.polygon(canvas,mix((8,10,22),self.colors[0],.75),[P(a,near),P(a-w,far),P(a+w,far)])

    def draw_score(self,canvas,ms,size):
        if ms<self.COUNT: return
        t=clamp((ms-self.COUNT)/(self.COUNTED-self.COUNT)); shown=round(self.points*(1-(1-t)**2.2)) if t<1 else self.points
        f=self.font(50+int(22*t)); text=f'+{shown:,}'; color=BLUE_AURA[2] if self.level==5 and t>=1 else SCORE
        body=f.render(text,True,color); s=pygame.Surface((body.get_width()+10,body.get_height()+10),pygame.SRCALPHA)
        depth=f.render(text,True,(109,46,179))
        for d in range(5,0,-1): s.blit(depth,(d,d))
        s.blit(body,(0,0)); pop=back_out((ms-self.COUNT)/220)*(1+(.28*math.exp(-(ms-self.COUNTED)/85) if ms>=self.COUNTED else 0))
        if abs(pop-1)>.01: s=pygame.transform.rotozoom(s,0,max(.05,pop))
        y=min(self.LEFT[1]-self.aura_top(size) if size>2 else H,self.LEFT[1]-self.BODY_H-100)-56
        canvas.blit(s,s.get_rect(center=(max(self.LEFT[0],self.STAGE.x+24+s.get_width()/2),max(y,self.STAGE.y+52))))

    # ---- 每幀 ----
    def draw(self,canvas,ms):
        c=self.work; area=self.STAGE.inflate(16,16); c.blit(self.base,area.topleft,area)
        app=self.app; keep=app.canvas; app.canvas=c
        try: app.draw_frame(self.STAGE,(16,25,45))
        finally: app.canvas=keep
        c.set_clip(self.STAGE.inflate(-6,-6)); sec=ms/1000
        move=smooth((ms-self.MOVE)/(self.READY-self.MOVE)); after=ms-self.RELEASE; size=self.aura_size(ms)
        freeze=self.HIT<=ms<self.RELEASE; force=.35+.65*self.power
        charging=clamp((ms-self.CHARGE)/(self.CHARGED-self.CHARGE)) if ms<self.CHARGED else 1-move
        shiver=charging*(1+3*self.power)*math.sin(ms/11)
        foot=(lerp(self.CENTER[0],self.LEFT[0],move)+shiver,lerp(self.CENTER[1],self.LEFT[1],move))
        spot=(self.SNORER[0]-14,self.SNORER[1]-62)   # 命中點：頭頂
        if freeze: c.fill((8,10,22)); self.draw_speed_lines(c,spot)
        else:
            for x,y,r,p in self.stars: pygame.draw.circle(c,mix((16,25,45),(216,240,255),.45+.35*math.sin(sec*2+p)),(x,y),r)
            self.draw_bed(c,foot[0]-shiver,foot[1],(110,58,76))
        # 打呼者連床從右邊進來
        body=None; knock=math.exp(-after/320) if after>=0 else 0
        if ms>self.MOVE:
            sx,sy=self.SNORER; sx+=(1-move)*520
            dip=20*force*knock*abs(math.cos(after/90)) if after>=0 else 0   # 床被震得往下沉
            if not freeze: self.draw_bed(c,sx,sy+self.R+4+dip,(39,93,100))
            if ms>=self.HIT: self.draw_burst(c,spot,ms-self.HIT)
            squash=(.18+.24*force) if freeze else (.20*force*knock*math.cos(after/58) if after>=0 else .02*math.sin(sec*2.4))
            body=self.draw_snorer(c,(sx+34*force*knock*math.sin(after/50),sy+dip-46*force*knock*abs(math.sin(after/95))),squash)
            if after>=0 and self.level: self.draw_bump(c,body,back_out(after/200))
        # 打巴掌者
        lean=-smooth((ms-self.STRIKE)/90)*(1-smooth((after-500)/400)) if ms>=self.STRIKE else .5*smooth((ms-self.READY)/160)
        skew=-26*lean; crouch=.08*charging+(.06*smooth((ms-self.READY)/160) if ms<self.STRIKE else 0)
        self.draw_aura(c,foot,ms if not freeze else self.HIT,size,self.aura_colors(ms),skew)
        apex=self.draw_slapper(c,foot,crouch,skew)
        if not freeze:
            b=self.bubbles['mischief']; c.blit(b,b.get_rect(midtop=(foot[0]+skew-(18*move)+4,apex-104+3*math.sin(ms/470))))
            if body:
                b=self.bubbles['surprised' if after>=0 else 'sleep']; k=back_out((after-260)/220) if after>=0 else 1-smooth((ms-self.STRIKE)/60)
                if abs(k-1)>.01: b=pygame.transform.rotozoom(b,0,max(.01,k))
                if k>.05: c.blit(b,b.get_rect(midbottom=(body.centerx+5,body.y+4+3*math.sin(ms/470+1))))
        if ms>self.READY-160:   # 漂浮的手掌
            if ms>=self.STRIKE: self.draw_trail(c,96,self.hand_pose(min(ms,self.HIT))[1],1-smooth(after/300))
            pose=self.hand_pose(ms); self.draw_hand(c,pose); t=ms-self.STRIKE+330
            if 0<t<260:   # 砍下前指尖一閃（和星星的亮閃同一種十字）
                q=46*math.sin(t/260*math.pi); d=math.radians(pose[1]); x,y=pose[0][0]+math.cos(d)*108,pose[0][1]-math.sin(d)*108
                pygame.draw.polygon(c,(250,252,255),[(x,y-q),(x+q*.16,y-q*.16),(x+q,y),(x+q*.16,y+q*.16),(x,y+q),(x-q*.16,y+q*.16),(x-q,y),(x-q*.16,y-q*.16)])
        if ms>=self.HIT: self.draw_impact(c,spot,ms)
        self.draw_bar(c,ms); self.draw_score(c,ms,size); c.set_clip(None)
        amp=0
        for i in range(self.level):
            t=ms-self.crossed(i)
            if 0<=t<200: amp=max(amp,(2+i)*(1-t/200))
        if 0<=after<360: amp=(5+13*self.power)*(1-after/360)
        show=smooth(ms/self.FADE)*(1-smooth((ms-self.OUT)/(self.TOTAL-self.OUT)))
        panel=c.subsurface(area); spot=(area.x+round(amp*math.sin(ms/13)),area.y+round(amp*.7*math.cos(ms/17)+14*(1-show)))
        if show>=1: canvas.blit(self.base,(0,0)); canvas.blit(panel,spot); return
        if ms<self.OUT: canvas.blit(self.bright,(0,0))   # 淡出時 canvas 已是新的對戰畫面
        self.base.set_alpha(int(255*show)); canvas.blit(self.base,(0,0)); self.base.set_alpha(None)
        panel.set_alpha(int(255*show)); canvas.blit(panel,spot)
