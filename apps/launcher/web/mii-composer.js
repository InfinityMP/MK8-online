// SPDX-License-Identifier: AGPL-3.0-or-later
// Mii creator. The head is drawn by FFL from the local AFL library; the body is MK8's own MiiBodyMiddle
// (/api/mii/body, read from the prepared game). Every option is a button showing the Mii with that option.
import * as THREE from './vendor/three/three.module.js';
import {FFL,CharModel,FFLCharModelDescDefault} from './vendor/ffl/ffl.js';
import FFLShaderMaterial from './vendor/ffl/materials/FFLShaderMaterial.js';
import {GLTFLoader} from './vendor/three/GLTFLoader.js';
import {OrbitControls} from './vendor/three/OrbitControls.js';

const el=id=>document.getElementById(id);
const HEAD_SCALE=0.1; // FFL head units -> MiiBodyMiddle units (its own MiiFace placeholder is ~7 units tall)
const THUMB=84;
// Thumbnail framings (FFL head space: neck at y=0, head ~75 units tall).
const VIEWS={head:{y:34.5,h:104},face:{y:32,h:62},eyes:{y:32,h:30},nose:{y:25,h:32},mouth:{y:18,h:40}};
// Parts of the Mii, as the console's Mii Maker groups them. kind: style | color | toggle | range | skin | favorite | gender
const TABS=[
  ['body','Corpo',[[40,'Tipo','gender'],[41,'Altura','range'],[42,'Porte','range'],[39,'Cor favorita','favorite']]],
  ['face','Rosto',[[45,'Formato do rosto','style','face'],[46,'Tom de pele','skin'],[47,'Rugas','style','face'],[48,'Maquiagem','style','face']]],
  ['hair','Cabelo',[[49,'Penteado','style','head'],[50,'Cor do cabelo','color','head'],[51,'Inverter penteado','toggle']]],
  ['eyes','Olhos',[[52,'Olhos','style','eyes'],[53,'Cor dos olhos','color','eyes'],[54,'Tamanho','range'],[55,'Proporção','range'],[56,'Rotação','range'],[57,'Distância','range'],[58,'Altura','range']]],
  ['brows','Sobrancelhas',[[59,'Sobrancelhas','style','eyes'],[60,'Cor','color','eyes'],[61,'Tamanho','range'],[62,'Proporção','range'],[63,'Rotação','range'],[64,'Distância','range'],[65,'Altura','range']]],
  ['nose','Nariz',[[66,'Nariz','style','nose'],[67,'Tamanho','range'],[68,'Altura','range']]],
  ['mouth','Boca',[[69,'Boca','style','mouth'],[70,'Cor','color','mouth'],[71,'Tamanho','range'],[72,'Proporção','range'],[73,'Altura','range']]],
  ['beard','Barba',[[76,'Bigode','style','mouth'],[75,'Barba','style','face'],[74,'Cor','color','face'],[77,'Tamanho do bigode','range'],[78,'Altura do bigode','range']]],
  ['glasses','Óculos',[[79,'Óculos','style','face'],[80,'Cor','color','face'],[81,'Tamanho','range'],[82,'Altura','range']]],
  ['mole','Pinta',[[83,'Pinta','toggle'],[84,'Tamanho','range'],[85,'Posição horizontal','range'],[86,'Posição vertical','range']]],
];

let schema=new Map(), data=null, profiles=[], active=null, creating=false, dirty=false, tab='body', menu=0, editorLoaded=false;
let ffl=null, fflLoading=null, stage=null, thumbs=null, thumbScene=null, bodies=null, head=null, headY=10.56, redraw=0, thumbRun=0;
const thumbCache=new Map();
const status=text=>{i18n.text(el('mii-status'),text);notifyEditor();};
const hex=id=>id.map(v=>v.toString(16).padStart(2,'0')).join('');
function notifyEditor(){
  window.dispatchEvent(new CustomEvent('miieditorchange',{detail:{loaded:editorLoaded,creating,hasData:!!data,dirty,tab,profile:active?hex(active.id):null}}));
}

