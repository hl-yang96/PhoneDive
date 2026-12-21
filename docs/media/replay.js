document.body.classList.add('replay')
onkeydown=onkeyup=onblur=null
// Offline replay of pd2. Every action is timestamped. Only selected public frames are included.
document.title='PhoneDive Studio · 影院任务回放'
const labels={T:'点击',N:'下一页',A:'切换到高德地图',W:'等待',B:'返回',I:'输入搜索词',
  strategy_ready:'规划已就绪',cancel:'画面变化，撤销上一步计划',
  animation_deferred:'等待动画结束',review_start:'核对原图与任务要求',end:'任务结束'}
const summary='**推荐 19:30 场 · UME 安贞**\n猫眼普通票 59.9 元起，双人 119.8 元起。另一候选是和美万国城 19:50 场，双人 96 元。选择前者，两边通勤接近，散场也早 20 分钟。\n\n**18:00 出发**\n甲地铁约 42 分钟，乙约 51 分钟。各预留 10 分钟，预计 18:52 和 19:01 到，分别还剩 38 和 29 分钟。打车估时 35 和 38 分钟，另留 20 分钟缓冲。\n\n**未核实**\n乙的地铁换乘站、排片年份与结算价。路线按查询当时估算。没有订票。\n\n本页为原答复节选整理。人工评分 95 / 100，单次费用估算 $0.267。'
const duration=recording.events.at(-1)[0]
const moments=Object.keys(recording.frames).map(Number)
let position=0, playing=false, last=0, previousFrame=-1, previousEvent=-1
lock(true)
for(const id of ['stop','sample','wake','help','provider','auto','go']) $(id).hidden=true
$('task').value='两个人都在 18:00 下班，从不同地点出发。查猫眼两家影院的场次和价格，用高德对比两人的路线，选一场都赶得上的电影。'
document.querySelector('h1').textContent='下班后，哪一场电影赶得上？'
const controls=document.querySelector('.options')
controls.replaceChildren()
const make=(tag,id,title)=>{
  const el=document.createElement(tag)
  el.id=id
  el.textContent=title
  controls.append(el)
  return el
}
const play=make('button','play','播放')
play.style='background:var(--mint);color:#06241e;min-width:76px;font-weight:600'
const range=make('input','position','')
range.type='range'
range.min=0
range.max=duration
range.step='any'
range.style='flex:1;min-width:85px;cursor:pointer'
range.setAttribute('aria-label','回放进度')
const speed=make('select','speed','')
speed.setAttribute('aria-label','回放速度')
for(const n of [1,2,4,8,16]) speed.add(new Option(n+'×',n))
speed.value=8
make('button','jump','看结论').onclick=()=>seek(duration)
document.querySelector('aside .row:last-child span').textContent='真机关键帧 · 间隔内保留上张图'
document.querySelector('footer').textContent='离线回放 · 任务与结果已节选 · 无需密钥，不控制手机'
$('screen').alt='录像关键帧'
function show(t){
  position=Math.min(duration,t)
  const key=moments.filter(x=>x<=position).at(-1)
  if(key!==previousFrame){
    frame(recording.frames[key],key)
    previousFrame=key
    $('device').textContent=key<76?'猫眼 · 北京':'高德地图 · 北京'
    $('link').textContent='REPLAY  /  真机回放'
    $('rate').textContent='帧 @ '+clock(key*1000)
  }
  const rows=recording.events.filter(([at])=>at<=position)
  const done=position>=duration
  if(rows.length!==previousEvent){
    if(rows.length<previousEvent){
      reset()
      previousEvent=0
    }
    for(const [at,op] of rows.slice(Math.max(0,previousEvent))){
      $('time').textContent=clock(at*1000)
      log(labels[op],op.length===1)
    }
    previousEvent=rows.length
    $('count').textContent=rows.filter(([,v])=>v.length===1).length
    $('status').textContent=rows.length?labels[rows.at(-1)[1]]:'等待回放'
    if(done) renderAnswer(summary)
  }
  $('time').textContent=clock(position*1000)
  range.value=position
  if(done) playing=false
  play.textContent=done?'重播':playing?'暂停':'播放'
  document.body.classList.toggle('running',playing)
}
function seek(t){playing=false;show(t)}
range.oninput=()=>seek(Number(range.value))
play.onclick=()=>{
  playing=!playing
  last=performance.now()
  show(position>=duration?0:position)
}
function advance(t){
  if(playing) show(position+Math.max(0,t-last)*Number(speed.value)/1000)
  last=t
  requestAnimationFrame(advance)
}
show(0)
requestAnimationFrame(advance)
