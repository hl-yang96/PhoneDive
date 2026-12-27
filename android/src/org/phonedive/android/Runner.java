package org.phonedive.android;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import org.json.JSONObject;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicLong;

/** Lifecycle and UI event bridge only. All agent logic lives in the shared Python core. */
final class Runner {
    static volatile String status="请启用无障碍服务", transcript="", answer="", heard="", answerKind="", feedback="";
    static volatile boolean running, listening, voiceReady, speaking, wakeStandby, voiceDeciding;
    static volatile String voiceStatus="", speechNotice="", routeNotice="";
    static volatile float outputLevel;
    static volatile long outputAt;
    static volatile float audioLevel;
    static volatile long audioAt;
    private static final AtomicLong generation=new AtomicLong();
    private final PhoneService service;
    private final ExecutorService commands=Executors.newSingleThreadExecutor(r->{Thread t=new Thread(r,"PhoneDive-host");t.setDaemon(true);return t;});
    private volatile PyObject engine;
    private volatile long activeToken=-1;
    Runner(PhoneService service){this.service=service;}
    static synchronized void publish(String value) {
        if(value.equals(status))return;
        status=value;transcript+="\n"+value;
        if(transcript.length()>16000)transcript=transcript.substring(transcript.length()-16000);
        PhoneService active=PhoneService.instance;if(active!=null)active.progress(value);
    }
    boolean exportTrace(java.io.File destination){
        PyObject active=engine;
        return active!=null && active.callAttr("export_diagnostics",destination.getAbsolutePath()).toBoolean();
    }
    void check(long token) throws InterruptedException {
        if(token!=generation.get() || Thread.currentThread().isInterrupted())throw new InterruptedException();
    }
    void clearTurn(){
        heard=answer=answerKind=feedback=speechNotice=routeNotice="";
        service.clearGuides();
        service.clearCaption();
    }
    // Invalidate events, pending gestures and the planner journal together. Keep the
    // user-enabled microphone service alive across standby, never the old task.
    private void retire(){
        generation.incrementAndGet();
        PyObject old=engine;
        engine=null;
        activeToken=-1;
        service.preview.bind(null);
        service.secondaryActive=false;
        running=speaking=voiceDeciding=false;
        audioLevel=outputLevel=0;
        audioAt=0;
        service.speech.stop();
        service.glow(false);
        clearTurn();
        if(old!=null)commands.execute(()->{try{old.callAttr("close");}catch(Exception ignored){}});
    }
    synchronized void stopTurn(){
        if(!VoiceService.standbyEnabled()){
            stop("本轮已停止");
            return;
        }
        retire();
        wakeStandby=true;
        voiceReady=false;
        VoiceService.returnToStandby();
        service.overlay(true);
        beginVoice();
    }
    synchronized void stop(String reason) {
        try{RuntimeStats.event(service,"session_stop",new JSONObject().put("reason",reason.contains("接管")?"overlay_or_touch":reason.contains("无障碍")?"accessibility_lost":reason.contains("语音")?"voice_end":"user_or_configuration"));}catch(Exception ignored){}
        retire();
        wakeStandby=false;
        if(VoiceService.active())VoiceService.end(false);
        service.overlay(false);publish(reason);
    }
    void pauseCurrent(String reason){
        if(!running)return;
        running=false;service.glow(false);service.speech.stop();
        commands.execute(()->{try{PyObject active=engine;if(active!=null)active.callAttr("pause");}catch(Exception ignored){}});
        publish(reason);if(listening)service.overlay(true);
    }
    void start(String task){submit(task,true,true);}
    void speakAnswer(){commands.execute(()->{try{if(engine!=null)engine.callAttr("speak",answer);}catch(Exception ignored){}});}
    void endVoice(){commands.execute(()->{try{PyObject active=engine;if(active!=null)active.callAttr("stop_voice");}catch(Exception ignored){}});}
    void voiceMode(boolean standby){
        final long token=activeToken;
        commands.execute(()->{
            try{
                check(token);
                PyObject active=engine;
                if(active!=null && VoiceService.active())active.callAttr("set_standby",standby);
            }catch(InterruptedException ignored){}catch(Exception error){publish("切换待命失败，请重新打开语音");}
        });
    }
    synchronized void beginVoice(){
        if(!running && engine!=null && !"question".equals(answerKind))retire();
        submit("",false,false);
        final long token=activeToken;
        commands.execute(()->{
            try{
                check(token);
                PyObject active=engine;
                if(active!=null)active.callAttr("start_voice");
                else VoiceService.end(false);
            }catch(InterruptedException ignored){}catch(Exception e){
                if(token==generation.get()){publish("语音连接失败，请检查语音配置");VoiceService.end(false);}
            }
        });
    }
    void speech(String words,boolean finalText){heard=words;submit(words,finalText,false);}
    private synchronized void submit(String words,boolean finalText,boolean typed) {
        if(typed){clearTurn();heard=words;}
        if(engine!=null && activeToken==generation.get()) {
            long token=activeToken;if(!words.trim().isEmpty()){running=true;service.overlay(true);}
            commands.execute(()->{try{check(token);PyObject active=engine;if(active!=null)active.callAttr("update",words,finalText,typed);}catch(InterruptedException ignored){}catch(Exception e){publish("会话暂时不可用，请重新启动");}});
            return;
        }
        // One initialization command owns this token. Later partial transcripts
        // queue behind it without starting another interpreter or agent.
        if(activeToken!=generation.get())activeToken=generation.incrementAndGet();
        long token=activeToken;if(!words.trim().isEmpty()){running=true;service.overlay(true);}publish("正在连接助手…");
        commands.execute(()->{
            try {
                check(token);
                if(engine==null) {
                    String provider=service.getSharedPreferences("settings",0).getString("modelProvider","terra");
                    String key=Vault.modelKey(service,provider);if(key.isEmpty())throw new Exception("请先配置所选模型的 API Key");
                    if(!Python.isStarted())Python.start(new AndroidPlatform(service));
                    check(token);
                    PyObject created=Python.getInstance().getModule("phonedive_android").callAttr("Engine",new NativeHost(service),key,token);
                    synchronized(this){
                        if(token!=generation.get()){created.callAttr("close");return;}
                        engine=created;
                    }
                }
                check(token);engine.callAttr("update",words,finalText,typed);
            } catch(InterruptedException ignored){}catch(Exception e){if(token==generation.get()){running=false;publish("核心启动失败，请检查服务与配置（"+e.getClass().getSimpleName()+"）");service.overlay(false);}}
        });
    }
    synchronized void event(String json,long token) {
        if(token!=generation.get())return;
        try {
            JSONObject event=new JSONObject(json);RuntimeStats.event(service,event.optString("kind"),event);String kind=event.getString("kind"),text=event.optString("text");
            // Never log transcripts, audio, custom wake words or model data.
            if(kind.equals("wake") || kind.equals("wake_revision") || kind.equals("input_complete"))
                android.util.Log.i("DoujieWake",kind+" standby="+event.optBoolean("standby")+" stopped="+event.optBoolean("stopped")+" reason="+event.optString("reason",kind.equals("wake")?"button":"asr_revision"));
            switch(kind) {
                case "connected": publish("助手已就绪");break;
                case "state": running=!(text.equals("等待指令") || text.equals("等待补充"));service.glow(running && !service.secondaryActive);if(running || listening)service.overlay(true);publish(text);break;
                case "send": if(running)publish(event.optString("lane").equals("actor")?"正在看屏幕，规划下一步…":"正在核对任务…");break;
                case "dispatch": publish(text);break;
                case "highlight": break;
                case "receipt": if(!event.optBoolean("applied"))publish("重新观察，核对操作目标…");break;
                case "display": publish("正在使用"+text);break;
                case "voice_deciding": voiceDeciding=event.optBoolean("on");break;
                case "voice_paused":
                    clearTurn();running=false;service.glow(false);speechNotice=text;publish(text);break;
                case "voice_reply":
                    if(!running){
                        clearTurn();heard=event.optString("request");
                        answerKind=event.optBoolean("question")?"question":"reply";answer=text;
                    }else feedback=text;
                    break;
                case "voice_request": clearTurn();heard=text;break;
                case "voice_route_error": routeNotice=text;break;
                case "asr":
                    speechNotice="";
                    if(!answerKind.isEmpty() || !feedback.isEmpty())clearTurn();
                    heard=text;
                    if(!event.optBoolean("typed"))service.caption(text,event.optBoolean("final")?1300:2200,false);
                    break;
                case "input_complete":
                    wakeStandby=event.optBoolean("standby");
                    if(wakeStandby)VoiceService.modeChanged(true);else VoiceService.end(false);
                    if(event.optBoolean("stopped")){running=false;service.glow(false);clearTurn();publish("已停止操作");}
                    service.progress(status);break;
                case "speaking": speaking=event.optBoolean("on");if(speaking)speechNotice="";if(!speaking)outputLevel=0;service.progress(status);break;
                case "output_level": outputLevel=(float)event.optDouble("level");outputAt=android.os.SystemClock.elapsedRealtime();break;
                case "speech_status": speechNotice=text;break;
                case "wake":
                    if(event.optBoolean("standby") && !wakeStandby && VoiceService.standbyEnabled()){
                        stopTurn();
                        break;
                    }
                    wakeStandby=event.optBoolean("standby");if(!running || wakeStandby)clearTurn();VoiceService.modeChanged(wakeStandby);voiceStatus=wakeStandby?"语音待命 · 说「"+service.getSharedPreferences("settings",0).getString("wakePhrase","你好豆姐")+"」":"我在，请说";if(!wakeStandby){service.caption("我在听，说出你的任务",1800,false);service.glow(true);service.main.postDelayed(()->{if(!running)service.glow(false);},1000);}publish(voiceStatus);break;
                case "audio_level":
                    org.json.JSONArray levels=event.optJSONArray("levels");
                    double level=levels!=null && levels.length()>0?levels.optDouble(levels.length()-1):0;
                    audioLevel=event.optBoolean("ready") && Double.isFinite(level)?(float)Math.max(0,Math.min(1,level)):0;
                    audioAt=android.os.SystemClock.elapsedRealtime();break;
                case "listening":
                    voiceReady=text.equals("正在听");
                    if(voiceReady)VoiceService.capture(true);
                    if(!running)publish(voiceReady && wakeStandby?voiceStatus:text);
                    if(!voiceReady)service.caption("语音正在重连…",2200,false);
                    break;
                case "user_feedback": feedback=text;service.caption(text,2400,false);publish(text);break;
                case "answer": feedback="";service.glow(false);answerKind="answer";answer=text;running=false;publish("结果："+text);service.caption(text,8500,true);break;
                case "question": case "actor_question": feedback="";service.glow(false);answerKind="question";answer=text;running=false;publish("需要你确认："+text);service.caption(text,15000,true);break;
                case "error": running=false;feedback="";service.glow(false);answerKind="error";answer=text.isEmpty()?"连接暂时中断，请检查网络":text;publish(answer);service.caption(answer,5200,true);transcript+="\n诊断："+event.optString("diagnostic",event.optString("reason"));break;
            }
        }catch(Exception ignored){}
    }
    static String safeError(Exception error) {
        Throwable cause=error;while(cause.getCause()!=null)cause=cause.getCause();
        if(cause instanceof java.net.SocketTimeoutException)return "网络超时，请检查连接";
        if(cause instanceof java.io.IOException)return "网络连接失败，请检查网络";
        String message=cause.getMessage();
        return message!=null && message.matches("^(请|保存失败|模型|当前界面|密码|截图|页面|前台|未找到|提交|不支持|坐标|任务|界面|连续操作|已达)[\\s\\S]*")
            ?PhoneService.clip(message,180):"操作不可用，请检查服务和配置";
    }
}
