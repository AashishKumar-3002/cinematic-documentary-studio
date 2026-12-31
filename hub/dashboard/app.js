const $ = id => document.getElementById(id);
const view = $('view');
const panel = $('panel');
const content = $('content');
const escapeText = value => String(value ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
const options = entries => Object.entries(entries).map(([id, name]) =>
  `<option value="${escapeText(id)}">${escapeText(name)}</option>`).join('');
let data,timer;
function notify(message) {
  $('toast').textContent = message;
  clearTimeout(timer);
  timer = setTimeout(() => $('toast').textContent = '', 4000);
}
async function refresh() {
  const response = await fetch('/api/workspace');
  if (!response.ok) throw new Error('Could not load local workspace.');
  data = await response.json();
}
function showPanel(title, html) {
  content.innerHTML = '<h2 id="panelTitle">' + escapeText(title) + '</h2>' + html;
  if (!panel.open) panel.showModal();
  panel.scrollTop = 0;
}
function articles(items) {
  return items.map(([title, text]) => `<article><h3>${escapeText(title)}</h3><p>${escapeText(text)}</p></article>`).join('');
}
function projectRows(projects) {
  if (!projects.length) return '<p>No matching projects.</p>';
  return '<div class="project columns"><small>Name</small><small>Production</small><small>Stage</small><small>Updated</small></div>' +
    projects.map(p => `<button class="project" data-project="${escapeText(p.id)}">
    <span class="projectName"><span class="thumb">${thumb(p)}</span>${escapeText(p.title || p.id)}</span><small>${escapeText(data.studios[p.direction?.studio]?.name || p.workflow || 'Local')}</small>
    <small>${escapeText(p.stage || 'Check project')}</small><small>${p.modified ? new Date(p.modified*1000).toLocaleDateString(undefined,{month:'short',day:'numeric'}) : '—'}</small></button>`).join('');
}
function handoffText(p) {
  const notes = (p.notes || []).map(n=>`${n.file} at ${timeLabel(n.seconds)} — ${n.note}`);
  return [`Use content-studio. Resume projects/${p.id}. Read the current project files and review decisions. ${p.next_action || ''}`, ...notes].join('\n');
}
function inspectProject(id) {
  $('film')?.pause();
  const p = data.projects.find(item => item.id === id);
  const files = p.stage === 'Legacy' ? ['README.md'] : ['brief.md','script.md','direction.csv'];
  if (p.review) files.push('build/review.html');
  const handoff = handoffText(p);
  showPanel(p.title || id, `
    ${p.cuts?.length ? `<button id="watch" class="textButton">Watch cut ↗</button>` : ''}
    ${p.error || p.stage==='Legacy' ? `<p>${escapeText(p.error || p.next_action)}</p>` :
      `<label>Next task<textarea id="task" class="projectTask" maxlength="800">${escapeText(p.next_action)}</textarea></label>
       <button id="saveTask">Save task</button> <small id="saved" role="status"></small>`}
    <div class="actions">${files.map(f => `<a target="_blank" rel="noopener" href="/projects/${encodeURIComponent(id)}/${f}">${f}</a>`).join('')}</div>
    <div class="actions">${Object.entries(p.gates || {}).map(([key,gate]) =>
      `<small>${escapeText(key)} · ${escapeText(gate.replaceAll('-',' '))}</small>`).join('')}</div>
    <p>${escapeText(p.direction?.support?.join(' · '))}</p>
    <label>Continue in your agent<textarea id="handoff" readonly>${escapeText(handoff)}</textarea></label>
    <button id="copy" class="primary">Copy instructions</button>`);
  if ($('watch')) $('watch').onclick = () => {
    watch(id);
  };
  if ($('saveTask')) $('saveTask').onclick = async event => {
    const button = event.currentTarget;
    const status = $('saved');
    const action = $('task').value.trim();
    button.disabled = true;
    try {
      const response = await fetch('/api/task',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({id,action,previous:p.next_action})});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error);
      p.next_action = action;
      if ($('assignment') && selectedId === id) $('assignment').querySelector('p').textContent = action;
      status.textContent = 'Saved to project';
      if (button.isConnected) $('handoff').value = handoffText(p);
    } catch (error) {status.textContent = error.message;}
    finally {button.disabled=false;}
  };
  $('copy').onclick = async () => {
    try {
      await navigator.clipboard.writeText($('handoff').value);
      $('copy').textContent = 'Copied';
    } catch {
      $('handoff').select();
      $('copy').textContent = 'Press Ctrl+C or Cmd+C';
    }
  };
}
const treatments='anime drama marketing card batch faceless explainer animation training podcast event motion gameplay loop camera storyboard'.split(' ');
function studioArt(key){
  const i=treatments.indexOf(key);
  if(i<0)return `<img class="art" alt="" src="/photos/${key}.jpg">`;
  return `<span aria-hidden="true" class="art sheet" style="--x:${i%4*100/3}%;--y:${Math.floor(i/4)*100/3}%"></span>`;
}
function thumb(p){
  return p.cuts?.length ? `<video muted playsinline preload="metadata" src="${p.cuts[0].url}#t=1"></video>` : studioArt(data.studios[p.direction?.studio]?p.direction.studio:'custom');
}
const picks={
  anime:['Anime series','Build a recurring cast and direct an illustrated scene.'],
  drama:['Short drama','Turn a conflict into a scene with a decisive reversal.'],
  marketing:['Brand film','Plan a campaign around a product and its audience.'],
  gameplay:['Gameplay','Shape a play session into a narrated highlight.'],
  documentary:['Documentary','Trace a question through sources, evidence and narration.']
};
let pick='anime';
function discover(){
  view.innerHTML=`<div class="showcase">
    <section id="feature"></section>
    <section class="picker"><div class="row"><h2>Studios</h2><a href="#studios">All ${Object.keys(data.studios).length} →</a></div>
    <div id="picks">${Object.entries(picks).map(([k,[name]])=>`<button data-pick="${k}">${studioArt(k)}<span>${name}</span></button>`).join('')}</div></section>
    </div>
    <div class="row section"><h2>Recent projects</h2><a href="#projects">View projects →</a></div>
    <div class="recents">${data.projects.slice(0,4).map(p=>`<button data-resume="${escapeText(p.id)}"><span class="still">${thumb(p)}${p.cuts?.length?icon('play'):''}</span>
      <strong>${escapeText(p.title||p.id)}</strong><small>${escapeText(p.stage)} · ${p.cuts?.length?'Review cut':'Project files'}</small></button>`).join('')||'<p>Start a brief to save your first project here.</p>'}</div>`;
  function choose(key){
    pick=key;
    const [name,copy]=picks[key];
    for(const b of $('picks').children)b.setAttribute('aria-pressed',b.dataset.pick===key);
    $('feature').innerHTML=studioArt(key)+`<div><h2>${name}</h2><p>${copy}</p><button class="primary" data-studio="${key}">Start brief →</button></div>`;
  }
  for(const b of $('picks').children)b.onclick=()=>choose(b.dataset.pick);
  choose(pick);
}
function watch(id){
  selectedId=id;
  if(panel.open)panel.close();
  if(location.hash==='#review')selectProject(id);
  else location.hash='#review';
}
function openIntake(){location.hash='#brief';}
function createProject(studio,aspect,skill,technique){
  if(draft.mode!==studio){
    draft.mode=studio;
    draft.angle='';
    Object.assign(draft,data.studios[studio].defaults);
  }
  if(aspect)draft.aspect=aspect;
  if(skill)draft.skills.add(skill);
  if(technique){
    const [group,key,description]=technique;
    if(['genre','tempo','color','style'].includes(group))draft[group]=key;
    const line=group+' / '+key+' — '+description;
    if(!draft.prompt.includes(line))draft.prompt=[draft.prompt,line].filter(Boolean).join('\n\n');
  }
  openIntake();
}
function brief(){
  const studios=Object.fromEntries(Object.entries(data.studios).map(([k,s])=>[k,s.name]));
  const choices=keys=>options(Object.fromEntries(keys.map(k=>[k,k.replaceAll('-',' ')])));
  view.innerHTML=`<form id="create" class="split">
    <section class="stack">
      <div class="fields"><label>Studio<select name="studio">${options(studios)}</select></label>
      <label>Project name<input name="title" maxlength="100" required placeholder="Untitled project"></label></div>
      <div><div class="row"><label for="idea">Idea, script or chapter</label>
      <input hidden type="file" id="source" accept=".txt,.md,text/plain,text/markdown">
      <button type="button" class="textButton" id="attach">Import text ↑</button></div>
      <textarea id="idea" name="prompt" required placeholder="Describe what happens, who it’s for and how it should feel…"></textarea></div>
      <label><span id="question"></span><input name="angle" placeholder="Let the director choose, or write your own"></label>
      <div id="angles" class="actions"></div>
      <details id="art"><summary>Art direction and delivery</summary><div class="fields">
        ${['style','genre','color','tempo'].map(k=>`<label>${k}<select name="${k}">${choices(Object.keys(data.craft[k]))}</select></label>`).join('')}
        ${['fps','language','duration','destination','audience','sound','avoid'].map(k=>`<label>${k}<input name="${k}"></label>`).join('')}</div>
        <a href="#craft">Browse techniques →</a></details>
      <details id="specialists"><summary>Additional skills <span id="counter"></span></summary>
      <a href="#skills">Compare skills →</a><div class="fields">${Object.keys(data.skills).sort().map(k=>`<label><input type="checkbox" name="skills" value="${k}">${k}</label>`).join('')}</div></details>
    </section>
    <section class="inspector">
      <div id="artwork"></div>
      <div class="pair"><label>Length<select name="format"><option value="short-form">Short form</option><option value="long-form">Long form</option></select></label>
      <label>Canvas<select name="aspect">${options({'16:9':'16:9','9:16':'9:16','1:1':'1:1','4:5':'4:5','2.39:1':'2.39:1',source:'Match source'})}</select></label></div>
      <div><h3>Story beats</h3><p id="beats"></p></div>
      <details><summary>First test and suggested skills</summary><p id="proof"></p></details>
      <small>Creates local project files and instructions for your agent. Rendering is a separate step.</small>
      <p id="error" role="alert" hidden></p>
      <button type="submit" class="primary">Create project</button>
      <button type="button" class="textButton" id="resetDraft">Clear draft</button>
    </section></form>`;
  const form=$('create'),fields=form.elements;
  function sync(){
    const s=data.studios[draft.mode];
    fields.studio.value=draft.mode;
    for(const input of form.querySelectorAll('[name]')){
      if(input.name==='skills')input.checked=draft.skills.has(input.value);
      else if(input.name!=='studio')input.value=draft[input.name]??s.defaults[input.name]??input.value;
    }
    $('question').textContent=s.question;
    $('angles').innerHTML=s.options.map(x=>`<button type="button">${escapeText(x)}</button>`).join('');
    for(const b of $('angles').children)b.onclick=()=>{fields.angle.value=b.textContent;remember();};
    $('beats').textContent=s.beats.replaceAll(' > ',' → ');
    $('proof').textContent=s.proof+'\n\n'+s.skills.join(', ');
    $('artwork').innerHTML=studioArt(draft.mode)+'<small>Style reference</small>';
    remember();
  }
  function remember(){
    const values=new FormData(form);
    for(const [key,value] of values)if(!['skills','studio'].includes(key))draft[key]=value;
    draft.skills=new Set(values.getAll('skills'));
    $('counter').textContent=draft.skills.size?'('+draft.skills.size+')':'';
    for(const b of $('angles').children)b.setAttribute('aria-pressed',fields.angle.value===b.textContent);
    $('new').textContent='Resume brief';
  }
  form.oninput=e=>{if(e.target!==fields.studio)remember();};
  fields.studio.onchange=()=>{
    draft.mode=fields.studio.value;
    Object.assign(draft,data.studios[draft.mode].defaults,{angle:''});
    sync();
  };
  sync();
  $('resetDraft').onclick=()=>{
    if(!confirm('Discard this unsaved brief and start again?'))return;
    draft=freshDraft();
    render();
  };
  $('specialists').open=!!draft.skills.size;
  $('attach').onclick=()=>$('source').click();
  $('source').onchange=async e=>{
    const file=e.target.files[0];
    if(!file)return;
    e.target.value='';
    if(file.size>1800000)return notify('Choose a text file under 1.8 MB.');
    try{
      const text=await file.text();
      if(!form.isConnected)return;
      fields.prompt.value=[fields.prompt.value,text].filter(Boolean).join('\n\n');
      remember();fields.prompt.focus();
    }catch{notify('Could not read this file. Try another text file.');}
  };
  form.onsubmit = async event => {
    event.preventDefault();
    const input = new FormData(form);
    const {title, studio, format, prompt, ...settings} = Object.fromEntries(input);
    settings.skills = input.getAll('skills').join(' ');
    settings.angle ||= 'Director chooses based on the brief';
    const slug = title.toLowerCase().replace(/[^a-z0-9]+/g,'-').slice(0,64).replace(/^-|-$/g,'') || 'video-' + Date.now();
    const button = form.querySelector('button[type=submit]');
    button.disabled = true;
    try {
      const response = await fetch('/api/projects', {method:'POST',headers:{'Content-Type':'application/json'},
        body: JSON.stringify({title, slug, studio, format, prompt, settings})});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error);
      await refresh();
      selectedId = result.id;
      draft=freshDraft();
      $('new').textContent='+ New brief';
      if(form.isConnected){
        history.replaceState(null,'','#projects');
        render();
        inspectProject(result.id);
      }else notify('Project created. Open Projects to continue.');
    } catch (e) {
      form.querySelector('#error').hidden=false;
      form.querySelector('#error').textContent = e.message;
    } finally {button.disabled = false;}
  };
}
function searchable(entries, renderResults, placeholder, group, cards=false) {
  const groups = group ? [...new Set(entries.flatMap(group))].filter(Boolean).sort() : [];
  view.insertAdjacentHTML('beforeend', `<div id="filters"><label>Search<input id="search" type="search" placeholder="${placeholder}"></label>
    ${groups.length ? `<label>Filter<select id="filter"><option value="">All categories</option>${options(Object.fromEntries(groups.map(k=>[k,k])))}</select></label>` : ''}</div>
    <div id="results" class="${cards?'catalog':''}"></div>`);
  let limit = 12;
  const filter = () => {
    const query = $('search').value.trim().toLowerCase().replaceAll('-',' ').split(/\s+/);
    const category = $('filter')?.value;
    const hits = entries.filter(e=>{
      if (category && ![group(e)].flat().includes(category)) return false;
      const haystack = JSON.stringify(e).toLowerCase().replaceAll('-',' ');
      return query.every(word=>haystack.includes(word));
    });
    $('results').innerHTML = hits.length ? renderResults(hits.slice(0,limit)) : '<p>No results. Try another term.</p>';
    if (hits.length>limit) {
      const more = document.createElement('button');
      more.className = 'more';
      more.textContent = 'Show more ('+limit+' of '+hits.length+')';
      more.onclick = () => {
        const previous = limit;
        limit += 12;
        filter();
        $('results').children[previous]?.querySelector('button')?.focus({preventScroll:true});
      };
      $('results').append(more);
    }
  };
  function reset(){limit=12;filter();}
  $('search').oninput = reset;
  if ($('filter')) $('filter').onchange = reset;
  filter();
}
function usage(projects) {
  const counts = new Map();
  const waiting = [];
  for (const p of projects) {
    const name = data.studios[p.direction?.studio]?.name || p.workflow || 'Other';
    counts.set(name,(counts.get(name)||0)+1);
    if (Object.values(p.gates || {}).includes('awaiting-signoff')) waiting.push(p);
  }
  const feedback = projects.reduce((sum,p)=>sum+(p.feedback||0),0);
  view.innerHTML = `<div class="row"><h2>Local production activity</h2></div>
    <p>${projects.length} projects · ${feedback} feedback entries · ${waiting.length} awaiting sign-off</p>
    ${[...counts.entries()].sort((a,b)=>b[1]-a[1]).map(([name,count])=>
      `<label class="meter">${escapeText(name)}<progress max="${projects.length}" value="${count}"></progress>${count}</label>`).join('')}
    <div class="row"><h2>Review queue</h2></div>
    ${waiting.length ? projectRows(waiting) : '<p>No pending sign-offs.</p>'}
    <div class="row"><h2>Recorded decisions</h2></div>
    ${projects.map(p=>`<article><h3>${escapeText(p.title || p.id)}</h3><p>${Object.entries(p.gates||{}).map(([key,state])=>escapeText(key+' · '+state.replaceAll('-',' '))).join('　 /　 ')}</p></article>`).join('')}`;
}
const freshDraft=()=>({mode:'custom',prompt:'',skills:new Set()});
let draft=freshDraft();
let selectedId;
const preferredCuts = new Map();
const icons = {
  play: 'M6 4 19 12 6 20Z',
  pause: 'M8 5V19M16 5V19',
  sound: 'M3 9H7L12 5V19L7 15H3ZM16 9Q19 12 16 15M19 6Q25 12 19 18',
  mute: 'M3 9H7L12 5V19L7 15H3ZM16 9L22 15M16 15L22 9',
  fullscreen: 'M3 9V3H9M15 3H21V9M3 15V21H9M15 21H21V15',
  back: 'M7 4V20M19 5 8 12 19 19Z',
  forward: 'M17 4V20M5 5 16 12 5 19Z'
};
function icon(key) {
  return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[key]}"/></svg>`;
}
function timeLabel(seconds) {
  const t = Math.max(0,Math.floor(seconds));
  return [Math.floor(t/60),t%60].map(n=>String(n).padStart(2,'0')).join(':');
}
function reviewNotes(project, media, film) {
  const version = media.url.split('/').pop();
  const list = $('noteList');
  function refreshNotes() {
    list.replaceChildren();
    for (const entry of project.notes.filter(n=>n.version===version).sort((a,b)=>a.seconds-b.seconds)) {
      const jump = document.createElement('button');
      jump.textContent = timeLabel(entry.seconds)+'  ·  '+entry.note;
      jump.onclick = () => {
        film.pause();
        film.currentTime = entry.seconds;
        film.scrollIntoView({block:'nearest'});
      };
      list.append(jump);
    }
  }
  refreshNotes();
  $('addNote').onclick = () => {
    film.pause();
    const seconds = film.currentTime;
    showPanel('Note at '+timeLabel(seconds), `<form id="noteForm">
      <label>What should change?<textarea maxlength="800" required id="noteText"></textarea></label>
      <button class="primary">Save note</button><p role="alert" id="error"></p></form>`);
    $('noteText').focus();
    $('noteForm').onsubmit = async event => {
      event.preventDefault();
      const form = event.currentTarget;
      const button = form.querySelector('button');
      button.disabled = true;
      try {
        const response = await fetch('/api/note',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({id:project.id,cut:version,seconds,action:$('noteText').value})});
        const entry = await response.json();
        if (!response.ok) throw new Error(entry.error);
        if (!project.notes.some(n=>n.recorded_at===entry.recorded_at)) project.notes.push(entry);
        refreshNotes();
        if (form.isConnected) panel.close();
        notify('Saved at '+timeLabel(seconds));
      } catch (error) {form.querySelector('#error').textContent=error.message;}
      finally {button.disabled=false;}
    };
  };
}
function attachPlayer(project, index) {
  const media = project.cuts[index];
  const film = $('film');
  const scrub = $('scrub');
  function update() {
    if (!film.isConnected) return;
    scrub.value = film.currentTime;
    scrub.style.setProperty('--pos',100*film.currentTime/(film.duration || 1)+'%');
    $('elapsed').textContent = timeLabel(film.currentTime);
  }
  function control(id, name, label) {
    if (!film.isConnected) return;
    const button = $(id);
    button.innerHTML = icon(name);
    button.setAttribute('aria-label',label);
    button.title = label;
  }
  function toggle() {
    if (film.paused) film.play().catch(()=>notify('Playback unavailable. Try another cut.'));
    else film.pause();
  }
  const viewer = $('viewer');
  reviewNotes(project,media,film);
  film.onloadedmetadata = () => {
    if (!film.isConnected) return;
    scrub.max = film.duration;
    $('length').textContent = timeLabel(Math.round(film.duration));
    $('dimensions').textContent = film.videoWidth+' × '+film.videoHeight;
    if (film.videoHeight>film.videoWidth) {
      viewer.classList.add('portrait');
      for (const [id,fraction] of [['before',.3],['after',.95]]) {
        const side = $(id);
        const instant = fraction*film.duration;
        side.hidden = false;
        side.querySelector('video').src = media.url+'#t='+instant;
        side.querySelector('span').textContent = timeLabel(instant);
        side.setAttribute('aria-label','Jump to '+timeLabel(instant));
        side.onclick = () => {film.currentTime = instant;};
      }
    }
    update();
  };
  film.ontimeupdate = update;
  film.onplay = () => {viewer.classList.add('playing');control('play','pause','Pause');};
  film.onpause = () => {viewer.classList.remove('playing');control('play','play','Play');};
  film.onerror = () => {
    if (film.isConnected) $('player').innerHTML = '<p>This browser cannot play the cut. <a download href="'+media.url+'">Download the video</a></p>';
  };
  film.onclick = toggle;
  $('play').onclick = toggle;
  $('sound').onclick = () => {
    film.muted = !film.muted;
    control('sound',film.muted?'mute':'sound',film.muted?'Unmute':'Mute');
  };
  $('fullscreen').onclick = async () => {
    if (document.fullscreenElement) await document.exitFullscreen();
    else if ($('player').requestFullscreen) await $('player').requestFullscreen();
    else film.webkitEnterFullscreen?.();
  };
  $('back').onclick = () => {film.currentTime = Math.max(0,film.currentTime-1);};
  $('forward').onclick = () => {film.currentTime = Math.min(film.duration,film.currentTime+1);};
  scrub.oninput = () => {film.currentTime = Number(scrub.value);};
  control('play','play','Play');
  control('sound','sound','Mute');
  control('fullscreen','fullscreen','Full screen');
  control('back','back','Back one second');
  control('forward','forward','Forward one second');
  film.src = media.url;
}
function preview(project) {
  const cuts = project.cuts || [];
  const shotCount = cuts.filter(c => /^shot-\d+\.mp4$/.test(c.name)).length;
  const index = Math.max(0,cuts.findIndex(c=>c.url===preferredCuts.get(project.id)));
  const title = escapeText(project.title || project.id);
  const picker = cuts.length>1
    ? `<select id="cut" aria-label="Choose cut">${options(cuts.map(c=>c.name))}</select>`
    : escapeText(cuts[0]?.name || project.workflow);
  $('monitor').innerHTML = `
    <div class="eyeline"><span class="eyebrow">${cuts.length?'Cut review':'Project brief'}</span>
    <span class="metadata">${picker}</span></div>
    <h2>${title}</h2>
    ${cuts.length ? `<div id="player">
      <div id="viewer">
        <button hidden id="before" aria-label="Jump to earlier frame"><video muted playsinline></video><span></span></button>
        <video id="film" playsinline preload="auto"></video>
        <button hidden id="after" aria-label="Jump to later frame"><video muted playsinline></video><span></span></button>
      </div>
      <div class="transport">
        <button id="play"></button><button id="back"></button><button id="forward"></button>
        <time id="elapsed">00:00</time><input id="scrub" aria-label="Playback position in seconds" type="range" min="0" value="0" step=".01">
        <time id="length">00:00</time><button id="sound"></button><button id="fullscreen"></button>
      </div></div>` : `<div class="no-cut">${studioArt(data.studios[project.direction?.studio] ? project.direction.studio : 'custom')}
         <p>Review the brief and script while the first cut is in production.</p></div>`}
    <div class="monitorFooter">
      ${cuts.length ? '<button class="textButton" id="addNote">+ Add timed note</button>' : ''}
      <span id="dimensions"></span>
      <button class="textButton" data-project="${escapeText(project.id)}">Files & decisions ↗</button></div>
    <div id="noteList"></div>`;
  if (cuts.length) attachPlayer(project,index);
  if ($('cut')) {
    $('cut').value = index;
    $('cut').onchange = e => {
      preferredCuts.set(project.id,cuts[e.target.value].url);
      preview(project);
    };
  }
  $('assignment').innerHTML = `${project.direction?.studio ? `<h3>Local production</h3>
    <p>${shotCount} shot previews · ${cuts.some(c => c.name === 'master.mp4') ? 'Master available' : 'No assembled master'}</p>
    <p>Check the plan with <code>python studio.py produce ${escapeText(project.id)} plan</code></p>` : ''}
    <h3>Next task</h3><p>${escapeText(project.next_action || project.error || 'Set a task in the project.')}</p>
    <button class="textButton" data-project="${escapeText(project.id)}">Edit task ↗</button>`;
}
function selectProject(id) {
  selectedId = id;
  for (const button of $('recent').children) button.setAttribute('aria-pressed',button.dataset.select===id);
  preview(data.projects.find(p=>p.id===id));
}
function review() {
  view.append($('start').content.cloneNode(true));
  if (data.projects.length) {
    $('recent').innerHTML = data.projects.map(p=>{
      const name = p.title || p.id;
      const mode = data.studios[p.direction?.studio]?.name || p.workflow || 'Local';
      const image = thumb(p);
      return `<button data-select="${escapeText(p.id)}">
        <span class="thumb">${image}</span>
        <span><strong>${escapeText(name)}</strong><small>${escapeText(mode)} · ${escapeText(p.stage)}</small></span>
      </button>`;
    }).join('');
    selectProject(data.projects.find(p=>p.id===selectedId)?.id || data.projects[0].id);
  } else {
    document.querySelector('.bench').innerHTML='<section><h1>Start your first project</h1><button class="primary" id="begin">Write a brief</button></section>';
    $('begin').onclick = openIntake;
  }
}
function collection(id, groups) {
  view.innerHTML = '<div class="tabs"></div><section id="collection"></section>';
  function selectGroup(key) {
    for (const button of view.querySelectorAll('.tabs button')) {
      button.setAttribute('aria-pressed',button.dataset.key===key);
    }
    $('collection').replaceChildren();
    $('collection').dataset.section=key;
    const previous = $('filters');
    if (previous) previous.remove();
    $('results')?.remove();
    groups[key].render();
  }
  for (const [key,item] of Object.entries(groups)) {
    const button = document.createElement('button');
    button.textContent = item.name;
    button.dataset.key = key;
    button.onclick = () => selectGroup(key);
    view.querySelector('.tabs').append(button);
  }
  selectGroup(id);
}

