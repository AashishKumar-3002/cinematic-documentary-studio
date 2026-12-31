// Render a deterministic local ES module without HyperFrames or a dev server.
import {createRequire} from 'node:module';
import {readFile, writeFile} from 'node:fs/promises';
import {join} from 'node:path';
const [puppet, browserPath, three, source, dir, frames, rate, w, h] = process.argv.slice(2);
const puppeteer = createRequire(puppet)('puppeteer-core');
const browser = await puppeteer.launch({executablePath: browserPath, headless: true,
  args: ['--enable-unsafe-swiftshader', '--disable-background-networking']});
try {
  const page = await browser.newPage();
  const width = Number(w), height = Number(h);
  await page.setViewport({width, height});
  await page.setRequestInterception(true);
  const origin = 'http://studio.invalid/';
  const files = new Map([
    [origin, ['text/html', '<style>body{margin:0}</style>']],
    [origin+'scene.js', ['text/javascript', await readFile(source)]],
    [origin+'three.js', ['text/javascript', await readFile(three)]],
  ]);
  page.on('request', request => {
    const entry = files.get(request.url());
    return entry ? request.respond({contentType:entry[0], body:entry[1]}) : request.abort();
  });
  await page.goto(origin);
  await page.evaluate(async ({width,height})=>{
    const THREE = await import('/three.js');
    const {default: create} = await import('/scene.js');
    const renderer = new THREE.WebGLRenderer({antialias:true, preserveDrawingBuffer:true});
    renderer.setSize(width,height);
    document.body.append(renderer.domElement);
    window.draw = await create({THREE, renderer, width, height});
  }, {width,height});
  for(let i=0;i<Number(frames);i++){
    const data = await page.evaluate(async (i, rate)=>{
      await window.draw(i,i/rate);
      return document.querySelector('canvas').toDataURL().split(',')[1];
    },i,Number(rate));
    await writeFile(join(dir,'frame-'+String(i).padStart(8,'0')+'.png'),Buffer.from(data,'base64'));
  }
} finally {await browser.close();}
