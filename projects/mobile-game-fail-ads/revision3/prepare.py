"""Prepare a source-led replacement sample while preserving the approved v2 files."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

P=Path(__file__).resolve().parent
EPISODE=P.parent
ROOT=EPISODE.parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from studio_runtime import find_tool
os.environ["HF_HOME"]=str(ROOT/".cache/huggingface")
os.environ["PLAYWRIGHT_BROWSERS_PATH"]=str(ROOT/".cache/playwright")

TAKES=[
    ("reaction",.96,.30,"Oh, come on! You had it.\n\nThat shot looked easy. And if you're already thinking, give me the controls... you're seeing the bet behind these ads."),
    ("comparison",.92,.38,"Here are two ads for the same game, Wanted Fish. One catches the fish. The other makes you wait, then misses.\n\nThe publisher, MondayOFF, says the version that missed cut its cost per install by sixty percent.\n\nSo why would an ad that ends badly do better?"),
    ("limits",.89,.46,"First, a limit on that number. It's the publisher's report. We don't have the spending totals or the full test setup, and the two ads differ in presentation.\n\nBut we can follow the incentive. The company is measuring how much it spends to get someone to install.")
]


def assets():
    from PIL import Image
    for folder in ["audio","out","fonts","assets/prep/footage"]:
        (P/folder).mkdir(parents=True,exist_ok=True)
    for file in (EPISODE/"fonts").iterdir():
        target=P/"fonts"/file.name
        if not target.exists():
            shutil.copyfile(file,target)
    manifest=[]
    for index,name in [(0,"success"),(1,"failure")]:
        source=ROOT/"research/mobile-game-fail-ads"/f"fish-{index}.gif"
        im=Image.open(source)
        times=[]
        elapsed=0.
        for i in range(im.n_frames):
            im.seek(i)
            path=P/"assets/prep/footage"/f"{name}-{i:03}.jpg"
            # Remove the publisher's decorative phone frame while retaining the gameplay.
            im.convert("RGB").crop((30,193,440,707)).save(path,quality=94)
            times.append(elapsed)
            elapsed+=im.info.get("duration",40)/1000
        manifest.append(dict(name=name,frames=im.n_frames,times=times,seconds=elapsed,
                             source=str(source.relative_to(ROOT)),crop=[30,193,440,707]))
    (P/"footage.json").write_text(json.dumps(manifest,indent=2),encoding="utf8")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as browser:
        engine=browser.chromium.launch(headless=True)
        page=engine.new_page(viewport={"width":1440,"height":1000},device_scale_factor=4)
        page.goto("https://blog.mondayoff.me/Why-do-mobile-game-ads-often-show-failed-scenarios/21/",
                  wait_until="domcontentloaded",timeout=60000)
        page.get_by_text("Why do mobile game ads often show failed scenarios?",exact=True).first.wait_for(state="visible")
        page.screenshot(path=str(P/"assets/prep/article-top.png"))
        page.get_by_text("Wanted Fish",exact=True).first.scroll_into_view_if_needed()
        page.screenshot(path=str(P/"assets/prep/article-wanted-fish.png"))
        # Keep a readable, actual source paragraph for a focused documentary insert.
        paragraph=page.get_by_text("Finally, Wanted Fish is a game",exact=False).first
        paragraph.screenshot(path=str(P/"assets/prep/article-paragraph.png"))
        result=paragraph.evaluate("""el => {
          const walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);
          const needle='60% decrease in CPI';
          while(walker.nextNode()){
            const node=walker.currentNode;
            const i=node.textContent.indexOf(needle);
            if(i<0) continue;
            const range=document.createRange();
            range.setStart(node,i);range.setEnd(node,i+needle.length);
            const r=range.getBoundingClientRect();
            return {x:r.x,y:r.y,width:r.width,height:r.height};
          }
          throw new Error('Result phrase not found');
        }""")
        page.screenshot(path=str(P/"assets/prep/article-result.png"),clip=result)
        engine.close()
    print("Source footage and actual article screenshots prepared",flush=True)


def voice():
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro
    from faster_whisper import WhisperModel
    tts=Kokoro(str(ROOT/"models/kokoro-v1.0.onnx"),str(ROOT/"models/voices-v1.0.bin"))
    whisper=WhisperModel("base",device="cpu",compute_type="int8",cpu_threads=4,
                         download_root=str(ROOT/"models/whisper"),local_files_only=True)
    cursor=.18
    parts=[np.zeros(round(cursor*24000),dtype=np.float32)]
    segments=[]
    for number,(name,speed,pause,text) in enumerate(TAKES,1):
        path=P/"audio"/(name+".wav")
        spoken=text.replace("MondayOFF","Monday Off")
        samples,rate=tts.create(spoken,voice="af_heart",lang="en-us",speed=speed,continuous=True,
                                sentence_pause=pause,clause_pause=.16)
        sf.write(str(path),samples,rate)
        rec,_=whisper.transcribe(str(path),language="en",word_timestamps=True,beam_size=5)
        words=[dict(word=w.word.strip(),start=round(cursor+w.start,3),end=round(cursor+w.end,3))
               for s in rec for w in s.words or []]
        segments.append(dict(id=number,scene=name,caption=text,vo=text,start=cursor,
                             end=cursor+len(samples)/rate,words=words))
        parts.extend([samples,np.zeros(round(.7*rate),dtype=np.float32)])
        cursor+=len(samples)/rate+.7
        print(name,round(len(samples)/rate,2),flush=True)
    parts.append(np.zeros(24000,dtype=np.float32))
    audio=np.concatenate(parts)
    sf.write(str(P/"audio/draft.wav"),audio,24000)
    subprocess.run([find_tool("ffmpeg"),"-y","-v","error","-i",str(P/"audio/draft.wav"),
                    "-af","loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000","-c:a","aac",
                    "-b:a","192k",str(P/"audio/narration.m4a")],check=True)
    timing=dict(total_duration=len(audio)/24000,lead_in=.18,tail_out=1.7,
                voice="af_heart",revision="source-led-v3",segments=segments)
    (P/"audio/timing.json").write_text(json.dumps(timing,indent=2),encoding="utf8")
    (P/"sample-script.md").write_text("# Revised source-led opening\n\n"+"\n\n".join(t[3] for t in TAKES)+"\n",encoding="utf8")
    print("Sample",round(timing["total_duration"],2),"seconds",flush=True)


if __name__=="__main__":
    mode=sys.argv[1]
    if mode=="assets":
        assets()
    elif mode=="voice":
        voice()
