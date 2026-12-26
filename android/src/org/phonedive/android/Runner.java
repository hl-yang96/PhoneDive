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
    static volatile boolean running, listening, voiceReady, speaking, wakeStandby;
    static volatile String voiceStatus="", speechNotice="";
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
    void stop(String reason) {
        try{RuntimeStats.event(service,"session_stop",new JSONObject().put("reason",reason.contains("接管")?"overlay_or_touch":reason.contains("无障碍")?"accessibility_lost":reason.contains("语音")?"voice_end":"user_or_configuration"));}catch(Exception ignored){}
        generation.incrementAndGet();service.secondaryActive=false;feedback="";running=false;answerKind="";audioLevel=0;audioAt=0;speaking=false;wakeStandby=false;outputLevel=0;service.speech.stop();service.glow(false);
        if(VoiceService.active())VoiceService.end(false);
        PyObject old=engine;engine=null;activeToken=-1;
        if(old!=null)commands.execute(()->{try{old.callAttr("close");}catch(Exception ignored){}});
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
    void beginVoice(){
        submit("",false,false);
        commands.execute(()->{try{PyObject active=engine;if(active!=null)active.callAttr("start_voice");else VoiceService.end(false);}catch(Exception e){publish("语音连接失败，请检查语音配置");VoiceService.end(false);}});
    }
    void speech(String words,boolean finalText){heard=words;submit(words,finalText,false);}
    private synchronized void submit(String words,boolean finalText,boolean typed) {
        if(typed){feedback="";answer="";answerKind="";heard=words;}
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
                    String key=Vault.load(service,provider.equals("deepseek")?"deepseek":"key");if(key.isEmpty())throw new Exception("请先配置所选模型的 API Key");
                    if(!Python.isStarted())Python.start(new AndroidPlatform(service));
                    check(token);
                    PyObject created=Python.getInstance().getModule("phonedive_android").callAttr("Engine",new NativeHost(service),key,token);
                    if(token!=generation.get()){created.callAttr("close");return;}engine=created;
                }
                check(token);engine.callAttr("update",words,finalText,typed);
            } catch(InterruptedException ignored){}catch(Exception e){if(token==generation.get()){running=false;publish("核心启动失败，请检查服务与配置（"+e.getClass().getSimpleName()+"）");service.overlay(false);}}
        });
    }
    void event(String json,long token) {
        if(token!=generation.get())return;
        try {
            JSONObject event=new JSONObject(json);RuntimeStats.event(service,event.optString("kind"),event);String kind=event.getString("kind"),text=event.optString("text");
            switch(kind) {
                case "connected": publish("助手已就绪");break;
                case "state": running=!(text.equals("等待指令") || text.equals("等待补充"));service.glow(running && !service.secondaryActive);if(running || listening)service.overlay(true);publish(text);break;
                case "send": if(running)publish(event.optString("lane").equals("actor")?"正在看屏幕，规划下一步…":"正在核对任务…");break;
                case "dispatch": publish(text);break;
                case "highlight": publish("已圈出："+text);break;
                case "receipt": if(!event.optBoolean("applied"))publish("重新观察，核对操作目标…");break;
                case "display": publish("正在使用"+text);break;
                case "partial_transcript": heard=text;break;
                case "asr": feedback="";speechNotice="";heard=text;answer="";answerKind="";break;
                case "speaking": speaking=event.optBoolean("on");if(speaking)speechNotice="";if(!speaking)outputLevel=0;service.progress(status);break;
                case "output_level": outputLevel=(float)event.optDouble("level");outputAt=android.os.SystemClock.elapsedRealtime();break;
                case "speech_status": speechNotice=text;break;
                case "wake": wakeStandby=event.optBoolean("standby");VoiceService.modeChanged(wakeStandby);voiceStatus=wakeStandby?"语音待命 · 说「"+service.getSharedPreferences("settings",0).getString("wakePhrase","你好豆包")+"」":"我在，请说";if(!wakeStandby){service.glow(true);service.main.postDelayed(()->{if(!running)service.glow(false);},1000);}publish(voiceStatus);break;
                case "audio_level":
                    org.json.JSONArray levels=event.optJSONArray("levels");
                    double level=levels!=null && levels.length()>0?levels.optDouble(levels.length()-1):0;
                    audioLevel=event.optBoolean("ready") && Double.isFinite(level)?(float)Math.max(0,Math.min(1,level)):0;
                    audioAt=android.os.SystemClock.elapsedRealtime();break;
                case "listening":
                    voiceReady=text.equals("正在听");
                    VoiceService.capture(voiceReady);
                    if(!running)publish(voiceReady && wakeStandby?voiceStatus:text);
                    break;
                case "user_feedback": feedback=text;publish(text);break;
                case "answer": feedback="";service.glow(false);answerKind="answer";answer=text;running=false;publish("结果："+text);service.completed(text);break;
                case "question": case "actor_question": feedback="";service.glow(false);answerKind="question";answer=text;running=false;publish("需要你确认："+text);service.completed(text);break;
                case "error": running=false;service.glow(false);answerKind="error";answer=text.isEmpty()?"连接暂时中断，请检查网络":text;publish(answer);transcript+="\n诊断："+event.optString("diagnostic",event.optString("reason"));service.completed(status);break;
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