// ---- stage: body + head --------------------------------------------------------------------------------------
// The body plays MK8's own MiiBodyMiddle animations (idle, talk, dance...) and the FFL head follows its head bone.
// Clips ending in _o/_oe play once in the game; _l ones loop.
const AUTO_LOOPS=['Wait00_l','Talk00_l','Wait02_l','MessageHappy00_l','Wait05_l'];
const AUTO_GESTURES=['LookAround00_o','Scratch00_o','Wait01_o','Surprise02_o'];
// The body view is framed for the tallest Mii, so the height and build sliders visibly change the body.
const FRAME_HEIGHT=10.56*1.27+8;
const calm=matchMedia('(prefers-reduced-motion: reduce)').matches;
let rig=null, mixer=null, clips=new Map(), action=null, headBone=null, autoStep=0, autoLeft=0;
// (a private or locked-down WebView may refuse storage; the choice is then only kept for this session)
let motion=(()=>{try{return localStorage.getItem('mk8-mii-motion');}catch{return null;}})()||(calm?'Wait00_l':'auto');
const bodyScale=new THREE.Vector3(1,1,1), targetScale=new THREE.Vector3(1,1,1);
function setupStage(){
  const renderer=new THREE.WebGLRenderer({canvas:el('mii-stage'),antialias:true,preserveDrawingBuffer:true});
  renderer.setSize(560,640,false);renderer.outputColorSpace=THREE.SRGBColorSpace;
  const scene=new THREE.Scene();scene.background=new THREE.Color('#303033');
  scene.add(new THREE.HemisphereLight(0xffffff,0x6a7480,2.2));
  const sun=new THREE.DirectionalLight(0xffffff,1.6);sun.position.set(6,14,12);scene.add(sun);
  const floor=new THREE.Mesh(new THREE.CircleGeometry(6,48),new THREE.MeshStandardMaterial({color:0x242426}));
  floor.rotation.x=-Math.PI/2;scene.add(floor);
  const camera=new THREE.PerspectiveCamera(28,560/640,0.5,200);
  const controls=new OrbitControls(camera,renderer.domElement);controls.enablePan=false;controls.minDistance=8;controls.maxDistance=70;
  const render=()=>renderer.render(scene,camera);controls.addEventListener('change',()=>{if(!stage.running)render();});
  stage={renderer,scene,camera,controls,render,view:'body',last:0,visible:true,running:false,framed:false};
  // Animate only while the stage is on screen and the launcher window is shown.
  new IntersectionObserver(([entry])=>{stage.visible=entry.isIntersecting;animate();}).observe(el('mii-stage'));
  document.addEventListener('visibilitychange',animate);
  frame('body');
}
function animate(){
  if(!stage)return;
  const on=stage.visible&&!document.hidden&&!!rig;
  if(on===stage.running)return;
  stage.running=on;stage.last=performance.now();
  stage.renderer.setAnimationLoop(on?tick:null);
}
function tick(){
  const now=performance.now(),dt=Math.min((now-stage.last)/1000,.1);stage.last=now;
  if(motion==='auto')autoMotion(dt);
  mixer?.update(dt);
  bodyScale.lerp(targetScale,1-Math.exp(-dt*9));
  pose();
  if(stage.view==='face')follow(dt);
  stage.render();
}
function pose(){
  if(rig)rig.scale.copy(bodyScale);
  if(!head)return;
  if(!headBone){head.meshes.position.set(0,headY,-0.4*bodyScale.z);return;}
  rig.updateMatrixWorld(true);
  headBone.getWorldPosition(head.meshes.position);
  // The head turns with the bones but keeps its own size: the body scale stretches the body only.
  head.meshes.quaternion.identity();
  for(let b=headBone;b&&b!==rig;b=b.parent)head.meshes.quaternion.premultiply(b.quaternion);
}
function faceCenter(){
  if(!head)return new THREE.Vector3(0,headY+3.6,0);
  head.meshes.updateMatrixWorld(true);
  return head.meshes.localToWorld(new THREE.Vector3(0,36,0));
}
function follow(dt){
  const step=faceCenter().sub(stage.controls.target).multiplyScalar(1-Math.exp(-dt*6));
  stage.controls.target.add(step);stage.camera.position.add(step);stage.controls.update();
}
function frame(view){
  stage.view=view;
  for(const b of document.querySelectorAll('.mii-view [data-view]'))b.setAttribute('aria-pressed',String(b.dataset.view===view));
  if(view==='face'){
    const c=faceCenter();stage.controls.target.copy(c);stage.camera.position.set(c.x,c.y+1,c.z+17);
  }else{
    const y=FRAME_HEIGHT*.5;stage.controls.target.set(0,y,0);stage.camera.position.set(0,y+1,FRAME_HEIGHT*2.45);
  }
  stage.controls.update();stage.render();
}
function play(name){
  if(!mixer)return;
  const clip=clips.get(name);
  if(!clip){
    mixer.stopAllAction();action=null;
    for(const body of Object.values(bodies))body.traverse(m=>m.isSkinnedMesh&&m.skeleton.pose());
    return;
  }
  const next=mixer.clipAction(clip),once=!name.endsWith('_l');
  next.reset();next.setLoop(once?THREE.LoopOnce:THREE.LoopRepeat,Infinity);next.clampWhenFinished=once;
  if(action&&action!==next)action.fadeOut(.35);
  next.fadeIn(action?.35:0).play();action=next;
}
function autoMotion(dt){
  if((autoLeft-=dt)>0||!clips.size)return;
  // A calm loop for a while, then a short gesture, as the Miis waiting in the game's lobby.
  const gesture=autoStep%2===1,list=gesture?AUTO_GESTURES:AUTO_LOOPS;
  const name=list[Math.floor(autoStep/2)%list.length];autoStep++;
  if(!clips.has(name))return;
  play(name);autoLeft=gesture?clips.get(name).duration:Math.max(6,clips.get(name).duration*2);
}
function chooseMotion(value){
  motion=value;try{localStorage.setItem('mk8-mii-motion',value);}catch{/* optional preference */}
  autoLeft=0;autoStep=0;
  if(value!=='auto')play(value);
  if(stage&&!stage.running)tick();
}
async function loadBodies(){
  if(!stage)return;
  try{
    const response=await fetch('/api/mii/body',{headers:{'X-MK8-Token':token}});
    if(!response.ok)throw Error((await response.json()).error);
    const gltf=await new GLTFLoader().parseAsync(await response.arrayBuffer(),'');
    const group=new THREE.Group();
    for(const node of [...gltf.scene.children])group.add(node);  // (adding a node elsewhere removes it from gltf.scene)
    bodies={};
    for(const name of ['MaleBody','FemaleBody']){
      const node=group.getObjectByName(name);
      if(!node)throw Error('Corpo Mii: '+name+' ausente.');
      bodies[name]=node;node.visible=false;
      // The bind pose bounds do not cover the animated body.
      node.traverse(m=>{if(m.isMesh){m.material=m.material.clone();m.frustumCulled=false;}});
    }
    headBone=group.getObjectByName('head')??null;
    stage.scene.add(group);rig=group;
    mixer=new THREE.AnimationMixer(rig);
    clips=new Map(gltf.animations.map(c=>[c.name,c]));
    // A chosen one-time gesture repeats after a short pause.
    mixer.addEventListener('finished',({action:done})=>{
      if(motion!=='auto'&&done===action)setTimeout(()=>{if(done===action&&motion!=='auto')done.reset().play();},1200);
    });
    el('mii-motion').disabled=!clips.size;
    if(motion!=='auto')play(clips.has(motion)||motion==='none'?motion:(motion='auto'));
    el('mii-motion').value=motion;
  }catch(e){bodies=null;rig=null;mixer=null;status(e.message);}
  updateStage();animate();
}
// The game's body scale from the Mii's height (offset 41) and build (42), as FFL's getBodyScale.
function bodyScaleOf(bytes){
  if(!bytes)return {x:1,y:1,z:1};
  const height=bytes[41],build=bytes[42];
  const x=build*(height*(.47/128)+.4)/128+height*(.23/128)+.4;
  return {x,y:height*(.77/128)+.5,z:x};
}
function updateStage(){
  if(!stage)return;
  const gender=data?.[40]===1?'FemaleBody':'MaleBody';
  let favorite=new THREE.Color('#d21e14');
  const scale=bodyScaleOf(data),next=ffl&&data?makeModel(data,stage.renderer):null;
  if(next)favorite=next.favoriteColor.clone();
  targetScale.set(scale.x,scale.y,scale.z);
  if(!stage.framed)bodyScale.copy(targetScale);  // the first body appears at its size; later changes grow or shrink
  if(bodies){
    for(const [name,node] of Object.entries(bodies)){
      node.visible=name===gender;
      if(node.visible)el('mii-stage').dataset.body=name;
      node.traverse(m=>{
        if(!m.isMesh)return;
        const mat=m.material.name;
        if(mat==='mt_body')m.material.color.copy(favorite);
        else if(mat==='mt_scarf')m.material.color.copy(favorite).lerp(new THREE.Color(1,1,1),.55);
      });
    }
  }
  if(head){stage.scene.remove(head.meshes);head.dispose();head=null;}
  if(next){
    const bone=bodies?.[gender]?.userData?.head??[0,10.56,-0.4];
    headY=bone[1]*scale.y;
    next.meshes.scale.setScalar(HEAD_SCALE);
    stage.scene.add(next.meshes);head=next;el('mii-stage').dataset.head='true';
  }
  pose();
  if(!stage.framed){stage.framed=true;frame(stage.view);}
  else if(!stage.running)stage.render();
}
function makeModel(bytes,renderer){
  try{
    const model=new CharModel(ffl,new Uint8Array(bytes),FFLCharModelDescDefault,THREE.MeshStandardMaterial);
    try{model.initTextures(renderer,FFLShaderMaterial);}catch(e){model.dispose();throw e;}
    return model;
  }catch(e){status(e.message);return null;}
}
const scheduleStage=()=>{cancelAnimationFrame(redraw);redraw=requestAnimationFrame(updateStage);};

