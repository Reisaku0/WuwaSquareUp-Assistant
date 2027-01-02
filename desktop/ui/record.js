'use strict';
// 两个窗口共用：战绩、总进度，以及把任务日志翻成一句玩家看得懂的话。
const goals={fast:'拿满奖励',all:'全部收集',caps:'收瓶盖'};
function renderRecord(wins=0,defeats=0){
  document.getElementById('progressLabel').textContent=({all:'已通关',caps:'已收完'})[goal]||'已击败';
  document.getElementById('wins').textContent=wins;
  document.getElementById('defeats').textContent=defeats;
}
function elapsed(since){
  const t=Math.max(0,Math.floor((Date.now()-since)/1000)),two=n=>String(n).padStart(2,'0');
  return (t>=3600?Math.floor(t/3600)+':':'')+two(Math.floor(t/60)%60)+':'+two(t%60);
}
const goalSize=goal=>({all:64,caps:36})[goal]||43;
const goalUnit=goal=>goal==='all'?'个难度':'位对手';
function readProgress({tag,text},goal){
  if(goal==='caps'){const m=tag==='瓶盖进度'&&text.match(/(\d+)\s*\/\s*36/);return m?Number(m[1]):null;}
  const m=/^(首胜进度|地图识别)$/.test(tag)&&text.match(/(\d+)\s*\/\s*43.*?(\d+)\s*\/\s*64/);
  return m?Number(m[goal==='all'?2:1]):null;
}
// 藏起和叫回游戏窗口。轮到玩家操作时不给藏；点下去到窗口真正变化之前先按住，免得连点。
function gameButton(button,running,state){
  button.hidden=!running||!['shown','hidden','moving'].includes(state);
  button.disabled=state==='moving';
  if(state!=='moving')button.textContent=state==='hidden'?'显示游戏窗口':'隐藏游戏窗口';
}
// 停下来的原因翻成两句话：出了什么事，要做什么。原话留在「运行记录」里。从上往下第一条匹配的为准。
const troubles=[
  [/登录超时|用户登录|需要用户输入|输入要求/,'还没登录','点「继续」，在弹出的浏览器里登录云鸣潮。'],
  [/画面未恢复/,'连不上云鸣潮','检查网络，再点「继续」。'],
  [/别处登录/,'云鸣潮在别处登录了','先退出另一边，再点「继续」。'],
  [/登录冲突|付费|交易|确认(框|提示|，)|额外确认|提示发生变化/,'游戏里弹出了提示','到浏览器里看一眼，处理好再点「继续」。'],
  [/^角色/,'游戏角色换了','确认现在是要打的角色，再点「继续」。'],
  [/已离开|Chrome 已关闭/,'浏览器被关掉了','点「继续」会重新打开，接着打。'],
  [/对局预算/,'这次先打到这里','已经打满 96 局，点「继续」接着打。'],
  [/专用 Chrome 下载未完成/,'浏览器没下载好','检查网络后点「继续」。仍失败可用网盘里的浏览器修复包。'],
  [/文件校验失败/,'浏览器文件不对','点「继续」重新下载。'],
  [/安装不完整/,'浏览器没装好','看看磁盘还有没有空间，再点「继续」。'],
  [/下载未完成|组件(大小|校验)|PyPI/,'浏览器没下载好','检查网络和磁盘空间，再点「继续」。'],
  [/专用云游戏窗口仍在运行/,'云游戏窗口还开着','请先关闭上次的云游戏窗口，找不到就重启电脑，再点「继续」。'],
  [/重复启动|已在运行/,'好像已经开了一个','关掉其他助手和它打开的浏览器，再点「继续」。'],
  [/任务记录/,'存不了打到哪了','检查磁盘空间，再点「继续」。'],
  [/缺少|损坏|不完整|组件|版本|依赖|目录|内置|检查未通过|解码检查|异常结束|PowerShell|热键/,'程序文件有缺损','关掉助手再重新打开，会自动修好。'],
  [/活动入口|大世界|F1|活动列表|活动地图|活动页/,'没找到方块对决','先做完任务「方块对决·命运博弈」，站到大世界里，再点「继续」。'],
  [/连接|云端(连接|视频)|画布|云游戏画面|画面已消失|画面状态|视频/,'连不上云鸣潮','检查网络，再点「继续」。'],
  [/奖励|进度|秘藏|徽记|目标|领取|解锁|对局结果|任务页|完成状态/,'没看清打到哪了','回到大世界，再点「继续」。'],
];
function displayIssue(reason){
  const [,kind,size,advice]=reason.split(' · ');
  if(reason.startsWith('云端视频未铺满'))return ['游戏画面没铺满','最大化窗口，再切一次全屏'];
  if(!reason.startsWith('画面校准失败 · '))return null;
  const [title,tip]=({
    '浏览器视口':['浏览器缩放不对','最大化浏览器，再按 Ctrl+0'],
    '播放器边界':['游戏画面没铺满','最大化窗口，再切一次全屏'],
    '视频比例':['游戏画面比例不对','把云游戏分辨率调成 16:9'],
    '画面低于 720p':['画质太低，看不清','切到高清，等画面变清楚'],
  })[kind]||['游戏画面没对齐','看一下云游戏窗口'];
  return [title,tip,size,advice];
}
const unknown='没认出游戏画面';
const lesson='先做完任务「方块对决·命运博弈」';
const stalledMap='核对进度已 3 分钟无进展';
// 收瓶盖每人最多补两次，之后再点继续也不会去打这几位。
function leftover(reason){
  const names=reason.match(/已补打 2 次，[^·]+ · ([^。]+)/)?.[1].split('、');
  return names&&['还差 '+names.length+'\u00a0位没收完',names.slice(0,2).join('、')+(names.length>2?'等':'')+'。助手已经补过两次，剩下的要你自己打。'];
}
function advise(reason,button='「继续」'){
  if(reason===lesson)return [lesson,'跟曼弗雷德学完进阶规则，再点开始'];
  if(reason.startsWith(stalledMap))return ['卡住 3 分钟了','回到大世界，再点'+button+'。'];
  const left=leftover(reason);
  if(left)return left;
  const issue=displayIssue(reason);
  if(issue)return [issue[0],issue[1]+'，再点'+button+'。'];
  if(/云鸣潮页面已离开/.test(reason))return ['云鸣潮页面已离开','回到原来的云鸣潮页面，再点'+button+'。'];
  const install=reason.match(/^专用 Chrome (.+?失败|安装空间不足)(?:（系统 \d+）)? · (.+)$/);
  if(install)return [install[1]==='安装空间不足'?'磁盘空间不够':'浏览器没装好',install[2].replace(/。?$/,'。')];
  const known=troubles.find(([words])=>words.test(reason)),{action,full}=paused(reason);
  const [title,todo]=known?known.slice(1):action!==unknown?[action,full]:['停下来了','点「继续」接着打。还是不行，就到「遇到问题」里检查一下。'];
  return [title,todo.replace('「继续」',button)];
}
// 寻路提示很细，玩家只需要知道人在干什么。从上往下第一条匹配的为准。
const moves=[
  [/已找到|靠近桌旁|交互|已到达附近|名牌|挑战键|找桌位/,'快到了'],
  [/重新定位|重新传送|重新识别|重试前往/,'正在重新找路'],
  [/绕|脱墙|反坡|障碍|被挡|退后|柱间/,'正在绕路'],
  [/岩壁|攀/,'正在攀爬'],
  [/降落|下降|落地/,'正在降落'],
  [/升空|起飞|飞越|越过|上空|升到/,'正在飞行'],
  [/街口|步行|台阶|楼梯|出门|出街|坡/,'正在步行'],
  [/寻找|传送/,'正在出发'],
];
function recommend(who,why=''){
  const gear=why==='先打别人攒装备';
  return {kind:'need',action:'你来跑',who,recommend:true,why,
    detail:(gear?'装备还不够打曼弗雷德':'走到谁旁边，就跟谁打')+'\n不用按顺序来',
    full:(gear?'装备还不够打曼弗雷德，先打'+who+'。':'建议先打'+who+'，也可以走到谁旁边就打谁。')};
}
function paused(reason,local=false){
  if(reason.startsWith(stalledMap)||leftover(reason)){
    const [action,full]=advise(reason);
    return {kind:'need',action,detail:full.replace(/。$/,'').replace('。','\n'),full,recheck:true,local,reason,who:''};
  }
  const issue=displayIssue(reason);
  if(issue)return {kind:'need',action:issue[0],detail:issue[1],full:issue[1]+'，再点「继续」。',recheck:true,local,reason,who:''};
  const badge=reason.match(/^配装没换好 · .*?带「(.+?)」/)?.[1];
  const item=[
    [/云鸣潮页面已离开/,'云鸣潮页面已离开','回到原来的云鸣潮页面，再点继续'],
    [/^配装没换好/,'配装没换好','选好带'+badge+'的那套，再点继续'],
    [/瓶盖不够下注/,'瓶盖不够下注','先去拿几个再来'],
    [/瓶盖.*(未|不清|看不清|变化)|滑块|押注/,'没看清旧瓶盖','看看双方还有多少，再点继续'],
    [/结算按钮/,'结算页还没关','点一下游戏里的确定，再点继续'],
    [/付费时长|畅玩卡权益即将失效/,'接下来要扣付费时长','先处理云鸣潮里的提示，再点继续'],
    [/^连续 3 次核对失败/,'试了 3 次都没认出来','看看游戏是不是卡住了，再点继续'],
    [/游玩时间已全部耗尽/,'游玩时间用完了','补了时长再点继续'],
    [/未能核实免费时长/,'没读到免费时长','看看还有没有时长，再点继续'],
    [/免费时长已用完|时长不足/,'免费时长不够了','助手不会替你花库币'],
    [/付费|库币/,'游戏在问要不要付费','你来决定，助手不会点'],
    [/未确认进入对局|未确认开局/,'还没开局','留在挑战详情或棋局里，点继续'],
    [/弹窗或结束配装编辑/,'还有弹窗没关','关掉弹窗或退出配装，再点继续'],
    [/方案 08|方案列表末位/,'最下面那套配装没存好','回到挑战详情，再点继续'],
    [/走到|无法抵达|寻路|未能找到|前往.*失败/,'走不到对手身边','你走过去，再点继续'],
    [/连续落败|同一目标多次失败/,'连输了好几把','看看配装对不对，再点继续'],
    [/徽记.*未核实/,'没看清徽记','回到大世界，再点继续'],
    [/配装|装备|方案|收藏品|槽位/,'配装没换好','看看徽记、方块和收藏品，再点继续'],
    [/任务占用/,'这位对手在忙别的任务','先做完那个任务，再点继续'],
    [/角色|别处登录|登录冲突/,'账号好像换了','确认是要打的号，再点继续'],
    [/对局预算/,'这次先打到这里','已经打了 96 局，再点继续'],
    [/16:9/,'游戏画面比例不对','把云游戏分辨率调成 16:9，再点继续'],
    [/连接|断开/,'连不上云鸣潮','看看网络，再点继续'],
    [/活动|地图|进度|奖励|对局结果|确认领/,'没看清打到哪了','回到大世界，再点继续'],
    [/弹窗|提示|确认框/,'游戏里弹了个提示','处理好，再点继续'],
  ].find(([test])=>test.test(reason));
  // 剩下的都是没看清、没点上。原话在「运行记录」里，这里只说怎么接着打。
  const [,action,detail]=item||[null,unknown,'回到大世界，再点继续'];
  const full=detail.replace('点继续','点「继续」')+'。';
  const person=local?undefined:reason.match(/^(?:未能走到|配装未核实|连续落败 3 次) · ([^，、 ]+)(?=、|，请)/)?.[1];
  return {kind:'need',action,detail,full,recheck:true,local,reason,who:person};
}
const tables={本桌结束:'这桌打完了',当前无需挑战:'这桌的奖励拿过了',暂缓:'这桌先放一放',配装未核实:'配装没换好'};
// kind：travel 赶路，battle 对局，result 结算，need 要本人动手，work 其他。who 是对手名字。
// 返回 null 表示玩家看到的画面不用变。
function explain({tag,text},transferring=false){
  const [name,level,reason]=text.split(' · ');
  const work=(action,detail='',more)=>({kind:'work',action,detail,...more});
  switch(tag){
    case '徽记进度':return work('徽记 '+name,level,{who:''});
    case '当前桌':return work(tables[level]||level,name,{who:''});
    case '建议对手':return recommend(name,level);
    case '提示':
      if(text.includes('时长可能不足'))return work('免费时长可能不够',name,{full:'现在的免费时长可能打不完。用完了助手会停下，不会替你付费。'});
      return null;
    case '瓶盖进度':
    case '首胜进度':
    case '地图识别': return work('正在看打到哪了','打过的会跳过',{early:true});
    case '对手': return work('准备开局',level,{who:name,level});
    case '追踪':{
      const meters=text.match(/(\d+) 米/)?.[1];
      return {kind:'travel',who:name,meters,action:meters<=8?'快到了':!meters?'':text.includes('隧铠')?'正在飞行':'正在步行'};
    }
    case '带路':{
      const sending=text.match(/^正在送你去(.+)附近$/);
      if(sending)return work(text,'落地后，最后一段由你跑',{who:sending[1],transfer:true});
      const landed=text.match(/^去找(.+)，跟着追踪标记走$/);
      if(landed)return {kind:'need',action:text,who:landed[1],transfer:true};
      if(name==='等待开局')return {kind:'need',action:'都打完了',detail:'还想打就自己开局，助手来出牌',who:''};
      if(name==='等待选桌')return recommend(level,reason);
      if(name==='调整视角')return {kind:'need',action:'看不清是谁',who:level,detail:'转一下视角，或者按 F'};
      if(name==='挑战未响应')return {kind:'need',action:'帮忙按一下 F',who:level,detail:'助手按了没反应'};
      if(name==='选择再战')return {kind:'need',action:'选「再次挑战」',who:level,detail:'选完助手接着来'};
      if(name==='退出详情')return {kind:'need',action:'这桌的奖励拿过了',who:level,detail:'还想打就点「开始挑战」，助手来出牌'};
      if(name==='离开对话')return {kind:'need',action:'这桌的奖励拿过了',who:level,detail:'选「离开」，去找下一位'};

      if(name==='建议接管')return {kind:'travel',who:level,action:'一直没走到',urge:true};
      return null;
    }
    case '开局':
      if(name==='仍在原桌')return work('再点一次开始');
      if(name==='等待棋局')return work('正在进棋局');
      return work('准备开局','',/^(简单|困难|挑战赛|对决)$/.test(level)?{who:name,level}:{});
    case '配装':
      if(name==='方案已满'||name==='列表已满')return work('正在改最下面那套配装');
      return work('正在换配装');
    case '对话': return work('正在对话');
    case '当前决策':
    case '战况': return {kind:'battle'};
    case '复盘':{
      const m=text.match(/^(.+?) · (\d+) 轮 .*?对局 (\d+) 秒 · (.+)$/);
      return m&&{kind:'result',won:m[4]==='胜',lost:m[4]==='负',name:m[1],
        action:m[4]==='胜'?'胜利':m[4]==='负'?'落败':'打完了',seconds:m[3]+'\u00a0秒',
        detail:m[4]==='胜'?m[2]+' 轮，用时 '+m[3]+' 秒':m[4]==='负'?(goal==='caps'?'先找下一位':'再来一把'):'正在看输赢'};
    }
    case '领奖': return work(text.includes('秘藏')?'领到秘藏奖励':'领到命运点数','',{who:''});
    case '重试':
      return /断|重连|连接|重启|校准/.test(text)?work('正在重连','进度都在，连上接着打'):/组合无效/.test(text)?null:work('再试一次','不用管');
    case '阶段':
      if(name==='正在校准云游戏画面')return work('正在调整画面','',{who:'',recheck:false});
      if(name==='已松键并保留云游戏'){
        const reason=text.split(' · ').slice(3).join(' · ')||'请查看运行记录';
        return paused(reason,text.includes('F9 原地继续'));
      }
      if(name==='原地复核牌桌')return work('接着来','',{recheck:false});
      if(name==='已看到挑战')return work('正在看是谁','',{who:''});
      if(name==='正在重新核对当前目标')return work('接着来','',{who:'',recheck:false});
      if(/^已暂停|退出/.test(text))return null;
      if(name==='正在排队')return work('正在排队','排到了自动进游戏',{who:''});
      if(name==='正在核对云游戏时长')return work('正在看剩余时长','',{who:''});
      if(name==='先关掉云鸣潮的弹窗')return {kind:'need',action:name,detail:'关掉后助手会接着来',who:'',recheck:false};
      if(name==='请确认免费时长')return {kind:'need',action:'没读到免费时长',detail:'还有时长就点「进入游戏」',full:'还有免费时长，就在云鸣潮里点「进入游戏」，后面助手接着来。',who:'',recheck:false};
      if(name==='请自行选择排队队列')return {kind:'need',action:'选一个排队队列',detail:'在云鸣潮里选，选完自动继续',who:''};
      if(name==='正在重连云游戏')return work('正在重连','进度都在，连上接着打');
      if(/登录或验证/.test(text))return {kind:'need',action:'登录云鸣潮',detail:'登录好就自动开始'};
      if(/下载|安装/.test(text))return work('正在下载浏览器','只有第一次需要');
      if(/已核实完成/.test(text))return work(goal==='caps'?'瓶盖收完了':'奖励领好了','',{who:''});
      if(name==='查看旧瓶盖')return work('正在看剩余瓶盖',level,{who:''});
      if(name==='核对秘藏奖励')return work('正在看秘藏奖励','',{who:''});
      if(/复核秘藏|任务进度/.test(text))return work('正在看秘藏进度','',{who:''});
      if(name==='已返回大世界')return work('回到大世界了','',{who:''});
      if(/返回大世界/.test(text))return work('正在回大世界','',{who:''});
      if(text.startsWith('对局中'))return {kind:'battle',who:level==='本局'?'':level,fresh:true};
      if(/月相/.test(text))return work('正在领登录奖励');
      if(/领奖|领取|秘藏|任务进度/.test(text))return work('正在领奖励','',{who:''});
      if(/遇敌|识别队伍|敌情|锁敌|自动战斗/.test(text))return work('正在清理敌人','打完继续赶路');
      if(/自动对话|就近寻找兰德里|救援|任务占用|解救|劫持/.test(text))return work('正在做前置任务','做完才能挑战这位对手');
      if(/核对挑战|原地续打|原地接续/.test(text))return work('准备开局');
      if(/云端画面/.test(text))return work('正在进入云鸣潮');
      // 选人和翻页属于这次传送。保留带路提示，暂停、接手和切回自动跑图仍照常显示。
      if(transferring&&/活动|对手地图|核对各页|重试前往|已核实二次传送提示/.test(text))return null;
      if(/^寻找/.test(text))return {kind:'travel',action:'正在出发',who:text.slice(2)};
      if(/^核对(游戏画面|各页)/.test(text))return work('正在看打到哪了','打过的会跳过');
      for(const [words,action] of moves)if(words.test(text))return {kind:'travel',action};
  }
  return null;
}
