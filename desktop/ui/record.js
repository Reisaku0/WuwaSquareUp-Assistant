'use strict';
// 两个窗口共用：战绩、总进度，以及把任务日志翻成一句玩家看得懂的话。
const goals={fast:'快速拿满奖励',clear:'全图首胜',all:'全部任务'};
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
  [/专用 Chrome 下载未完成/,'浏览器没下载好','检查网络后点「继续」。仍失败可用网盘里的浏览器修复包。'],
  [/文件校验失败/,'浏览器校验未通过','文件未启用，请点「继续」重新下载。'],
  [/安装不完整/,'浏览器没装好','检查磁盘空间和目录写入权限，再点「继续」。'],
  [/下载未完成|组件(大小|校验)|PyPI/,'浏览器没下载好','检查网络和磁盘空间，再点「继续」。'],
  [/专用云游戏窗口仍在运行/,'云游戏窗口还开着','请先关闭上次的云游戏窗口，再点「继续」。'],
  [/重复启动|已在运行/,'好像已经开了一个','关掉其他助手和它打开的浏览器，再点「继续」。'],
  [/任务记录/,'存不了打到哪了','检查磁盘空间，再点「继续」。'],
  [/缺少|损坏|不完整|组件|版本|依赖|目录|内置|检查未通过|解码检查|异常结束|PowerShell|热键/,'程序文件有缺损','关掉助手再重新打开，会自动修好。'],
  [/活动入口|大世界|F1|活动列表|活动地图|活动页/,'没找到方块对决','先做完任务「方块对决·命运博弈」，站到大世界里，再点「继续」。'],
  [/连接|云端(连接|视频)|画布|云游戏画面|画面已消失|画面状态|视频/,'连不上云鸣潮','检查网络，再点「继续」。'],
  [/奖励|进度|秘藏|徽记|目标|领取|解锁|对局结果|任务页|完成状态/,'有些进度没核对上','打过的都算数，点「继续」会重新核对。'],
];
function displayIssue(reason){
  const [,kind,size,advice]=reason.split(' · ');
  if(reason.startsWith('云端视频未铺满'))return ['云游戏画面未对齐','检查窗口大小和云游戏清晰度'];
  if(!reason.startsWith('画面校准失败 · '))return null;
  const [title,tip]=({
    '浏览器视口':['浏览器缩放未恢复','最大化浏览器，再按 Ctrl+0'],
    '播放器边界':['游戏画面没铺满','最大化窗口，切换一次全屏'],
    '视频比例':['游戏画面比例不符','将云游戏分辨率调为 16:9'],
    '画面低于 720p':['云端画质低于 720p','切换到高清，等画面清晰'],
  })[kind]||['云游戏画面未对齐','请检查云游戏窗口'];
  return [title,tip,size,advice];
}
function advise(reason,button='「继续」'){
  const issue=displayIssue(reason);
  if(issue)return [issue[0],issue[1]+'，再点'+button+'。'];
  const install=reason.match(/^专用 Chrome (.+?失败|安装空间不足)(?:（系统 \d+）)? · (.+)$/);
  if(install)return ['浏览器'+install[1],install[2]];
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
function recommend(who,why=''){
  if(why==='先打别人攒装备')return {kind:'need',action:why,who,level:'',recommend:true,why,
    detail:'曼弗雷德的配装还没凑齐\n推荐先打上方对手，也可以换人',
    full:'曼弗雷德的配装还没凑齐。推荐先打'+who+'，也可以换人。获得新装备后会重新判断。'};
  return {kind:'need',action:'推荐下一位',who,level:'',recommend:true,why,
    detail:(why?why+'\n':'')+'也可以先打其他对手\n走到桌旁，助手会自动接手',
    full:'推荐先打'+who+(why?'，'+why:'')+'。也可以先打其他对手，走到桌旁就会自动接手。'};
}
function paused(reason,local=false){
  const issue=displayIssue(reason);
  if(issue){
    const [action,detail,size,advice]=issue;
    const full=[size,advice||detail,'处理后按 F9 '+(local?'原地继续':'重新核对')].filter(Boolean).join('\n');
    return {kind:'need',action,detail,full,recheck:true,local,reason,who:''};
  }
  const item=[
    [/付费时长|畅玩卡权益即将失效/,'即将使用付费时长','请先在云鸣潮处理付费提示'],
    [/^连续 3 次核对失败/,'连续 3 次核对失败','请检查游戏画面后点继续或按 F9'],
    [/游玩时间已全部耗尽/,'游玩时间已全部耗尽','请自行补充时长或按 F8 停止'],
    [/未能核实免费时长/,'请确认免费时长','请核实免费权益后按 F9 重新检查'],
    [/免费时长已用完|时长不足/,'免费时长不足','请核实剩余时长，助手不会用库币'],
    [/付费|库币/,'请确认付费提示','请自行处理，助手不会用库币'],
    [/未确认进入对局|未确认开局/,'还没进入棋局','留在挑战详情或棋局，按 F9 继续'],
    [/弹窗或结束配装编辑/,'等待返回牌桌','请先处理弹窗或结束编辑'],
    [/方案 08|方案列表末位/,'末位方案未核实','回到挑战详情，再按 F9 继续'],
    [/走到|无法抵达|寻路|未能找到|前往.*失败/,'没走到对手身边','请走到对手身边再重新核对'],
    [/连续落败|同一目标多次失败/,'连续挑战失利','请检查当前配装后再试'],
    [/配装|装备|方案|收藏品|槽位/,'配装未核实','请检查徽记、方块和收藏品'],
    [/徽记.*未核实/,'徽记任务待核对','请检查「命运挑战」后回到大世界'],
    [/任务占用/,'对手被任务占用','请完成前置任务后再试'],
    [/角色|别处登录|登录冲突/,'请核对登录角色','确认角色后再重新核对'],
    [/活动|地图|进度|奖励|对局结果|确认领/,'进度未核实','请回到大世界再核对进度'],
    [/弹窗|提示|确认框/,'游戏内有提示','请自行处理云游戏中的提示'],
  ].find(([test])=>test.test(reason));
  const [,action,detail]=item||[null,'操作已暂停',reason.length<=24?reason:'请查看主窗口中的具体原因'];
  const full=local?reason+(/F9/.test(reason)?'。':'。处理后按 F9 原地继续。'):
    reason+(/F9/.test(reason)?'。':/请/.test(reason)?'。处理后按 F9 重新核对。':'。'+detail+'，处理后按 F9 重新核对。');
  const person=local?undefined:reason.match(/^(?:未能走到|配装未核实|连续落败 3 次) · ([^，、 ]+)/)?.[1];
  return {kind:'need',action,detail,full,recheck:true,local,reason,who:person};
}
// kind：travel 赶路，battle 对局，result 结算，need 要本人动手，work 其他。who 是对手名字。
// 返回 null 表示玩家看到的画面不用变。
function explain({tag,text}){
  const [name,level,reason]=text.split(' · ');
  const work=(action,detail='',more)=>({kind:'work',action,detail,...more});
  switch(tag){
    case '徽记进度':return work('徽记任务 '+name,level,{who:''});
    case '当前桌':return work(level,name,{who:''});
    case '建议对手':return recommend(name,level);
    case '提示':
      if(text.includes('时长可能不足'))return work('免费时长可能不足',name,{full:text});
      return null;
    case '首胜进度':
    case '地图识别': return work('正在核对进度','打过的会自动跳过',{early:true});
    case '对手': return work('核对挑战详情',level,{who:name,level});
    case '追踪':{
      const meters=text.match(/(\d+) 米/)?.[1];
      return {kind:'travel',who:name,meters,action:meters<=8?'快到了':!meters?'':text.includes('隧铠')?'正在飞行':'正在步行'};
    }
    case '带路':
      if(name==='等待选桌')return recommend(level,reason);
      if(name==='调整视角')return {kind:'need',action:'看不清对手',who:level,detail:'请转动视角或按 F 进入挑战详情'};
      if(name==='挑战未响应')return {kind:'need',action:'挑战键没响应',who:level,detail:'请按 F 打开挑战，助手会自动接手'};
      if(name==='选择再战')return {kind:'need',action:'请选「再次挑战」',who:level,detail:'打开挑战详情后会自动接手'};
      if(name==='退出详情')return {kind:'need',action:'此桌无需再打',who:level,detail:'请退出详情，可自行选择下一位'};
      if(name==='离开对话')return {kind:'need',action:'此桌无需再打',who:level,detail:'请选择「离开」，再去找其他对手'};

      if(name==='建议接管')return {kind:'travel',who:level,action:'一直没走到',urge:true};
      return null;
    case '开局':
      if(name==='仍在原桌')return work('原地重试开局','对手、难度和配装已核对');
      if(name==='等待棋局')return work('正在进入棋局','等待画面切换');
      return work('正在准备对局','',/^(简单|困难|挑战赛)$/.test(level)?{who:name,level}:{});
    case '配装':
      if(name==='方案已满'||name==='列表已满')return work('正在调整配装',level,{full:text});
      return work('正在换配装');
    case '对话': return work('正在对话','会自动跳过');
    case '当前决策':
    case '战况': return {kind:'battle'};
    case '复盘':{
      const m=text.match(/^(.+?) · (\d+) 轮 .*?对局 (\d+) 秒 · (.+)$/);
      return m&&{kind:'result',won:m[4]==='胜',lost:m[4]==='负',name:m[1],
        action:m[4]==='胜'?'胜利':m[4]==='负'?'落败':'打完了',seconds:m[3]+'\u00a0秒',
        detail:m[4]==='胜'?m[2]+' 轮，用时 '+m[3]+' 秒':m[4]==='负'?'会自动再打':'正在核对输赢'};
    }
    case '领奖': return work(text.includes('秘藏')?'已领取秘藏奖励':'已领取任务点数','正在核对领取结果',{who:''});
    case '重试':
      return /断|重连|连接|重启|校准/.test(text)?work('正在重连','进度不会丢，连上后接着打'):/组合无效/.test(text)?null:work('正在重试','不用管，会自己恢复');
    case '阶段':
      if(name==='正在校准云游戏画面')return work(name,'正在调整画面，暂不发送操作',{who:'',recheck:false});
      if(name==='已松键并保留云游戏'){
        const reason=text.split(' · ').slice(3).join(' · ')||'请查看运行记录';
        return paused(reason,text.includes('F9 原地继续'));
      }
      if(name==='原地复核牌桌')return work('正在核对牌桌','沿用地图和任务进度',{recheck:false});
      if(name==='已看到挑战')return work('正在确认对手','确认后会自动配装和开局',{who:''});
      if(name==='正在重新核对当前目标')return work('正在重新核对','保留本次战绩',{who:'',recheck:false});
      if(/^已暂停|退出/.test(text))return null;
      if(name==='正在排队')return work('正在排队','排到后会自动进入游戏',{who:''});
      if(name==='正在核对云游戏时长')return work('核对剩余时长','检查畅玩卡和免费分钟数',{who:''});
      if(name==='请确认免费时长')return {kind:'need',action:name,detail:'确认有免费权益后，点「进入游戏」',full:'确认有免费权益后，点「进入游戏」。排队或进入后自动继续。',who:'',recheck:false};
      if(name==='请自行选择排队队列')return {kind:'need',action:'请选择排队队列',detail:'在云游戏窗口选择，选完自动继续',who:''};
      if(name==='正在重连云游戏')return work('正在重连云游戏','恢复后会重新核对进度');
      if(/登录或验证/.test(text))return {kind:'need',action:'请登录云鸣潮',detail:'登录后会自动核对进度'};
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
      if(/^核对(游戏画面|各页)/.test(text))return work('正在核对进度',level?'活动地图 '+level+'　已通关的会跳过':'打过的会自动跳过');
      for(const [words,action] of moves)if(words.test(text))return {kind:'travel',action};
  }
  return null;
}