// ---- FFL (head) ---------------------------------------------------------------------------------------------
async function loadFFL(){
  if(!stage)return false;
  if(ffl)return true;
  if(fflLoading)return fflLoading;
  fflLoading=(async()=>{
    const response=await fetch('/api/mii/composer/resource',{headers:{'X-MK8-Token':token}});
    if(!response.ok){await response.text();el('mii-library').hidden=false;return false;}  // (read: an unread body stays in flight)
    status('Carregando peças do Mii…');
    // (read the whole AFL first: FFL would wait for its wasm before reading the body, keeping this response open)
    const bytes=new Uint8Array(await response.arrayBuffer());
    libraryReady=true;
    ffl=await FFL.initWithResource(bytes,ModuleFFL({locateFile:n=>'/vendor/ffl/'+n}));
    ffl.module._FFLSetLinearGammaMode(1);
    const canvas=document.createElement('canvas');canvas.width=canvas.height=THUMB;
    thumbs=new THREE.WebGLRenderer({canvas,alpha:true,antialias:true,preserveDrawingBuffer:true});
    thumbs.outputColorSpace=THREE.SRGBColorSpace;
    thumbScene=new THREE.Scene();
    thumbScene.add(new THREE.HemisphereLight(0xffffff,0x6a7480,2.2));
    const sun=new THREE.DirectionalLight(0xffffff,1.6);sun.position.set(60,140,120);thumbScene.add(sun);
    el('mii-library').hidden=true;status('');
    return true;
  })();
  try{return await fflLoading;}catch(e){status(e.message);el('mii-library').hidden=false;return false;}finally{fflLoading=null;}
}
function fflColor(fn,index){
  const m=ffl.module,ptr=m._malloc(16);
  m[fn](ptr,index);
  const c=new THREE.Color(m.HEAPF32[ptr/4],m.HEAPF32[ptr/4+1],m.HEAPF32[ptr/4+2]);
  m._free(ptr);return c;
}
function iconCamera(view){
  const v=VIEWS[view]??VIEWS.head;
  const camera=new THREE.PerspectiveCamera(2*Math.atan(v.h/2/600)*180/Math.PI,1,400,800);
  camera.position.set(0,v.y,600);camera.lookAt(0,v.y,0);return camera;
}
function thumbnail(offset,value,view){
  const bytes=data.slice();bytes[offset]=value;
  const key=offset+':'+value+':'+view+':'+hex(Array.from(bytes));
  if(thumbCache.has(key))return thumbCache.get(key);
  const model=makeModel(bytes,thumbs);
  if(!model)return null;
  try{
    // The head uses lit materials, so the icon scene has the stage's lights.
    thumbScene.add(model.meshes);
    thumbs.render(thumbScene,iconCamera(view));
    const canvas=document.createElement('canvas');canvas.width=canvas.height=THUMB;
    canvas.getContext('2d').drawImage(thumbs.domElement,0,0);
    if(thumbCache.size>900)thumbCache.clear();
    thumbCache.set(key,canvas);return canvas;
  }finally{thumbScene.remove(model.meshes);model.dispose();}
}

