'use strict';
const $=id=>document.getElementById(id);
const canvas=$('image'),ctx=canvas.getContext('2d');
const names={uploading:'上传中',preparing:'主机正在读取视频',ready:'素材就绪',queued:'已排队',tracking:'跟踪与稳定',rendering:'正在导出',done:'处理完成',failed:'处理失败',cancelled:'已取消',cancelling:'正在取消'};
let id=sessionStorage.getItem('job')||'',state='',method='光流',mode='auto',poster=null,box=null,points=[],origin=null,timer=0;
let draft=null,dragId=null,requestId=0;
function theme(day){
  document.documentElement.dataset.theme=day?'day':'night';
  $('theme').textContent=day?'月夜':'晨雾';
  document.querySelector('[name="theme-color"]').content=day?'#e6f1ff':'#09111e';
  try{localStorage.setItem('glass',day?'day':'night')}catch{}
}
try{theme(localStorage.getItem('glass')==='day')}catch{theme(false)}
$('theme').onclick=()=>theme(document.documentElement.dataset.theme!=='day');
function resetOptions(){
  draft=null;dragId=null;requestId++;
  $('choices').replaceChildren();$('choices').hidden=true;
  $('subject').hidden=true;$('subject').value='';
  $('detect').textContent='识别主体'
}
$('custom').onclick=()=>{
  if(loading||state!=='ready')return;
  if(mode!=='box'&&canSwitch())changeMode('box');
  if(mode!=='box')return;
  $('subject').hidden=false;$('subject').focus()
};
$('detect').onclick=async()=>{
  if(loading||state!=='ready'||!poster)return;
  const token=++requestId,job=id,at=anchor;
  $('detect').textContent='正在识别…';error('');
  try{
    const resp=await fetch('/api/'+job+'/subjects?anchor='+at);
    const data=await resp.json();
    if(token!==requestId||job!==id||at!==anchor||loading)return;
    if(!resp.ok)throw Error(data.error);
    const group=$('choices');group.replaceChildren();group.hidden=false;
    if(!data.choices.length)group.textContent='没有清晰候选，可自定义框选';
    for(const pick of data.choices){
      const btn=document.createElement('button'),img=document.createElement('canvas');
      img.width=86;img.height=72;
      const [x,y,w,h]=pick.box,W=poster.naturalWidth,H=poster.naturalHeight,k=Math.min(86/(w*W),72/(h*H));
      img.getContext('2d').drawImage(poster,x*W,y*H,w*W,h*H,(86-k*w*W)/2,(72-k*h*H)/2,k*w*W,k*h*H);
      btn.append(img,document.createTextNode(pick.name));
      btn.onclick=()=>{
        if(at!==anchor||id!==job||loading)return;
        if(mode!=='box'&&!canSwitch())return;
        changeMode('box');box=pick.box;$('subject').value=pick.name;$('subject').hidden=false;render()
      };
      group.append(btn)
    }
  }catch(e){if(token===requestId)error(e.message)}
  finally{if(token===requestId)$('detect').textContent='识别主体'}
};
const messages={auto:'自动跟踪画面特征，保留自然运镜。',point:'点击当前帧中一个清晰的特征点。',multi:'在同一物体上点击 2 至 10 个特征点。',box:'先选候选主体，或在画面上拖框。'};
$('endpoint').value=location.origin+'/mcp';
$('endpoint').onclick=e=>e.target.select();
const error=msg=>{$('error').textContent=msg};
function online(v){
  $('online').textContent=v?'局域网主机':'连接中断';
  $('online').classList.toggle('off',!v)
}
async function api(action,data,k=id){
  const r=await fetch('/api/'+k+action,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
  const s=await r.json();
  if(!r.ok)throw Object.assign(new Error(s.error||'请求失败'),{status:r.status});
  return s
}
function render(){
  if(!poster)return;
  let w=canvas.width,h=canvas.height;
  ctx.drawImage(poster,0,0,w,h);
  ctx.strokeStyle='#ffd60a';ctx.lineWidth=Math.max(2,w/220);
  const region=draft||box;
  if(region)ctx.strokeRect(region[0]*w,region[1]*h,region[2]*w,region[3]*h);
  for(const p of points){
    ctx.beginPath();ctx.arc(p[0]*w,p[1]*h,Math.max(6,w/55),0,Math.PI*2);ctx.stroke()
  }
  $('reset').hidden=state!=='ready'||(!box&&!points.length)
}
function changeMode(value){
  resetOptions();mode=value;box=null;points=[];origin=null;
  for(const btn of $('modes').children)btn.classList.toggle('on',btn.dataset.mode===mode);
  $('hint').textContent=messages[mode];render()
}
let lastProfile=0;
function canSwitch(){
  return !(box||points.length)||confirm('切换跟踪方式会清除已选目标，继续吗？')
}
function preset(){
  const n=$('profile').selectedIndex;
  if([5,6].includes(n)&&mode!=='box'){
    if(!canSwitch()){$('profile').selectedIndex=lastProfile;return}
    changeMode('box')
  }
  lastProfile=n;
  $('strength').value=[80,100,95,100,72,100,100,100][n];
  $('amount').textContent=$('strength').value+'%'
}
$('profile').onchange=preset;
$('strength').oninput=e=>$('amount').textContent=e.target.value+'%';
$('modes').onclick=e=>{
  const m=e.target.dataset.mode;
  if(!m||m===mode||!canSwitch())return;
  if(m!=='box'&&[5,6].includes($('profile').selectedIndex)){$('profile').selectedIndex=0;preset()}
  changeMode(m)
};
$('methods').onclick=e=>{
  if(!e.target.dataset.method)return;
  method=e.target.dataset.method;
  for(const b of $('methods').children)b.classList.toggle('on',b===e.target);
  $('methodHint').textContent={'RIFE':'神经网络补帧 · 占用较高，首次可能下载模型','采样':'最近帧采样 · 不合成中间帧','光流':'光流补帧 · 兼顾速度和流畅度'}[method]
};
function coords(e){
  const r=canvas.getBoundingClientRect();
  return [(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height].map(v=>Math.max(0,Math.min(1,v)))
}
canvas.onpointerdown=e=>{
  if(state!=='ready'||loading||!e.isPrimary||mode==='auto')return;
  error('');canvas.setPointerCapture(e.pointerId);
  const p=coords(e);
  if(mode==='box'){origin=p;draft=null;dragId=e.pointerId}
  else if(mode==='point')points=[p];
  else if(points.length<10)points.push(p);
  render();remember()
};
canvas.onpointermove=e=>{
  if(!origin||!e.isPrimary||dragId!==e.pointerId)return;
  const [x,y]=coords(e),[a,b]=origin;
  draft=[Math.min(x,a),Math.min(y,b),Math.abs(x-a),Math.abs(y-b)];render()
};
canvas.onpointerup=e=>{
  if(!origin||dragId!==e.pointerId)return;
  canvas.onpointermove(e);origin=null;dragId=null;
  if(!draft||draft[2]<.05||draft[3]<.05)error('选框太小，原有选择已保留');
  else box=draft;
  draft=null;render();remember()
};
canvas.onpointercancel=e=>{
  if(dragId===e.pointerId){origin=null;draft=null;dragId=null;render()}
};
$('reset').onclick=()=>changeMode(mode);
let anchor=0,info=null,src="",loading=false,serial=0,seekTimer;
function stamp(i){$('stamp').textContent=(i/info.fps).toFixed(2)+' s · 第 '+(i+1)+' / '+info.frames+' 帧'}
function seek(i){
  if(state!=='ready'||!info)return;
  i=Math.max(+$("anchor").min,Math.min(+$("anchor").max,i));
  $('anchor').value=i;stamp(i);
  if(i!==anchor&&(points.length||box)&&!loading&&!confirm('切换参考帧会清除已选的点和框，继续吗？')){
    $('anchor').value=anchor;stamp(anchor);return
  }
  const ticket=++serial;
  clearTimeout(seekTimer);
  loading=true;$('submit').disabled=true;error('');
  if(i!==anchor)storeParams({...config(),anchor:i,points:[],box:null,subject:''});
  seekTimer=setTimeout(()=>{
    const pic=new Image();
    pic.onload=()=>{
      if(ticket!==serial||state!=='ready')return;
      if(anchor!==i){resetOptions();points=[];box=null;origin=null}
      anchor=i;poster=pic;loading=false;render();$('submit').disabled=false;remember();syncList()
    };
    pic.onerror=()=>{
      if(ticket!==serial)return;
      loading=false;$('anchor').value=anchor;stamp(anchor);remember();
      $('submit').disabled=state!=='ready'||loading||!poster;
  $('scrub').hidden=state!=='ready'||!poster;error('读帧失败，仍保留原来的参考帧，请重试')
    };
    pic.src=src+'?anchor='+i
  },220)
}
$('anchor').oninput=e=>seek(+e.target.value);
$('prev').onclick=()=>seek(+$('anchor').value-1);
$('next').onclick=()=>seek(+$('anchor').value+1);
function update(s){
  state=s.state;
  if(id&&library.has(id)){const d=library.get(id);d.state=state;if(s.video)d.video=s.video;syncList()}
  online(true);
  $('phase').textContent=s.position?'排队中 · 第 '+s.position+' 个':names[state]+(['tracking','rendering'].includes(state)?'  '+s.progress+'%':'');
  $('task').hidden=false;
  $('identity').hidden=!id;
  $('code').value=id;
  $('new').disabled=['uploading','preparing','tracking','rendering','queued','cancelling'].includes(state);
  $('cancel').hidden=!['tracking','queued','rendering','preparing'].includes(state);
  $('remove').hidden=$('new').disabled;
  $('controls').disabled=state!=='ready';
  $('submit').disabled=state!=='ready'||loading||!poster;
  $('scrub').hidden=state!=='ready'||!poster;
  $('download').hidden=state!=='done';
  $('bar').hidden=['ready','failed','cancelled'].includes(state);
  if(state==='preparing'||state==='queued')$('bar').removeAttribute('value');else $('bar').value=s.progress||0;
  if(s.video){
    const v=s.video;
    $('spec').textContent=v.width+' × '+v.height+'　·　'+v.duration.toFixed(2)+' s　·　'+v.fps.toFixed(1)+' fps';
    if(!poster){
      const pic=new Image(),current=id;
      pic.onload=()=>{
        if(current!==id)return;
        poster=pic;src=s.poster;info=v;setBounds(config(),v);$('anchor').value=anchor;stamp(anchor);
        $('scrub').hidden=$('submit').disabled=state!=='ready';
        canvas.width=pic.width;canvas.height=pic.height;canvas.hidden=false;$('empty').hidden=true;render();syncList()
      };
      pic.onerror=()=>error('画面暂时读取失败，正在重试');
      pic.src=s.poster+(anchor&&state==='ready'?'?anchor='+anchor:'')
    }
  }
  if(state==='done'){
    $('download').href=s.download;
    $('phase').textContent='完成 · '+s.output.duration.toFixed(2)+' s · 60 fps'
  }
  if(state!=='ready')$('reset').hidden=true;
  if(s.error)error(s.error)
}
async function poll(){
  const current=id;if(!current)return;
  let again=true;
  try{
    const s=await api('');
    if(current!==id)return;
    update(s);again=!['failed','done','cancelled'].includes(s.state)
  }catch(ex){
    if(current!==id)return;if(ex.status===404){library.delete(id);reset();syncList();error(ex.message);return}
    online(false)
  }
  if(again&&current===id)timer=setTimeout(poll,state==='ready'?2800:1200)
}
function reset(){
  clearTimeout(timer);
  resetOptions();serial++;clearTimeout(seekTimer);anchor=0;loading=false;info=null;src='';points=[];box=null;origin=null;$('scrub').hidden=true;
  sessionStorage.removeItem('job');id='';state='';poster=null;
  canvas.hidden=true;$('empty').hidden=false;$('task').hidden=true;
  $('reset').hidden=true;$('new').disabled=false;$('controls').disabled=false;
  $('submit').disabled=true;$('spec').textContent='原片只发送给当前局域网主机';error('');changeMode('auto')
}
function savedClips(){
  try{return new Map(JSON.parse(sessionStorage.getItem('clips')||'[]'))}
  catch{return new Map()}
}
const library=savedClips();
let sending=false;
function persist(){
  try{sessionStorage.setItem('clips',JSON.stringify([...library]))}
  catch{error('浏览器存储不足，刷新后可能丢失当前编辑')}
}
function syncList(){
  persist();
  $('library').hidden=library.size<2;
  $('clips').replaceChildren();
  let ready=0,done=0;
  for(const [k,d] of library){
    if(d.state==='ready')ready++;
    if(d.state==='done')done++;
    $('clips').add(new Option(d.name+' · '+(names[d.state]||'连接中'),k,false,k===id))
  }
  $('summary').textContent=ready+' 条待处理 · '+done+' 条已完成';
  $('all').disabled=sending||loading||!ready||[...library.values()].some(d=>d.state==='preparing');
  $('guide').disabled=$('all').disabled||!poster;
  $('guide').textContent=[...library.values()].some(d=>d.state==='ready'&&d.params?.mode==='box'&&!d.params.box)?'下一个待框选':'逐条框选';
}
function config(){
  return {mode,anchor,box,points,method,subject:$('subject').value,profile:$('profile').value,strength:+$('strength').value,
    curve:$('curve').value,sound:$('sound').value,width:+$('quality').value,head:+$('head').value,tail:+$('tail').value}
}
function storeParams(p){
  if(!library.has(id)||!info||state!=='ready')return;
  // Never overwrite the last valid edit with a partial number or an excluded anchor.
  try{
    const [lo,hi]=trimBounds(p,info);
    if(p.anchor<lo||p.anchor>hi)return
  }catch{return}
  library.get(id).params={...p,points:p.points.slice()};
  persist()
}
function remember(){
  if(!loading&&poster)storeParams(config())
}
document.addEventListener('input',e=>{
  if(e.target.id!=='profile'&&e.target.id!=='anchor')remember()
});
document.addEventListener('change',remember);
document.addEventListener('click',remember);
window.addEventListener('pagehide',remember);
function restore(d){
  const p=d?.params;
  $('profile').selectedIndex=0;$('quality').value=800;$('curve').selectedIndex=0;$('sound').selectedIndex=0;
  $('head').value=0;$('tail').value=0;preset();
  $('methods').querySelector('[data-method="光流"]').click();
  if(!p)return;
  $('profile').value=p.profile;lastProfile=$('profile').selectedIndex;changeMode(p.mode);
  $('strength').value=p.strength;$('amount').textContent=p.strength+'%';
  $('quality').value=p.width;$('curve').value=p.curve;$('sound').value=p.sound;
  $('methods').querySelector('[data-method="'+p.method+'"]').click();
  $('head').value=p.head;$('tail').value=p.tail;anchor=p.anchor;points=p.points;box=p.box;
  $('subject').value=p.subject||'';$('subject').hidden=!p.subject;
}
function trimBounds(p,v){
  const fps=v.frames/v.duration;
  if(!Number.isFinite(p.head+p.tail)||p.head<0||p.tail<0||p.head+p.tail>v.duration-.2)throw Error('每条视频至少保留 0.2 秒');
  return [Math.round(p.head*fps),Math.round((v.duration-p.tail)*fps)-1]
}
function showClip(k){
  if(loading||sending){$('clips').value=id;return}
  remember();reset();id=k;
  if(id){sessionStorage.setItem('job',id);$('controls').disabled=false;restore(library.get(k));$('controls').disabled=true;poll()}
  syncList()
}
$('clips').onchange=e=>showClip(e.target.value);
function trim(all){
  if(!info)return;
  try{
    const p=config(),edits=[];
    for(const [k,d] of library){
      if(k!==id&&(!all||d.state!=='ready'))continue;
      const q=k===id?p:{...(d.params||defaults()),head:p.head,tail:p.tail};
      const [lo,hi]=trimBounds(q,d.video);
      if(q.anchor<lo||q.anchor>hi){
        if(q.box||q.points.length)throw Error(d.name+' 的标记会被裁掉，请先清空或调整裁剪范围');
        q.anchor=lo
      }
      edits.push([d,q])
    }
    for(const [d,q] of edits)d.params=q;
    error('');setBounds(p,info);
    if(!box&&!points.length)seek(+$('anchor').min);
    syncList()
  }catch(ex){error(ex.message)}
}
function setBounds(p,v){
  const [lo,hi]=trimBounds(p,v);$('anchor').min=lo;$('anchor').max=hi
}
$('head').onchange=$('tail').onchange=()=>trim(false);
$('trimAll').onclick=()=>trim(true);
$('guide').onclick=()=>{
  if(loading||sending)return;
  remember();
  const ready=[...library].filter(([,d])=>d.state==='ready');
  const todo=ready.filter(([,d])=>!d.params?.box);
  if(!todo.length){syncList();error('已全部框选，可以批量稳定并导出。');return}
  if(todo.some(([,d])=>d.params?.points?.length)&&!confirm('逐条框选将替换已有的手动跟踪点，继续吗？'))return;
  for(const [,d] of todo){
    const p=d.params||defaults();
    d.params={...p,mode:'box',anchor:p.mode==='box'?p.anchor:trimBounds(p,d.video)[0],points:[],box:null};
  }
  if(todo.some(([k])=>k===id)){
    changeMode('box');seek(library.get(id).params.anchor);syncList();
    error('请拖框，完成后点击「下一个待框选」。')
  }else showClip(todo[0][0]);
};
function defaults(){return {mode:'auto',anchor:0,box:null,points:[],method:'光流',profile:$('profile').options[0].value,
  strength:80,curve:'1,1,1,1,1',sound:'原声',width:800,head:0,tail:0}}
async function upload(files){
  if(!files.length||sending||loading||$('new').disabled)return;
  if(files.length>6||files.some(f=>f.size>268435456||!f.size||!/[.](mp4|mov)$/i.test(f.name))){
    error('每次最多选 6 条，每条不超过 256 MiB，支持 MP4 和 MOV');return
  }
  remember();sending=true;clearTimeout(timer);
  let first='',message='';
  reset();update({state:'uploading'});
  try{
    for(const file of files){
      const s=await new Promise((resolve,reject)=>{
        const x=new XMLHttpRequest();
        x.open('POST','/api/videos');x.setRequestHeader('Content-Type','application/octet-stream');
        x.upload.onprogress=e=>{if(e.lengthComputable)$('bar').value=100*e.loaded/e.total};
        x.responseType='json';x.onerror=()=>reject(Error('上传中断，请检查网络'));
        x.onload=()=>x.status===200&&x.response?.id?resolve(x.response):reject(Error(x.response?.error||'上传失败'));
        x.send(file)
      });
      if(!first)first=s.id;
      library.set(s.id,{state:s.state,name:file.name,video:s.video});syncList()
    }
  }catch(ex){message=ex.message}
  sending=false;showClip(first||library.keys().next().value||'');if(message)error(message)
}
$('choose').onclick=$('new').onclick=()=>$('file').click();
$('file').onchange=e=>{upload([...e.target.files]);e.target.value=''};
$('stage').ondragover=e=>{e.preventDefault();$('stage').classList.add('drag')};
$('stage').ondragleave=()=>$('stage').classList.remove('drag');
$('stage').ondrop=e=>{e.preventDefault();$('stage').classList.remove('drag');upload([...e.dataTransfer.files])};
$('copy').onclick=()=>{
  $('code').select();$('code').setSelectionRange(0,id.length);
  $('copy').textContent=document.execCommand('copy')?'已复制':'长按复制';
  setTimeout(()=>$('copy').textContent='复制',2400)
};
function payload(p,v){
  const {mode,anchor,box,points,method,profile,strength,curve,sound,width,head,tail}=p;
  const [lo,hi]=trimBounds(p,v);
  if(anchor<lo||anchor>hi)throw Error('请在保留片段中选择参考帧');
  if((mode==='box'&&!box)||(mode==='point'&&!points.length)||(mode==='multi'&&points.length<2))throw Error(messages[mode]);
  return {profile,strength,speeds:curve.split(',').map(Number),sound,method,box,points,anchor,width,start:head,end:v.duration-tail}
}
async function runAll(all){
  if(sending||loading||(!all&&state!=='ready'))return;
  remember();sending=true;error('');clearTimeout(timer);$('submit').disabled=true;
  try{
    const work=[];
    for(const [k,d] of library){
      if((!all&&k!==id)||d.state!=='ready')continue;
      try{work.push([k,payload(k===id&&poster?config():(d.params||defaults()),d.video)])}
      catch(ex){throw Error(d.name+' · '+ex.message)}
    }
    if(all&&work.some(([,p])=>p.box)&&work.some(([,p])=>!p.box&&!p.points.length)&&!confirm('部分素材没有框选，将按全局防抖处理，继续吗？'))return;
    for(const [k,data] of work){
      const s=await api('/render',data,k);
      library.get(k).state=s.state;
      if(k===id)update(s)
    }
  }catch(ex){error(ex.message)}
  finally{sending=false;syncList();poll()}
}
$('all').onclick=()=>runAll(true);
$('submit').onclick=()=>runAll(false);
$('cancel').onclick=async()=>{
  try{clearTimeout(timer);await api('/cancel',{});poll()}catch(ex){error(ex.message);poll()}
};
$('remove').onclick=async()=>{
  if(!confirm('删除主机上的本次素材和成片？'))return;
  try{await api('/delete',{});library.delete(id);showClip(library.keys().next().value||'')}catch(ex){error(ex.message)}
};
preset();
if(id&&!library.has(id))library.set(id,{name:'当前素材',state:'preparing'});
showClip(id||library.keys().next().value||'');
setInterval(async()=>{
  if(sending||library.size<2)return;
  for(const [k,d] of library){
    if(k===id||['done','cancelled','failed','ready'].includes(d.state))continue;
    try{const r=await api('',undefined,k);d.state=r.state;if(r.video)d.video=r.video}
    catch(ex){if(ex.status===404)library.delete(k)}
  }
  syncList()
},2500)
