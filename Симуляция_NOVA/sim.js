'use strict';
(() => {
  const $ = id => document.getElementById(id);
  if (!window.THREE) { $('error').hidden=false; $('error').textContent='Не удалось загрузить 3D-библиотеку. Проверьте папку vendor рядом с файлом index.html.'; return; }
  let renderer;
  try { renderer = new THREE.WebGLRenderer({antialias:true}); }
  catch (e) { $('error').hidden=false; $('error').textContent='Браузер не запустил WebGL. Попробуйте открыть файл в Chrome или Edge с включённым аппаратным ускорением.'; return; }
  const host=$('scene'); renderer.setPixelRatio(Math.min(devicePixelRatio,2)); renderer.setSize(host.clientWidth,host.clientHeight); renderer.shadowMap.enabled=true; renderer.shadowMap.type=THREE.PCFSoftShadowMap; renderer.outputColorSpace=THREE.SRGBColorSpace; host.appendChild(renderer.domElement);
  const scene=new THREE.Scene(); scene.background=new THREE.Color(0xe8ece4);
  const camera=new THREE.PerspectiveCamera(38,1,.03,100); let azimuth=-.72, elevation=.82, zoom=13.5, follow=false, target=new THREE.Vector3(0,.15,0);
  const hemi=new THREE.HemisphereLight(0xffffff,0x899d87,2.0); scene.add(hemi);
  const sun=new THREE.DirectionalLight(0xfff8ea,2.2); sun.position.set(-4,9,-5); sun.castShadow=true; sun.shadow.mapSize.set(2048,2048); Object.assign(sun.shadow.camera,{left:-9,right:9,top:9,bottom:-9,near:.1,far:25}); sun.shadow.bias=-.0003; scene.add(sun);
  const frontLight=new THREE.DirectionalLight(0xeaf3ff,1.25);frontLight.position.set(1.5,3,5);scene.add(frontLight);
  const material=(color,roughness=.7,metalness=0)=>new THREE.MeshStandardMaterial({color,roughness,metalness});
  const white=material(0xeceeea,.36), black=material(0x20272a,.6), glass=material(0x101d22,.2,.18), wood=material(0xb99c7d), wall=material(0xf5f2ea), green=material(0x659775), moss=material(0x799477), steel=material(0x68777a,.3,.6);
  function box(parent,w,h,d,mat,x,y,z){const m=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),mat);m.position.set(x,y,z);m.castShadow=true;m.receiveShadow=true;parent.add(m);return m;}
  function cylinder(parent,r,h,mat,x,y,z){const m=new THREE.Mesh(new THREE.CylinderGeometry(r,r,h,32),mat);m.position.set(x,y,z);m.castShadow=true;parent.add(m);return m;}
  const floor=box(scene,10,.06,8,material(0xd7d0bd),0,-.03,0); floor.receiveShadow=true;
  for(let i=-9;i<=9;i++){const l=box(scene,.012,.001,8,material(0xc5bda9),i*.5,.001,0);l.castShadow=false;}
  const colliders=[];let scenarioBoxes=[];
  function obstacle(x,z,w,d,h,mat=wood){box(scene,w,h,d,mat,x,h/2,z);colliders.push({minX:x-w/2,maxX:x+w/2,minZ:z-d/2,maxZ:z+d/2});}
  // Outer walls of the 1-story house (10m x 8m), open-top cutaway (h=1.35m).
  obstacle(0,-4,10,.14,1.35,wall);obstacle(0,4,10,.14,1.35,wall);obstacle(-5,0,.14,8,1.35,wall);obstacle(5,0,.14,8,1.35,wall);
  // Interior partition walls with wide doorways (>= 0.9m) for robot navigation.
  // Z=0 divider: Bedroom (-5..0.5), Bathroom (0.5..3.0), Toilet (3.0..5.0)
  obstacle(-2.75,0,4.5,.12,1.30,wall); // doorway to Bedroom at x=-0.5..0.5
  obstacle(.9,0,.8,.12,1.30,wall);    // doorway to Bathroom at x=1.3..2.2
  obstacle(2.85,0,1.3,.12,1.30,wall);  // doorway to Toilet at x=3.5..4.4
  obstacle(4.7,0,.6,.12,1.30,wall);
  // Vertical dividers between Bedroom / Bathroom / Toilet (z=-4..0)
  obstacle(.5,-2,.12,4,1.30,wall);
  obstacle(3.0,-2,.12,4,1.30,wall);
  // Divider between Living Room and Kitchen (x=0.5, z=0..4) with wide 2m archway
  obstacle(.5,.25,.12,.5,1.30,wall);
  obstacle(.5,3.25,.12,1.5,1.30,wall);
  // 1. Bedroom (top-left): bed with headboard/pillows, nightstand with lamp, wardrobe
  box(scene,2.4,.005,2.2,material(0xcad5c5),-3.5,.003,-2.5); // bedroom rug
  obstacle(-3.6,-2.6,1.8,1.4,.20,wood); // bed frame
  box(scene,1.85,.55,.10,wood,-3.6,.275,-3.32); // headboard
  box(scene,1.68,.14,1.28,white,-3.6,.27,-2.58); // mattress
  box(scene,1.70,.05,.82,material(0x9fb8a8),-3.6,.35,-2.34); // blanket
  box(scene,.55,.08,.32,material(0xf7f5ef),-3.95,.37,-3.02);box(scene,.55,.08,.32,material(0xf7f5ef),-3.25,.37,-3.02); // pillows
  obstacle(-2.4,-3.5,.52,.48,.42,wood); // nightstand
  cylinder(scene,.06,.14,steel,-2.4,.49,-3.5);cylinder(scene,.12,.14,material(0xffe9b8),-2.4,.62,-3.5); // lamp
  obstacle(-4.6,-1.0,.55,1.3,.78,wood); // wardrobe
  box(scene,.02,.70,.58,material(0xa4886b),-4.32,.39,-1.32);box(scene,.02,.70,.58,material(0xa4886b),-4.32,.39,-.68); // doors
  // 2. Bathroom (top-center): bathtub with faucet, vanity with mirror, bath mat
  box(scene,1.0,.005,.65,material(0x9cc0c9),1.75,.003,-2.4); // bath mat
  obstacle(1.75,-3.35,1.6,.75,.36,white); // tub
  box(scene,1.38,.04,.55,material(0xa9d4de),1.75,.36,-3.35); // water
  cylinder(scene,.025,.12,steel,1.05,.42,-3.35); // faucet
  obstacle(2.65,-1.7,.52,.95,.46,white); // vanity
  box(scene,.36,.04,.52,material(0xdce8eb),2.62,.48,-1.7); // basin
  box(scene,.02,.48,.68,white,2.91,.88,-1.7); // mirror frame
  box(scene,.025,.42,.62,material(0xd6edf5,.08,.75),2.895,.88,-1.7); // bright mirror glass
  // 3. Toilet (top-right): realistic toilet + cabinet
  obstacle(4.0,-3.45,.46,.65,.24,white); // toilet base
  cylinder(scene,.19,.16,white,4.0,.30,-3.32); // bowl
  box(scene,.42,.38,.20,white,4.0,.43,-3.65); // tank
  obstacle(4.65,-1.6,.42,.60,.52,material(0xa9bba8)); // cabinet
  // 4. Living Room (bottom-left): rug, sofa with cushions, coffee table, TV stand + TV, plant
  box(scene,2.6,.005,2.2,material(0xc9c2b2),-3.1,.003,1.8); // living room rug
  obstacle(-3.4,2.6,2.0,.85,.24,material(0x9db09c)); // sofa base
  box(scene,2.0,.42,.18,material(0x8da18c),-3.4,.42,2.94); // backrest
  box(scene,.18,.34,.85,material(0x8da18c),-4.31,.35,2.6);box(scene,.18,.34,.85,material(0x8da18c),-2.49,.35,2.6); // armrests
  box(scene,1.62,.10,.65,material(0xd9e4d2),-3.4,.29,2.55); // seat cushion
  box(scene,.32,.22,.12,material(0xe6b89c),-4.0,.42,2.78);box(scene,.32,.22,.12,material(0xe6b89c),-2.8,.42,2.78); // throw pillows
  obstacle(-3.4,1.25,1.15,.65,.06,wood); // coffee table top (elevated visually, collider covers footprint)
  for(const [lx,lz] of [[-3.9,.98],[-2.9,.98],[-3.9,1.52],[-2.9,1.52]])box(scene,.06,.26,.06,black,lx,.13,lz);
  box(scene,1.15,.05,.65,wood,-3.4,.28,1.25);box(scene,.24,.03,.18,material(0x659775),-3.55,.32,1.22); // book on table
  obstacle(-.2,3.65,1.5,.42,.34,material(0x4b5254)); // TV stand
  box(scene,1.05,.55,.04,glass,-.2,.66,3.72); // flat-screen TV
  const pot=cylinder(scene,.22,.28,material(0xc18c74),-4.45,0.14,3.45);colliders.push({minX:-4.67,maxX:-4.23,minZ:3.23,maxZ:3.67});
  for(let i=0;i<7;i++){const leaf=new THREE.Mesh(new THREE.SphereGeometry(.13,12,10),i%2?green:moss);leaf.position.set(-4.45+Math.sin(i*2)*.14,.43+(i%3)*.09,3.45+Math.cos(i*2)*.14);leaf.scale.set(.65,1.8,.6);scene.add(leaf);}
  // 5. Kitchen (bottom-right): counter with sink/stove, realistic smart fridge, dining table + 4 chairs
  obstacle(4.55,1.9,.72,2.3,.52,material(0xe1dfd8)); // counter (clear of fridge)
  box(scene,.76,.04,2.34,material(0x52585a),4.55,.54,1.9); // dark countertop
  box(scene,.46,.02,.52,steel,4.52,.565,1.3); // kitchen sink
  box(scene,.48,.02,.56,black,4.52,.565,2.45); // stove
  // Realistic Smart Fridge (two-door stainless steel with touchscreen & dispenser)
  const fridgeMat=material(0xcbd2d6,.26,.45);
  obstacle(4.55,3.56,.72,.74,1.08,fridgeMat);
  box(scene,.008,1.04,.012,black,4.184,.54,3.56); // vertical door seam (clear of 4.19 face)
  box(scene,.02,.42,.022,steel,4.165,.62,3.45);box(scene,.02,.42,.022,steel,4.165,.62,3.67); // handles
  box(scene,.01,.22,.16,new THREE.MeshStandardMaterial({color:0x0f2430,emissive:0x1b5e7a,emissiveIntensity:.9,roughness:.15}),4.183,.72,3.73); // smart screen
  box(scene,.01,.18,.14,black,4.183,.56,3.37); // water/ice dispenser
  obstacle(2.35,2.1,1.3,.85,.45,wood);box(scene,1.4,.05,.95,material(0xe1c4a0),2.35,.48,2.1); // dining table
  for(const [cx,cz,rx] of [[2.0,1.45,0],[2.7,1.45,0],[2.0,2.75,1],[2.7,2.75,1]]){
    box(scene,.34,.04,.34,wood,cx,.26,cz);box(scene,.34,.28,.04,wood,cx,.40,cz+(rx?.15:-.15));
    for(const [lx,lz] of [[-.13,-.13],[.13,-.13],[-.13,.13],[.13,.13]])box(scene,.04,.26,.04,wood,cx+lx,.13,cz+lz);
    colliders.push({minX:cx-.17,maxX:cx+.17,minZ:cz-.17,maxZ:cz+.17});
  }
  // Smart Home Devices: Air Conditioner, Smart Doors, Windows & Smart Curtains
  let smartAcOn=true,smartDoorsOpen=true,smartCurtainsOpen=true;
  // Air Conditioner on Living Room partition wall (mounted high)
  box(scene,.95,.22,.18,white,-2.5,1.08,.15);
  box(scene,.86,.04,.04,black,-2.5,1.00,.22); // air louver
  const acLedMat=new THREE.MeshStandardMaterial({color:0x4fc3f7,emissive:0x29b6f6,emissiveIntensity:1.2,roughness:.2});
  box(scene,.08,.018,.01,acLedMat,-2.12,1.10,.245);
  // 3 Smart Doors (Bedroom, Bathroom, Toilet) — each opens/closes individually with physical collider
  const smartDoors=[];
  for(const [dx,dz,dw] of [[-.48,0,.92],[1.32,0,.88],[3.52,0,.88]]){
    const pivot=new THREE.Group();pivot.position.set(dx,0,dz);scene.add(pivot);
    const panel=new THREE.Mesh(new THREE.BoxGeometry(dw,1.15,.04),material(0xd8cbb8,.5));panel.position.set(dw/2,.575,0);panel.castShadow=true;pivot.add(panel);
    const handle=new THREE.Mesh(new THREE.BoxGeometry(.08,.025,.07),steel);handle.position.set(dw-.12,.55,0);pivot.add(handle);
    const led=new THREE.Mesh(new THREE.BoxGeometry(.04,.02,.05),new THREE.MeshStandardMaterial({color:0xdb8071,emissive:0xb55a4a,emissiveIntensity:1}));led.position.set(dw-.12,.62,0);pivot.add(led);
    const collision={minX:dx,maxX:dx+dw,minZ:dz-.04,maxZ:dz+.04};colliders.push(collision);
    smartDoors.push({pivot,led,openAngle:Math.PI/2,dx,dz,dw,x:dx+dw/2,z:dz,isOpen:false,manualOverride:false,collision});
  }
  // Smart Robot Vacuum (puck-shaped) + its own charging dock in Kitchen/Hallway
  const vacDockPos={x:1.05,z:3.72};
  box(scene,.36,.012,.36,black,vacDockPos.x,.006,vacDockPos.z);
  box(scene,.28,.12,.06,material(0x2d3436),vacDockPos.x,.06,vacDockPos.z+.16);
  const vac=new THREE.Group();vac.position.set(vacDockPos.x,0,vacDockPos.z);scene.add(vac);
  const vacBody=new THREE.Mesh(new THREE.CylinderGeometry(.155,.155,.055,32),material(0x23282b,.35,.3));vacBody.position.y=.03;vacBody.castShadow=true;vac.add(vacBody);
  const vacLidar=new THREE.Mesh(new THREE.CylinderGeometry(.045,.045,.022,24),material(0x3a4246,.3,.5));vacLidar.position.y=.068;vac.add(vacLidar);
  const vacLedMat=new THREE.MeshStandardMaterial({color:0x4fc3f7,emissive:0x29b6f6,emissiveIntensity:.2,roughness:.2});
  const vacRing=new THREE.Mesh(new THREE.CylinderGeometry(.06,.06,.004,24),vacLedMat);vacRing.position.y=.059;vac.add(vacRing);
  let vacActive=false,vacHeading=Math.PI,vacWpIdx=0;
  const vacWaypoints=[{x:1.05,z:2.4},{x:1.15,z:1.05},{x:0,z:1.05},{x:-1.5,z:1.2},{x:-1.5,z:2.1},{x:0,z:1.05},{x:1.15,z:1.05},{x:1.15,z:2.4}];
  // 3 Windows with independent Smart Curtains and opening Window Sash (Living Room, Bedroom, Kitchen)
  const smartCurtains=[],smartWindows=[];let smartWindowsOpen=false;
  function addWindow(x,z,w,rotY){
    const g=new THREE.Group();g.position.set(x,0,z);g.rotation.y=rotY;scene.add(g);
    const frame=new THREE.Mesh(new THREE.BoxGeometry(w,.55,.04),white);frame.position.set(0,.88,.04);g.add(frame);
    const hw=(w-.08)/2;
    const paneFixed=new THREE.Mesh(new THREE.BoxGeometry(hw,.47,.015),new THREE.MeshStandardMaterial({color:0xaad4e6,transparent:true,opacity:.55,roughness:.1}));paneFixed.position.set(-hw/2,.88,.055);g.add(paneFixed);
    const sashPivot=new THREE.Group();sashPivot.position.set(hw,.88,.06);g.add(sashPivot);
    const pane=new THREE.Mesh(new THREE.BoxGeometry(hw,.47,.015),new THREE.MeshStandardMaterial({color:0x92c8e0,transparent:true,opacity:.65,roughness:.1}));pane.position.set(-hw/2,0,0);sashPivot.add(pane);
    const rod=new THREE.Mesh(new THREE.CylinderGeometry(.012,.012,w+.5,12),steel);rod.rotation.z=Math.PI/2;rod.position.set(0,1.18,.12);g.add(rod);
    const cMat=material(0x9fb3a8,.75);
    const leftC=new THREE.Mesh(new THREE.BoxGeometry(w*.45,.62,.025),cMat);leftC.position.set(-w*.56,.86,.12);leftC.castShadow=true;g.add(leftC);
    const rightC=new THREE.Mesh(new THREE.BoxGeometry(w*.45,.62,.025),cMat);rightC.position.set(w*.68,.86,.12);rightC.castShadow=true;g.add(rightC);
    smartCurtains.push({leftC,rightC,w,isOpen:true});
    smartWindows.push({sashPivot,isOpen:false});
  }
  addWindow(-4.92,1.8,1.2,Math.PI/2);addWindow(-3.6,-3.92,1.3,0);addWindow(2.6,3.92,1.3,Math.PI);
  obstacle(2.35,2.1,1.3,.85,.45,wood);box(scene,1.4,.05,.95,material(0xe1c4a0),2.35,.48,2.1); // dining table
  for(const [cx,cz,rx] of [[2.0,1.45,0],[2.7,1.45,0],[2.0,2.75,1],[2.7,2.75,1]]){box(scene,.34,.04,.34,wood,cx,.26,cz);box(scene,.34,.28,.04,wood,cx,.40,cz+(rx?.15:-.15));} // 4 chairs
  // Charging station against the bottom wall in Living Room, facing -Z.
  const dockPos={x:-1.5,z:3.72},dockHeading=Math.PI;
  box(scene,.46,.014,.46,black,dockPos.x,.007,dockPos.z);
  box(scene,.38,.26,.08,white,dockPos.x,.13,dockPos.z+.20);
  const dockLedMat=new THREE.MeshStandardMaterial({color:0x5ca578,emissive:0x4a9e68,emissiveIntensity:1.1,roughness:.3});
  box(scene,.22,.025,.01,dockLedMat,dockPos.x,.21,dockPos.z+.155);
  box(scene,.04,.004,.16,steel,dockPos.x-.08,.016,dockPos.z+.04);
  box(scene,.04,.004,.16,steel,dockPos.x+.08,.016,dockPos.z+.04);
  // Detailed visual model based on the approved reference; approximate dimensions in metres.
  const nova=window.createNovaModel(THREE),robot=nova.root,wheels=nova.wheels;scene.add(robot);
  const raycaster=new THREE.Raycaster(); const sensorGroup=new THREE.Group();scene.add(sensorGroup);const rayMaterials=[0x6ab489,0x86bf9e,0xa4cbb2].map(c=>new THREE.LineBasicMaterial({color:c,transparent:true,opacity:.45}));
  for(let i=0;i<5;i++){let g=new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(),new THREE.Vector3(0,0,1)]);sensorGroup.add(new THREE.Line(g,rayMaterials[Math.abs(i-2)%3]));}
  const keys={forward:false,back:false,left:false,right:false};let auto=false,estop=false,charge=100,speed=0,heading=0,turnTimer=0,turnSign=1,near=false,lastLog='',returningToDock=false,charging=false,currentScenario='room',tourIndex=0;
  const tourWaypoints=[{x:-1.5,z:1.2},{x:0,z:1.05},{x:0,z:-1.25},{x:-1.5,z:-1.4},{x:0,z:-1.25},{x:0,z:1.05},{x:1.75,z:1.05},{x:1.75,z:-1.25},{x:1.75,z:-1.4},{x:1.75,z:-1.25},{x:1.75,z:1.05},{x:3.95,z:1.05},{x:3.95,z:-1.25},{x:3.95,z:-1.4},{x:3.95,z:-1.25},{x:3.95,z:1.05},{x:1.2,z:1.05},{x:1.2,z:2.2}];
  robot.position.set(-1.5,0,1.5);
  function log(t){if(t===lastLog)return;lastLog=t;const line=document.createElement('div');line.className='entry';const tm=document.createElement('time');tm.textContent=new Date().toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit',second:'2-digit'});const txt=document.createElement('span');txt.textContent=t;line.append(tm,txt);$('log').prepend(line);while($('log').children.length>5)$('log').lastChild.remove();}
  function setMode(v){auto=v&&!estop;if(!auto)returningToDock=false;else if(charge<15){returningToDock=true;charging=false;}$('auto').textContent=auto?'Ⅱ Остановить авто':'▶ Автопоездка';$('mode-tag').textContent=charging?'ЗАРЯДКА':returningToDock?'ДОК':auto?'АВТО':'РУЧНОЙ';$('mode-tag').classList.toggle('auto',auto||charging);turnTimer=0;if(auto&&returningToDock)log('Низкий заряд: еду на зарядную станцию');else log(auto?'Автопоездка включена':'Ручное управление');}
  function clearScenario(){for(const {mesh,collision} of scenarioBoxes){scene.remove(mesh);mesh.geometry.dispose();const index=colliders.indexOf(collision);if(index>=0)colliders.splice(index,1);}scenarioBoxes=[];}
  function extraBox(x,z,w,d,h){const mesh=box(scene,w,h,d,material(0xc79e80),x,h/2,z);const collision={minX:x-w/2,maxX:x+w/2,minZ:z-d/2,maxZ:z+d/2};colliders.push(collision);scenarioBoxes.push({mesh,collision});}
  function reset(){clearScenario();document.querySelectorAll('[data-scenario]').forEach(b=>b.classList.toggle('selected',b.dataset.scenario==='room'));robot.position.set(0,0,.3);heading=0;speed=0;charge=100;estop=false;near=false;returningToDock=false;charging=false;Object.keys(keys).forEach(k=>keys[k]=false);$('stop').classList.remove('active');$('stop').innerHTML='■ &nbsp; Аварийная остановка';setMode(false);lastLog='';log('Робот возвращён в начальное положение');}
  $('auto').addEventListener('click',()=>{if(estop){log('Снимите аварийную остановку');return;}setMode(!auto);});$('reset').addEventListener('click',reset);
  $('stop').addEventListener('click',()=>{estop=!estop;if(estop){setMode(false);speed=0;Object.keys(keys).forEach(k=>keys[k]=false);$('top-status').textContent='Аварийная остановка';$('speed').textContent='0.00 м/с';}else $('top-status').textContent='Готов к движению';$('stop').classList.toggle('active',estop);$('stop').innerHTML=estop?'↻ &nbsp; Снять остановку':'■ &nbsp; Аварийная остановка';lastLog='';log(estop?'Аварийная остановка включена':'Остановка снята, движение не возобновлено');});
  $('clear-log').onclick=()=>{$('log').replaceChildren();lastLog='';};
  $('sm-ac').onclick=()=>{smartAcOn=!smartAcOn;$('sm-ac').classList.toggle('selected',smartAcOn);acLedMat.emissiveIntensity=smartAcOn?1.2:0;acLedMat.color.setHex(smartAcOn?0x4fc3f7:0x444444);lastLog='';log(smartAcOn?'Умный дом: кондиционер включён':'Умный дом: кондиционер выключен');};
  $('sm-doors').onclick=()=>{smartDoorsOpen=!smartDoorsOpen;$('sm-doors').classList.toggle('selected',smartDoorsOpen);$('sm-doors').textContent=smartDoorsOpen?'🚪 Двери: откр.':'🚪 Двери: закр.';for(const d of smartDoors){d.manualOverride=smartDoorsOpen;d.isOpen=smartDoorsOpen;}lastLog='';log(smartDoorsOpen?'Умный дом: все двери открыты':'Умный дом: двери в авто-режиме');};
  $('sm-curtains').onclick=()=>{smartCurtainsOpen=!smartCurtainsOpen;$('sm-curtains').classList.toggle('selected',smartCurtainsOpen);$('sm-curtains').textContent=smartCurtainsOpen?'🪟 Шторы: откр.':'🪟 Шторы: закр.';for(const c of smartCurtains)c.isOpen=smartCurtainsOpen;lastLog='';log(smartCurtainsOpen?'Умный дом: шторы открыты':'Умный дом: шторы закрыты');};
  $('sm-windows').onclick=()=>{smartWindowsOpen=!smartWindowsOpen;$('sm-windows').classList.toggle('selected',smartWindowsOpen);$('sm-windows').textContent=smartWindowsOpen?'🪟 Окна: откр.':'🪟 Окна: закр.';for(const w of smartWindows)w.isOpen=smartWindowsOpen;lastLog='';log(smartWindowsOpen?'Умный дом: окна открыты':'Умный дом: окна закрыты');};
  $('sm-vac').onclick=()=>{vacActive=!vacActive;$('sm-vac').classList.toggle('selected',vacActive);$('sm-vac').textContent=vacActive?'🤖 Пылесос: вкл.':'🤖 Пылесос: выкл.';vacLedMat.emissiveIntensity=vacActive?1.2:.2;lastLog='';log(vacActive?'Умный дом: робот-пылесос запущен':'Умный дом: пылесос возвращается на базу');};
  // --- NOVA Voice AI (Web Speech API + Gemini API) ---
  // The key is not stored in the code: config.js (not in git, see config.example.js) or the browser's local storage.
  let GEMINI_KEY=window.NOVA_GEMINI_KEY||localStorage.getItem('nova_gemini_key')||'';
  function ensureKey(){
    if(GEMINI_KEY)return true;
    const k=(prompt('Введите ключ Gemini API (он сохранится только в этом браузере):')||'').trim();
    if(!k)return false;
    GEMINI_KEY=k;localStorage.setItem('nova_gemini_key',k);return true;
  }
  function speak(text){if(!window.speechSynthesis)return;window.speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(text);const voices=window.speechSynthesis.getVoices();const best=voices.find(v=>v.lang.startsWith('ru')&&(v.name.includes('Google')||v.name.includes('Svetlana')||v.name.includes('Dmitry')||v.name.includes('Irina')))||voices.find(v=>v.lang.startsWith('ru'));if(best)u.voice=best;u.lang='ru-RU';u.rate=1.0;u.pitch=1.05;window.speechSynthesis.speak(u);}
  function runAiActions(actions){
    if(!Array.isArray(actions))return;
    const setDoor=(i,v)=>{if(smartDoors[i]){smartDoors[i].manualOverride=v;smartDoors[i].isOpen=v;}};
    const setWin=(i,v)=>{if(smartWindows[i])smartWindows[i].isOpen=v;};
    const setCurt=(i,v)=>{if(smartCurtains[i])smartCurtains[i].isOpen=v;};
    for(const a of actions){
      if(a==='ac_on'&&!smartAcOn)$('sm-ac').click();
      else if(a==='ac_off'&&smartAcOn)$('sm-ac').click();
      else if(a==='doors_open'&&!smartDoorsOpen)$('sm-doors').click();
      else if(a==='doors_close'&&smartDoorsOpen)$('sm-doors').click();
      else if(a==='door_bedroom_open')setDoor(0,true);else if(a==='door_bedroom_close')setDoor(0,false);
      else if(a==='door_bath_open')setDoor(1,true);else if(a==='door_bath_close')setDoor(1,false);
      else if(a==='door_toilet_open')setDoor(2,true);else if(a==='door_toilet_close')setDoor(2,false);
      else if(a==='curtains_open'&&!smartCurtainsOpen)$('sm-curtains').click();
      else if(a==='curtains_close'&&smartCurtainsOpen)$('sm-curtains').click();
      else if(a==='curtain_living_open')setCurt(0,true);else if(a==='curtain_living_close')setCurt(0,false);
      else if(a==='curtain_bedroom_open')setCurt(1,true);else if(a==='curtain_bedroom_close')setCurt(1,false);
      else if(a==='curtain_kitchen_open')setCurt(2,true);else if(a==='curtain_kitchen_close')setCurt(2,false);
      else if(a==='windows_open'&&!smartWindowsOpen)$('sm-windows').click();
      else if(a==='windows_close'&&smartWindowsOpen)$('sm-windows').click();
      else if(a==='win_living_open')setWin(0,true);else if(a==='win_living_close')setWin(0,false);
      else if(a==='win_bedroom_open')setWin(1,true);else if(a==='win_bedroom_close')setWin(1,false);
      else if(a==='win_kitchen_open')setWin(2,true);else if(a==='win_kitchen_close')setWin(2,false);
      else if(a==='vacuum_on'&&!vacActive)$('sm-vac').click();
      else if(a==='vacuum_off'&&vacActive)$('sm-vac').click();
      else if(a==='auto_start'&&!auto)$('auto').click();
      else if(a==='auto_stop'&&auto)$('auto').click();
      else if(a==='go_dock'){returningToDock=true;if(!auto)setMode(true);}
      else if(a==='estop'&&!estop)$('stop').click();
    }
  }
  const chatHistory=[];
  async function askNova(promptText,audioBase64,audioMime){
    if(!promptText&&!audioBase64)return;
    if(!ensureKey()){$('ai-reply').textContent='Нет ключа Gemini: создайте config.js по образцу config.example.js';return;}
    $('ai-reply').textContent='Думаю...';
    const userParts=audioBase64?[{inlineData:{mimeType:audioMime||'audio/webm',data:audioBase64}},{text:'Послушай голосовое сообщение (на казахском или русском) и ответь в JSON.'}]:[{text:promptText}];
    chatHistory.push({role:'user',parts:userParts});
    if(chatHistory.length>12)chatHistory.splice(0,chatHistory.length-12);
    try{
      const res=await fetch('https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key='+GEMINI_KEY,{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({
          systemInstruction:{parts:[{text:'Ты NOVA — умный домашний робот-помощник. Отвечай кратко, естественно и дружелюбно ТОЛЬКО на русском языке (даже если вопрос задан на другом языке). ВАЖНО: если это голосовое аудио и в нём НЕТ обращения "Нова"/"Nova"/"Ново"/"Новый" (или похожего по звучанию) или это просто шум/тишина — верни строго {"reply":"","actions":[]}. Всегда возвращай JSON: {"reply":"твой ответ на русском","actions":[]}. Содержимое умного холодильника: молоко, яйца, сыр, курица, яблоки, сок, йогурт, сливочное масло, помидоры. Доступные actions: ac_on, ac_off, doors_open, doors_close, door_bedroom_open, door_bedroom_close, door_bath_open, door_bath_close, door_toilet_open, door_toilet_close, curtains_open, curtains_close, curtain_living_open, curtain_living_close, curtain_bedroom_open, curtain_bedroom_close, curtain_kitchen_open, curtain_kitchen_close, windows_open, windows_close, win_living_open, win_living_close, win_bedroom_open, win_bedroom_close, win_kitchen_open, win_kitchen_close, vacuum_on, vacuum_off, auto_start, auto_stop, go_dock, estop.'}]},
          contents:chatHistory,
          generationConfig:{responseMimeType:'application/json'}
        })
      });
      const data=await res.json();
      if(data.error){$('ai-reply').textContent='API ошибка: '+data.error.message;chatHistory.pop();return;}
      const raw=data?.candidates?.[0]?.content?.parts?.[0]?.text||'{}';
      const parsed=JSON.parse(raw);
      const reply=parsed.reply||'';
      if(!reply){chatHistory.pop();$('ai-reply').textContent='Жду команду («Нова...»)';return;}
      chatHistory.push({role:'model',parts:[{text:raw}]});
      $('ai-reply').textContent=reply;
      runAiActions(parsed.actions);
      speak(reply);
      log('NOVA: '+reply);
    }catch(e){$('ai-reply').textContent='Ошибка API: '+e.message;chatHistory.pop();}
  }
  $('ai-send').onclick=()=>{const v=$('ai-text').value;$('ai-text').value='';askNova(v);};
  $('ai-text').addEventListener('keydown',e=>{if(e.key==='Enter')$('ai-send').click();});
  let micOn=false,mediaRec=null,audioChunks=[],vadStream=null,vadCtx=null,vadRaf=0;
  $('ai-lang').style.display='none';
  $('ai-mic').textContent='🎤 Включить микрофон';
  function startVadLoop(){
    if(!micOn||!vadStream)return;
    audioChunks=[];mediaRec=new MediaRecorder(vadStream);
    let spoke=false,silenceStart=0,loudFrames=0;
    mediaRec.ondataavailable=e=>{if(e.data.size>0)audioChunks.push(e.data);};
    mediaRec.onstop=()=>{
      if(spoke&&audioChunks.length){
        const blob=new Blob(audioChunks,{type:mediaRec.mimeType||'audio/webm'});
        const reader=new FileReader();
        reader.onloadend=async()=>{await askNova('',reader.result.split(',')[1],blob.type);if(micOn)startVadLoop();};
        reader.readAsDataURL(blob);
      }else if(micOn)startVadLoop();
    };
    mediaRec.start();
    const analyser=vadCtx.createAnalyser();analyser.fftSize=512;
    vadCtx.createMediaStreamSource(vadStream).connect(analyser);
    const buf=new Uint8Array(analyser.frequencyBinCount);
    function checkVol(){
      if(!micOn||mediaRec.state!=='recording')return;
      if(window.speechSynthesis?.speaking){silenceStart=performance.now();vadRaf=requestAnimationFrame(checkVol);return;}
      analyser.getByteFrequencyData(buf);
      const avg=buf.reduce((a,b)=>a+b,0)/buf.length;
      if(avg>32){loudFrames++;if(loudFrames>=4){spoke=true;silenceStart=performance.now();$('ai-reply').textContent='Слушаю...';}}
      else{loudFrames=0;if(spoke&&performance.now()-silenceStart>1100){mediaRec.stop();return;}}
      vadRaf=requestAnimationFrame(checkVol);
    }
    vadRaf=requestAnimationFrame(checkVol);
  }
  $('ai-mic').onclick=async()=>{
    if(!navigator.mediaDevices?.getUserMedia){$('ai-reply').textContent='Микрофон не поддерживается.';return;}
    if(!micOn){
      try{
        vadStream=await navigator.mediaDevices.getUserMedia({audio:true});
        vadCtx=new (window.AudioContext||window.webkitAudioContext)();
        micOn=true;$('ai-mic').textContent='🔴 Остановить микрофон';$('ai-tag').textContent='СЛУШАЮ';$('ai-tag').classList.add('auto');
        $('ai-reply').textContent='Говорите (на казахском или русском)...';
        startVadLoop();
      }catch(e){$('ai-reply').textContent='Микрофон: '+e.message;}
    }else{
      micOn=false;cancelAnimationFrame(vadRaf);
      if(mediaRec&&mediaRec.state!=='inactive')mediaRec.stop();
      if(vadStream)vadStream.getTracks().forEach(t=>t.stop());
      if(vadCtx)vadCtx.close();
      $('ai-mic').textContent='🎤 Включить микрофон';$('ai-tag').textContent='ВЫКЛ';$('ai-tag').classList.remove('auto');
    }
  };
  $('focus').onclick=()=>{follow=true;zoom=.85;azimuth=-.38;elevation=.22;};
  $('overview').onclick=()=>{follow=false;zoom=13.5;azimuth=-.72;elevation=.82;target.set(0,.15,0);};
  document.querySelectorAll('[data-scenario]').forEach(button=>button.addEventListener('click',()=>{reset();document.querySelectorAll('[data-scenario]').forEach(b=>b.classList.toggle('selected',b===button));const scenario=button.dataset.scenario;currentScenario=scenario;tourIndex=0;if(scenario==='obstacle'){extraBox(0,1.15,.5,.35,.32);log('Сценарий: препятствие перед роботом');}else if(scenario==='narrow'){extraBox(-.44,1.05,.30,1.0,.45);extraBox(.44,1.05,.30,1.0,.45);log('Сценарий: узкий проход шириной 58 см');}else if(scenario==='low'){charge=12;log('Сценарий: низкий заряд, требуется зарядка');}else log('Сценарий: свободное исследование дома');}));
  const keymap={w:'forward',arrowup:'forward',s:'back',arrowdown:'back',a:'left',arrowleft:'left',d:'right',arrowright:'right'};
  window.addEventListener('keydown',e=>{let k=keymap[e.key.toLowerCase()];if(k){e.preventDefault();if(!estop){if(auto)setMode(false);keys[k]=true;}}});window.addEventListener('keyup',e=>{let k=keymap[e.key.toLowerCase()];if(k){e.preventDefault();keys[k]=false;}});
  window.addEventListener('blur',()=>Object.keys(keys).forEach(k=>keys[k]=false));
  document.querySelectorAll('.drive').forEach(b=>{let k=b.dataset.key;function release(){keys[k]=false;b.classList.remove('active');}b.addEventListener('pointerdown',e=>{e.preventDefault();if(estop)return;if(auto)setMode(false);keys[k]=true;b.classList.add('active');b.setPointerCapture(e.pointerId);});b.addEventListener('pointerup',release);b.addEventListener('pointercancel',release);b.addEventListener('lostpointercapture',release);});
  // Distances are calculated analytically against the same obstacle footprints as collisions.
  function hit(x,z,angle,max=2.5){const dx=Math.sin(angle),dz=Math.cos(angle);let best=max;for(const b of colliders){let tmin=0,tmax=max;for(const [pos,dir,lo,hi] of [[x,dx,b.minX,b.maxX],[z,dz,b.minZ,b.maxZ]]){if(Math.abs(dir)<1e-8){if(pos<lo||pos>hi){tmin=Infinity;break;}}else{let a=(lo-pos)/dir,c=(hi-pos)/dir;if(a>c)[a,c]=[c,a];tmin=Math.max(tmin,a);tmax=Math.min(tmax,c);if(tmin>tmax){tmin=Infinity;break;}}}if(tmin>=0&&tmin<best)best=tmin;}return best;}
  function blocked(x,z){const r=.145;if((x-vac.position.x)**2+(z-vac.position.z)**2<.29**2)return true;return colliders.some(b=>{const cx=Math.max(b.minX,Math.min(x,b.maxX)),cz=Math.max(b.minZ,Math.min(z,b.maxZ));return (x-cx)**2+(z-cz)**2<r*r;});}
  let dragging=false,oldX=0,oldY=0;renderer.domElement.addEventListener('pointerdown',e=>{dragging=true;oldX=e.clientX;oldY=e.clientY;renderer.domElement.setPointerCapture(e.pointerId);});renderer.domElement.addEventListener('pointermove',e=>{if(!dragging)return;azimuth-=(e.clientX-oldX)*.006;elevation=Math.max(.12,Math.min(1.4,elevation+(e.clientY-oldY)*.005));oldX=e.clientX;oldY=e.clientY;});renderer.domElement.addEventListener('pointerup',()=>dragging=false);renderer.domElement.addEventListener('pointercancel',()=>dragging=false);renderer.domElement.addEventListener('wheel',e=>{e.preventDefault();zoom=Math.max(.7,Math.min(18,zoom*Math.exp(e.deltaY*.001)));},{passive:false});
  function resize(){const w=host.clientWidth,h=host.clientHeight;if(!w||!h)return;camera.aspect=w/h;camera.updateProjectionMatrix();renderer.setSize(w,h);}new ResizeObserver(resize).observe(host);resize();
  let prev=performance.now(),elapsed=0;function frame(now){const dt=Math.min((now-prev)/1000,.05);prev=now;elapsed+=dt;
    let distance=Math.max(0,hit(robot.position.x,robot.position.z,heading)-.13), danger=distance<.22;
    if(danger&&!near){near=true;lastLog='';log('Препятствие близко: движение вперёд ограничено');}else if(!danger&&near){near=false;lastLog='';log('Путь впереди свободен');}
    let move=0,rotate=0;
    if(!estop){
      if(auto&&returningToDock){
        let dTarget=dockPos;
        if(robot.position.z<.3)dTarget={x:robot.position.x<.5?0:robot.position.x<3?1.75:3.95,z:1.05};
        else if(robot.position.x>.3)dTarget={x:-.2,z:1.4};
        const dx=dTarget.x-robot.position.x,dz=dTarget.z-robot.position.z,distToDock=Math.hypot(dx,dz);
        if(dTarget===dockPos&&distToDock<.16){
          const alignDiff=Math.atan2(Math.sin(dockHeading-heading),Math.cos(dockHeading-heading));
          if(Math.abs(alignDiff)>.05){
            rotate=Math.max(-1,Math.min(1,alignDiff*2.5));
          }else{
            returningToDock=false;charging=true;auto=false;speed=0;heading=dockHeading;robot.rotation.y=dockHeading;
            $('auto').textContent='▶ Автопоездка';$('mode-tag').textContent='ЗАРЯДКА';$('mode-tag').classList.add('auto');
            lastLog='';log('Робот на станции: идёт зарядка');
          }
        }else if(turnTimer>0){rotate=turnSign;turnTimer-=dt;}
        else if(distance<.42&&distToDock>.55){turnSign=hit(robot.position.x,robot.position.z,heading+.75)>hit(robot.position.x,robot.position.z,heading-.75)?1:-1;turnTimer=.85;rotate=turnSign;}
        else{const targetAngle=Math.atan2(dx,dz),diff=Math.atan2(Math.sin(targetAngle-heading),Math.cos(targetAngle-heading));rotate=Math.max(-1,Math.min(1,diff*2.5));if(Math.abs(diff)<.45)move=distToDock<.45?.65:1;}
      }else if(auto&&charge>=15&&currentScenario==='room'){
        const wp=tourWaypoints[tourIndex],dx=wp.x-robot.position.x,dz=wp.z-robot.position.z,distWp=Math.hypot(dx,dz);
        if(distWp<.16){tourIndex=(tourIndex+1)%tourWaypoints.length;}
        else if(turnTimer>0){rotate=turnSign*.75;move=-.3;turnTimer-=dt;}
        else if(distance<.22){turnSign=hit(robot.position.x,robot.position.z,heading+.75)>hit(robot.position.x,robot.position.z,heading-.75)?1:-1;turnTimer=.55;rotate=turnSign*.75;}
        else{const targetAngle=Math.atan2(dx,dz),diff=Math.atan2(Math.sin(targetAngle-heading),Math.cos(targetAngle-heading));rotate=Math.abs(diff)<.04?0:Math.max(-.85,Math.min(.85,diff*1.1));if(Math.abs(diff)<.65)move=1;}
      }else if(auto&&charge>=15){
        if(turnTimer>0){rotate=turnSign;turnTimer-=dt;}
        else if(distance<.48){turnSign=hit(robot.position.x,robot.position.z,heading+.75)>hit(robot.position.x,robot.position.z,heading-.75)?1:-1;turnTimer=1.05;rotate=turnSign;lastLog='';log('Препятствие обнаружено: ищу свободное направление');}
        else move=1;
      }else if(!auto&&!charging&&charge>=15){
        move=(keys.forward?1:0)-(keys.back?1:0);rotate=(keys.right?1:0)-(keys.left?1:0);
      }
    }
    if(move>0&&danger&&!returningToDock&&currentScenario!=='room')move=0;heading+=rotate*2.2*dt;robot.rotation.y=heading;
    speed+=(move*.65-speed)*Math.min(1,dt*8);if(estop||charging)speed=0;
    let nx=robot.position.x+Math.sin(heading)*speed*dt,nz=robot.position.z+Math.cos(heading)*speed*dt;
    if(!blocked(nx,nz)){robot.position.x=nx;robot.position.z=nz;}
    else if(!blocked(nx,robot.position.z)){robot.position.x=nx;}
    else if(!blocked(robot.position.x,nz)){robot.position.z=nz;}
    else{speed=0;if(auto&&turnTimer<=0){turnSign=hit(robot.position.x,robot.position.z,heading+.8)>hit(robot.position.x,robot.position.z,heading-.8)?1:-1;turnTimer=.7;}}
    wheels[0].rotation.x-=(speed+rotate*2.2*.115)*dt/.05;wheels[1].rotation.x-=(speed-rotate*2.2*.115)*dt/.05;
    if(charging){charge=Math.min(100,charge+dt*12);if(charge>=100){charge=100;charging=false;$('mode-tag').textContent='РУЧНОЙ';$('mode-tag').classList.remove('auto');lastLog='';log('Зарядка завершена (100%)');}}
    else if((Math.abs(speed)>.005||rotate)&&!returningToDock)charge=Math.max(0,charge-dt*(Math.abs(speed)*.08+Math.abs(rotate)*.003));
    if(charge<15&&auto&&!returningToDock){returningToDock=true;$('mode-tag').textContent='ДОК';lastLog='';log('Низкий заряд: возвращаюсь на станцию');}
    sensorGroup.position.set(robot.position.x,.045,robot.position.z);for(let i=0;i<5;i++){let a=heading+(i-2)*.16,dist=hit(robot.position.x,robot.position.z,a,1.2);const line=sensorGroup.children[i];line.geometry.setFromPoints([new THREE.Vector3(0,0,0),new THREE.Vector3(Math.sin(a)*dist,0,Math.cos(a)*dist)]);}
    if(elapsed>.12){elapsed=0;$('distance').textContent=distance>=2.35?'более 2 м':distance.toFixed(2)+' м';$('distance-bar').style.width=Math.min(100,distance/1.4*100)+'%';$('distance-bar').style.background=danger?'#db8071':'#5ca578';$('battery').textContent=Math.round(charge)+'%';$('battery-bar').style.width=charge+'%';$('battery-bar').style.background=charge<15?'#db8071':'#82b984';$('speed').textContent=Math.abs(speed).toFixed(2)+' м/с';$('sensor-detail').textContent=charging?'Идёт зарядка на станции':danger?'Робот остановится перед препятствием':'Виртуальный датчик препятствий';$('top-status').textContent=estop?'Аварийная остановка':charging?'Зарядка: '+Math.round(charge)+'%':returningToDock?'Возврат на станцию':charge<=5?'Заряд исчерпан':charge<15?'Низкий заряд':danger?'Препятствие впереди':auto?'Автопоездка':'Готов к движению';}
    for(const d of smartDoors){
      const distDoor=Math.hypot(robot.position.x-d.x,robot.position.z-d.z);
      d.isOpen=d.manualOverride||(distDoor<1.15);
      d.led.material.color.setHex(d.isOpen?0x5ca578:0xdb8071);d.led.material.emissive.setHex(d.isOpen?0x4a9e68:0xb55a4a);
      const tgt=d.isOpen?d.openAngle:0;d.pivot.rotation.y+=(tgt-d.pivot.rotation.y)*Math.min(1,dt*10);
      if(Math.abs(d.pivot.rotation.y)>1.2){Object.assign(d.collision,{minX:d.dx-.03,maxX:d.dx+.03,minZ:d.dz-d.dw,maxZ:d.dz});}
      else{Object.assign(d.collision,{minX:d.dx,maxX:d.dx+d.dw,minZ:d.dz-.04,maxZ:d.dz+.04});}
    }
    for(const c of smartCurtains){const tgtL=c.isOpen?c.w*.56:c.w*.23,tgtR=c.isOpen?(smartWindowsOpen?c.w*.72:c.w*.56):c.w*.23;c.leftC.position.x+=(-tgtL-c.leftC.position.x)*Math.min(1,dt*5);c.rightC.position.x+=(tgtR-c.rightC.position.x)*Math.min(1,dt*5);}
    for(const w of smartWindows){const tgt=w.isOpen?.75:0;w.sashPivot.rotation.y+=(tgt-w.sashPivot.rotation.y)*Math.min(1,dt*5);}
    // Smart Robot Vacuum navigation & collision avoidance with NOVA
    let vTarget=vacDockPos;
    if(vacActive)vTarget=vacWaypoints[vacWpIdx];
    else if(vac.position.z<0.3)vTarget={x:vac.position.x<0.5?0:1.75,z:1.2};
    else if(vac.position.x<0.75)vTarget={x:1.05,z:1.5};
    const vdx=vTarget.x-vac.position.x,vdz=vTarget.z-vac.position.z,vDist=Math.hypot(vdx,vdz);
    const distNova=Math.hypot(robot.position.x-vac.position.x,robot.position.z-vac.position.z);
    if(vacActive&&vDist<.22){vacWpIdx=(vacWpIdx+1)%vacWaypoints.length;}
    else if(vDist>.08){
      let vAng=Math.atan2(vdx,vdz);
      if(distNova<.45)vAng=Math.atan2(vac.position.x-robot.position.x,vac.position.z-robot.position.z)+.5; // move away from NOVA
      const vDiff=Math.atan2(Math.sin(vAng-vacHeading),Math.cos(vAng-vacHeading));
      vacHeading+=Math.max(-1,Math.min(1,vDiff*1.5))*2.6*dt;vac.rotation.y=vacHeading;
      if(Math.abs(vDiff)<1.1){
        const vnx=vac.position.x+Math.sin(vacHeading)*.42*dt,vnz=vac.position.z+Math.cos(vacHeading)*.42*dt;
        const vacHit=(x,z)=>colliders.some(b=>{const cx=Math.max(b.minX,Math.min(x,b.maxX)),cz=Math.max(b.minZ,Math.min(z,b.maxZ));return (x-cx)**2+(z-cz)**2<.16**2;});
        if(!vacHit(vnx,vnz)){vac.position.x=vnx;vac.position.z=vnz;}
        else if(!vacHit(vnx,vac.position.z)){vac.position.x=vnx;}
        else if(!vacHit(vac.position.x,vnz)){vac.position.z=vnz;}
      }
    }else if(!vacActive){vac.position.set(vacDockPos.x,0,vacDockPos.z);vac.rotation.y=Math.PI;}
    if(follow)target.set(robot.position.x,.16,robot.position.z);camera.position.set(target.x+zoom*Math.sin(azimuth)*Math.cos(elevation),target.y+zoom*Math.sin(elevation),target.z+zoom*Math.cos(azimuth)*Math.cos(elevation));camera.lookAt(target);renderer.render(scene,camera);requestAnimationFrame(frame);
  }
  log('Симуляция запущена. Робот готов к движению');requestAnimationFrame(frame);
})();