// ---- option panel ------------------------------------------------------------------------------------------
function setValue(offset,value){
  if(!data||data[offset]===value)return;
  data[offset]=value;dirty=true;
  for(const b of el('mii-options').querySelectorAll(`[data-offset="${offset}"][data-value]`))b.setAttribute('aria-pressed',String(Number(b.dataset.value)===value));
  scheduleStage();
  status('Alterações não salvas.');
}
function choice(offset,value,label){
  const b=document.createElement('button');b.type='button';b.className='mii-choice';
  b.dataset.offset=offset;b.dataset.value=value;b.setAttribute('aria-pressed',String(data?.[offset]===value));
  b.setAttribute('aria-label',label);b.title=label;
  b.onclick=()=>{setValue(offset,value);if(TABS.find(t=>t[0]===tab)[2].some(f=>f[0]!==offset&&['style','color'].includes(f[2])))refreshThumbs();};
  return b;
}
function openTab(key){
  tab=key;
  notifyEditor();
  for(const t of el('mii-tabs').children)t.setAttribute('aria-selected',String(t.dataset.part===key));
  const box=el('mii-options');box.replaceChildren();
  if(stage)frame(key==='body'?'body':'face');
  if(!data){const p=document.createElement('p');i18n.text(p,'Dê um nome ao Mii e toque em Criar Mii para começar.');box.append(p);return;}
  for(const [offset,label,kind,view] of TABS.find(t=>t[0]===key)[2]){
    const field=schema.get(offset);if(!field)continue;
    const section=document.createElement('section');section.className='mii-field';
    const title=document.createElement('h3');i18n.text(title,label);section.append(title);
    if(kind==='range'){
      const row=document.createElement('div');row.className='mii-range';
      const input=document.createElement('input');input.type='range';input.min=field.min;input.max=field.max;input.step=1;
      input.value=data[offset];input.dataset.offset=offset;input.setAttribute('aria-label',i18n.t(label));
      const minus=document.createElement('button'),plus=document.createElement('button');minus.type=plus.type='button';
      minus.innerHTML='<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8h10"/></svg>';
      plus.innerHTML='<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8h10M8 3v10"/></svg>';
      minus.setAttribute('aria-label','−');plus.setAttribute('aria-label','+');
      const set=v=>{v=Math.max(field.min,Math.min(field.max,v));input.value=v;setValue(offset,v);};
      input.oninput=()=>set(Number(input.value));minus.onclick=()=>set(data[offset]-1);plus.onclick=()=>set(data[offset]+1);
      row.append(minus,input,plus);section.append(row);
    }else{
      const grid=document.createElement('div');
      grid.className=kind==='style'||kind==='color'?'mii-grid':'mii-swatches';
      for(let v=field.min;v<=field.max;v++){
        let text=`${i18n.t(label)} ${v+1}`;
        if(kind==='gender')text=i18n.t(v?'Feminino':'Masculino');
        if(kind==='toggle')text=i18n.t(v?'Sim':'Não');
        const b=choice(offset,v,text);
        if(kind==='gender'||kind==='toggle'){b.classList.add('mii-word');b.textContent=text;}
        else if(kind==='skin'||kind==='favorite'){
          b.classList.add('mii-swatch');
          if(ffl)b.style.background='#'+fflColor(kind==='skin'?'_FFLGetFacelineColor':'_FFLGetFavoriteColor',v).getHexString();
          else b.textContent=v+1;
        }else{b.dataset.view=view;b.dataset.kind=kind;if(!ffl)b.textContent=v+1;}
        grid.append(b);
      }
      section.append(grid);
    }
    box.append(section);
  }
  refreshThumbs();
}
// Draws the visible option buttons a few at a time, so the page stays responsive.
async function refreshThumbs(){
  if(!ffl||!data)return;
  const run=++thumbRun;
  delete el('mii-options').dataset.thumbnails;
  const buttons=[...el('mii-options').querySelectorAll('.mii-choice[data-view]')];
  for(let i=0;i<buttons.length;i++){
    if(run!==thumbRun)return;
    const b=buttons[i];
    const canvas=thumbnail(Number(b.dataset.offset),Number(b.dataset.value),b.dataset.view);
    if(canvas){const copy=b.querySelector('canvas')||document.createElement('canvas');copy.width=copy.height=THUMB;
      copy.getContext('2d').clearRect(0,0,THUMB,THUMB);copy.getContext('2d').drawImage(canvas,0,0);b.replaceChildren(copy);}
    if(i%6===5)await new Promise(r=>setTimeout(r,0));
  }
  el('mii-options').dataset.thumbnails='ready';
}

