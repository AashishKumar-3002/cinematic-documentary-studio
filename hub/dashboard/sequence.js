// Tab-local editor. Keep sources and the latest export while switching workspaces.
const reel = {frames:[], index:0, size:'1280x720', hold:'2', fit:'contain', url:''};
let leaveSequence;
function sequence(){
  view.innerHTML = `<div class="split"><section>
    <div class="stage" id="drop">
      <div class="drop stack" id="empty">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 5H22V20H2ZM2 17L8 11L13 16L17 12L22 17M16 9h.1"/></svg>
        <h2>Drop images here</h2>
        <small>PNG, JPEG or WebP · Added in filename order</small>
        <button id="browse" class="primary">Choose images</button>
        <button id="sample" class="textButton">Try with sample photos</button>
      </div>
      <canvas id="canvas" aria-label="Selected frame" hidden></canvas>
    </div>
    <div class="transport" id="previewTools" hidden>
      <button id="toggle" aria-label="Play"></button>
      <time id="at"></time><input type="range" min="0" step="1" id="seek" aria-label="Frame"><time id="total"></time>
    </div>
    <div id="timeline" hidden>
      <div class="row"><h2 id="frameCount"></h2><button id="add">+ Add images</button></div>
      <div id="frames"></div>
      <div class="row"><small id="filename"></small><div class="actions">
        <button id="left" aria-label="Move earlier" title="Move earlier">←</button><button id="right" aria-label="Move later" title="Move later">→</button>
        <button id="remove">Remove</button></div></div>
    </div>
    <input hidden type="file" multiple id="images" accept="image/png,image/jpeg,image/webp">
    </section>
    <form class="inspector" id="sequence">
      <h2>Video settings</h2>
      <label>Canvas<select id="size">${options({'1280x720':'Landscape · 1280 × 720','720x1280':'Portrait · 720 × 1280','1080x1080':'Square · 1080 × 1080'})}</select></label>
      <label>Framing<select id="fit">${options({contain:'Fit entire image',cover:'Fill and crop'})}</select></label>
      <label>Seconds per image<input id="hold" type="number" min=".5" step=".5" max="60" required></label>
      <small>Silent WebM · 24 fps capture<br>Files stay in this tab. Keep it visible during export.</small>
      <button id="export" class="primary">Export video</button>
      <button type="button" id="cancel" hidden>Cancel export</button>
      <progress id="meter" aria-label="Export progress" hidden></progress>
      <p role="status" id="progress"></p><div id="output"></div>
    </form></div>`;
  const {frames} = reel;
  const form = $('sequence'), canvas = $('canvas'), status = $('progress');
  let timer, busy=false, cancelled=false;
  const duration = () => Number(reel.hold)*1000;
  function pause(){
    clearTimeout(timer);
    timer = null;
    if(!form.isConnected) return;
    $('toggle').innerHTML=icon('play');
    $('toggle').setAttribute('aria-label','Play');
  }
  function interrupt(){if(busy) cancelled=true; pause();}
  document.addEventListener('visibilitychange',interrupt);
  leaveSequence=()=>{
    interrupt();
    document.removeEventListener('visibilitychange',interrupt);
  };
  function paint(image){
    const {width:w,height:h}=canvas, ctx=canvas.getContext('2d');
    const ratio=(reel.fit==='contain'?Math.min:Math.max)(w/image.naturalWidth,h/image.naturalHeight);
    const x=image.naturalWidth*ratio,y=image.naturalHeight*ratio;
    ctx.fillRect(0,0,w,h);
    ctx.drawImage(image,(w-x)/2,(h-y)/2,x,y);
  }
  function select(index){
    reel.index=index;
    const frame=frames[index];
    paint(frame.image);
    $('filename').textContent=frame.name;
    $('left').disabled=busy||index===0;
    $('right').disabled=busy||index===frames.length-1;
    $('seek').value=index;
    $('at').textContent=(index*duration()/1000)+'s';
    for(const [i,b] of [...$('frames').children].entries()) b.setAttribute('aria-pressed',i===index);
    const strip=$('frames'), current=strip.children[index];
    if(current.offsetLeft<strip.scrollLeft || current.offsetLeft+current.offsetWidth>strip.scrollLeft+strip.clientWidth)
      strip.scrollLeft=current.offsetLeft-strip.clientWidth/2+current.offsetWidth/2;
  }
  function draw(){
    pause();
    const n=frames.length;
    $('empty').hidden=!!n;
    for(const id of ['canvas','previewTools','timeline']) $(id).hidden=!n;
    $('export').disabled=!n||busy;
    if(!n) return;
    [canvas.width,canvas.height]=reel.size.split('x').map(Number);
    $('total').textContent=n*duration()/1000+'s';
    $('seek').max=n-1;
    $('frameCount').textContent=n+(n===1?' frame':' frames');
    $('frames').innerHTML=frames.map(({name,image},i)=>`<button aria-label="Frame ${i+1}, ${escapeText(name)}"><img src="${escapeText(image.src)}" alt=""><span>${i+1}</span></button>`).join('');
    for(const [i,b] of [...$('frames').children].entries()) b.onclick=()=>{pause();select(i);};
    select(Math.min(reel.index,n-1));
  }
  function lock(value){
    busy=value;
    for(const el of view.querySelectorAll('button,input,select')) el.disabled=value;
    $('cancel').disabled=false;
  }
  async function add(files){
    if(busy) return;
    pause();lock(true);
    status.textContent='Loading images…';
    let skipped=0;
    for(const file of files){
      if(!form.isConnected) return;
      const image=new Image();
      image.src=file.url||URL.createObjectURL(file);
      try{
        if(!file.url&&!['image/png','image/jpeg','image/webp'].includes(file.type)) throw Error();
        await image.decode();
        if(!form.isConnected){URL.revokeObjectURL(image.src);return;}
        frames.push({name:file.name,image});
      }catch{URL.revokeObjectURL(image.src);skipped++;}
    }
    if(!form.isConnected)return;
    status.textContent=skipped?skipped+' unreadable or unsupported. Choose PNG, JPEG or WebP.':'';
    lock(false);draw();
  }
  $('browse').onclick=$('add').onclick=()=>$('images').click();
  $('sample').onclick=()=>add(['cinema','property','documentary'].map(k=>({name:k+'.jpg',url:'/photos/'+k+'.jpg'})));
  const importFiles=files=>add([...files].sort((a,b)=>a.name.localeCompare(b.name,undefined,{numeric:true})));
  $('images').onchange=e=>{importFiles(e.target.files);e.target.value='';};
  $('drop').ondragover=e=>{e.preventDefault();$('drop').classList.add('drag');};
  $('drop').ondragleave=()=>$('drop').classList.remove('drag');
  $('drop').ondrop=e=>{e.preventDefault();$('drop').ondragleave();importFiles(e.dataTransfer.files);};
  for(const id of ['size','fit','hold']){
    $(id).value=reel[id];
    $(id).oninput=e=>{pause();if(e.target.validity.valid){reel[id]=e.target.value;draw();}};
  }
  $('seek').oninput=e=>{pause();select(Number(e.target.value));};
  $('toggle').onclick=()=>{
    if(timer) return pause();
    if(!$('hold').reportValidity())return;
    if(reel.index===frames.length-1)select(0);
    $('toggle').innerHTML=icon('pause');
    $('toggle').setAttribute('aria-label','Pause');
    function tick(){
      if(reel.index===frames.length-1) return pause();
      select(reel.index+1);
      timer=setTimeout(tick,duration());
    }
    timer=setTimeout(tick,duration());
  };
  for(const [id,step] of [['left',-1],['right',1],['remove',0]]) $(id).onclick=()=>{
    const [frame]=frames.splice(reel.index,1);
    if(step) frames.splice(reel.index+=step,0,frame);
    else URL.revokeObjectURL(frame.image.src);
    draw();
    if(!frames.length){reel.index=0;$('browse').focus();}
  };
  function output(){
    if(reel.url) $('output').innerHTML=`<h3>Last export</h3><video controls playsinline src="${reel.url}"></video><a download="sequence.webm" href="${reel.url}">Download WebM ↓</a>`;
  }
  $('cancel').onclick=interrupt;
  form.onsubmit=async e=>{
    e.preventDefault();
    if(busy||!frames.length)return;
    pause();cancelled=false;
    const chunks=[], meter=$('meter');
    let stream,recorder;
    try{
      if(!window.MediaRecorder?.isTypeSupported('video/webm')||!canvas.captureStream)throw Error('WebM recording unavailable. Try a recent Chromium browser.');
      stream=canvas.captureStream(24);
      recorder=new MediaRecorder(stream,{mimeType:'video/webm'});
      recorder.ondataavailable=e=>chunks.push(e.data);
      recorder.onerror=interrupt;
      const done=new Promise(resolve=>recorder.onstop=resolve);
      meter.hidden=$('cancel').hidden=false;
      meter.max=frames.length;
      lock(true);
      select(0);
      recorder.start();
      for(let i=0;i<frames.length;i++){
        if(cancelled)break;
        select(i);
        status.textContent='Recording frame '+(i+1)+' of '+frames.length;
        const start=performance.now();
        do{
          paint(frames[i].image);
          meter.value=i+(performance.now()-start)/duration();
          await new Promise(resolve=>setTimeout(resolve,40));
        }while(!cancelled&&performance.now()-start<duration());
      }
      if(recorder.state==='recording')recorder.stop();
      await done;
      if(cancelled)throw Error('Recording stopped. Keep the tab visible to export.');
      if(!chunks.some(c=>c.size))throw Error('Empty recording. Try another browser.');
      if(reel.url)URL.revokeObjectURL(reel.url);
      reel.url=URL.createObjectURL(new Blob(chunks,{type:'video/webm'}));
      output();status.textContent='Export ready';
    }catch(err){status.textContent=err.message;}
    finally{
      stream?.getTracks().forEach(t=>t.stop());
      if(form.isConnected){meter.hidden=$('cancel').hidden=true;lock(false);draw();}
    }
  };
  draw();output();
}