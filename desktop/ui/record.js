'use strict';
// 两个窗口共用：战绩、总进度，以及把任务日志翻成一句玩家看得懂的话。
const goals={fast:'快速拿满奖励',clear:'全图首胜',all:'全部任务',table:'只打牌'};
function renderRecord(wins=0,defeats=0){
  const total=wins+defeats;
  document.getElementById('total').textContent='本次 '+total+'\u00a0场';
  document.getElementById('progressLabel').textContent=goal==='fast'?'已击败':'已通关';
  document.getElementById('wins').textContent=wins;
  document.getElementById('defeats').textContent=defeats;
  document.getElementById('rate').textContent=total?Math.round(1000*wins/total)/10+'%':'—';
}
function elapsed(since){
  const t=Math.max(0,Math.floor((Date.now()-since)/1000)),two=n=>String(n).padStart(2,'0');
  return (t>=3600?Math.floor(t/3600)+':':'')+two(Math.floor(t/60)%60)+':'+two(t%60);
}
const goalSize=goal=>goal==='fast'?43:64;
const goalUnit=goal=>goal==='fast'?'位对手':'个难度';
function readProgress({tag,text},goal){
  if(goal==='table')return null;
  const m=/^(首胜进度|地图识别)$/.test(tag)&&text.match(/(\d+)\s*\/\s*43.*?(\d+)\s*\/\s*64/);
  return m?Number(m[goal==='fast'?1:2]):null;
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
  [/下载未完成|安装不完整|组件(大小|校验)|文件校验失败|PyPI/,'浏览器没下载好','检查网络和磁盘空间，再点「继续」。'],
  [/专用云游戏窗口仍在运行/,'云游戏窗口还开着','请先关闭上次的云游戏窗口，再点「继续」。'],
  [/重复启动|已在运行/,'好像已经开了一个','关掉其他助手和它打开的浏览器，再点「继续」。'],
  [/任务记录/,'存不了打到哪了','检查磁盘空间，再点「继续」。'],
  [/缺少|损坏|不完整|组件|版本|依赖|目录|内置|检查未通过|解码检查|异常结束|PowerShell|热键/,'程序文件有缺损','关掉助手再重新打开，会自动修好。'],
  [/活动入口|大世界|F1|活动列表|活动地图|活动页/,'没找到方块对决','先做完任务「方块对决·命运博弈」，站到大世界里，再点「继续」。'],
  [/连接|云端(连接|视频)|画布|云游戏画面|画面已消失|画面状态|视频/,'连不上云鸣潮','检查网络，再点「继续」。'],
  [/奖励|进度|秘藏|徽记|目标|领取|解锁|对局结果|任务页|完成状态/,'有些进度没核对上','打过的都算数，点「继续」会重新核对。'],
];
function advise(reason,button='「继续」'){
  const [,title,todo]=troubles.find(([words])=>words.test(reason))||[,'任务中断了','点「继续」接着打。还是不行，就到「遇到问题」里重新检查。'];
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
// kind：travel 赶路，battle 对局，result 结算，need 要本人动手，work 其他。who 是对手名字。
// 返回 null 表示玩家看到的画面不用变。
function explain({tag,text}){
  const [name,level]=text.split(' · ');
  const work=(action,detail='',more)=>({kind:'work',action,detail,...more});
  switch(tag){
    case '首胜进度':
    case '地图识别': return work('正在核对进度','打过的会自动跳过',{early:true});
    case '对手': return {kind:'travel',action:'正在出发',who:name,level};
    case '追踪':{
      const meters=text.match(/(\d+) 米/)?.[1];
      return {kind:'travel',who:name,meters,action:meters<=8?'快到了':!meters?'':text.includes('隧铠')?'正在飞行':'正在步行'};
    }
    case '带路':
      if(name==='手动')return {kind:'need',who:level,action:'请走到对手旁边',detail:'看到挑战提示就松手，会自动接着打'};
      if(name==='等待离桌')return {kind:'need',who:level,action:'请先离开牌桌',detail:'走到空地后会自动继续'};
      if(name==='自动')return {kind:'travel',who:level,action:'正在重新找路'};
      if(name==='建议接管')return {kind:'travel',who:level,action:'一直没走到',urge:true};
      return null;
    case '开局': return work('正在准备对局','',level?{who:name,level}:{});
    case '配装': return work('正在换配装');
    case '对话': return work('正在对话','会自动跳过');
    case '当前决策':
    case '战况': return {kind:'battle'};
    case '复盘':{
      const m=text.match(/^(.+?) · (\d+) 轮 .*?对局 (\d+) 秒 · (.+)$/);
      return m&&{kind:'result',won:m[4]==='胜',lost:m[4]==='负',name:m[1],
        action:m[4]==='胜'?'胜利':m[4]==='负'?'落败':'打完了',seconds:m[3]+'\u00a0秒',
        detail:m[4]==='胜'||goal==='table'?m[2]+' 轮，用时 '+m[3]+' 秒':m[4]==='负'?'会自动再打':'正在核对输赢'};
    }
    case '领奖': return work(text.includes('秘藏')?'已领取秘藏奖励':'已领取任务点数','正在核对领取结果',{who:''});
    case '重试':
      return /断|重连|连接|重启|校准/.test(text)?work('正在重连','进度不会丢，连上后接着打'):/组合无效/.test(text)?null:work('正在重试','不用管，会自己恢复');
    case '阶段':
      if(/^已暂停|退出/.test(text))return null;
      if(name==='只打牌')return level==='请接手本局'
        ?{kind:'need',action:'请接手本局',detail:'下一局会重新识别',who:''}
        :work('等待你开局','请自行跑图、配装并开始挑战',{who:''});
      if(goal==='table'&&/登录或验证/.test(text))return {kind:'need',action:'请登录云鸣潮',detail:'登录后请自行开局'};
      if(/登录或验证/.test(text))return {kind:'need',action:'请登录云鸣潮',detail:'在弹出的浏览器里登录，之后全自动'};
      if(/下载|安装/.test(text))return work('正在下载浏览器','只有第一次需要');
      if(/已核实完成/.test(text))return work('奖励已领取','准备返回大世界',{who:''});
      if(name==='核对秘藏奖励')return work('核对秘藏奖励',level||'',{who:''});
      if(/复核秘藏|任务进度/.test(text))return work('核对秘藏进度','检查已完成的挑战和奖励',{who:''});
      if(name==='已返回大世界')return work('已回到大世界','云游戏窗口已保留',{who:''});
      if(/返回大世界/.test(text))return work('正在返回大世界','奖励已领取',{who:''});
      if(text.startsWith('对局中'))return {kind:'battle',who:level==='本局'?'':level,fresh:true};
      if(/月相/.test(text))return work('正在领登录奖励');
      if(/领奖|领取|秘藏|任务进度/.test(text))return work('正在领奖励','',{who:''});
      if(/遇敌|识别队伍|敌情|锁敌|自动战斗/.test(text))return work('正在清理敌人','打完继续赶路');
      if(/自动对话|就近寻找兰德里|救援|任务占用|解救|劫持/.test(text))return work('正在做前置任务','做完才能挑战这位对手');
      if(/核对挑战|原地续打|原地接续/.test(text))return work('正在准备对局');
      if(/云端画面/.test(text))return work('正在进入云鸣潮');
      if(/^寻找/.test(text))return {kind:'travel',action:'正在出发',who:text.slice(2)};
      if(/^核对(游戏画面|各页)/.test(text))return work('正在核对进度','打过的会自动跳过');
      for(const [words,action] of moves)if(words.test(text))return {kind:'travel',action};
  }
  return null;
}