// ---- profiles ------------------------------------------------------------------------------------------------
function setName(bytes,name){
  bytes.fill(0,16,38);
  [...name].slice(0,10).forEach((c,i)=>{const u=c.charCodeAt(0);bytes[16+2*i]=u&255;bytes[17+2*i]=u>>8;});
}
function listProfiles(){
  const box=el('mii-saved');
  const options=profiles.map(profile=>new Option(profile.appearance.name,hex(profile.id)));
  if(creating)options.unshift(new Option(i18n.t('Novo Mii'),'',true,true));
  box.replaceChildren(...options);
  box.value=!creating&&active?hex(active.id):'';
}
el('mii-saved').onchange=async event=>{
  const box=event.currentTarget;
  const next=profiles.find(profile=>hex(profile.id)===box.value);
  if(el('mii-save').disabled)return;
  el('mii-save').disabled=true;
  try{if(next)await switchTo(next);}
  finally{listProfiles();el('mii-save').disabled=false;}
};
async function load(){
  const info=await api('mii');
  profiles=info.profiles;active=info.active;
  if(active){
    creating=false;data=new Uint8Array((await api('mii/export')).data);
    el('mii-name').value=active.appearance.name;
  }else{creating=true;data=null;el('mii-name').value='';}
  dirty=false;
  updateSaveLabel();
  editorLoaded=true;listProfiles();openTab(tab);scheduleStage();
  if(creating)status('Dê um nome ao Mii e toque em Criar Mii para começar.');
}
function updateSaveLabel(){
  i18n.text(el('mii-save'),creating?'Criar Mii':el('mii-play-prompt').hidden?'Salvar Mii':'Salvar e continuar');
}
new MutationObserver(updateSaveLabel).observe(el('mii-play-prompt'),{attributes:true,attributeFilter:['hidden']});
async function switchTo(p){
  if(dirty&&!confirm(i18n.t('Descartar as alterações não salvas?')))return;
  try{await api('mii/select',{id:hex(p.id)});await load();status('');}catch(e){status(e.message);}
}
const deleteDialog=el('mii-delete-dialog'), confirmDelete=el('mii-delete-confirm');
el('mii-delete').onclick=()=>{
  const selected=profiles.find(profile=>hex(profile.id)===el('mii-saved').value);
  if(!selected||el('mii-save').disabled)return;
  deleteDialog.dataset.profileId=hex(selected.id);
  i18n.text(el('mii-delete-warning'), `Tem certeza de que deseja excluir ${selected.appearance.name}? Isso não pode ser desfeito.`);
  deleteDialog.showModal();
};
deleteDialog.addEventListener('cancel', event=>{if(confirmDelete.disabled)event.preventDefault();});
confirmDelete.onclick=async()=>{
  if(confirmDelete.disabled||el('mii-save').disabled)return;
  const cancel=el('mii-delete-cancel');
  confirmDelete.disabled=cancel.disabled=el('mii-save').disabled=true;
  try{
    const result=await api('mii/delete',{id:deleteDialog.dataset.profileId});
    await load();
    status(result.files_removed?'Mii excluído.':'Mii excluído da lista. Não foi possível limpar todos os arquivos do perfil.');
  }catch(e){status(e.message);}
  finally{
    deleteDialog.close();
    confirmDelete.disabled=cancel.disabled=el('mii-save').disabled=false;
    if(!profiles.length)el('mii-name').focus();
  }
};
el('mii-export').onclick=()=>{
  if(!data||dirty||creating)return;
  const link=document.createElement('a');
  link.download='mii-'+hex(active.id)+'.charinfo';
  link.href='data:application/octet-stream;base64,'+btoa(String.fromCharCode(...data));
  link.click();
};
el('mii-import').onclick=()=>el('mii-import-file').click();
el('mii-import-file').onchange=async event=>{
  const file=event.target.files[0];
  event.target.value='';
  if(!file)return;
  if(file.size!==88){status('Importe um arquivo Switch .charinfo de exatamente 88 bytes.');return;}
  if((dirty||(creating&&el('mii-name').value.trim()))&&!confirm(i18n.t('Descartar as alterações não salvas?')))return;
  try{
    await api('mii/import',Array.from(new Uint8Array(await file.arrayBuffer())));
    await load();
    status('Mii importado.');
    prepareForGame();
  }catch(e){status(e.message);}
};
el('mii-new').onclick=()=>{
  if(dirty&&!confirm(i18n.t('Descartar as alterações não salvas?')))return;
  creating=true;data=null;dirty=false;el('mii-name').value='';el('mii-name').focus();
  i18n.text(el('mii-save'),'Criar Mii');listProfiles();openTab('body');scheduleStage();
  status('Dê um nome ao Mii e toque em Criar Mii para começar.');
};
el('mii-save').onclick=async()=>{
  const name=el('mii-name').value.trim();
  if(!name||name.length>10){status('Use um nome de 1 a 10 caracteres.');el('mii-name').focus();return;}
  el('mii-save').disabled=true;
  try{
    if(creating){
      await api('mii/create',{name,color:0,gender:0});
      tab='face';await load();status('Mii criado. Escolha rosto, cabelo, olhos e o resto; depois salve.');
      prepareForGame();
    }else{
      const bytes=data.slice();setName(bytes,name);
      await api('mii/data',Array.from(bytes));
      await load();status('Mii salvo. O jogo usa este Mii na próxima vez que abrir.');
      await libraryDownload;
      await prepareForGame();
      window.dispatchEvent(new Event('miireadytoplay'));
    }
  }catch(e){status(e.message);}finally{el('mii-save').disabled=false;}
};
el('mii-name').oninput=()=>{if(!creating){dirty=true;status('Alterações não salvas.');}};
for(const b of document.querySelectorAll('.mii-view [data-view]'))b.onclick=()=>stage&&frame(b.dataset.view);
el('mii-motion').value=motion;el('mii-motion').onchange=e=>chooseMotion(e.target.value);

