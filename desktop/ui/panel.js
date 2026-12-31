'use strict';
const node=id=>document.getElementById(id);
const put=(id,value)=>{node(id).textContent=value};
const goals={fast:'快速拿满奖励',clear:'全图首胜',all:'全部任务'};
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
let host,goal,start,mode,rank,rival,difficulty,health,events=[],problem='';
let renderPending=false;
let wins=0,defeats=0,badge=0;
function clock(){
  if(!start||mode!=='running')return;
  const sec=Math.max(0,Math.floor((Date.now()-start)/1000));
  put('elapsed',[Math.floor(sec/3600),Math.floor(sec/60)%60,sec%60].map(x=>String(x).padStart(2,'0')).join(':'));
}
function redraw(){
  if(renderPending)return;
  renderPending=true;
  requestAnimationFrame(()=>{
    renderPending=false;
    const feed=node('feed');
    feed.replaceChildren();
    for(const {time,label,kind} of events){
      const entry=document.createElement('div');
      entry.className='entry '+kind;
      const at=document.createElement('time'),text=document.createElement('span');
      at.textContent=time;
      text.textContent=label;
      entry.append(at,text);
      feed.append(entry);
    }
    const bottom=feed.getBoundingClientRect().bottom;
    for(const row of [...feed.children]){
      if(row.getBoundingClientRect().bottom>bottom+.25){
        while(row.nextSibling)row.nextSibling.remove();
        row.remove();
        break;
      }
    }
  });
}
new ResizeObserver(redraw).observe(node('feed'));
document.fonts.ready.then(redraw);
function note(time,label,kind='normal'){
  if(!label||events[0]?.label===label)return;
  events.unshift({time,label,kind});
  events.length=Math.min(32,events.length);
  redraw();
}
// tone 决定整块画面：need 等本人处理，bad 中断；win 和 lose 换成游戏的结算牌。
function now(phase,action,detail='',tone=''){
  const current=node('current');
  delete current.dataset.view;
  for(const id of ['numbers','hand','range','sign','gauge','emblem'])node(id).hidden=true;
  put('context','');
  if(action.length>12){
    if(/专用 Chrome|专用浏览器/.test(action)){
      const login=action.includes('登录');
      if(login){phase='需要你操作';tone='need'}
      detail=login?'在专用 Chrome 里完成后自动继续':'使用独立的浏览器环境';
      action=login?'请登录云鸣潮':'连接云游戏';
    }else if(/退出状态/.test(action)){
      action='退出状态待核对';detail='专用浏览器已关闭';
    }else if(/徽记|配装|方案/.test(action)){
      detail='复核徽记、方块与收藏品';action='校验配装';
    }else{
      detail=action.length<=17?action:'完整信息见运行日志';
      action='核对任务状态';
    }
  }
  if(detail.length>(tone==='bad'?44:20))detail='完整信息见运行日志';
  current.dataset.tone=tone;
  if(tone==='win'||tone==='lose'){
    current.dataset.view='result';
    show('emblem','stash');
  }
  put('phase',phase);
  put('action',action);
  put('detail',detail.replace(/(\d+) (枚|点|秒|米|分|轮)/g,'$1\u00a0$2'));
}
function show(id,image){
  node(id).src='game/'+image+'.webp';
  node(id).hidden=false;
}
function gauge(part,label){
  const bar=node('gauge');
  bar.hidden=false;
  bar.toggleAttribute('data-full',part>=1);
  bar.setAttribute('aria-label',label);
  bar.firstElementChild.style.width=Math.max(0,Math.min(1,part))*100+'%';
}
function opponent(name,level='',kind=name?'rival':'idle'){
  if(name!==rival){health=null;distanceSeen=null;farthest=0;policy='';difficulty=''}
  rival=name;
  if(level)difficulty=level;
  put('name',name||'正在核对进度');
  put('rank',rank||'');
  put('meta',difficulty||'');
  const face=portraits[name];
  node('portrait').hidden=!face;
  if(face)node('portrait').src='game/rival/'+face+'.webp';
  node('plate').dataset.kind=kind;
  node('plate').toggleAttribute('data-long',(name||'').length>8);
}
function progress(n){
  const total=goal==='fast'?43:64;
  put('progressLabel',goal==='fast'?'已击败对手':'已通关难度');
  put('progress',(n??'—')+' / '+total);
  node('bar').style.width=n?`calc(${n/total*100}% - 2px)`:0;
  node('bar').parentElement.style.setProperty('--total',total);
}
function die(pip){
  const img=new Image();
  img.src='art/die'+pip+'.webp';
  img.alt='';
  return img;
}
function group(pips,label){
  const span=document.createElement('span');
  span.className='diceGroup';
  span.setAttribute('role','img');
  span.setAttribute('aria-label',label);
  span.append(...pips.map(die));
  return span;
}
// 画出本次选中的骰子，同一组合挨在一起。返回枚数，满 6 枚就是全消。
function drawHand(combo){
  const hand=node('hand'),groups=[];
  let count=0;
  hand.hidden=false;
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
function tactics(rethrow,score,hit,enemy,picked){
  const gap=enemy-score-hit;
  if(rethrow){
    if(picked===6&&enemy&&gap>0)return '全消重投 6 枚，还差 '+gap+' 点';
    if(picked===6)return '全消触发连击，重投全部 6 枚';
    if(enemy&&gap>0)return '还差 '+gap+' 点，保留得分组合追分';
    return '保留得分组合，继续争取连击';
  }
  if(enemy&&gap<=0)return hit?'含 '+hit+' 点直伤，预计击破本阶段':'已达击破线，锁定本轮伤害';
  if(hit)return '另有 '+hit+' 点直伤，及时结算';
  return '锁定本轮得分，降低空掷风险';
}
function battle(action,style,why,score){
  now('正在对局',action,why);
  node('current').dataset.view='battle';
  put('context',style);
  node('numbers').hidden=false;
  put('player',health?.player??'—');
  put('enemy',health?.enemy??'—');
  put('score',score??'—');
  node('hand').hidden=false;
  const slots=new Image();
  slots.src='game/slots.webp';slots.alt='等待选取方块';
  node('hand').replaceChildren(slots);
  gauge(0,'等待选取方块');
  if(action.includes('投掷'))show('sign','throw');
}
function decision(time,text){
  if(text.includes('初始投掷')){
    battle('本轮投掷',policy,'识别点数，评估可用组合');
    note(time,'开始新一轮投掷','play');
    return;
  }
  const pick=text.match(/^(.+?) · (.+?) · (重投|结算)，预计结算 (\d+)(?:，直伤 (\d+))?/);
  if(!pick){
    const settle=text.includes('结算')&&!text.includes('重投');
    battle(settle?'准备结算':'评估组合','本地推演',settle?'核对本轮得分':'比较重投与结算收益');
    return;
  }
  const [,style,combo,move,score,hit]=pick,reroll=move==='重投';
  policy=style;
  battle(reroll?'继续重投':'本轮结算',style,'',score);
  const selected=drawHand(combo),direct=Number(hit)||0,total=Number(score)+direct;
  if(direct){
    const extra=document.createElement('small');
    extra.textContent='+'+direct;node('score').append(extra);
  }
  show('sign',reroll?'reroll':'settle');
  if(health?.enemy)gauge(total/health.enemy,'预计伤害 '+total+'，对手生命 '+health.enemy);
  put('detail',tactics(reroll,+score,direct,health?.enemy,selected).replace(/(\d+) (枚|点)/g,'$1\u00a0$2'));
  const detail=score+' 分'+(+hit?' · 直伤 '+hit:'');
  note(time,move+' · '+detail,'move');
}
let distanceSeen,farthest=0,policy='';
function travel(action,why,meters){
  if(meters!==undefined){
    distanceSeen={meters,at:Date.now()};
    farthest=Math.max(farthest,Number(meters));
  }
  now('正在寻路',action,why);
  node('current').dataset.view='travel';
  if(distanceSeen&&Date.now()-distanceSeen.at<11000){
    put('meters',distanceSeen.meters);
    put('reach',meters===undefined?'上次距离':'距目标');
    node('range').hidden=false;
    gauge(farthest?1-distanceSeen.meters/farthest:0,'距目标 '+distanceSeen.meters+' 米');
  }
}
function navigation(text){
  if(/重新定位|重新传送/.test(text)){
    distanceSeen=null;
    travel('重新定位','回到传送点，切换接近路线');
  }else if(/酒吧侧门|已到街口|柜台左侧|下坡口/.test(text)){
    if(text.includes('酒吧侧门'))travel('走出侧门','沿花坛绕到街口，避开外墙');
    else if(text.includes('柜台左侧'))travel('左侧出街','横移让开柜台，接回步行路线');
    else if(text.includes('下坡口'))travel('沿坡下行','从树旁绕到下层牌桌');
    else travel('沿街步行','已到街口，重新对准追踪标记');
  }else if(/红棚|进门|室外信标|出门|吧台|街口/.test(text)){
    if(/室外信标/.test(text))travel('切换信标','避开室内顶棚，从室外起飞');
    else if(/红棚|进门/.test(text))travel('提前降落','避开屋顶，从正门步行进入');
    else if(/圆形吧台/.test(text))travel('绕过吧台','从右侧通道靠近牌桌');
    else travel('离开室内','从街口继续追踪');
  }else if(/脱墙|反坡|攀爬未/.test(text)){
    travel('脱墙绕行','停止攀爬，沿侧面寻找通路');
  }else if(/绕过障碍|绕行|绕障|横移/.test(text)){
    travel('绕开障碍',text.includes('左')?'向左绕行，重新对准目标':text.includes('右')?'向右绕行，重新对准目标':'调整路线，核对实际位移');
  }else if(/沿岩壁/.test(text)){
    travel('攀爬岩壁','根据目标高度调整攀爬方向');
  }else if(/降落|下降|落地/.test(text)){
    travel('准备着陆','收起隧铠，步行接近目标');
  }else if(/升空|起飞|飞越/.test(text)){
    travel('隧铠升空','先抬升高度，再对准目标');
  }else if(/找到|靠近桌旁|交互/.test(text)){
    travel('抵达牌桌','核对对手身份与挑战入口');
  }else if(/校正方向/.test(text)){
    travel('校正方向','根据追踪标记调整视角');
  }else if(/寻找|传送|就近/.test(text)){
    distanceSeen=null;
    travel('确认落点','识别追踪标记与接近方向');
  }else return false;
  return true;
}
function record({time,tag,text}){
  const [name,level]=text.split(' · ');
  if(tag==='对手'||tag==='配装')badge=badges[[...text.matchAll(/(..)徽记/g)].at(-1)?.[1]]||badge;
  switch(tag){
    case '带路':
      if(name==='等待离桌'){
        now('手动带路','请离开当前牌桌','回到空地后恢复自动寻路','need');
        break;
      }
      node('guide').hidden=name==='结束'||name==='自动';
      node('guide').setAttribute('aria-pressed',String(name==='手动'));
      node('guide').toggleAttribute('data-urge',name==='建议接管');
      put('guideLabel',name==='手动'?'交还寻路':'手动带路');
      if(name==='手动'){
        opponent(level);
        distanceSeen=null;
        now('手动带路','请靠近'+level,'看到挑战提示后松开，自动继续','need');
        note(time,'已松开按键，等待到桌','move');
      }else if(name==='自动'){
        now('恢复自动','核对'+level+'的位置','继续当前挑战');
        note(time,'已交还寻路 · '+level,'move');
      }else if(name==='建议接管'){
        note(time,'重试中，F9 可手动带路','warn');
      }
      break;
    case '首胜进度':
    case '地图识别':{
      const m=text.match(/(命运等级 \d+).*?(\d+)\s*\/\s*43.*?(\d+)\s*\/\s*64/);
      if(m){
        rank=m[1];opponent(rival);
        progress(Number(m[goal==='fast'?2:3]));
        if(tag==='地图识别')note(time,rank+' · 已击败 '+m[2]+' 位对手');
      }else if(!rank)now('核对进度','识别地图与挑战记录',text);
      break;
    }
    case '对手':
      opponent(name,level);
      now('准备挑战','前往'+name,difficulty);
      note(time,'选定'+name+' · '+difficulty,'play');
      break;
    case '追踪':{
      const dist=text.match(/(\d+) 米/);
      const air=text.includes('隧铠');
      opponent(name);
      if(!dist)navigation('校正方向');
      else if(air)travel('隧铠飞行',+dist[1]>40?'沿追踪方向飞行，持续校正航向':'接近目标，判断落点高度',dist[1]);
      else if(+dist[1]<=8)travel('靠近牌桌','缩短步幅，识别对话入口',dist[1]);
      else travel('步行接近','跟随标记，核对移动距离',dist[1]);
      break;
    }
    case '打法':
      policy=name;break;
    case '对话':
      now('正在对话','跳过对话，进入挑战',rival);
      break;
    case '配装':
      if(/已核对方案/.test(text))now('准备挑战',name,level||'检查装备方案');
      else if(level)now('核对配装',level,name);
      else if(text.includes('沿用'))now('核对配装','沿用现有方案',text.match(/..徽记/)?.[0]||'装备已核实');
      else now('准备挑战',text,difficulty);
      if(/已核对|沿用|已保存/.test(text))note(time,text,'gear');
      break;
    case '开局':
      if(tag==='开局'&&level)opponent(name,level);
      now('准备挑战',level?'开始挑战':text,difficulty);
      break;
    case '战况':{
      const hp=text.match(/^我方 (\d+) · 对手 (\d+)$/);
      health=hp?{player:+hp[1],enemy:+hp[2]}:null;
      break;
    }
    case '当前决策':
      decision(time,text);
      break;
    case '复盘':{
      const result=text.match(/^(.+?) · (\d+) 轮 .*?对局 (\d+) 秒 · (.+)$/);
      health='';
      if(!result){note(time,text);break}
      const [,who,turns,seconds,outcome]=result;
      const win=outcome==='胜';
      const title=win?'击败'+who:outcome==='负'?'不敌'+who:who+' · '+outcome;
      const duration=turns+' 轮用时 '+seconds+' 秒';
      now(win||outcome==='负'?title:'与'+who+'的对局',win?'胜利':outcome==='负'?'落败':outcome,duration,win?'win':'lose');
      if(badge)show('emblem','badge'+badge);
      note(time,title+' · '+duration,win?'win':'warn');
      break;
    }
    case '胜场':
    case '负场':
      if(/^\d+$/.test(text)){
        if(tag==='胜场')wins=Number(text);
        else defeats=Number(text);
        renderRecord(wins,defeats);
      }
      break;
    case '秘藏':
      note(time,'秘藏'+text,'gear');
      break;
    case '阶段':{
      if(text.includes('已核实完成和领取')){
        progress(goal==='fast'?43:64);
        now('已核实奖励','已完成领取','正在退出云游戏','win');
        note(time,'奖励已领取并核实','win');
      }else if(text.includes('已退出云游戏')){
        now('收尾','已退出云游戏');
        note(time,'已退出云游戏');
      }else if(text.startsWith('对局中')){
        opponent(level);health=null;
        battle('等待首轮投掷',policy,'核对双方生命与场地效果');
        note(time,'开始挑战'+level,'play');
      }else if(/领奖|领取|秘藏|任务进度/.test(text)){
        opponent('核对奖励','','done');
        now('活动进度',text);
      }else if(/遇敌|识别队伍|复核附近敌情|补充锁敌|自动战斗/.test(text)){
        const team=text.includes('识别队伍');
        const fallback=text.includes('补充锁敌');
        now('清理附近敌人',team?'按角色轮换出招':fallback?'重新锁定敌人':name==='复核附近敌情'?'确认战斗结束':'自动战斗',
            team?'已识别 '+level.split('、').length+' 名队员':'清场后原地继续寻路');
        note(time,text,'play');
      }else if(/任务占用|加油站|解救|劫持/.test(text)){
        now('处理前置任务',level||'核对任务状态','确认占用解除后就近挑战');
        note(time,text,'play');
      }else if(text.includes('原地转动视角')){
        travel('寻找对手','转动视角，核对金色名牌');
      }else if(text.startsWith('寻找')){
        opponent(text.slice(2));
        navigation(text);
        note(time,'前往'+rival,'move');
      }else if(text.startsWith('与')&&text.endsWith('交互')){
        navigation(text);
        note(time,'已到达'+rival,'move');
      }else if(navigation(text)){
        if(!text.includes('绕过障碍'))note(time,text,'move');
      }else{
        now(rival?'推进路线':'准备任务',name,level||'');
      }
      break;
    }
    case '重试':
      now('自动恢复',text.includes('断')?'正在重连':'重新核对进度',level||'保留当前路线与已完成进度');
      note(time,text,'warn');
      break;
    case '领奖':
    case '提示':
    case '暂停':
    case '异常':
      if(tag==='暂停'||tag==='异常')problem=text;
      if(tag==='提示'&&text.includes('已核对勾选状态')){
        note(time,'已勾选「'+(level||'不再提醒')+'」','normal');
      }else{
        now(tag,name,level||'');
        note(time,text,tag==='领奖'?'win':'warn');
      }
      break;
  }
}
function receive(json){
  const event=JSON.parse(json);
  if(event.reset){
    node('guide').hidden=true;
    start=event.started;goal=event.goal;mode='running';
    events=[];rank=health=rival=difficulty=problem='';badge=0;
    put('route',goals[goal]);wins=defeats=0;renderRecord();
    opponent('');progress();redraw();
    now('准备任务','启动专用浏览器','进入游戏后自动核对进度');
  }
  if(event.pinned!==undefined)node('pin').setAttribute('aria-pressed',String(event.pinned));
  for(const row of event.logs||[])record(row);
  if(event.mode){
    clock();
    mode=event.mode;
    if(mode!=='running')node('guide').hidden=true;
    document.body.dataset.mode=mode;
    put('status',modes[mode]);
    if(mode==='complete'){
      opponent('路线已完成','','done');
      now('任务和奖励已核实','全部完成',problem,'win');
    }
    if(mode==='stopped')now('已停止','任务已停止','下次启动会重新核对游戏进度');
    if(mode==='stopping')now('正在停止','等待当前操作结束','松开按键后关闭专用窗口');
    if(mode==='failed')now('需要你处理','任务已暂停',problem.replace(/^已暂停 · /,'')||'请在主窗口查看详细日志','bad');
  }
}
setInterval(clock,1000);
function request(name){host?.action(name)}
node('drag').onpointerdown=e=>{if(e.button===0&&!e.target.closest('button'))request('move')};
node('resize').onpointerdown=e=>{if(e.button===0)request('resize')};
for(const id of ['pin','hide','guide'])node(id).onclick=()=>request(id);
if(window.qt){
  const api=document.createElement('script');api.src='qrc:///qtwebchannel/qwebchannel.js';
  api.onload=()=>new QWebChannel(qt.webChannelTransport,c=>{
    host=c.objects.panel;
    host.message.connect(receive);
    request('ready');
  });
  document.head.append(api);
}