function library() {
  const cuts=data.projects.flatMap(p=>(p.cuts||[]).map(c=>({...c,id:p.id,project:p.title||p.id})));
  const assets = data.projects.flatMap(project=>(project.assets||[]).map(asset=>({...asset,project:project.id,title:project.title})));
  const choices = Object.entries(data.craft).flatMap(([group,items])=>Object.entries(items).map(([key,description])=>[group,key,description]));
  collection('techniques',{
    techniques:{name:'Techniques ('+choices.length+')', render(){
      searchable(choices,items=>items.map(([group,key,description])=>
        `<article><span class="stamp">${escapeText(group)}</span><h3>${escapeText(key.replaceAll('-',' '))}</h3>
         <p>${escapeText(description)}</p><button aria-label="Add to brief · ${escapeText(key)}" data-technique="${group}/${key}">Add to brief</button></article>`).join(''),
        'Try lighting, lens, reveal or reaction', ([group])=>group,true);
      const index=document.createElement('div');
      index.className='disciplines';
      $('collection').append(index);
      const select=$('filter');
      for(const option of select.options){
        const b=document.createElement('button');
        b.textContent=option.value||'All disciplines';
        b.onclick=()=>{select.value=option.value;select.onchange();};
        index.append(b);
      }
      const reset=select.onchange;
      select.onchange=()=>{
        reset();
        [...index.children].forEach((b,i)=>b.setAttribute('aria-pressed',i===select.selectedIndex));
      };
      select.onchange();
    }},
    cuts:{name:'Cuts ('+cuts.length+')',render(){
      if(!cuts.length){$('collection').innerHTML='<p>No registered cuts yet. Finished project videos will appear here.</p>';return;}
      searchable(cuts,items=>items.map(c=>`<article>
        <video muted playsinline preload="metadata" src="${c.url}#t=1"></video>
        <div><h3>${escapeText(c.project)}</h3><p>${escapeText(c.name)}</p></div>
        <a download href="${c.url}">Download</a>
        <button data-version="${c.url}" data-owner="${escapeText(c.id)}">Review cut</button></article>`).join(''),
        'Find a cut or project',c=>c.project);
    }},
    assets:{name:'Project assets ('+assets.length+')',render(){
      searchable(assets,items=>items.map(a=>
        `<article><span class="stamp">${escapeText(a.asset_id)} · ${escapeText(a.register)}</span>
         <h3>${escapeText(a.description)}</h3><p>${escapeText([a.creator,a.license,a.local_path].filter(Boolean).join(' · '))}</p>
         <button data-project="${escapeText(a.project)}">${escapeText(a.title||a.project)} ↗</button></article>`).join(''),
        'Find a recorded asset, credit or license',a=>a.title||a.project,true);
    }}
  });
}
function capabilities() {
  const entries = Object.entries(data.skills).map(([key,description])=>{
    const packs = Object.entries(data.packs).filter(([,pack])=>pack.skills.includes(key)).map(([name])=>name);
    return {key,description,packs:packs.length?packs:['studio']};
  });
  const tools = Object.entries(data.tools);
  collection('skills',{
    skills:{name:'Skills ('+entries.length+')', render(){
      searchable(entries,items=>items.map(s=>
        `<article><span class="stamp">${escapeText(s.packs.join(' / '))}</span>
        <h3>${escapeText(s.key.replaceAll('-',' '))}</h3><p>${escapeText(s.description)}</p>
        <button aria-label="Add to brief · ${escapeText(s.key)}" data-skill="${escapeText(s.key)}">Add to brief</button></article>`).join(''),
        'What do you want to make?',s=>s.packs,true);
    }},
    engines:{name:'Render engines', render(){
      const hw = data.hardware;
      const memory = n => n == null ? 'unknown' : (n/1024).toFixed(1)+' GiB';
      const gpu = hw.gpu.map(g => g.name + (g.unified_memory ? ' (shared)' :
        g.free_mb != null ? ' · '+memory(g.free_mb)+' free' : '')).join(', ');
      $('collection').innerHTML = `<p>${escapeText(hw.os)} · ${hw.threads || '?'} threads ·
        ${memory(hw.ram_mb)} RAM · ${memory(hw.disk_mb)} disk free<br>
        GPU · ${escapeText(gpu || 'Unknown')}</p>
        <p>Check versions or render disposable test scenes. Setup and repair use the workspace cache.</p>
        <div id="runtimeActions" class="actions">
        <button data-runtime="discover">Check versions</button>
        <button data-runtime="verify">Test renders</button>
        <button data-runtime="setup">Install web tools</button>
        <button data-runtime="repair">Repair web tools</button></div>
        <pre id="runtimeReport" aria-live="polite" style="white-space:pre-wrap;overflow-wrap:anywhere"></pre>`;
      const actions = $('runtimeActions');
      actions.onclick = async event => {
        const action = event.target.dataset.runtime;
        if (!action) return;
        if (['setup','repair'].includes(action) && !confirm('Download locked npm packages and replace the managed web tool cache?')) return;
        const report = $('runtimeReport');
        const busy = value => actions.querySelectorAll('button').forEach(b=>b.disabled=value);
        busy(true);
        report.textContent = 'Running '+action+'…';
        try {
          const response = await fetch('/api/engines',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({action})});
          const result = await response.json();
          if (!response.ok) throw Error(result.error || 'Runtime action failed');
          await refresh();
          if (!actions.isConnected) return;
          view.querySelector('button[data-key="engines"]')?.click();
          ($('runtimeReport') || report).textContent = action === 'verify' ?
            Object.entries(result).map(([k,v])=>k+' · '+v.state+' · '+(v.reason || v.seconds+'s')).join('\n') :
            JSON.stringify(result,null,2);
        } catch (err) { report.textContent = err.message; }
        finally {busy(false);}
      };
      searchable(Object.entries(data.routing), items=>items.map(([name,route])=>
        `<article><span class="stamp runtime ${route.available?'ready':''}">${route.available?'Detected':'Unavailable'}</span>
        <h3>${escapeText(name)}</h3><p>${escapeText(route.reason || 'Ready for a test render.')}</p></article>`).join(''),
        'Search render engines', ([,r])=>r.available?'Detected':'Unavailable',true);
    }},
    tools:{name:'Local tools ('+tools.length+')', render(){
      $('collection').innerHTML='<p>Detection checks local files. Verify model readiness and account access separately.</p>';
      searchable(tools,items=>items.map(([name,tool])=>
        `<article><span class="stamp runtime ${tool.found?'ready':''}">${tool.found?'Detected':'Missing'}</span>
        <h3>${escapeText(name)}</h3><p>${escapeText(tool.purpose)}</p></article>`).join(''),
        'Search by tool or task',([,tool])=>tool.found?'Detected':'Missing',true);
    }}
  });
}
function showStudios() {
  view.classList.add('studios');
  const entries = Object.entries(data.studios);
  searchable(entries,items=>items.map(([key,s])=>
    `<article>${studioArt(key)}
      <span class="stamp">${escapeText(s.workflow)}</span><h3>${escapeText(s.name)}</h3>
      <p>${escapeText(s.beats.replaceAll(' > ',' → '))}</p>
      <button aria-label="Start brief · ${escapeText(s.name)}" data-studio="${key}">Start brief</button></article>`).join(''),
    'Try anime, training or gameplay',([,s])=>s.workflow,true);
}
function render() {
  leaveSequence?.();
  leaveSequence=null;
  if(panel.open)panel.close();
  const current = document.querySelector('nav a[href="'+CSS.escape(location.hash)+'"]') || document.querySelector('nav a');
  const route=location.hash==='#brief'?'#brief':current.hash;
  document.querySelectorAll('nav a').forEach(a=>{
    a.classList.toggle('active',a===current);
    if(a===current)a.setAttribute('aria-current','page');
    else a.removeAttribute('aria-current');
  });
  $('title').textContent=route==='#brief'?'Production brief':current.textContent;
  $('new').hidden=route==='#brief';
  document.title=$('title').textContent+' · Rushes';
  document.body.dataset.route=route.slice(1);
  window.scrollTo(0,0);
  $('title').focus({preventScroll:true});
  $('menu').setAttribute('aria-expanded','false');
  $('film')?.pause();
  view.classList.remove('studios');
  view.replaceChildren();
  const {projects}=data;
  switch(route){
    case '#home':discover();break;
    case '#brief':brief();break;
    case '#review':review();break;
    case '#projects':
      searchable(projects,projectRows,'Project name, stage or skill',p=>p.stage);
      break;
    case '#studios':
      showStudios();
      break;
    case '#craft':
      library();
      break;
    case '#skills':
      capabilities();
      break;
    case '#usage':
      usage(projects);
      break;
    case '#sequence': sequence();
  }
}
document.querySelector('.close').onclick = () => panel.close();
view.onclick = event => {
  const button = event.target.closest('button');
  if(button?.dataset.version){
    preferredCuts.set(button.dataset.owner,button.dataset.version);
    watch(button.dataset.owner);
  }
  if(button?.dataset.resume){
    const id=button.dataset.resume;
    if(data.projects.find(p=>p.id===id)?.cuts?.length)watch(id);
    else inspectProject(id);
  }
  if (button?.dataset.select) selectProject(button.dataset.select);
  if (button?.dataset.studio) createProject(button.dataset.studio);
  if (button?.dataset.project) inspectProject(button.dataset.project);
  if (button?.dataset.skill) createProject(draft.mode,draft.aspect,button.dataset.skill);
  if (button?.dataset.technique) {
    const [group,key] = button.dataset.technique.split('/');
    createProject(draft.mode,draft.aspect,null,[group,key,data.craft[group][key]]);
  }
};
async function loadWorkspace() {
  try {
    await refresh();
    $('new').onclick = openIntake;
    $('new').disabled = false;
    render();
  } catch(e) {
    view.innerHTML='<p role="alert"></p><button id="retry">Retry</button>';
    view.querySelector('p').textContent=e.message;
    $('retry').onclick=loadWorkspace;
  }
}
$('menu').onclick = () => {
  $('menu').setAttribute('aria-expanded', $('menu').getAttribute('aria-expanded') !== 'true');
};
$('navigation').onclick = () => $('menu').setAttribute('aria-expanded','false');
document.querySelector('.skip').onclick=e=>{e.preventDefault();$('main').focus();};
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&$('menu').getAttribute('aria-expanded')==='true'){
    $('menu').setAttribute('aria-expanded','false');
    $('menu').focus();
  }
});
window.onhashchange = loadWorkspace;
loadWorkspace();