// ---- parts library and the game's Mii resources ------------------------------------------------------
let libraryDownload=null,libraryReady=false,creatorReady=false;
function downloadLibrary(){
  if(libraryReady)return;
  if(!libraryDownload)libraryDownload=fetchLibrary().finally(()=>{libraryDownload=null;});
  return libraryDownload;
}
async function fetchLibrary(){
  el('mii-library').hidden=false;el('mii-library-download').disabled=true;
  i18n.text(el('mii-library-status'),'Baixando biblioteca do Internet Archive…');
  try{
    let job=await api('mii/composer/download',{});
    while(job.state==='running'){
      await new Promise(r=>setTimeout(r,700));
      job=await api('mii/composer/download');
    }
    if(job.state!=='done')throw new Error(job.detail||'Não foi possível baixar a biblioteca Mii.');
    libraryReady=true;
    el('mii-library-status').textContent='';
    if(await loadFFL()){openTab(tab);scheduleStage();}
    await prepareForGame({onlyMissing:true});
  }catch(e){i18n.text(el('mii-library-status'),e.message);}
  finally{el('mii-library-download').disabled=false;}
}
// Don't allocate WebGL contexts or load the parts library on unrelated screens.
let previewStart;
async function startPreview(){
  try{setupStage();}catch(e){
    console.warn('Mii preview could not start:',e);
    stage?.renderer.dispose();
    stage=null;
    status('A prévia 3D do Mii não abriu neste PC (WebGL indisponível). Você ainda pode criar e salvar o Mii.');
  }
  const ready=await loadFFL();
  if(stage)loadBodies();
  if(ready){openTab(tab);scheduleStage();}
}
async function autoLibrary(){
  if(!creatorReady||el('miis').hidden)return;
  if(!previewStart)previewStart=startPreview();
  await previewStart;
  if(el('miis').hidden)return;
  if(libraryReady)return prepareForGame({onlyMissing:true});
  await downloadLibrary();
}
el('mii-library-download').onclick=downloadLibrary;
window.addEventListener('launchertabchange',autoLibrary);
el('mii-library-browse').onclick=async()=>{
  try{
    const r=await api('browse',{kind:'afl',language:i18n.language,title:i18n.t('Biblioteca de peças'),current:el('mii-library-path').value.trim()});
    if(r.path)el('mii-library-path').value=r.path;
  }catch(e){status(e.message);}
};
el('mii-library-load').onclick=async()=>{
  try{
    await api('mii/composer/resource',{path:el('mii-library-path').value.trim()});
    libraryReady=true;
    if(await loadFFL()){openTab(tab);scheduleStage();}
    prepareForGame();
  }catch(e){status(e.message);}
};
// The game draws Miis with resources generated once from the same library (mii_resources). Done automatically.
let preparing;
function prepareForGame({onlyMissing=false}={}){
  if(!libraryReady||!active)return;
  if(!preparing) preparing=prepareResources(onlyMissing).finally(()=>{preparing=null;});
  return preparing;
}
async function prepareResources(onlyMissing){
  try{
    const resources=await api('mii/resources');
    if(resources?.enabled||(onlyMissing&&resources))return;
    const native=await api('mii/native');
    if(onlyMissing&&native.enabled)return;
    if(native.enabled)await api('mii/native/enabled',{expected:Array.from(data),enabled:false});
    await api('mii/resources/generate',{});
    status('Preparando os modelos do Mii para o jogo…');
    for(;;){
      await new Promise(r=>setTimeout(r,1000));
      const job=await api('mii/resources/job');
      if(job.state!=='running'){status(job.state==='failed'?job.detail:'Mii pronto para o jogo.');break;}
    }
  }catch(e){status(e.message);}
}

