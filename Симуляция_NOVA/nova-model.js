/* NOVA V1 — hand-modelled visual interpretation of the approved front reference.
   Metres, Y up, Z forward. Geometry and back details are provisional. */
window.createNovaModel = function (T) {
  const root = new T.Group(); root.name='NOVA V1';
  const mat=(color,roughness=.42,metalness=0)=>new T.MeshStandardMaterial({color,roughness,metalness});
  const shell=mat(0xe8ebeb,.32),cover=mat(0xf1f1ee,.42), seam=mat(0x9ca5a3,.9),rubber=mat(0x181d20,.86),tread=mat(0x242a2c,.78),graphite=mat(0x272e30,.48),screen=mat(0x07131a,.16,.12), silver=mat(0x9ba4a3,.28,.7), lens=mat(0x193844,.12,.35);
  const glow=new T.MeshStandardMaterial({color:0xffe5b1,emissive:0xffd394,emissiveIntensity:1.25,roughness:.32});
  function roundShape(x,y,w,h,r){const s=new T.Shape();s.moveTo(x+r,y);s.lineTo(x+w-r,y);s.quadraticCurveTo(x+w,y,x+w,y+r);s.lineTo(x+w,y+h-r);s.quadraticCurveTo(x+w,y+h,x+w-r,y+h);s.lineTo(x+r,y+h);s.quadraticCurveTo(x,y+h,x,y+h-r);s.lineTo(x,y+r);s.quadraticCurveTo(x,y,x+r,y);return s;}
  function solid(shape,depth,material,z,bevel=.0015){const g=new T.ExtrudeGeometry(shape,{depth,bevelEnabled:!!bevel,bevelSegments:4,steps:1,bevelSize:bevel,bevelThickness:bevel,curveSegments:32});const o=new T.Mesh(g,material);o.position.z=z;o.castShadow=true;o.receiveShadow=true;root.add(o);return o;}
  function plate(x,y,w,h,r,z,depth,material){return solid(roundShape(x,y,w,h,r),depth,material,z,Math.min(.001,r/3));}
  function disc(x,y,z,r,depth,material){const mesh=new T.Mesh(new T.CylinderGeometry(r,r,depth,40),material);mesh.rotation.x=Math.PI/2;mesh.position.set(x,y,z);mesh.castShadow=true;root.add(mesh);return mesh;}
  function line(points,z,r=.00035,material=seam){const path=new T.CatmullRomCurve3(points.map(([x,y])=>new T.Vector3(x,y,z)));const o=new T.Mesh(new T.TubeGeometry(path,64,r,6,false),material);root.add(o);return o;}
  // The sculpted shell continues around the bottom arch. Front is +Z.
  const s=new T.Shape();s.moveTo(-.098,.027);s.lineTo(-.098,.200);s.bezierCurveTo(-.098,.267,-.082,.317,0,.320);s.bezierCurveTo(.082,.317,.098,.267,.098,.200);s.lineTo(.098,.027);s.quadraticCurveTo(.098,.019,.089,.019);s.lineTo(.019,.019);s.lineTo(.019,.038);s.bezierCurveTo(.019,.068,-.019,.068,-.019,.038);s.lineTo(-.019,.019);s.lineTo(-.089,.019);s.quadraticCurveTo(-.098,.019,-.098,.027);
  solid(s,.172,shell,-.086,.004);
  // Seam between the upper face and the lower closed body, matching the reference.
  line([[-.095,.218],[-.088,.203],[-.07,.191],[-.045,.183],[0,.18],[.045,.183],[.07,.191],[.088,.203],[.095,.218]],.091);
  for(const side of [-1,1]){
    line([[side*.095,.211],[side*.087,.204],[side*.067,.198],[side*.058,.187],[side*.058,.156],[side*.061,.145]],.091,.00029);
    plate(side<0?-.096:.092,.118,.004,.014,.002,.091,.001,cover);
  }
  // Camera recessed into a small white curved upper face.
  const mount=new T.Shape();mount.moveTo(-.027,.312);mount.bezierCurveTo(-.022,.306,-.024,.291,-.017,.287);mount.quadraticCurveTo(0,.282,.017,.287);mount.bezierCurveTo(.024,.291,.022,.306,.027,.312);
  solid(mount,.0016,cover,.091,.0005);line([[-.027,.312],[-.023,.303],[-.020,.289],[0,.285],[.020,.289],[.023,.303],[.027,.312]],.094,.00032);
  disc(0,.297,.095,.0078,.0025,graphite);disc(0,.297,.097,.0051,.001,lens);disc(-.0013,.299,.098,.0011,.0005,cover);
  // Display is an independently modelled glass and bezel assembly.
  plate(-.052,.221,.104,.057,.002,.092,.0025,graphite);
  plate(-.049,.224,.098,.051,.0015,.095,.0008,screen);
  const reflect=new T.Mesh(new T.PlaneGeometry(.022,.045),new T.MeshBasicMaterial({color:0xb0c5c6,transparent:true,opacity:.045,depthWrite:false,side:T.DoubleSide}));reflect.position.set(-.027,.249,.0963);reflect.rotation.z=-.25;root.add(reflect);
  const lightmat=new T.MeshStandardMaterial({color:0xffebc5,emissive:0xffdb9c,emissiveIntensity:.8,roughness:.3});
  for(const side of [-1,1]){
    const housing=plate(-.0045,-.020,.009,.040,.003,0,.001,graphite);housing.position.set(side*.078,.251,.092);housing.rotation.z=side*.19;
    for(let i=0;i<4;i++){const light=plate(-.002,-.002,.004,.004,.001,0,.0006,lightmat);light.position.set(side*(.0775+i*.0008),.239+i*.008,.095);light.rotation.z=side*.19;}
  }
  for(let ix=-3;ix<=3;ix++)for(let iy=-3;iy<=3;iy++)if(ix*ix+iy*iy<=10)disc(ix*.0015,.207+iy*.0015,.0915,.00043,.0006,graphite);
  // Diagonal sensor strip consists of a bezel and individual small dark windows.
  const sensor=plate(-.019,-.003,.038,.006,.002,0,.001,graphite);sensor.position.set(.068,.206,.092);sensor.rotation.z=.46;
  for(let i=0;i<5;i++)disc(.054+i*.0064,.199+i*.0032,.095,.0014,.0005,lens);
  // Subtle fitted covers and small central arch from the supplied front view.
  for(const side of [-1,1]){let x=side<0?-.087:.040;plate(x,.024,.047,.049,.007,.091,.0015,cover);line([[x+.004,.024],[x+.043,.024],[x+.047,.03],[x+.047,.066],[x+.041,.073],[x+.006,.073],[x,.066],[x,.03],[x+.004,.024]],.094,.00025);for(const dx of [.005,.042])disc(x+dx,.030,.094,.0007,.0005,silver);}
  // Fully enclosed belt drives and animated wheels with real tread geometry.
  const wheels=[];
  for(const side of [-1,1]){
    const group=new T.Group();group.position.set(side*.114,.050,0);root.add(group);wheels.push(group);
    const cyl=(radius,width,m)=>{const o=new T.Mesh(new T.CylinderGeometry(radius,radius,width,64,1),m);o.rotation.z=Math.PI/2;o.castShadow=true;group.add(o);return o;};
    cyl(.05,.028,rubber);cyl(.027,.0305,graphite);cyl(.018,.031,silver);cyl(.006,.032,graphite);
    const blocks=new T.InstancedMesh(new T.BoxGeometry(.006,.0014,.0048),tread,96);const dummy=new T.Object3D();let n=0;
    for(let j=0;j<32;j++)for(let k=-1;k<=1;k++){const a=j*Math.PI*2/32;dummy.position.set(k*.008,Math.cos(a)*.0499,Math.sin(a)*.0499);dummy.rotation.set(a,0,(j%2?1:-1)*.12);dummy.updateMatrix();blocks.setMatrixAt(n++,dummy.matrix);}blocks.instanceMatrix.needsUpdate=true;blocks.castShadow=true;group.add(blocks);
  }
  const caster=new T.Mesh(new T.CylinderGeometry(.017,.017,.012,32),rubber);caster.rotation.z=Math.PI/2;caster.position.set(0,.017,-.084);root.add(caster);
  // Simple rear service features are a design assumption.
  const rear=new T.Mesh(new T.PlaneGeometry(.09,.08),cover);rear.position.set(0,.155,-.091);rear.rotation.y=Math.PI;root.add(rear);
  return {root,wheels};
};
