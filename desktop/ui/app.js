'use strict';
const $=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)];
let host,mode='checking',active='home',goal='fast',issuesOnly=false,rows=[],toastId,runStart=0;
// queued：检查还没完就点了开始，通过后自动开跑。
let queued='',step=null,who='',count=null,last={mode:'checking',wins:0,defeats:0,percent:-1};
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
  all('main section').forEach(s=>s.hidden=s.id!==id);
  all('nav button').forEach(b=>{b.classList.toggle('on',b.dataset.page===id);b.setAttribute('aria-current',b.dataset.page===id?'page':'false');});
  if(id==='help')renderLog();
}
all('[data-page]').forEach(b=>b.onclick=()=>show(b.dataset.page));
all('[data-act]').forEach(b=>b.onclick=()=>request(b.dataset.act));
all('[data-dismiss]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('#about').onclick=()=>$('#credits').showModal();
$('#compare').onclick=()=>$('#comparison').showModal();
$('#walk').onclick=()=>{
  if(queued){queued='';notify('跑图方式已变更，请重新点「开始」。');paint(last);}
  request(last.autoWalk===false?'walk.auto':'walk.manual');
};
const cards=all('.route').map(button=>{
  const id=button.dataset.goal,gets=button.querySelector('.gets span'),estimate=button.querySelector('.estimate');
  const row=$('#comparison tbody').insertRow(),label=document.createElement('th');
  label.scope='row';
  label.textContent=goals[id];
  row.append(label);
  const projection=document.createElement('span');
  projection.className='projection';
  projection.hidden=true;
  projection.append(document.createElement('span'),document.createElement('span'));
  estimate.after(projection);
  return {id,button,gets,estimate,projection,original:gets.textContent,row,
    missing:row.insertCell(),games:row.insertCell(),time:row.insertCell()};
});
const units=text=>String(text??'').replace(/(\d) *(分钟|小时|胜|级|人|件|枚|档|局|秒|次|项|场)/g,'$1\u00a0$2');
function objectives(node,text){
  if(node.dataset.value===text)return;
  node.dataset.value=text;
  // Keep a target and its count together, even on the smallest window.
  if(!text.includes(' · ')){node.textContent=text;return;}
  node.replaceChildren(...text.split(' · ').map(part=>{
    const item=document.createElement('span');
    item.className='objective';item.textContent=part;return item;
  }));
}
function paintOptions(s,running){
  const auto=s.autoWalk!==false;
  $('#walk').setAttribute('aria-checked',String(auto));
  $('#walk').disabled=mode==='stopping';
  $('#walkHelp').textContent=s.resumable?'处理提示后，点「继续」或按 F9。':
    auto?(running?'按 F9 切换为自己跑图，可自由选人。':'关闭后可自由选人，助手负责配装和开局。'):
      (running?'自由选人，到桌自动接手。按 F9 恢复自动跑图。':'可不按推荐顺序。走到对手身边，助手自动配装开局。');
  const estimates=s.estimates||{};
  const ready=cards.every(c=>estimates[c.id]);
  $('#compare').hidden=!ready;
  if(!ready)$('#comparison').close();
  for(const c of cards){
    const e=estimates[c.id];
    c.button.classList.toggle('projected',Boolean(e));
    objectives(c.gets,running&&e?units(e.missing):c.original);
    c.estimate.hidden=Boolean(e);
    c.projection.hidden=!e;
    c.row.setAttribute('aria-current',String(c.id===goal));
    objectives(c.missing,units(e?.missing));
    c.games.textContent=c.projection.firstElementChild.textContent=units(e?.games);
    c.time.textContent=c.projection.lastElementChild.textContent=units(e?.time);
    c.projection.lastElementChild.hidden=e?.games===e?.time;
  }
  const free=s.freeMinutes;
  const card=s.passDays>0?'畅玩卡剩余 '+s.passDays+'\u00a0天':'';
  const known=Number.isInteger(free)&&free>=0,short=!card&&known&&free<estimates[goal]?.minutes;
  for(const item of [$('#free'),$('#freeDetail')]){
    item.hidden=!card&&!known;
    item.classList.toggle('short',short);
    const minutes=known?'免费剩余 '+free+'\u00a0分钟':'';
    item.textContent=item.id==='freeDetail'?[card,minutes].filter(Boolean).join(' · ')+(short?'，可能不够完成当前路线。':''):card||minutes;
  }
}
function select(id){
  if(!cards.some(c=>c.id===id))return;
  if(id!==goal)count=null;
  goal=id;
  all('.route').forEach(b=>{b.classList.toggle('chosen',b.dataset.goal===id);b.setAttribute('aria-pressed',String(b.dataset.goal===id));});
}
function choose(id){
  if(id===goal||mode==='running'||mode==='stopping')return;
  if(queued)notify('已换路线，请重新点「开始」。');
  queued='';
  request('choose.'+id);
  paint({...last,goal:id,mode:mode==='checking'||mode==='broken'?mode:'ready',wins:0,defeats:0});
}
all('.route').forEach(b=>b.onclick=()=>choose(b.dataset.goal));
$('#run').onclick=()=>{
  if(mode==='running')request('stop');
  else if(mode==='checking'){queued=queued?'':goal;paint(last);}
  else if(mode==='broken'){queued=goal;request('diagnose');}
  else if(mode!=='stopping')request('start.'+goal);
};
function clock(){if(runStart)$('#clockText').textContent=elapsed(runStart)}
setInterval(clock,500);
// 控制台只说两件事：现在怎么样，接下来会怎样。
function policyNote(s){
  const service=String(s.checks?.policy||'');
  if(service.startsWith('备用'))return '已切换到备用计算服务，可正常开始。';
  if(service.startsWith('常规'))return '已启用常规重投，复杂局面的出牌可能有差异。';
  return '';
}
function message(s){
  const reason=(s.hint||'').replace(/^已暂停 · /,'');
  switch(mode){
    case 'ready':return ['准备好了',policyNote(s)||{
      fast:'登录后按进度补首胜和秘藏，可能跳过部分困难和徽记。',
      clear:'简单、困难和挑战赛都打到首胜，另拿满 30 级秘藏。',
      all:'补齐 64 档首胜、6 项徽记、收集和 60 胜，最后领奖。'
    }[goal]];
    case 'checking':return s.percent>=0
      ?['正在下载浏览器 '+s.percent+'%',s.hint||'下载完成后自动校验。']
      :['正在准备',s.hint||(queued?'准备好就自动开始。':'可以先点「开始」，准备好自动启动。')];
    case 'broken':return advise(reason,'「修复并开始」');
    case 'stopping':return ['正在停止','马上就好。'];
    case 'stopped':return ['已停止',s.retained?'已交还操作，请自行关闭云游戏。':'点「继续」会接着打。'];
    case 'failed':return s.retained==='failed'?['已停止操作','已保留云游戏。请在「遇到问题」查看原因。']:advise(reason);
    case 'complete':return ['已完成',reason||'奖励都领好了。'];
  }
  if(!step)return ['正在打开云鸣潮',''];
  if(step.kind==='need'||step.kind==='work')return [step.action,step.full||step.detail||''];
  if(step.kind==='travel'&&who)return ['正在前往'+who,step.urge?'按 F9 自己跑图，也可以换个对手。':step.meters?'还有 '+step.meters+'\u00a0米':step.action];
  if(step.kind==='battle')return [who?'正在对战'+who:'正在打牌',''];
  if(step.kind==='result')return [step.name==='本局'?step.action:step.won?'击败'+step.name:step.lost?'输给'+step.name:'打完'+step.name,step.detail];
  return [step.action,step.full||step.detail||''];
}
function paint(s){
  const before=mode;
  mode=s.mode;last=s;
  if(s.goal)select(s.goal);
  const running=['running','stopping'].includes(mode),checking=mode==='checking',broken=mode==='broken';
  paintOptions(s,running);
  if(mode==='ready')count=null;
  if(running&&!runStart){runStart=Date.now();step=null;who='';count=null;clock();}
  if(!running&&runStart){clock();runStart=0;}
  if(mode==='complete')count=goalSize(goal);
  if((broken&&before==='checking')||(queued&&queued!==goal))queued='';
  const [phase,hint]=message(s),control=$('#control');
  $('#phase').textContent=units(phase);
  $('#hint').textContent=running?units(hint).replace(/。(?=[^\n])/g,'。\n'):units(hint);
  $('#hint').hidden=!hint;
  $('#home').classList.toggle('live',running);
  control.classList.toggle('need',mode==='running'&&step?.kind==='need');
  control.classList.toggle('bad',broken||mode==='failed');
  control.classList.toggle('done',mode==='complete');
  const run=$('#run'),waiting=checking&&queued||mode==='stopping';
  $('#resume').hidden=mode!=='running'||!(s.resumable??step?.recheck);
  run.disabled=mode==='stopping';
  run.classList.toggle('stop',running);
  run.setAttribute('aria-pressed',String(Boolean(checking&&queued)));
  run.querySelector('span').textContent=mode==='stopping'?'正在停止':running?'停止':checking&&queued?'准备好就开始':broken?'修复并开始':mode==='failed'||mode==='stopped'?'继续':'开始';
  run.querySelector('use').setAttribute('href',waiting?'#wait':running?'#stop':broken?'#repeat':'#play');
  run.querySelector('svg').classList.toggle('spin',waiting);
  run.querySelector('kbd').hidden=mode!=='running';
  all('.route').forEach(b=>b.disabled=running);
  renderRecord(s.wins,s.defeats);
  $('#overall').hidden=count===null;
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
  $('#result').textContent=checking?'正在检查':broken?'需要修复':policyNote(s)?'备用方案可用':'程序正常';
  $('#detail').textContent=checking||broken?s.hint:policyNote(s)||(running?'任务停下后才能重新检查。':'还是不对劲，就导出诊断包发给帮你排查的人，里面没有登录资料和截图。');
  if(mode==='ready'&&queued===goal){queued='';request('start.'+goal);}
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
        if(row.tag==='带路'&&now.recommend&&!now.why&&step?.recommend&&now.who===step.who)continue;
        if(now.kind==='need'&&now.action!==step?.action)$('#comparison').close();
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
    $('#comparison').close();
    $('#closing').showModal();
  }
  if(event.version)$('#ver').textContent=event.version;
}
if(window.qt){
  const api=document.createElement('script');api.src='qrc:///qtwebchannel/qwebchannel.js';
  api.onload=()=>new QWebChannel(qt.webChannelTransport,c=>{host=c.objects.desktop;host.message.connect(receive);request('ready');});
  document.head.append(api);
}
