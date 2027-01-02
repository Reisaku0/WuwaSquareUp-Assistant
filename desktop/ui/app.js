'use strict';
const $=s=>document.querySelector(s), all=s=>[...document.querySelectorAll(s)];
let host,mode='checking',active='home',goal='fast',rows=[],toastId,runStart=0;
// queued：检查还没完就点了开始，通过后自动开跑。
let queued='',step=null,who='',count=null,last={mode:'checking',wins:0,defeats:0,percent:-1};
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
$('[data-act=uninstall]').onclick=()=>{$('#removing').close();request('uninstall');};
$('#uninstall').onclick=()=>{$('#credits').close();$('#removing').showModal();};
$('#walk').onclick=()=>request(last.autoWalk===false?'walk.auto':'walk.manual');
$('#gameWindow').onclick=()=>request(last.window==='hidden'?'game.show':'game.hide');
const cards=all('.route').map(button=>{
  const gets=button.querySelector('.gets span');
  return {id:button.dataset.goal,button,gets,estimate:button.querySelector('.estimate'),original:gets.textContent,
    fromScratch:button.querySelector('.estimate').textContent};
});
// 两小时以内写分钟，再长就写小时。
function span(text=''){
  const m=text.match(/(\d+)(?:–(\d+))? 分钟/);
  if(!m||Number(m[2]||m[1])<120)return units(text);
  const [lo,hi]=[m[1],m[2]||m[1]].map(n=>Math.round(n/30)/2);
  return '约 '+(lo===hi?lo:lo+'–'+hi)+'\u00a0小时';
}
const units=text=>String(text??'').replace(/(\d) *(分钟|小时|胜|级|人|件|枚|位|个|局|秒|次|项|场)/g,'$1\u00a0$2');
function walkHelp(s,running,auto){
  if(!running)return auto?'关掉后，最后一段你来跑。':'助手送你到附近，最后一段你来跑。';
  if(s.window==='hidden')return '需要你操作时，窗口会自己回来。';
  // F9 换过人，开关却还是原来的样子，只有这时要说一句。
  if(s.walkNow!=null&&s.walkNow!==s.autoWalk)return auto?'这段助手跑，打完换你。':'这段你来跑，打完换助手。';
  return '';
}
function paintOptions(s,running){
  // F9 只切换这段路。主开关始终显示保存的偏好。
  const preferred=s.autoWalk!==false,auto=running?s.walkNow??preferred:preferred;
  $('#walk').setAttribute('aria-checked',String(preferred));
  $('#walk').disabled=mode==='stopping';
  // 轮到玩家操作时不给藏。点下去到窗口真正变化之前先按住，免得连点。
  const view=$('#gameWindow');
  view.hidden=mode!=='running'||!['shown','hidden','moving'].includes(s.window);
  view.disabled=s.window==='moving';
  if(s.window!=='moving')view.textContent=s.window==='hidden'?'显示游戏窗口':'隐藏游戏窗口';
  const help=walkHelp(s,running,auto);
  if($('#walkHelp').textContent!==help)$('#walkHelp').textContent=help;
  $('#before').hidden=!s.fresh;
  const estimates=s.estimates||{};
  for(const c of cards){
    const e=estimates[c.id],done=e?.minutes===0;
    c.gets.textContent=e?(done?'已经拿满了':units(e.missing)):c.original;
    c.estimate.textContent=!e?c.fromScratch:e.time?'还要'+span(e.time):'';
    c.estimate.hidden=done||!c.estimate.textContent;
  }
  const free=s.freeMinutes,known=Number.isInteger(free)&&free>=0,need=estimates[goal]?.minutes;
  // 有畅玩卡就不用操心时长。
  const short=known&&free<need;
  $('#free').hidden=!known||s.passDays>0;
  $('#free').classList.toggle('short',short);
  $('#free').textContent=known?'免费时长还有 '+free+'\u00a0分钟'+(short?'，今天可能打不完':''):'';
}
function select(id){
  if(!cards.some(c=>c.id===id))return;
  if(id!==goal)count=null;
  goal=id;
  all('.route').forEach(b=>{b.classList.toggle('chosen',b.dataset.goal===id);b.setAttribute('aria-pressed',String(b.dataset.goal===id));});
}
function choose(id){
  if(id===goal||mode==='running'||mode==='stopping')return;
  if(queued)notify('换好了，再点一次「开始」。');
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
function message(s){
  const reason=(s.hint||'').replace(/^已暂停 · /,'');
  switch(mode){
    // 只说助手会动玩家的什么东西。
    case 'ready':return ['准备好了',(goal==='caps'?'每局最多押 30 个旧瓶盖。':'')+'配装存满时，会改掉最下面那套。'];
    case 'checking':return s.percent>=0
      ?['正在下载浏览器 '+s.percent+'%',s.hint||'只有第一次要下载。']
      :['正在准备',queued?'好了就自动开始。':'可以先点「开始」，好了会自己跑起来。'];
    case 'broken':return advise(reason,'「修复并开始」');
    case 'stopping':return ['正在停下','马上就好。'];
    case 'stopped':return ['停下了',s.retained?'云游戏还开着，不玩了记得关掉。':'点「继续」接着打。'];
    case 'failed':return advise(reason);
    case 'complete':return {
      fast:['奖励都领完了','想拿齐收藏品，再选「全部收集」。'],
      all:['全部打完了',/^收藏品/.test(s.hint)?s.hint:'还想要瓶盖，再选「收瓶盖」。'],
      caps:['瓶盖收完了','36 位对手的旧瓶盖都拿到了。']
    }[goal];
  }
  if(!step)return ['正在打开云鸣潮',''];
  if(step.kind==='need'||step.kind==='work')return [step.action,step.full||step.detail||''];
  if(step.kind==='travel'&&who)return ['正在前往'+who,step.urge?'一直没走到。按 F9 自己走过去更快，到了助手接着打。':step.meters?'还有 '+step.meters+'\u00a0米':step.action];
  if(step.kind==='battle')return [who?'正在对战'+who:'正在打牌',''];
  if(step.kind==='result')return [step.name==='本局'?step.action:step.won?'赢了'+step.name:step.lost?'输给'+step.name:'打完'+step.name,step.detail];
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
  const restartLesson=mode==='failed'&&phase===lesson;
  run.querySelector('span').textContent=mode==='stopping'?'正在停下':running?'停下':checking&&queued?'准备好就开始':broken?'修复并开始':restartLesson?'开始':mode==='failed'||mode==='stopped'?'继续':'开始';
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
  $('.repair').classList.toggle('bad',broken);
  const [result,detail]=broken?advise((s.hint||'').replace(/^已暂停 · /,''),'「检查并修复」'):checking?['正在检查','马上就好。']
    :['没发现问题','还是不对劲，就导出诊断包，发给帮你排查的人。里面没有登录资料和截图。'];
  $('#result').textContent=result;
  $('#detail').textContent=units(detail);
  if(mode==='ready'&&queued===goal){queued='';request('start.'+goal);}
}
function renderLog(){
  const list=$('#entries');
  if(list.hidden)return;
  const near=list.scrollHeight-list.scrollTop-list.clientHeight<55;
  const frag=document.createDocumentFragment();
  for(const x of rows.slice(-350)){
    const line=document.createElement('div');line.className='row '+x.kind;
    for(const [tag,text] of [['time',x.time],['span',x.tag],['p',x.text]]){
      const node=document.createElement(tag);node.textContent=text;line.append(node);
    }
    frag.append(line);
  }
  if(!rows.length){const p=document.createElement('p');p.className='empty';p.textContent='还没有记录';frag.append(p);}
  list.replaceChildren(frag);
  if(near||!list.dataset.opened){list.scrollTop=list.scrollHeight;list.dataset.opened='1';}
}
$('#log').onclick=()=>{
  const list=$('#entries'),open=list.hidden;
  list.hidden=!open;
  $('#log').setAttribute('aria-expanded',String(open));
  $('#log').textContent=open?'收起运行记录':'查看运行记录';
  if(open)renderLog();
};
function receive(json){
  const event=JSON.parse(json);
  if(typeof event.maximized==='boolean')setMaximized(event.maximized);
  if(event.state)paint(event.state);
  if(event.logs){
    rows=rows.concat(event.logs).slice(-1500);
    if(mode==='running'){
      for(const row of event.logs){
        count=readProgress(row,goal)??count;
        const now=explain(row,step?.transfer);
        if(!now||now.early&&who)continue;
        if(row.tag==='带路'&&now.recommend&&!now.why&&step?.recommend&&now.who===step.who)continue;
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
    $('#closing').showModal();
  }
  if(event.version)$('#ver').textContent=event.version;
}
if(window.qt){
  const api=document.createElement('script');api.src='qrc:///qtwebchannel/qwebchannel.js';
  api.onload=()=>new QWebChannel(qt.webChannelTransport,c=>{host=c.objects.desktop;host.message.connect(receive);request('ready');});
  document.head.append(api);
}
