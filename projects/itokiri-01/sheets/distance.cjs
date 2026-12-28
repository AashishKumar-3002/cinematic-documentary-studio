const fs=require('fs'),p=require('path'),{execFileSync}=require('child_process'),{pathToFileURL}=require('url')
process.chdir(__dirname)
const style=fs.readFileSync('layout.cjs','utf8').split('const style=`')[1].split('`')[0]
const a=['distance/coat','father','distance/place','distance/night','distance/breath','distance/resolve']
const l=['Swordswoman','Demon  /  UNUSED','Yard  /  far barn','Night  /  light only','Face  /  breath','Face  /  resolve']
const h='<!doctype html><meta charset=utf-8><title>ITOKIRI / Distance</title><style>'+style+'figure:nth-child(2) img{opacity:.32;background:#17202c}figure:nth-child(2) b{background:#8793a4}figure:nth-child(2){color:#b1bbc9}</style><header>ITOKIRI &nbsp; / &nbsp; Distance<small>YARD &nbsp; / &nbsp; 24 FPS &nbsp; / &nbsp; 21:9</small></header><main>'+a.map((f,i)=>'<figure><figcaption><b>'+(i+1)+'</b>'+l[i]+'</figcaption><img src="../references/'+f+'.png"></figure>').join('')+'</main>'
fs.writeFileSync('distance.html',h)
execFileSync('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',['--headless','--disable-gpu','--no-first-run','--disable-background-networking','--user-data-dir='+p.resolve('../../../.cache/itokiri-layout'),'--hide-scrollbars','--window-size=2520,1080','--force-device-scale-factor=1','--virtual-time-budget=3000','--screenshot='+p.resolve('distance.png'),pathToFileURL(p.resolve('distance.html')).href],{timeout:25000,stdio:'ignore'})
