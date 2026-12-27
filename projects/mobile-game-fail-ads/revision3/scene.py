"""Source-led documentary cut with publisher footage and actual article captures."""
from bisect import bisect_right
import json
from pathlib import Path
import re
import skia
from engine import Film, Item, SAMPLING, draw_text, paint, clamp

P=Path(__file__).resolve().parent
PAPER=(240,237,229)
INK=(24,28,29)
GREY=(91,98,98)
ACCENT=(158,62,39)


class Documentary(Item):
    def __init__(self,doc):
        super().__init__()
        self.doc=doc
        self.footage={row["name"]:row for row in json.loads((P/"footage.json").read_text())}

    def word(self,chapter,word):
        norm=lambda s:re.sub(r"[^a-z0-9]","",s.lower())
        return next(w["start"] for w in self.doc.seg[chapter]["words"] if norm(w["word"])==norm(word))

    def text(self,c,res,text,x,y,size=72,color=INK,role="labelm",align="left"):
        draw_text(c,res,text,x,y,size,font=role,rgb=color,align=align)

    def photo(self,c,res,key,x,y,w,h):
        c.drawImageRect(res.image(key),skia.Rect.MakeXYWH(x,y,w,h),SAMPLING)

    def result_excerpt(self,c,res,x,y,width):
        image=res.image("article-result.png")
        height=width*image.height()/image.width()
        c.drawImageRect(image,skia.Rect.MakeXYWH(x,y,width,height),SAMPLING)
        return height

    def frame_key(self,name,seconds):
        info=self.footage[name]
        index=min(info["frames"]-1,max(0,bisect_right(info["times"],seconds)-1))
        return f"footage/{name}-{index:03}.jpg"

    def source(self,c,res):
        c.drawRect(skia.Rect.MakeXYWH(-1850,780,3700,145),paint(PAPER))
        self.text(c,res,"Source: MondayOFF · Wanted Fish examples · 04 Aug 2023",-1730,840,51,GREY)
        self.text(c,res,"blog.mondayoff.me",-1730,905,49,GREY)

    def reaction(self,c,res,t):
        key=self.frame_key("failure",t if t<4.96 else .96)
        c.drawRect(skia.Rect.MakeXYWH(-1550,-900,1450,1818),paint((255,255,255)))
        self.photo(c,res,key,-1532,-882,1414,1772)
        # A close-up of the same source frame makes the missed shot readable.
        c.save()
        c.clipRect(skia.Rect.MakeXYWH(250,-640,1450,1080))
        self.photo(c,res,key,70,-1700,2600,3260)
        c.restore()
        self.text(c,res,"DETAIL" if t<4.96 else "FREEZE-FRAME DETAIL",250,-720,56,GREY)
        self.text(c,res,"Publisher's ad example",250,650,56,GREY)

    def comparison(self,c,res,t):
        self.text(c,res,"WANTED FISH",-1690,-880,110,INK,"label")
        for name,x,label,start in [
            ("success",-1510,"Catches the fish",self.word(2,"catches")),
            ("failure",300,"Misses the fish",self.word(2,"other"))]:
            key=self.frame_key(name,clamp((t-start)/4.95)*4.95)
            self.photo(c,res,key,x,-650,1120,1404)
            self.text(c,res,label,x,-710,62,INK,"label")

    def article(self,c,res,t):
        self.photo(c,res,"article-top.png",-1730,-1000,3460,2403)
        number=self.word(2,"60")
        if t>=number:
            image=res.image("article-result.png")
            height=2600*image.height()/image.width()
            c.drawRect(skia.Rect.MakeXYWH(-1640,-20,3280,height+360),paint((255,255,255)))
            self.result_excerpt(c,res,-1480,100,2600)
            progress=clamp((t-number)/.65)
            baseline=100+height+35
            c.drawLine(-1480,baseline,-1480+2600*progress,baseline,paint(ACCENT,.6,stroke=11))
            self.text(c,res,"Reported reduction in cost per install",-1480,baseline+105,65,INK)

    def limitations(self,c,res,t):
        self.text(c,res,"WHAT WE CAN VERIFY",-1690,-810,105,INK,"label")
        self.text(c,res,"A published comparison.",-1690,-570,90,INK,"label")
        height=self.result_excerpt(c,res,-1690,-395,1950)
        self.text(c,res,"The publisher's reported result",-1690,-395+height+80,55,GREY)
        if t>=self.word(3,"spending"):
            self.text(c,res,"Spending totals unavailable",-1690,80,78,INK)
        if t>=self.word(3,"setup"):
            self.text(c,res,"Full test setup unavailable",-1690,225,78,INK)
        if t>=self.word(3,"differ"):
            self.text(c,res,"The creatives also differ in presentation.",-1690,415,65,ACCENT)
        if t>=self.word(3,"measuring"):
            c.drawRect(skia.Rect.MakeXYWH(700,-650,1070,1180),paint((227,222,211)))
            self.text(c,res,"Ad spend",1235,-240,84,INK,"label","center")
            c.drawLine(830,-90,1640,-90,paint(INK,stroke=4))
            self.text(c,res,"Installs",1235,70,84,INK,"label","center")
            self.text(c,res,"Cost per install",1235,380,61,GREY,"labelm","center")

    def captions(self,c,res,t):
        segment=next((s for s in self.doc.seg.values() if s["start"]<=t<=s["end"]),None)
        if not segment:return
        words=segment["words"]
        index=max((i for i,w in enumerate(words) if w["start"]<=t),default=0)
        group=words[index//8*8:index//8*8+8]
        text=" ".join(w["word"] for w in group)
        c.drawRect(skia.Rect.MakeXYWH(-1850,935,3700,130),paint(PAPER,.98))
        self.text(c,res,text,0,1020,65,INK,"labelm","center")

    def draw(self,c,res,t):
        c.drawRect(skia.Rect.MakeXYWH(-2200,-1400,4400,2800),paint(PAPER))
        if t<self.doc.L(2):
            self.reaction(c,res,t)
        elif t<self.word(2,"publisher"):
            self.comparison(c,res,t)
        elif t<self.doc.L(3):
            self.article(c,res,t)
        else:
            self.limitations(c,res,t)
        if t>=self.doc.L(2):self.source(c,res)
        self.captions(c,res,t)


def build_film(doc):
    film=Film(doc.duration,fps=30,look="paper")
    film.items=[]
    film.look.update(grain=.003,glow=0,vignette=.04,curve=0,grade=(1,1,1))
    film.fade_in=.08
    film.fade_out=.45
    film.auto_cues=False
    film.auto_whoosh=False
    item=film.add(Documentary(doc))
    film.shot(0,0,0,1,strength=0)
    film.shot(doc.duration,0,0,1,strength=0)
    film.cue("tick",1.1,.12)
    film.cue("slide",doc.L(2),.12)
    film.cue("pencil",item.word(2,"60"),.18,dur=.7)
    return film
