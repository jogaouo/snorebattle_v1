"""出牌小動畫：只在出牌方的畫面播放。

動畫播放期間遊戲狀態完全不變（不換人、不落點、鏡頭不動），播完才真正執行出牌命令；
連線模式下播完才把出牌送給主機，所以對手畫面會停在出牌前的狀態直到動畫結束。

新增某張牌的動畫：繼承 CardAnimation，用 @card_animation('卡牌 id') 註冊，改寫 draw()。
"""
import math
import random
import pygame

ANIMATIONS={}


def card_animation(card_id):
    def register(cls):
        ANIMATIONS[card_id]=cls
        return cls
    return register


class CardAnimation:
    duration=1500  # 毫秒，建議 1000～2000
    hide_card=True  # 動畫一開始就在出牌方自己的手牌中藏起這張牌（對手畫面不受影響）

    def __init__(self,app,card,player):
        self.app=app
        self.card=card            # 被打出的那張牌（狀態上仍在手牌中，動畫結束才離開）
        self.card_uid=card.uid
        self.player=player        # 出牌方
        self.definition=app.game.catalog[card.definition]
        self.started=pygame.time.get_ticks()

    def progress(self):
        return min(1.0,(pygame.time.get_ticks()-self.started)/max(1,self.duration))

    def finished(self):
        return self.progress()>=1.0

    def draw(self,canvas,t):
        """t 從 0 到 1。預設：暫用的簡單牌名淡入淡出，之後由各卡牌的動畫取代。"""
        alpha=int(255*min(1.0,t*4,(1-t)*4))
        if alpha<=0: return
        font=self.app.assets.font(40)
        label=font.render(self.definition['name'],True,(247,204,113))
        layer=pygame.Surface((label.get_width()+80,label.get_height()+40),pygame.SRCALPHA)
        pygame.draw.rect(layer,(20,28,45,220),layer.get_rect(),border_radius=18)
        layer.blit(label,(40,20))
        layer.set_alpha(alpha)
        canvas.blit(layer,layer.get_rect(center=(640,300)))


def _clamp(v): return max(0.0,min(1.0,v))
def _smooth(t):
    t=_clamp(t); return t*t*(3-2*t)


_GRADIENTS={}
def radial(color,size,power=2.0):
    """柔邊圓形：中心不透明、往外漸透明。先畫 64px 再放大，邊緣平滑。"""
    key=(color,power)
    if key not in _GRADIENTS:
        base=pygame.Surface((64,64),pygame.SRCALPHA)
        for y in range(64):
            for x in range(64):
                d=math.hypot(x-31.5,y-31.5)/32
                a=0 if d>=1 else int(255*(1-d)**power)
                base.set_at((x,y),(*color,a))
        _GRADIENTS[key]=base
    return pygame.transform.smoothscale(_GRADIENTS[key],(max(1,int(size)),)*2)


