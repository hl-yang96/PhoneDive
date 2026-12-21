import {createInterface} from 'node:readline';
const {PlannerLoop,MultiDisplayComposition,FrameRing,DisplayFrameFence,SafetyGate,OpenAIModelAdapter} = await import(process.argv[2]);
const rl=createInterface({input:process.stdin}), lines=rl[Symbol.asyncIterator]();
const receive=async()=>JSON.parse((await lines.next()).value),send=x=>console.log(JSON.stringify(x));
const init=await receive(), ring=new FrameRing(8),composition=new MultiDisplayComposition();
let n=0;
function add(f){
 const m={seq:++n,frame_gen:1,display_id:1,width:f.w,height:f.h,scale:1,active_display_rect:[0,0,f.w,f.h],displays:[],cursor:{x:0,y:0},capture_pid:1,capture_bundle_id:'android.public',frontmost_bundle_id:'android.public',capture_monotonic_ms:performance.now()};
 composition.updateFromMeta(m);ring.pushMeta(m);ring.pushJpeg(n,Date.now(),Buffer.from(f.image,'base64'));
}
add(init);
let nextid=0;const pending=new Map();
async function read(){for(;;){let r=await receive();if(r.type==='frame'){add(r.frame);continue;}if(r.type==='reply'){const completed=performance.now();if(r.frame)add(r.frame);planner.handleCommandResult({cmd_id:r.id,ok:r.ok,status:r.ok?'succeeded':'failed',error:r.error,post_state:r.ok?{settled_frame_seq:n,settle_reason:'frames_stable'}:undefined,completed_monotonic_ms:completed});}
else {const ctrl=pending.get(r.id);if(!ctrl)continue;if(r.type==='delta')ctrl.enqueue(new TextEncoder().encode('data: '+JSON.stringify({choices:[{delta:{content:r.text}}]})+'\n\n'));else {ctrl.enqueue(new TextEncoder().encode('data: [DONE]\n\n'));ctrl.close();pending.delete(r.id);}}}}
const model=new OpenAIModelAdapter({model:init.model,apiKey:'no-secret-in-bridge',reasoningEffort:'none',maxTokens:init.life?3200:1200,fetchFn:async(_,o)=>{
 const id=++nextid;send({type:'request',id,messages:JSON.parse(o.body).messages});return new Response(new ReadableStream({start(c){pending.set(id,c)},cancel(){pending.delete(id)}}),{status:200,headers:{'content-type':'text/event-stream'}})}});
const sink={sendInspectRequest(d){
 if(!d.request_id.startsWith('refresh-'))return false;
 send({type:'refresh'});return true;
},sendLabelUpdated(){},sendSafetyStarted(){},sendSafetyFinished(){},sendConfirmRequest(){send({type:'stop'})},sendSay(){},sendInkClear(){},sendInkDraw(){},sendCommands(d){send({type:'action',id:d.cmd_id,seq:d.frame_seq,cmds:d.cmds});return true;}};
const planner=new PlannerLoop({model,composition,frameRing:ring,fence:new DisplayFrameFence(composition),sink,safetyGate:new SafetyGate(),awaitCommandResults:true,commandResultTimeoutMs:init.life?30000:6000,settleTimeoutMs:1000,turnTimeoutMs:init.life?1200000:155000});
read().catch(()=>process.exit(2));
const result=await planner.runTurn({userText:init.task,mode:'drive',coordinateSpace:'pixels',requiresVision:true,maxTurns:init.life?100:32});
send({type:'result',ok:result.ok,errors:result.parseErrors?.map(e=>({code:e.code,len:e.line.length,quotes:(e.line.match(/"/g)||[]).length,verb:e.line.match(/^(done|type|wait|open|click|scroll|press|note|say)\b/)?.[0]})),code:result.errorCode,summary:result.doneSummary,turns:result.telemetry?.turnsUsed});rl.close();process.exitCode=0;process.stdin.unref();
