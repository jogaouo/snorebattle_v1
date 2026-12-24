"""出牌小動畫：只在出牌方的畫面播放。

一般的牌（after_play=False）：動畫播放期間遊戲狀態完全不變，播完才真正執行出牌命令；
連線模式下播完才把出牌送給主機，所以對手畫面會停在出牌前的狀態直到動畫結束。
after_play=True 的牌（睡衣口袋）：照常立刻出牌、補牌，新畫面出來後才在出牌方畫面上播。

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
    preview_bonus=0  # 動畫期間額外顯示的預知範圍（秒）；遊戲畫面據此提前露出波形、把夢境雲畫在新位置
    after_play=False  # True：先照常出牌、補牌，等新的畫面出來後才播（對手畫面會立刻更新）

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

    def draw_under_cloud(self,canvas,t):
        """遊戲畫未知區域的雲之前呼叫；預設不畫。"""

    def draw(self,canvas,t):
        """t 從 0 到 1。預設：簡單的牌名淡入淡出（沒有專屬動畫的牌才會用到）。"""
        alpha=int(255*min(1.0,t*4,(1-t)*4))
        if alpha<=0: return
        font=self.app.assets.font(40)
        label=font.render(self.app.tr(self.definition['name']),True,(247,204,113))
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
    """預知夢：未知區域的雲中「即將看得到」的那一段，散成幾朵小雲往左右飄開、淡出，露出底下的波形。"""
    duration=1500
    preview_bonus=1

    def __init__(self,app,card,player):
        super().__init__(app,card,player)
        self.slice=None; self.right_part=None; self.clouds=[]
        old=getattr(app,'unknown_rect',None)
        if old is None: return
        old=pygame.Rect(old)
        split_x=old.left+round(self.preview_bonus*52)   # 新的雲左緣
        # 把目前的雲（不含羊）畫到透明圖層上
        layer=pygame.Surface(app.canvas.get_size(),pygame.SRCALPHA)
        saved=app.canvas; app.canvas=layer
        try: app.draw_unknown_cloud(old,sheep=False)
        finally: app.canvas=saved
        bounds=layer.get_bounding_rect()
        if bounds.width<=0: return
        cut=split_x+10
        # 要露出的那段舊雲：很快淡掉，換成小雲
        left=pygame.Rect(bounds.left,bounds.top,max(0,min(bounds.right,cut)-bounds.left),bounds.height)
        if left.width>0: self.slice=(layer.subsurface(left).copy(),left.topleft)
        # 新雲左緣右側的舊雲：蓋在新雲上迅速淡出，避免換形狀時跳一下
        if bounds.right>cut:
            r=pygame.Rect(cut,bounds.top,bounds.right-cut,bounds.height)
            self.right_part=(layer.subsurface(r).copy(),r.topleft)
        # 小雲：沿用遊戲的方角雲畫法，3 朵在基準線（波形 0 的那條線）附近散開
        rng=random.Random(card.uid)
        make=getattr(app,'_make_angular_cloud',None)
        geometry=getattr(app,'score_graph_geometry',None)
        base_y=geometry[4] if geometry else old.centery
        mid_x=left.left+left.width/2 if left.width>0 else old.left+26
        for i,(side,dy,dist) in enumerate(((-1,-20,120),(1,4,110),(-1,26,80))):
            w=round(rng.uniform(64,84)); h=round(w*rng.uniform(.42,.5))
            color=(233,237,245) if i%2 else (219,225,236)
            img=make(w,h,color,4,small=True) if make else radial(color,w,1.0)
            self.clouds.append(dict(img=img,pos=(mid_x+rng.uniform(-8,8),base_y+dy),side=side,
                                    dist=dist*rng.uniform(.9,1.1),delay=i*.06,bob=rng.uniform(3,5),
                                    phase=rng.uniform(0,math.tau)))

    def draw(self,canvas,t):
        for part,dur in ((self.right_part,.25),(self.slice,.2)):
            if part:
                img,pos=part
                img.set_alpha(int(255*(1-_smooth(t/dur))))
                canvas.blit(img,pos)

    def draw_under_cloud(self,canvas,t):
        """在夢境雲之前畫：往右飄的小雲會鑽到大雲後面。"""
        for c in self.clouds:
            k=_clamp((t-c['delay'])/(1-c['delay']))
            appear=_smooth(t/.2)
            e=_smooth(k)
            x=c['pos'][0]+c['side']*c['dist']*e
            y=c['pos'][1]+math.sin(k*math.pi*1.5+c['phase'])*c['bob']
            alpha=appear*(1-_smooth((k-.3)/.7))
            if alpha<=0.01: continue
            img=c['img']; img.set_alpha(int(255*alpha))
            canvas.blit(img,img.get_rect(center=(round(x),round(y))))


def octagon(rect,cut):
    l,t,r,b=rect.left,rect.top,rect.right-1,rect.bottom-1
    return [(l+cut,t),(r-cut,t),(r,t+cut),(r,b-cut),(r-cut,b),(l+cut,b),(l,b-cut),(l,t+cut)]


def flat_star(surface,center,size,color,width=0):
    """方角風格的四角星（實心、無漸層）。"""
    if size<1: return
    x,y=center; w=max(1,size*.3)
    pts=[(x,y-size),(x+w,y-w),(x+size,y),(x+w,y+w),(x,y+size),(x-w,y+w),(x-size,y),(x-w,y-w)]
    pygame.draw.polygon(surface,color,pts,width)


@card_animation('pocket')
class PocketAnimation(CardAnimation):
    """睡衣口袋：先照常補牌，再在多出來的那張牌上亮起方角霓虹外框、掃過一道亮光、跳出小星星。"""
    duration=900
    after_play=True
    hide_card=False
    NEON=(155,248,218); LIGHT=(132,216,210); DEPTH=(109,46,179); THEME=(146,180,255); STAR=(255,240,169)
    CARD_W,CARD_H=120,185

    def __init__(self,app,card,player):
        super().__init__(app,card,player)
        # 出完牌、補完牌後才建立：多出來的那張就是手牌最後一張。
        # 手牌超過 4 張時先自動捲到最後，讓那張牌一定看得到；沒抽到牌就不播。
        hand=app.game.players[player].hand if hasattr(app.game,'players') else []
        self.skip=not hand
        visible=4
        offset=max(0,len(hand)-visible)
        if hasattr(app,'hand_offset'): app.hand_offset=offset
        index=max(0,len(hand)-1-offset)
        viewport=app.hand_viewport() if hasattr(app,'hand_viewport') else pygame.Rect(295,566,610,195)
        self.slot=pygame.Rect(viewport.left+44+index*134,576,self.CARD_W,self.CARD_H)
        s=self.slot
        self.stars=[((s.right+4,s.top+18),11,.10),((s.left-6,s.top+70),8,.22),
                    ((s.right-6,s.bottom-10),9,.34),((s.left+16,s.bottom+6),7,.44)]

    def finished(self):
        return self.skip or super().finished()

    def draw(self,canvas,t):
        fade=1-_smooth((t-.7)/.3)
        if self.skip or fade<=0: return
        pop=_smooth(t/.22)
        grow=round(10*(1-pop))
        rect=self.slot.inflate(grow*2,grow*2)
        w,h=rect.width+10,rect.height+10
        layer=pygame.Surface((w,h),pygame.SRCALPHA)
        local=pygame.Rect(0,0,rect.width,rect.height)
        shape=octagon(local,12)
        # 卡面淡淡染上「功能」色，之後退掉露出真正的牌
        tint=pygame.Surface((w,h),pygame.SRCALPHA)
        pygame.draw.polygon(tint,(*self.THEME,int(80*(1-_smooth((t-.15)/.45)))),shape)
        layer.blit(tint,(0,0))
        # 一道硬邊亮光斜掃過卡面（裁在外框裡）
        k=_clamp((t-.12)/.5)
        if 0<k<1:
            band=pygame.Surface((w,h),pygame.SRCALPHA)
            x=-60+k*(local.width+120)
            pygame.draw.polygon(band,(255,255,255,95),[(x,local.height),(x+22,local.height),(x+22+60,0),(x+60,0)])
            pygame.draw.polygon(band,(255,255,255,60),[(x+30,local.height),(x+36,local.height),(x+36+60,0),(x+30+60,0)])
            mask=pygame.Surface((w,h),pygame.SRCALPHA); pygame.draw.polygon(mask,(255,255,255,255),shape)
            band.blit(mask,(0,0),special_flags=pygame.BLEND_RGBA_MULT)
            layer.blit(band,(0,0))
        # 方角霓虹外框：紫色厚度往右下偏，再疊亮色外框與兩端高光
        for off in (4,2):
            pygame.draw.lines(layer,self.DEPTH,True,[(x+off,y+off) for x,y in shape],2)
        pygame.draw.lines(layer,self.NEON,True,shape,3)
        top,bottom=0,local.height-1
        for y in (top,bottom):
            pygame.draw.line(layer,(255,255,255),(12+5,y),(12+30,y),2)
            pygame.draw.line(layer,(255,255,255),(local.width-12-30,y),(local.width-12-5,y),2)
        layer.set_alpha(int(255*pop*fade))
        canvas.blit(layer,rect.topleft)
        # 小星星依序跳出再縮回
        for pos,size,delay in self.stars:
            q=_clamp((t-delay)/.4)
            if 0<q<1:
                sz=size*math.sin(q*math.pi)
                flat_star(canvas,(pos[0]+2,pos[1]+2),sz,self.DEPTH)
                flat_star(canvas,pos,sz,self.STAR)


def create(app,card,player):
    cls=ANIMATIONS.get(card.definition)
    return cls(app,card,player) if cls else None