// ---- start ---------------------------------------------------------------------------------------------------
for(const [key,label] of TABS){
  const t=document.createElement('button');t.type='button';t.dataset.part=key;t.setAttribute('role','tab');
  i18n.text(t,label);t.onclick=()=>openTab(key);el('mii-tabs').append(t);
}
(async()=>{
  try{
    for(const f of await api('mii/fields'))schema.set(f.offset,f);
    await load();
    creatorReady=true;autoLibrary();
  }catch(e){status(e.message);}
})();
// The game's Mii editor (its applet, or Perfil Mii in the F1 menu) opens this screen.
setInterval(async()=>{
  try{const r=await api('mii/menu');if(r.menu!==menu){menu=r.menu;window.showTab?.('miis');}}catch(_){}
},2000);
window.addEventListener('languagechange',()=>openTab(tab));
// The active Mii's face, for the Multiplayer tab.
window.miiIcon=async canvas=>{
  try{
    if(!data||creating||!(await loadFFL()))return;
    const icon=thumbnail(39,data[39],'head');
    if(icon){const c=canvas.getContext('2d');c.clearRect(0,0,canvas.width,canvas.height);c.drawImage(icon,0,0,canvas.width,canvas.height);}
  }catch(_){}
};
window.addEventListener('beforeunload',()=>{head?.dispose();stage?.renderer.dispose();thumbs?.dispose();});
