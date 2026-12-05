// Studio integration check: exercise React Three Rapier in a real local browser,
// not just the underlying WASM import. No external assets or service calls.
import {build} from 'esbuild';
import {chromium} from '../../motion-runtime/node_modules/playwright/index.mjs';
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import http from 'node:http';
import assert from 'node:assert/strict';

const here=path.dirname(fileURLToPath(import.meta.url));
const out=path.resolve(process.argv[process.argv.indexOf('--out')+1]);
await fs.mkdir(out,{recursive:true});
await build({entryPoints:[path.join(here,'scene.tsx')],bundle:true,format:'esm',platform:'browser',
  outfile:path.join(out,'app.js'),jsx:'automatic',logLevel:'warning'});
const html='<!doctype html><html lang="en"><meta charset="utf-8"><title>Rapier fixed-step check</title>'+
  '<style>body{margin:0;background:#101b26;color:#f3eee2;font:22px sans-serif}#root{width:960px;height:540px}'+
  '#result{position:absolute;left:24px;top:24px}</style><div id="root"></div><div id="result"></div>'+
  '<script type="module" src="/app.js"></script></html>';
const server=http.createServer(async(req,res)=>{
  if(req.url==='/'){res.setHeader('Content-Type','text/html; charset=utf-8');res.end(html);}
  else if(req.url==='/app.js'){res.setHeader('Content-Type','text/javascript');res.end(await fs.readFile(path.join(out,'app.js')));}
  else{res.statusCode=404;res.end();}
});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
let browser;
try{
  browser=await chromium.launch({executablePath:process.env.STUDIO_BROWSER_EXECUTABLE,
    args:['--use-angle=swiftshader','--enable-unsafe-swiftshader']});
  const url=`http://127.0.0.1:${server.address().port}/`;
  const results=[];
  for(let run=0;run<2;run++){
    const page=await browser.newPage({viewport:{width:960,height:540}});
    const errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.goto(url);
    await page.waitForFunction(()=>window.physicsReady===true,null,{timeout:60000});
    const start=await page.evaluate(()=>window.advancePhysics(0));
    const end=await page.evaluate(()=>window.advancePhysics(180));
    assert.ok(start.y>3.9,'body should start above the floor');
    assert.ok(Math.abs(end.y-0.5)<0.05,'body should settle on the ground');
    assert.deepEqual(errors,[]);
    results.push(end);
    if(run===0)await page.screenshot({path:path.join(out,'scene.png')});
    await page.close();
  }
  for(const axis of ['x','y','z'])assert.ok(Math.abs(results[0][axis]-results[1][axis])<1e-5,'fixed steps should repeat');
  await fs.writeFile(path.join(out,'result.json'),JSON.stringify({step:1/60,steps:180,runs:results},null,2));
  console.log('PASS: React Three Rapier fell, collided and repeated 180 fixed steps.',JSON.stringify(results));
}finally{
  if(browser)await browser.close();
  await new Promise(r=>server.close(r));
}
