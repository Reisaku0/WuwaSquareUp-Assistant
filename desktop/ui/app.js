'use strict';
const $=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)];
let host,mode='checking',active='home',goal='fast',issuesOnly=false,rows=[],toastId,runStart=0;
// queued：检查还没完就点了开始，通过后自动开跑。
let queued=false,step=null,who='',count=null,route='fast',last={mode:'checking',wins:0,defeats:0,percent:-1};
const checked=['core','policy','vision','browser'];
function icon(name){
  const node=document.createElementNS('http://www.w3.org/2000/svg','svg'),use=document.createElementNS(node.namespaceURI,'use');
  use.setAttribute('href','#'+name);node.append(use);return node;
}
function request(action){if(host)host.command(action);else notify('请从桌面程序打开此页面。')}
// Drag the empty parts of the title bar. A stationary double-click toggles the window.
const titlebar=$('#titlebar');
let dragStart=null;
titlebar.onpointerdown=e=>{
  if(e.button!==0||!e.isPrimary||e.target.closest('nav,.caption'))return;
  dragStart=e;
  titlebar.setPointerCapture(e.pointerId);
};
titlebar.onlostpointercapture=()=>{dragStart=null;};
titlebar.onpointermove=e=>{
  if(!dragStart||e.pointerId!==dragStart.pointerId||!(e.buttons&1))return;
  if(Math.hypot(e.clientX-dragStart.clientX,e.clientY-dragStart.clientY)<4)return;
  dragStart=null;
  titlebar.releasePointerCapture(e.pointerId);
  request('window.move');
};
titlebar.ondblclick=e=>{
  if(e.button===0&&!e.target.closest('nav,.caption'))request('window.maximize');
};
for(const edge of ['n','s','e','w','ne','nw','se','sw']){
  const grip=document.createElement('div');
  grip.className=edge.length===2?'grip corner':'grip';
  grip.dataset.edge=edge;
  grip.onpointerdown=e=>{if(e.button===0&&e.isPrimary)request('window.'+edge)};
  document.body.append(grip);
}
function setMaximized(value){
  document.body.classList.toggle('maximized',value);
  const toggle=$('[data-act="window.maximize"]');
  toggle.title=value?'还原':'最大化';
  toggle.setAttribute('aria-label',toggle.title);
}
function notify(t){const n=$('#toast');n.textContent=t;n.hidden=false;clearTimeout(toastId);toastId=setTimeout(()=>n.hidden=true,3500);}
function show(id){
  active=id;
  all('main section').forEach(s=>s.hidden=s.id!==(id==='table'?'home':id));
  all('nav button').forEach(b=>{b.classList.toggle('on',b.dataset.page===id);b.setAttribute('aria-current',b.dataset.page===id?'page':'false');});
  if(id==='help')renderLog();
}
all('[data-page]').forEach(b=>b.onclick=()=>{
  const page=b.dataset.page;
  if(page!=='help'){
    const next=page==='table'?'table':route;
    if(next!==goal){
      queued=false;
      select(next);
      request('choose.'+goal);
      paint({...last,goal,mode:mode==='checking'||mode==='broken'?mode:'ready',wins:0,defeats:0});
    }
  }
  show(page);
});
all('[data-act]').forEach(b=>b.onclick=()=>request(b.dataset.act));
all('[data-dismiss]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('#about').onclick=()=>$('#credits').showModal();
function select(id){
  if(!Object.hasOwn(goals,id))return;
  if(id!==goal)count=null;
  goal=id;
  if(id!=='table')route=id;
  $('#home .intro').hidden=$('#routes').hidden=id==='table';
  $('#tableCard').hidden=id!=='table';
  if(active!=='help')show(id==='table'?'table':'home');
  all('.route').forEach(b=>{b.classList.toggle('chosen',b.dataset.goal===id);b.setAttribute('aria-pressed',String(b.dataset.goal===id));});
}
all('.route').forEach(b=>b.onclick=()=>{select(b.dataset.goal);request('choose.'+goal);});
$('#run').onclick=()=>{
  if(mode==='running')request('stop');
  else if(mode==='checking'){queued=!queued;paint(last);}
  else if(mode==='broken'){queued=true;request('diagnose');}
  else if(mode!=='stopping')request('start.'+goal);
};
function clock(){if(runStart)$('#clockText').textContent=elapsed(runStart)}
setInterval(clock,500);
// 控制台只说两件事：现在怎么样，接下来会怎样。
function message(s){
  const reason=(s.hint||'').replace(/^已暂停 · /,'');
  switch(mode){
    case 'ready':return goal==='table'?['准备好了','点「开始」打开云鸣潮，进入对局后自动接手。']:['准备好了','第一次会弹出浏览器，登录云鸣潮后就不用管了。打过的会自动跳过。'];
    case 'checking':return s.percent>=0
      ?['正在下载浏览器 '+s.percent+'%','只有第一次需要。'+(queued?'下好就自动开始。':'可以先点「开始」，下好会自动启动。')]
      :['正在准备',queued?'准备好就自动开始。':'几秒钟就好，可以先点「开始」。'];
    case 'broken':return advise(reason,'「修复并开始」');
    case 'stopping':return ['正在停止','马上就好。'];
    case 'stopped':return ['已停止',goal==='table'?(s.retained?'已交还操作，请自行关闭云游戏。':'只打牌已停止。'):'点「继续」会接着打。'];
    case 'failed':return s.retained==='failed'?['已停止操作','已保留云游戏。请在「遇到问题」查看原因。']:advise(reason,goal==='table'?'「开始」':'「继续」');
    case 'complete':return ['已完成',reason||'奖励都领好了。'];
  }
  if(!step)return ['正在打开云鸣潮',''];
  if(step.kind==='travel'&&who)return ['正在前往'+who,step.urge?'一直没走到，可以按 F9 自己走过去。':step.meters?'还有 '+step.meters+'\u00a0米':step.action];
  if(step.kind==='battle')return [who?'正在对战'+who:'正在打牌',goal==='table'?'自动选骰和结算中，暂时不用操作。':''];
  if(step.kind==='result')return [step.name==='本局'?step.action:step.won?'击败'+step.name:step.lost?'输给'+step.name:'打完'+step.name,step.detail];
  return [step.action.replace('对手',who||'对手'),step.detail||''];
}
function paint(s){
  const before=mode;
  mode=s.mode;last=s;
  if(s.goal)select(s.goal);
  const running=['running','stopping'].includes(mode),checking=mode==='checking',broken=mode==='broken';
  $('[data-page=home]').disabled=running&&goal==='table';
  $('[data-page=table]').disabled=running&&goal!=='table';
  if(mode==='ready')count=null;
  if(running&&!runStart){runStart=Date.now();step=null;who='';count=null;clock();}
  if(!running&&runStart){clock();runStart=0;}
  if(mode==='complete')count=goalSize(goal);
  if(broken&&before==='checking')queued=false;
  const [phase,hint]=message(s),control=$('#control');
  $('#phase').textContent=phase;
  $('#hint').textContent=hint;
  $('#hint').hidden=!hint;
  $('#home').classList.toggle('live',running);
  control.classList.toggle('need',mode==='running'&&step?.kind==='need');
  control.classList.toggle('bad',broken||mode==='failed');
  control.classList.toggle('done',mode==='complete');
  const run=$('#run'),waiting=checking&&queued||mode==='stopping';
  run.disabled=mode==='stopping';
  run.classList.toggle('stop',running);
  run.setAttribute('aria-pressed',String(checking&&queued));
  run.querySelector('span').textContent=mode==='stopping'?'正在停止':running?'停止':checking&&queued?'准备好就开始':broken?'修复并开始':goal!=='table'&&(mode==='failed'||mode==='stopped')?'继续':'开始';
  run.querySelector('use').setAttribute('href',waiting?'#wait':running?'#stop':broken?'#repeat':'#play');
  run.querySelector('svg').classList.toggle('spin',waiting);
  run.querySelector('kbd').hidden=mode!=='running';
  all('.route').forEach(b=>b.disabled=running);
  renderRecord(s.wins,s.defeats);
  $('#overall').hidden=goal==='table'||count===null;
  if(count!==null){$('#progress').textContent=count+' / '+goalSize(goal);$('#unit').textContent=goalUnit(goal);}
  $('[data-act=panel]').hidden=!running;
  $('.tally').hidden=!(running||s.wins+s.defeats);
  $('.meter').hidden=!(s.percent>=0);
  $('.meter>div').style.width=Math.min(Math.max(s.percent,0),100)+'%';
  $('[data-act=diagnose]').disabled=checking||running;
  const items=s.checks||{},next=checked.find(key=>!items[key]);
  for(const key of checked){
    const badge=$('[data-key='+key+'] span'),failed=broken&&key===next,busy=checking&&key===next;
    badge.className=items[key]?'ok':failed?'bad':'';
    badge.replaceChildren(...items[key]?[icon('check')]:failed?[icon('close')]:busy?[icon('wait')]:[]);
    badge.firstChild?.classList.toggle('spin',busy);
    badge.setAttribute('aria-label',items[key]?'正常':failed?'异常':'等待检查');
    badge.setAttribute('role','img');
  }
  $('.repair').classList.toggle('bad',broken);
  $('#result').textContent=checking?'正在检查':broken?'需要修复':'程序正常';
  $('#detail').textContent=checking||broken?s.hint:running?'任务停下后才能重新检查。':'还是不对劲，就导出诊断包发给帮你排查的人，里面没有登录资料和截图。';
  if(mode==='ready'&&queued){queued=false;request('start.'+goal);}
}
function renderLog(){
  const list=$('#entries'),near=list.scrollHeight-list.scrollTop-list.clientHeight<55;
  const shown=rows.filter(x=>!issuesOnly||x.kind==='warn'),frag=document.createDocumentFragment();
  for(const x of shown.slice(-350)){
    const line=document.createElement('div');line.className='row '+x.kind;
    for(const [tag,text] of [['time',x.time],['span',x.tag],['p',x.text]]){
      const node=document.createElement(tag);node.textContent=text;line.append(node);
    }
    frag.append(line);
  }
  if(!shown.length){const p=document.createElement('p');p.className='empty';p.textContent=issuesOnly?'没有异常':'还没有记录';frag.append(p);}
  list.replaceChildren(frag);
  if(near||!list.dataset.opened){list.scrollTop=list.scrollHeight;list.dataset.opened='1';}
}
$('#issues').onclick=e=>{issuesOnly=!issuesOnly;e.currentTarget.setAttribute('aria-pressed',String(issuesOnly));renderLog();};
function receive(json){
  const event=JSON.parse(json);
  if(typeof event.maximized==='boolean')setMaximized(event.maximized);
  if(event.state)paint(event.state);
  if(event.logs){
    rows=rows.concat(event.logs).slice(-1500);
    if(mode==='running'){
      for(const row of event.logs){
        count=readProgress(row,goal)??count;
        const now=explain(row);
        if(!now||now.early&&who)continue;
        if(now.who!==undefined)who=now.who;
        if(now.action===''&&step?.kind==='travel')now.action=step.action;
        step=now;
      }
      paint(last);
    }
    if(active==='help')renderLog();
  }
  if(event.toast)notify(event.toast);
  if(event.close&&!$('#closing').open){
    $('#credits').close();
    $('#closing p').textContent=goal==='table'?'助手会停止操作，云游戏窗口会保留。':'进度不会丢，下次打开接着打。';
    $('#closing').showModal();
  }
  if(event.version)$('#ver').textContent=event.version;
}
if(window.qt){
  const api=document.createElement('script');api.src='qrc:///qtwebchannel/qwebchannel.js';
  api.onload=()=>new QWebChannel(qt.webChannelTransport,c=>{host=c.objects.desktop;host.message.connect(receive);request('ready');});
  document.head.append(api);
}