@card_animation('forecast')
class ForecastAnimation(CardAnimation):
    """預知夢：雲霧從畫面外四周聚集、蓋住整個畫面，停留一下後透出微微閃爍的光芒，霧再往外散開。"""
    duration=2000
    FOG=(205,200,235)
    LIGHT=(255,238,175)
    W,H=1280,840

    def __init__(self,app,card,player):
        super().__init__(app,card,player)
        self.center=self.W/2,self.H/2
        # 光芒從未知區域（打呼者做夢數羊的雲）中央透出；沒有時用波形區中央
        self.light_at=pygame.Rect(getattr(app,'unknown_rect',None) or getattr(app,'graph_rect',None) or (40,120,1200,300)).center
        cx,cy=self.center
        rng=random.Random(card.uid)
        ends=[((i+.5)/7*self.W+rng.uniform(-50,50),(j+.5)/5*self.H+rng.uniform(-40,40))
              for i in range(7) for j in range(5)]
        ends+=[(rng.uniform(0,self.W),rng.uniform(0,self.H)) for _ in range(10)]
        self.puffs=[]
        for ex,ey in ends:
            dx,dy=ex-cx,ey-cy
            if abs(dx)+abs(dy)<1: dx=rng.uniform(-1,1)
            angle=math.atan2(dy,dx)
            ux,uy=math.cos(angle),math.sin(angle)
            self.puffs.append(dict(end=(ex,ey),dir=(ux,uy),angle=angle,
                                   come=rng.uniform(800,1000),go=rng.uniform(900,1150),
                                   delay=rng.uniform(0,.1),swirl=rng.uniform(-.12,.12),
                                   sprite=radial(self.FOG,rng.uniform(190,280),2.0),
                                   alpha=rng.uniform(.55,.8)))
        self.sparks=[dict(angle=rng.uniform(0,math.tau),speed=rng.uniform(160,460),
                          delay=rng.uniform(0,.12),size=rng.uniform(3,7)) for _ in range(30)]
        # 霧與光芒都很柔，先畫在半解析度圖層再放大，省下大量運算
        self.layer=pygame.Surface((self.W//2,self.H//2),pygame.SRCALPHA)
        self.rays=self._make_rays(rng)
        self.glow=radial(self.LIGHT,560,2.2)
        self.core=radial((255,252,235),150,2.0)
        self.spark=radial((255,248,215),24,1.0)
        self.veil=pygame.Surface((self.W,self.H)); self.veil.fill((10,12,30))
        self.mist=pygame.Surface((self.W,self.H)); self.mist.fill((150,145,185))

    def _make_rays(self,rng,size=560):
        """柔和光束：先在大圖上畫細長光束，再縮小放大模糊，邊緣不會有鋸齒。"""
        big=size*2
        rays=pygame.Surface((big,big),pygame.SRCALPHA)
        c=big/2
        for i in range(18):
            a=i/18*math.tau+rng.uniform(-.1,.1)
            width=rng.uniform(.012,.03)
            length=c*rng.uniform(.55,.95)
            points=[(c,c),(c+math.cos(a-width)*length,c+math.sin(a-width)*length),
                    (c+math.cos(a+width)*length,c+math.sin(a+width)*length)]
            pygame.draw.polygon(rays,(*self.LIGHT,int(rng.uniform(110,200))),points)
        mask=radial((255,255,255),big,1.8)
        rays.blit(mask,(0,0),special_flags=pygame.BLEND_RGBA_MULT)
        soft=pygame.transform.smoothscale(rays,(size//4,size//4))
        soft=pygame.transform.smoothscale(soft,(size,size))
        sharp=pygame.transform.smoothscale(rays,(size,size))
        sharp.set_alpha(110)
        soft.blit(sharp,(0,0))
        return soft

    def blit_center(self,canvas,sprite,pos,alpha):
        if alpha<=0.004: return
        sprite.set_alpha(int(255*_clamp(alpha)))
        canvas.blit(sprite,sprite.get_rect(center=(int(pos[0]),int(pos[1]))))

    def draw(self,canvas,t):
        cx,cy=self.center
        # 0～0.42 雲霧從畫面外聚集並蓋滿畫面；0.42～0.6 停留翻湧；0.58 起光芒閃現、霧往外散出畫面
        cover=_smooth(t/.42)
        spread=_smooth((t-.6)/.4)
        self.veil.set_alpha(int(110*_smooth(t/.3)*(1-spread)))
        canvas.blit(self.veil,(0,0))
        # 底層薄霧，確保霧最濃時整個畫面都被蓋住、沒有空隙
        self.mist.set_alpha(int(195*_smooth((t-.18)/.24)*(1-_smooth((t-.58)/.3))))
        canvas.blit(self.mist,(0,0))
        light=_smooth((t-.58)/.14)*(1-_smooth((t-.8)/.2))
        layer=self.layer; layer.fill((0,0,0,0))
        for p in self.puffs:
            g=_smooth((t-p['delay'])/(.42-p['delay']))
            ux,uy=p['dir']; ex,ey=p['end']
            d=p['come']*(1-g)+p['go']*spread
            breathe=math.sin(t*14+p['angle']*3)*8*_smooth((t-.3)/.15)
            x=ex+ux*(d+breathe); y=ey+uy*(d+breathe)
            a=p['swirl']*t; dx,dy=x-cx,y-cy
            x,y=cx+dx*math.cos(a)-dy*math.sin(a),cy+dx*math.sin(a)+dy*math.cos(a)
            alpha=p['alpha']*(.35+.65*cover)*(1-.6*spread)
            self.blit_center(layer,p['sprite'],(x/2,y/2),alpha)
        # 光：亮度較低，帶一點閃爍，從霧中透出
        if light>0:
            ms=t*self.duration
            flicker=.72+.18*math.sin(ms/38)+.10*math.sin(ms/17+1.3)
            scale=.55+.6*_smooth((t-.58)/.42)
            rays=pygame.transform.rotozoom(self.rays,t*24,scale)
        canvas.blit(pygame.transform.smoothscale(layer,(self.W,self.H)),(0,0))
        if light>0:
            self.blit_center(canvas,self.glow,self.light_at,light*.45*flicker)
            self.blit_center(canvas,rays,self.light_at,light*.55*flicker)
            self.blit_center(canvas,self.core,self.light_at,light*.7*flicker)
        for s in self.sparks:
            k=_clamp((t-.6-s['delay'])/.38)
            if k<=0 or k>=1: continue
            d=s['speed']*_smooth(k)
            lx,ly=self.light_at
            pos=(lx+math.cos(s['angle'])*d,ly+math.sin(s['angle'])*d*.7)
            twinkle=.5+.5*math.sin(t*self.duration/45+s['angle']*7)
            self.blit_center(canvas,self.spark,pos,(1-k)*.8*twinkle)


def star(surface,center,size,color,alpha):
    """四角星閃光。"""
    if alpha<=0.01 or size<1: return
    x,y=center; w=size*.28
    layer=pygame.Surface((int(size*2+4),)*2,pygame.SRCALPHA); c=size+2
    pts=[(c,c-size),(c+w,c-w),(c+size,c),(c+w,c+w),(c,c+size),(c-w,c+w),(c-size,c),(c-w,c-w)]
    pygame.draw.polygon(layer,(*color,255),pts)
    layer.set_alpha(int(255*_clamp(alpha)))
    surface.blit(layer,(x-c,y-c))


@card_animation('pocket')
class PocketAnimation(CardAnimation):
    """睡衣口袋：睡衣出現→左胸口袋冒出閃亮卡牌→卡牌以中心旋轉飛到手牌區。"""
    duration=2000
    SHIRT=(166,170,178); SHIRT_DARK=(118,122,132)
    TRIM=(196,199,206); GOLD=(247,204,113)
    CARD_W,CARD_H=120,185

    def __init__(self,app,card,player):
        super().__init__(app,card,player)
        self.center=(640,330)
        # 飛到出牌後那張新牌實際出現的位置：上限 +1 後補滿，最後一張的索引等於原本的上限
        try: limit=app.game.stat('hand_limit',player)
        except Exception: limit=3
        index=max(0,min(int(limit),3))  # 手牌一次顯示 4 張
        self.target=getattr(app,'card_anim_hand_target',None) or (249+index*134+60,576+92)
        self.shirt=self._make_shirt()
        self.face=self._make_card()
        self.halo=radial((255,226,140),230,1.6)
        # 卡牌左胸口袋：穿的人的左胸＝畫面右側
        self.pocket_rect=pygame.Rect(0,0,66,58)
        self.pocket_rect.center=(self.center[0]+52,self.center[1]-8)
        rng=random.Random(card.uid)
        self.twinkles=[dict(dx=rng.uniform(-90,90),dy=rng.uniform(-120,110),phase=rng.uniform(0,6.3),
                            size=rng.uniform(6,13)) for _ in range(9)]
        self.trail=[dict(phase=rng.uniform(0,6.3),off=rng.uniform(-30,30)) for _ in range(10)]

    def _make_shirt(self):
        w,h=320,300
        s=pygame.Surface((w,h),pygame.SRCALPHA)
        body=[(70,40),(125,22),(195,22),(250,40),(318,105),(272,150),(250,128),(250,292),(70,292),(70,128),(48,150),(2,105)]
        pygame.draw.polygon(s,self.SHIRT,body)
        pygame.draw.polygon(s,self.SHIRT_DARK,body,4)
        # 領口與前襟
        pygame.draw.polygon(s,self.TRIM,[(125,22),(160,70),(195,22),(185,20),(160,52),(135,20)])
        pygame.draw.polygon(s,self.TRIM,[(125,22),(160,70),(118,74),(108,30)])
        pygame.draw.polygon(s,self.TRIM,[(195,22),(160,70),(202,74),(212,30)])
        pygame.draw.line(s,self.SHIRT_DARK,(160,70),(160,292),3)
        for y in (110,160,210,258):
            pygame.draw.circle(s,self.TRIM,(150,y),6); pygame.draw.circle(s,self.SHIRT_DARK,(150,y),6,2)
        # 袖口與下擺滾邊
        pygame.draw.line(s,self.TRIM,(318,105),(272,150),8); pygame.draw.line(s,self.TRIM,(2,105),(48,150),8)
        pygame.draw.line(s,self.TRIM,(70,288),(250,288),8)
        return s

    def _make_card(self):
        w,h=self.CARD_W,self.CARD_H
        s=pygame.Surface((w,h),pygame.SRCALPHA)
        for y in range(h):
            k=y/h
            pygame.draw.line(s,(int(92+60*k),int(84+40*k),int(160-20*k)),(0,y),(w,y))
        mask=pygame.Surface((w,h),pygame.SRCALPHA); pygame.draw.rect(mask,(255,255,255,255),(0,0,w,h),border_radius=14)
        s.blit(mask,(0,0),special_flags=pygame.BLEND_RGBA_MIN)
        pygame.draw.rect(s,self.GOLD,(0,0,w,h),5,border_radius=14)
        pygame.draw.rect(s,(255,236,180),(8,8,w-16,h-16),1,border_radius=10)
        return s

    def _shine(self,card,k):
        """斜向掃過的亮光。"""
        w,h=card.get_size()
        band=pygame.Surface((w,h),pygame.SRCALPHA)
        x=-w+k*(w*2.5)
        pygame.draw.polygon(band,(255,255,255,120),[(x,h),(x+28,h),(x+28+h*.5,0),(x+h*.5,0)])
        mask=pygame.Surface((w,h),pygame.SRCALPHA)
        pygame.draw.rect(mask,(255,255,255,255),(0,0,w,h),border_radius=14)
        band.blit(mask,(0,0),special_flags=pygame.BLEND_RGBA_MULT)
        card.blit(band,(0,0))

    def draw(self,canvas,t):
        cx,cy=self.center
        ms=t*self.duration
        # 睡衣：0～0.18 彈出；0.62～0.85 淡出
        pop=_clamp(t/.18)
        scale=.6+.4*_smooth(pop)+.06*math.sin(pop*math.pi)
        shirt_alpha=_smooth(pop)*(1-_smooth((t-.62)/.23))
        shirt=pygame.transform.rotozoom(self.shirt,0,scale) if abs(scale-1)>.01 else self.shirt
        if shirt_alpha>0:
            shirt.set_alpha(int(255*shirt_alpha))
            canvas.blit(shirt,shirt.get_rect(center=(cx,cy+20)))
        # 卡牌：0.22～0.48 從口袋往上冒出；0.48～0.58 在口袋上方閃亮；0.58～1 旋轉飛向手牌區
        pocket=self.pocket_rect
        rise=_smooth((t-.22)/.26)
        fly=_smooth((t-.58)/.4)
        card_scale=.42+.2*rise+.38*fly
        start=(pocket.centerx,pocket.top+35-95*rise)
        tx,ty=self.target
        arc=-120*math.sin(fly*math.pi)
        pos=(start[0]+(tx-start[0])*fly,start[1]+(ty-start[1])*fly+arc)
        angle=-360*fly
        if t>.22:
            face=self.face.copy()
            self._shine(face,(ms%650)/650)
            card=pygame.transform.rotozoom(face,angle,card_scale)
            card.set_alpha(int(255*(1-_smooth((t-.93)/.07))))
            rect=card.get_rect(center=(int(pos[0]),int(pos[1])))
            halo=_smooth((t-.3)/.15)*(1-_smooth((t-.88)/.12))*(.55+.2*math.sin(ms/55))
            if halo>0:
                self.halo.set_alpha(int(255*_clamp(halo)))
                canvas.blit(self.halo,self.halo.get_rect(center=rect.center))
            if fly<=0:
                # 還在口袋裡：只畫口袋上緣以上的部分
                clip=canvas.get_clip()
                canvas.set_clip(pygame.Rect(0,0,canvas.get_width(),pocket.top+4).clip(clip))
                canvas.blit(card,rect); canvas.set_clip(clip)
            else: canvas.blit(card,rect)
            # 閃亮小星星
            bling=_smooth((t-.3)/.15)*(1-_smooth((t-.9)/.1))
            for tw in self.twinkles:
                a=bling*(.5+.5*math.sin(ms/70+tw['phase']))
                sp=card_scale
                star(canvas,(pos[0]+tw['dx']*sp,pos[1]+tw['dy']*sp),tw['size']*(.6+.4*a),(255,246,200),a)
            for i,tr in enumerate(self.trail):
                k=fly-(i+1)*.035
                if fly<=0 or k<=0: continue
                px=start[0]+(tx-start[0])*k; py=start[1]+(ty-start[1])*k-120*math.sin(k*math.pi)+tr['off']*.3
                a=(1-i/len(self.trail))*.8*(.5+.5*math.sin(ms/60+tr['phase']))*(1-_smooth((t-.9)/.1))
                star(canvas,(px+tr['off'],py),7*(1-i/12),(255,236,170),a)
        # 口袋（畫在卡牌前面，卡牌像是從裡面冒出來）
        if shirt_alpha>0:
            layer=pygame.Surface(pocket.size,pygame.SRCALPHA)
            w,h=pocket.size
            pygame.draw.rect(layer,self.SHIRT,(0,6,w,h-6),border_bottom_left_radius=12,border_bottom_right_radius=12)
            pygame.draw.rect(layer,self.SHIRT_DARK,(0,6,w,h-6),3,border_bottom_left_radius=12,border_bottom_right_radius=12)
            pygame.draw.rect(layer,self.TRIM,(0,0,w,12),border_radius=4)
            pygame.draw.rect(layer,self.SHIRT_DARK,(0,0,w,12),2,border_radius=4)
            pc=(cx+(pocket.centerx-cx)*scale,cy+20+(pocket.centery-cy-20)*scale)
            if abs(scale-1)>.01: layer=pygame.transform.rotozoom(layer,0,scale)
            layer.set_alpha(int(255*shirt_alpha))
            canvas.blit(layer,layer.get_rect(center=(int(pc[0]),int(pc[1]))))


def create(app,card,player):
    cls=ANIMATIONS.get(card.definition)
    return cls(app,card,player) if cls else None
