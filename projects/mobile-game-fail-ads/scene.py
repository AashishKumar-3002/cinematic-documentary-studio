"""Opening workprint using cinematic-film with original game and evidence graphics."""
import math
import skia
from engine import Film, Item, draw_text, paint, clamp, ease_in_out

BG = (13, 20, 29)
PANEL = (23, 35, 47)
WHITE = (242, 240, 228)
MUTED = (149, 169, 181)
CYAN = (96, 204, 226)
LIME = (201, 233, 129)
RED = (244, 120, 104)


def rounded(c, x, y, w, h, rgb, radius=24, stroke=None, alpha=1):
    rect = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x,y,w,h),radius,radius)
    c.drawRRect(rect, paint(rgb,alpha,stroke=stroke))


class Opening(Item):
    def __init__(self, doc):
        super().__init__()
        self.doc = doc

    def word(self, line, word):
        for entry in self.doc.seg[line].get("words", []):
            if entry["word"].strip(".,?!").lower() == word.lower():
                return entry["start"]
        raise ValueError("Missing aligned word " + str(line) + " " + word)

    def txt(self,c,res,text,x,y,size=72,rgb=WHITE,role="label",align="left",alpha=1):
        return draw_text(c,res,text,x,y,size,font=role,rgb=rgb,align=align,a=alpha)

    def person(self,c,x,y,rgb,phase,size=1):
        c.save()
        c.translate(x,y)
        c.scale(size,size)
        c.drawCircle(0,-25,12,paint(rgb))
        c.drawLine(0,-9,0,26,paint(rgb,stroke=17))
        step=math.sin(phase)*12
        c.drawLine(0,0,-19,13+step,paint(rgb,stroke=10))
        c.drawLine(0,0,19,13-step,paint(rgb,stroke=10))
        c.drawLine(-2,23,-13,49+step,paint(rgb,stroke=11))
        c.drawLine(2,23,13,49-step,paint(rgb,stroke=11))
        c.restore()

    def gate(self,c,res,x,label,active):
        rounded(c,x-190,-210,380,190,LIME if active else PANEL,24)
        rounded(c,x-190,-210,380,190,LIME if active else MUTED,24,stroke=5)
        self.txt(c,res,label,x,-76,145,BG if active else WHITE,"cond","center")

    def game(self,c,res,t):
        L=self.doc.L
        rounded(c,-1500,-900,1180,1740,(7,12,18),50)
        rounded(c,-1460,-860,1100,1660,PANEL,30)
        self.txt(c,res,"REACH 20 TO CLEAR", -910,-755,63,MUTED,"cond","center")
        path=skia.Path()
        path.moveTo(-1390,640)
        path.lineTo(-1280,-610)
        path.lineTo(-520,-610)
        path.lineTo(-430,640)
        path.close()
        c.drawPath(path,paint((31,49,61)))
        for i in range(8):
            y=-550+i*160+((t*65)%160)
            c.drawLine(-915,y,-915,y+60,paint((74,95,106),.5,stroke=5))
        move=clamp((t-self.word(6,"left"))/.85)
        march=clamp((t-L(7))/(max(.1,self.doc.E(7)-L(7))))
        count=15 if t>=L(7) else 10
        x=-910-220*ease_in_out(move)
        y=430-480*ease_in_out(move)-430*march
        for i in range(20):
            self.person(c,-1220+(i%5)*140,-615+(i//5)*78,RED,t*5+i,.7)
        self.gate(c,res,-1170,"+5",False)
        self.gate(c,res,-650,"×2",t>=L(4))
        for i in range(count):
            self.person(c,x+(i%5-2)*56,y+(i//5)*82,CYAN,t*9+i,.78)
        self.txt(c,res,str(count),x,y+265,120,CYAN,"cond","center")
        if L(5)<=t<L(6):
            rounded(c,-865,-245,430,260,LIME,30,stroke=5)
        if L(6)<=t<L(8):
            pointer_x=-750-400*ease_in_out(move)
            c.drawCircle(pointer_x,150-230*move,30,paint(WHITE,stroke=7))
            c.drawCircle(pointer_x,150-230*move,8,paint(WHITE))
        if t>=L(8):
            rounded(c,-1395,-50,970,340,BG,22,alpha=.94)
            self.txt(c,res,"DEFEAT",-910,110,165,RED,"cond","center")
            self.txt(c,res,"TRY AGAIN",-910,230,64,MUTED,"labelm","center")
        self.txt(c,res,"Original demonstration",-910,755,54,MUTED,"labelm","center")
        return count

    def opening_copy(self,c,res,t):
        L=self.doc.L
        if t<L(3):
            self.txt(c,res,"THE OTHER",40,-300,195,WHITE,"cond")
            self.txt(c,res,"GATE.",40,-85,235,LIME,"cond")
        elif t<L(6):
            self.txt(c,res,"10 + 5 = 15",40,-320,175,MUTED,"cond")
            if t>=L(4):
                self.txt(c,res,"10 × 2 = 20",40,-100,195,LIME,"cond")
        elif t<L(10):
            self.txt(c,res,"15" if t>=L(7) else "10",40,-270,360,CYAN,"cond")
            self.txt(c,res,"RUNNERS",445,-275,94,MUTED,"cond")
            self.txt(c,res,"20",40,110,360,RED,"cond")
            self.txt(c,res,"ENEMIES",445,100,94,MUTED,"cond")
        else:
            self.txt(c,res,"WHY LOSE",40,-300,205,WHITE,"cond")
            self.txt(c,res,"ON PURPOSE?",40,-70,205,LIME,"cond")
            self.txt(c,res,"A game-advertising investigation",45,170,65,MUTED,"labelm")
            if t>=L(12):
                self.txt(c,res,"MONDAYOFF",45,470,94,WHITE,"cond")
                self.txt(c,res,"Publisher report · 2023",45,575,62,MUTED,"labelm")

    def fish(self,c,x,y,caught,progress):
        progress=ease_in_out(clamp(progress))
        c.drawLine(x-290,y+170,x+280,y+170,paint(CYAN,.5,stroke=5))
        rise=progress*140 if caught else 0
        c.save()
        c.translate(0,-rise)
        c.drawOval(skia.Rect.MakeXYWH(x-55,y+40,160,76),paint(CYAN))
        tail=skia.Path()
        tail.moveTo(x+100,y+77)
        tail.lineTo(x+155,y+30)
        tail.lineTo(x+155,y+125)
        tail.close()
        c.drawPath(tail,paint(CYAN))
        c.drawCircle(x-20,y+70,7,paint(BG))
        c.restore()
        target=x if caught else x-190*progress
        end_y=y+65-rise if caught else y+65
        c.drawLine(x-260,y-100,target,end_y,paint(WHITE,stroke=5))
        c.drawCircle(target,end_y,20,paint(LIME if caught else RED,stroke=5))

    def evidence(self,c,res,t):
        L=self.doc.L
        self.txt(c,res,"WANTED FISH",-1650,-750,125,WHITE,"cond")
        self.txt(c,res,"Two creatives described by the publisher",-1650,-630,63,MUTED,"labelm")
        chart_time=self.word(18,"sixty")
        if t<chart_time:
            self.fish(c,-940,-80,True,(t-self.word(16,"catches"))/1.2)
            self.fish(c,830,-80,False,(t-self.word(17,"then"))/1.2)
            self.txt(c,res,"QUICK CATCH",-940,-270,96,LIME,"cond","center")
            self.txt(c,res,"MISSED CATCH",830,-270,96,RED,"cond","center")
            if t>=L(17):
                c.drawCircle(630,0,160,paint(RED,.45,stroke=5))
            self.txt(c,res,"Illustrations based on the publisher's descriptions",0,570,58,MUTED,"labelm","center")
        else:
            self.txt(c,res,"REPORTED COST PER INSTALL",-1650,-370,90,WHITE,"cond")
            self.txt(c,res,"Quick catch",-1550,-155,56,MUTED,"labelm")
            self.txt(c,res,"Missed catch",-1550,145,56,LIME,"labelm")
            p=ease_in_out(clamp((t-chart_time)/.8))
            c.drawRect(skia.Rect.MakeXYWH(-1550,-100,1100,170),paint(MUTED))
            c.drawRect(skia.Rect.MakeXYWH(-1550,200,1100*(1-.6*p),170),paint(LIME))
            self.txt(c,res,"100",-350,35,130,WHITE,"cond")
            self.txt(c,res,str(round(100-60*p)),-950+660*(1-p),335,130,LIME,"cond")
            if t<L(21):
                self.txt(c,res,"−60%",620,220,340,LIME,"cond")
            else:
                self.txt(c,res,"NOT PUBLISHED",570,-155,77,RED,"cond")
                for index,(label,anchor) in enumerate([
                    ("Spend totals","totals"),("Audience sizes","sizes"),("Full test setup","setup")]):
                    if t>=self.word(21,anchor):
                        self.txt(c,res,label,575,-20+index*125,65,WHITE,"labelm")
            self.txt(c,res,"Relative index · successful version = 100",-1550,550,58,MUTED,"labelm")
            if t>=L(19):
                self.txt(c,res,"PUBLISHER-REPORTED",520,470,70,RED,"cond")
            if t>=L(21):
                if t>=L(22):
                    self.txt(c,res,"The creatives also differ in presentation",-1550,680,54,MUTED,"labelm")
        self.txt(c,res,"MondayOFF · 04 Aug 2023 · blog.mondayoff.me",-1650,765,57,MUTED,"labelm")

    def captions(self,c,res,t):
        active=next((s for s in self.doc.seg.values() if s["start"]<=t<=s["end"]),None)
        if not active:
            return
        words=active["words"]
        index=max((i for i,w in enumerate(words) if w["start"]<=t),default=0)
        group=words[(index//9)*9:(index//9+1)*9]
        text=" ".join(w["word"] for w in group)
        # Caption strip is outside the game and evidence areas.
        rounded(c,-1770,870,3540,145,BG,16,alpha=.96)
        self.txt(c,res,text,0,968,66,WHITE,"labelm","center")

    def draw(self,c,res,t):
        c.drawRect(skia.Rect.MakeXYWH(-2200,-1300,4400,2600),paint(BG))
        c.drawLine(-1720,-990,1720,-990,paint(MUTED,.25,stroke=2))
        self.txt(c,res,"WHY MOBILE GAME ADS LOSE ON PURPOSE",-1720,-930,52,MUTED,"labelm")
        if t<self.doc.L(15):
            self.game(c,res,t)
            self.opening_copy(c,res,t)
        else:
            self.evidence(c,res,t)
        self.captions(c,res,t)


def build_film(doc):
    duration=min(doc.duration,doc.L(26))
    film=Film(duration,fps=30,look="night")
    film.items=[]
    film.look.update(grain=.004,glow=0,vignette=.12,curve=.05,grade=(1,1,1))
    film.fade_in=.12
    film.fade_out=.6
    film.auto_cues=False
    film.auto_whoosh=False
    item=film.add(Opening(doc))
    film.shot(0,0,0,1,strength=0)
    film.shot(duration,0,0,1,strength=0)
    for line,word,kind,gain in [(3,"five","tick",.16),(4,"doubles","pop",.2),
                                (6,"left","tick",.3),(8,"Defeat","impact",.2),
                                (13,"numbers","slide",.18),(18,"sixty","impact",.24)]:
        film.cue(kind,item.word(line,word),gain)
    return film
