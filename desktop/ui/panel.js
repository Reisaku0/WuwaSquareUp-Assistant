'use strict';
const node=id=>document.getElementById(id);
const put=(id,value)=>{node(id).textContent=value};
const modes={running:'运行中',stopping:'停止中',stopped:'已停止',failed:'已暂停',complete:'已完成'};
// 对手名字对应的立绘编号，和游戏「挑战详情」页一致。
const portraits={
  米米:'002',塞维尼:'007',怀亚特:'018',艾莉盖特:'001',马仪:'021',迪伦:'025',
  威吉老妈:'017',布里吉特:'005',文森特琼斯:'027',杰西卡:'006',德雷斯:'023',文崔斯:'024',
  安布罗司:'022',布朗特:'041',荒野行者:'028',弗朗索瓦兹:'030',乌鸫:'010',热心的机械师:'008',
  逆刃:'026',布兰登:'032',淘金客猎手:'011',雷迪欧:'035',灰脚:'044',认真的淘金客:'034',
  芙蕾雅:'013',锯齿:'031',乔伊斯:'033',活泼的淘金客:'003',群山:'037',沉默的男人:'036',
  格里宾:'042',短刀:'009',耶格尔:'043',梅尔:'012',华宴侍者:'029',精明的女士:'016',
  乔瓦娜:'014',贝拉克:'038',米耶尔:'004',塔希娅:'015',威吉老爹:'020',憨厚的淘金客:'019',
  曼弗雷德:'039',
};
const badges={命运:1,深岩:2,灵药:3,共舞:4,聚响:5,热焰:6,不夜:7};
let host,goal='fast',start,mode,rival='',health,distance,canGuide=false;
let events=[],wins=0,defeats=0,badge=0,problem='',renderPending=false;
let waiting='',suggestion,autoWalk=true,resumable=false;
function clock(){if(start&&mode==='running')put('elapsed',elapsed(start))}
// 战果列表：放得下几条就显示几条，不留半截字。
function redraw(){
  if(renderPending)return;
  renderPending=true;
  requestAnimationFrame(()=>{
    renderPending=false;
    const feed=node('feed');
    feed.replaceChildren(...events.map(({time,label,more,kind})=>{
      const entry=document.createElement('div'),at=document.createElement('time'),what=document.createElement('span'),tail=document.createElement('small');
      entry.className='entry '+kind;
      at.textContent=time.slice(0,5);what.textContent=label;tail.textContent=more;
      entry.append(at,what,tail);
      return entry;
    }));
    const bottom=feed.getBoundingClientRect().bottom;
    for(const row of [...feed.children])if(row.getBoundingClientRect().bottom>bottom+.25)row.remove();
  });
}
new ResizeObserver(redraw).observe(node('feed'));
document.fonts.ready.then(redraw);
function note(time,label,more='',kind=''){
  if(events[0]?.label===label&&events[0].more===more)return;
  events.unshift({time,label,more,kind});
  events.length=Math.min(24,events.length);
  redraw();
}
function image(id,src){node(id).src='game/'+src+'.webp';node(id).hidden=false}
// 牌桌上只放一件事。view 决定版式：travel、battle、result，其余是一句话。
// tone 是整块底色：need 等本人动手，bad 中断；win 和 lose 换成游戏的结算牌。
function board(action,detail='',{view='',tone=''}={}){
  if(action===lesson){
    view='lesson';
    action=action.replace('「','\n「');
  }else if(action===stalledMap){
    view='stalled';
    action='3 分钟无进展';
    detail=detail.split('。')[0]+'\n回到大世界，点「继续」';
  }
  for(const id of ['range','hand','numbers','gauge','sign','emblem'])node(id).hidden=true;
  node('current').dataset.view=view;
  node('current').dataset.tone=tone;
  put('action',action);
  put('detail',detail.replace(/(\d+) (枚|点|秒|米|分|轮)/g,'$1\u00a0$2'));
  node('guide').hidden=!(canGuide&&(view==='travel'||view==='transfer'||tone==='need'));
}
function opponent(name,level=''){
  if(name!==rival){health=null;distance=null;put('level','')}
  rival=name;
  if(level)put('level',level);
  put('name',name||goals[goal]);
  put('route',name?goals[goal]:'');
  const face=portraits[name];
  node('portrait').hidden=!face;
  if(face)node('portrait').src='game/rival/'+face+'.webp';
  node('plate').dataset.kind=name?'rival':'idle';
  node('plate').toggleAttribute('data-long',(name||'').length>8);
}
function progress(n){
  const total=goalSize(goal);
  put('progress',n==null?'—':n+' / '+total);
  put('unit',n==null?'':goalUnit(goal));
  node('bar').style.width=n?`calc(${n/total*100}% - 2px)`:0;
  node('bar').parentElement.style.setProperty('--total',total);
}
function group(pips,label){
  const span=document.createElement('span');
  span.className='diceGroup';
  span.setAttribute('role','img');
  span.setAttribute('aria-label',label);
  span.append(...pips.map(pip=>{const img=new Image();img.src='art/die'+pip+'.webp';img.alt='';return img}));
  return span;
}
// 画出本次选中的骰子，同一组合挨在一起。返回枚数，满 6 枚就是全消。
function drawHand(combo){
  const hand=node('hand'),groups=[];
  let count=0;
  for(const part of combo.split('+')){
    const same=part.match(/^(单|灵药|对子|[3-6]个)([1-6])$/),run=part.match(/^顺子([1-6])-([1-6])$/);
    let pips;
    if(same)pips=Array(/^[3-6]/.test(part)?Number(part[0]):same[1]==='对子'?2:1).fill(same[2]);
    else if(run)pips=[...'123456'].slice(run[1]-1,run[2]);
    else{
      // 三对没有写明点数，只显示组合名，不猜是哪几颗。
      hand.textContent=combo.length>11?'组合计分':combo.replaceAll('+','、');
      return combo==='三对'?6:0;
    }
    count+=pips.length;
    groups.push(group(pips,part));
  }
  hand.replaceChildren(...groups);
  return count;
}
function battle(action,sign){
  board(action,'',{view:'battle'});
  image('sign',sign);
  node('hand').hidden=false;
  const slots=new Image();
  slots.src='game/slots.webp';slots.alt='等待选骰';
  node('hand').replaceChildren(slots);
  node('numbers').hidden=!health;
  put('player',health?.player??'');put('enemy',health?.enemy??'');put('score','—');
}
function decision(text){
  const pick=text.match(/^.+? · (.+?) · (重投|结算)，预计结算 (\d+)(?:，直伤 (\d+))?/);
  if(!pick)return battle('投掷','throw');
  const [,combo,move,score,hit]=pick,reroll=move==='重投';
  battle(move,reroll?'reroll':'settle');
  const all=drawHand(combo)===6,damage=Number(score)+Number(hit||0);
  node('numbers').hidden=false;
  put('player',health?.player??'—');put('enemy',health?.enemy??'—');put('score',damage);
  const gap=health?health.enemy-damage:null;
  if(health){
    const bar=node('gauge');
    bar.hidden=false;
    bar.toggleAttribute('data-full',gap<=0);
    bar.setAttribute('aria-label','预计伤害 '+damage+'，对手生命 '+health.enemy);
    bar.firstElementChild.style.width=Math.max(0,Math.min(1,damage/health.enemy))*100+'%';
  }
  put('detail',reroll?(all?'六颗全用上了，再投六颗':gap>0?'还差 '+gap+'\u00a0点':'再投一次'):gap!==null&&gap<=0?'伤害够了，收手':'先收下，防止空掷');
}
function travel(step){
  const urge=step.urge;
  if(step.meters!==undefined)distance={meters:step.meters,at:Date.now()};
  else if(/找路|出发/.test(step.action))distance=null;
  board(urge?'一直没走到':step.action||node('action').textContent,urge?'按 F9 自己走过去更快':'',{view:'travel'});
  if(!urge&&distance&&Date.now()-distance.at<11000){put('meters',distance.meters);node('range').hidden=false}
  node('guide').toggleAttribute('data-urge',Boolean(urge));
}
function record(row){
  const {time,tag,text}=row;
  const count=readProgress(row,goal);
  if(count!==null)progress(count);
  if(tag==='对手'||tag==='配装')badge=badges[[...text.matchAll(/(..)徽记/g)].at(-1)?.[1]]||badge;
  if(tag==='带路'&&!resumable){
    canGuide=/^(可接管|建议接管)/.test(text);
    node('guide').setAttribute('aria-pressed',String(!autoWalk));
    put('guideLabel',autoWalk?'我来跑':'让助手跑');
    if(!canGuide)node('guide').hidden=true;
    else if(text.startsWith('可接管')&&node('current').dataset.view==='travel')node('guide').hidden=false;
  }
  if(/^[胜负]场$/.test(tag)&&/^\d+$/.test(text)){
    if(tag==='胜场')wins=Number(text);else defeats=Number(text);
    renderRecord(wins,defeats);
  }
  if(tag==='暂停'||tag==='异常')problem=text.replace(/^已暂停 · /,'');
  if(tag==='战况'){
    const hp=text.match(/^我方 (\d+) · 对手 (\d+)$/);
    health=hp?{player:+hp[1],enemy:+hp[2]}:null;
    return;
  }
  if(tag==='当前决策')return decision(text);
  let step=explain(row,node('current').dataset.view==='transfer'&&!autoWalk);
  if(!step||step.early&&rival)return;
  if(tag==='建议对手')suggestion=step;
  if(tag==='带路'&&step.recommend&&!step.why&&suggestion?.who===step.who)step=suggestion;
  const walking=step.recommend||(step.transfer&&step.kind==='need');
  waiting=step.recheck?'已暂停':walking?'你在跑图':step.kind==='need'?'等你操作':
    step.action==='正在排队'?'排队中':'';
  if(tag==='配装'&&text.startsWith('方案已满 · '))note(time,'改了最下面那套配装');
  if(tag==='提示'&&text.includes('时长可能不足'))note(time,'时长可能不够',text.split(' · ')[0],'warn');
  if(tag==='当前桌'||tag==='建议对手'){
    const [person,why]=text.split(' · ');
    if(tag==='当前桌')note(time,person,tables[why]||why);
  }
  if(step.recheck)put('level','');
  if(step.recheck||step.recommend||step.action==='选一个排队队列')canGuide=Boolean(step.recheck||step.recommend);
  if(step.recheck!==undefined){
    resumable=step.recheck;
    canGuide=step.recheck;
    put('guideLabel',canGuide?'继续':autoWalk?'我来跑':'让助手跑');
    node('guide').setAttribute('aria-pressed','false');
    node('guide').removeAttribute('data-urge');
    if(canGuide)note(time,'停下等你',step.action,'warn');
  }
  if(tag==='徽记进度')note(time,'徽记',text.split(' · ')[0]);
  if(step.who!==undefined)opponent(step.who,step.level);
  if(step.transfer){
    canGuide=true;
    node('guide').removeAttribute('data-urge');
    board(step.action.replace('，','，\n'),step.detail,{view:'transfer',tone:step.kind==='need'?'need':''});
  }else if(step.kind==='travel')travel(step);
  else if(step.kind==='battle'){health=null;battle('准备投掷','throw')}
  else if(step.kind==='result'){
    health=null;
    board(step.action,step.detail,{view:'result',tone:step.won?'win':'lose'});
    image('emblem',badge?'badge'+badge:'stash');
    const title=step.name==='本局'?(step.won?'本局获胜':'本局落败'):(step.won?'赢了':step.lost?'输给':'打完')+step.name;
    note(time,title,step.seconds,step.won?'win':'lose');
  }else board(step.action,step.detail,{tone:step.kind==='need'?'need':'',view:step.recommend?'recommend':''});
  if(tag==='重试'&&/重连/.test(step.action))note(time,'掉线，正在重连','','warn');
  if(tag==='领奖')note(time,text.includes('秘藏')?'领到秘藏奖励':'领到命运点数','','win');
}
function receive(json){
  const event=JSON.parse(json);
  if(event.reset){
    start=event.started;goal=event.goal;mode='running';
    waiting='';suggestion=null;resumable=false;autoWalk=true;
    events=[];problem='';wins=defeats=badge=0;canGuide=false;
    document.body.dataset.mode=mode;put('status',modes[mode]);
    renderRecord();opponent('');progress();redraw();clock();
    board('正在打开云鸣潮');
  }
  if(event.pinned!==undefined)node('pin').setAttribute('aria-pressed',String(event.pinned));
  if(event.autoWalk!==undefined)autoWalk=event.autoWalk;
  for(const row of event.logs||[])record(row);
  if(event.resumable!==undefined)resumable=event.resumable;
  if(!resumable){
    put('guideLabel',autoWalk?'我来跑':'让助手跑');
    node('guide').setAttribute('aria-pressed',String(!autoWalk));
  }
  if(!event.mode)return;
  clock();
  mode=event.mode;
  document.body.dataset.mode=mode;
  put('status',mode==='running'&&waiting?waiting:modes[mode]);
  document.body.toggleAttribute('data-waiting',mode==='running'&&Boolean(waiting));
  node('stopKey').hidden=mode!=='running';
  put('footerHint',mode==='running'?'停下':event.retained?'不玩了记得关云游戏':'');
  if(mode!=='running')canGuide=false;
  if(mode==='stopping')board('正在停下','马上就好');
  if(mode==='stopped')board('停下了','下次接着打');
  if(mode==='failed'){
    board(...advise(problem,'主窗口的「继续」'),{tone:'bad'});
  }
  if(mode==='complete'){
    opponent('');progress(goalSize(goal));
    const world=event.retained==='world',page=event.retained==='page';
    board({fast:'奖励都领完了',all:'全部打完了',caps:'瓶盖收完了'}[goal],
      world?'已经回到大世界':page?'停在领奖页，没回大世界':'',{view:'result',tone:'win'});
    image('emblem',goal==='caps'?'cap':'stash');
  }
}
setInterval(clock,1000);
function request(name){host?.action(name)}
node('drag').onpointerdown=e=>{if(e.button===0&&!e.target.closest('button'))request('move')};
node('resize').onpointerdown=e=>{if(e.button===0)request('resize')};
for(const id of ['pin','hide'])node(id).onclick=()=>request(id);
node('guide').onclick=()=>request(resumable?'resume':'swap');
if(window.qt){
  const api=document.createElement('script');api.src='qrc:///qtwebchannel/qwebchannel.js';
  api.onload=()=>new QWebChannel(qt.webChannelTransport,c=>{
    host=c.objects.panel;
    host.message.connect(receive);
    request('ready');
  });
  document.head.append(api);
}
