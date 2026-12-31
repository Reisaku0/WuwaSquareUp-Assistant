'use strict';
const $=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)];
let host,mode='check',active='home',goal='fast',filter='all',rows=[],toastId,runStart=0;
const checked=['core','policy','vision','browser'];
const titles={fast:'快速拿满奖励',clear:'全图首胜',all:'全部任务'};
const icon=(name)=>{const node=document.createElementNS('http://www.w3.org/2000/svg','svg');
  const use=document.createElementNS(node.namespaceURI,'use');use.setAttribute('href','#'+name);node.append(use);return node;};
function request(action){if(host)host.command(action);else notify('请从桌面程序打开此页面。')}
function notify(t){const n=$('#toast');n.textContent=t;n.hidden=false;clearTimeout(toastId);toastId=setTimeout(()=>n.hidden=true,3500);}
function show(id){
  active=id;
  all('main section').forEach(s=>s.hidden=s.id!==id);
  all('nav button').forEach(b=>{b.classList.toggle('on',b.dataset.page===id);b.setAttribute('aria-current',b.dataset.page===id?'page':'false');});
  if(id==='logs')renderLog();
}
all('[data-page]').forEach(b=>b.onclick=()=>show(b.dataset.page));
all('[data-act]').forEach(b=>b.onclick=()=>request(b.dataset.act));
all('[data-dismiss]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('#about').onclick=()=>$('#credits').showModal();
function select(id){
  if(!Object.hasOwn(titles,id))return;
  goal=id;
  all('.route').forEach(b=>{b.classList.toggle('chosen',b.dataset.goal===id);b.setAttribute('aria-pressed',b.dataset.goal===id?'true':'false');});
  if(mode==='ready')$('#phase').textContent='准备就绪 · '+titles[id];
}
all('.route').forEach(b=>b.onclick=()=>{select(b.dataset.goal);request('choose.'+goal);});
$('#run').onclick=()=>{
  if(mode==='running')request('stop');
  else if(mode==='broken'){show('health');request('diagnose');}
  else if(!['checking','stopping'].includes(mode))request('start.'+goal);
};
function clock(){
  if(!runStart)return;
  let t=Math.floor((Date.now()-runStart)/1000);
  $('#clockText').textContent=[Math.floor(t/3600),Math.floor(t/60)%60,t%60].map(x=>String(x).padStart(2,'0')).join(':');
}
setInterval(clock,500);
function paint(s){
  mode=s.mode;
  if(s.goal)select(s.goal);
  const running=['running','stopping'].includes(mode),checking=mode==='checking',broken=mode==='broken';
  const status=$('#status');
  status.classList.toggle('issue',broken);
  status.classList.toggle('wait',checking);
  $('#status span').textContent=broken?'需要修复':checking?'正在检查环境':'环境就绪';
  const phase={ready:'准备就绪 · '+titles[goal],checking:'正在检查环境',running:s.phase||'正在运行',stopping:'正在停止',stopped:'任务已停止',failed:'任务已暂停',broken:'环境检查未通过',complete:'已完成所选路线'};
  $('#phase').textContent=phase[mode];
  $('#headline').textContent=running?'正在打这条路线':'选一条路线';
  $('#before').hidden=running;$('#during').hidden=!running;
  const login=mode==='running'&&s.phase==='等待登录';
  $('#hint').textContent=login?'请在专用 Chrome 里登录或完成验证，之后会自动继续。'
    :(s.hint||'选好路线就能开始，已有进度会自动接着打。').replace(/^已暂停 · /,'');
  // 登录和带路要本人操作，整块控制台换成醒目的金色。
  $('#control').classList.toggle('need',login||mode==='running'&&s.phase==='手动带路');
  $('#control').classList.toggle('bad',broken||mode==='failed');
  $('#control').classList.toggle('done',mode==='complete');
  const run=$('#run');
  run.disabled=checking||mode==='stopping';
  run.classList.toggle('stop',running);
  $('#run span').textContent=checking?'正在检查':running?(mode==='stopping'?'正在停止':'停止运行'):broken?'检查并修复':mode==='failed'||mode==='stopped'?'继续运行':'开始运行';
  const busy=run.disabled;
  $('#run use').setAttribute('href',busy?'#wait':running?'#stop':broken?'#repeat':'#play');
  $('#run svg').classList.toggle('spin',busy);
  all('.route').forEach(b=>b.disabled=running);
  renderRecord(s.wins,s.defeats);
  if(running)$('[data-act=panel]').hidden=false;
  if(running||s.wins+s.defeats)$('.tally').hidden=false;
  if(running&&!runStart){runStart=Date.now();clock();}
  if(!running&&runStart){clock();runStart=0;}
  $('.meter').hidden=!(s.percent>=0);
  if(s.percent>=0)$('.meter>div').style.width=Math.min(s.percent,100)+'%';
  $('[data-act=diagnose]').disabled=checking||running;
  const items=s.checks||{},next=checked.find(key=>!items[key]);
  for(const key of checked){
    const area=$('[data-key='+key+']'),badge=area.querySelector('span');
    const waiting=checking&&key===next, failed=broken&&key===next;
    area.querySelector('p').textContent=items[key]||(waiting?s.hint:failed?'请查看下方提示':'等待检查');
    badge.className=items[key]?'ok':failed?'bad':'';
    badge.replaceChildren();
    if(items[key])badge.append(icon('check'),'通过');
    else badge.textContent=waiting?'检查中':failed?'异常':'待检查';
  }
  $('#result').textContent=checking?'正在检查':broken?'需要修复':'环境正常';
  $('#detail').textContent=broken?s.hint:running?'任务结束后可重新检查。':'检查不会登录游戏或消耗云游戏时长。';
}
function renderLog(){
  const list=$('#entries'),kw=$('input').value.trim().toLowerCase();
  const near=list.scrollHeight-list.scrollTop-list.clientHeight<55;
  const filtered=rows.filter(x=>(filter==='all'||x.kind===filter)&&(!kw||(x.tag+' '+x.text).toLowerCase().includes(kw)));
  const frag=document.createDocumentFragment();
  for(const x of filtered.slice(-350)){
    const line=document.createElement('div');line.className='row '+x.kind;
    for(const [tag,text] of [['time',x.time],['strong',x.tag],['p',x.text]]){
      const node=document.createElement(tag);node.textContent=text;line.append(node);
    }
    frag.append(line);
  }
  if(!filtered.length){const p=document.createElement('p');p.className='empty';p.textContent=kw?'没有匹配的日志':'还没有这类记录';frag.append(p);}
  list.replaceChildren(frag);
  if(near||!list.dataset.opened){list.scrollTop=list.scrollHeight;list.dataset.opened='1';}
}
all('[data-filter]').forEach(b=>b.onclick=()=>{
  filter=b.dataset.filter;all('[data-filter]').forEach(node=>{node.classList.toggle('on',node===b);node.setAttribute('aria-pressed',String(node===b));});renderLog();
});
$('input').oninput=renderLog;
function receive(json){
  const event=JSON.parse(json);
  if(event.state)paint(event.state);
  if(event.logs){rows=rows.concat(event.logs).slice(-1500);if(active==='logs')renderLog();}
  if(event.toast)notify(event.toast);
  if(event.close&&!$('#closing').open){$('#credits').close();$('#closing').showModal();}
  if(event.version)$('#ver').textContent=event.version;
}
if(window.qt){
  const api=document.createElement('script');api.src='qrc:///qtwebchannel/qwebchannel.js';
  api.onload=()=>new QWebChannel(qt.webChannelTransport,c=>{host=c.objects.desktop;host.message.connect(receive);request('ready');});
  document.head.append(api);
}
