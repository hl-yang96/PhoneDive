package org.phonedive.android;

import android.app.Instrumentation;
import android.os.*;
import android.util.Base64;
import android.widget.*;
import com.chaquo.python.*;
import org.json.*;
import java.io.*;
import java.nio.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.BooleanSupplier;

/** Test-only recorded PCM replay. Never opens a microphone or audio output. */
public final class QuietVoiceTests {
    final Instrumentation test;final PhoneService service;final Bundle args;
    QuietVoiceTests(Instrumentation test,PhoneService service,Bundle args){this.test=test;this.service=service;this.args=args;}
    void verify(boolean condition,String name) throws Exception {if(!condition)throw new Exception("FAIL "+name);Bundle out=new Bundle();out.putString("stream","PASS "+name+"\n");test.sendStatus(1,out);}
    void await(BooleanSupplier check,int seconds,String name) throws Exception {long until=SystemClock.elapsedRealtime()+seconds*1000L;while(!check.getAsBoolean() && SystemClock.elapsedRealtime()<until)Thread.sleep(50);verify(check.getAsBoolean(),name);}
    byte[] read(String parameter,String suffix) throws Exception {
        String path=args.getString(parameter,"");if(!path.matches("/data/local/tmp/phonedive-[a-z0-9-]+\\."+suffix))throw new Exception("invalid private fixture path");
        try(ParcelFileDescriptor fd=test.getUiAutomation(android.app.UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES).executeShellCommand("cat "+path);
            InputStream input=new ParcelFileDescriptor.AutoCloseInputStream(fd)){
            ByteArrayOutputStream bytes=new ByteArrayOutputStream();byte[] block=new byte[4096];int n;while((n=input.read(block))!=-1)bytes.write(block,0,n);return bytes.toByteArray();
        }
    }
    byte[] pcm(byte[] wav) throws Exception {
        ByteBuffer b=ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN);boolean format=false;
        for(int i=12;i+8<=wav.length;){int length=b.getInt(i+4);if(length<0 || i+8L+length>wav.length)break;
            String kind=new String(wav,i,4,java.nio.charset.StandardCharsets.US_ASCII);
            if(kind.equals("fmt "))format=b.getShort(i+8)==1 && b.getShort(i+10)==1 && b.getInt(i+12)==16000 && b.getShort(i+22)==16;
            if(kind.equals("data") && format)return Arrays.copyOfRange(wav,i+8,i+8+length);
            i+=8+length+(length&1);
        }throw new Exception("fixture must be mono PCM16/16kHz WAV");
    }
    void run() throws Exception {
        String modelKey=new String(read("keyFile","key"),java.nio.charset.StandardCharsets.UTF_8).trim();
        String speechKey=new String(read("asrFile","key"),java.nio.charset.StandardCharsets.UTF_8).trim();
        byte[] follow=pcm(read("followFile","wav")),stop=pcm(read("stopFile","wav"));
        boolean callMode=args.getString("call","").equals("true");
        byte[] wake=callMode?pcm(read("wakeFile","wav")):null;
        test.getTargetContext().startActivity(new android.content.Intent(test.getTargetContext(),LabActivity.class).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK));
        Thread.sleep(900);
        test.runOnMainSync(()->{
            LabActivity.current.editor.setText("");LabActivity.current.entered="";LabActivity.current.clicked=false;
            LinearLayout content=(LinearLayout)LabActivity.current.scroller.getChildAt(0);
            TextView fixture=new TextView(test.getTargetContext());fixture.setText("示例影片列表（仅测试数据）\n第一部：晨光\n第二部：山海");fixture.setTextSize(22);fixture.setPadding(16,30,16,30);fixture.setTextColor(android.graphics.Color.BLACK);content.addView(fixture,1);
        });
        Thread.sleep(400);
        Python python=Python.getInstance();
        if(args.getString("proxy","").equals("emulator-host")){
            PyObject env=python.getModule("os").get("environ");
            env.callAttr("__setitem__","HTTPS_PROXY","http://10.0.2.2:7890");
            env.callAttr("__setitem__","HTTP_PROXY","http://10.0.2.2:7890");
            env.callAttr("__setitem__","NO_PROXY","dashscope.aliyuncs.com");
        }
        java.lang.reflect.Field field=Runner.class.getDeclaredField("generation");field.setAccessible(true);
        long token=((java.util.concurrent.atomic.AtomicLong)field.get(null)).get();
        ReplayHost host=new ReplayHost(new NativeHost(service),speechKey,token);host.callMode=callMode;
        PyObject engine=python.getModule("phonedive_android").callAttr("Engine",host,modelKey,token);
        Runner.listening=true;
        try {
            engine.callAttr("start_voice");await(()->host.readyCount>0,25,"quiet APK ASR handshake without microphone or speaker");
            if(callMode){
                host.enqueue(follow);Thread.sleep(4500);
                verify(host.sends==0 && host.lastFinal.isEmpty(),"standby rejects unaddressed speech before wake word");
                host.enqueue(wake);
            }else engine.callAttr("update","只读当前测试页面。告诉我示例影片列表中第一部影片的名字。不要打开其他应用，不要点击或输入。",true,true);
            await(()->host.answers.size()>=1,90,"shared core delivers first checked answer");
            verify(host.answers.get(0).contains("晨光"),"first answer agrees with independent fixture text");
            if(callMode)await(()->host.speechBytes>host.firstAnswerSpeechBytes,25,"verified reply synthesizes real Bailian PCM into silent sink");
            verify(host.completed==0 && host.rearmed==0,"answer leaves listener awake");
            host.enqueue(follow);
            await(()->host.lastFinal.contains("第二部"),20,"recorded speech reaches actual streaming ASR final transcript");
            await(()->host.answers.size()>=2,90,"spoken follow-up completes in the same shared conversation");
            verify(host.answers.get(1).contains("山海"),"follow-up answer agrees with second independent fixture value");
            verify(host.peak>.1f,"visual feedback uses measured PCM levels");
            verify(!VoiceService.active(),"quiet replay never starts Android microphone service");
            if(!callMode){
                verify(host.completed==0 && host.rearmed==0,"manual voice stays open after a command");
                return;
            }
            verify(host.rearmed==0,"followup requires no second wake");
            int requests=host.sends;engine.callAttr("update","在测试中文输入框输入“不得执行的旧任务”，然后点击核对文字。不要离开页面。",true,true);
            await(()->host.sends>requests,20,"new action task reaches model before voice interruption");
            int pauses=host.pauses;host.enqueue(stop);
            await(()->host.pauses>pauses && host.rearmed==1,20,"spoken stop pauses core and rearms");
            int mutations=host.mutations;Thread.sleep(3000);
            verify(host.mutations==mutations && service.onMain(()->LabActivity.current.editor.getText().toString()).isEmpty(),"no queued mutation or old input after spoken stop");
            verify(!engine.get("voice").callAttr("done").toBoolean(),"spoken pause keeps the same listener alive");
            engine.callAttr("stop_voice");await(()->Runner.audioLevel==0,5,"ending listener clears visual audio feedback");
        }finally{
            host.active=false;engine.callAttr("close");Runner.listening=false;Runner.voiceReady=false;Runner.audioLevel=0;Runner.audioAt=0;
            service.overlay(false);host.key="";modelKey="";speechKey="";
        }
    }
    public static final class ReplayHost {
        final NativeHost live;final long token;final Queue<byte[]> queue=new ConcurrentLinkedQueue<>();
        final List<String> answers=new CopyOnWriteArrayList<>();volatile String key,lastFinal="";volatile boolean active=true,ready;
        volatile int completed,rearmed,readyCount,sends,pauses,mutations,speechBytes,firstAnswerSpeechBytes;volatile float peak;long next;volatile boolean callMode;
        final java.util.concurrent.atomic.AtomicLong outputEpoch=new java.util.concurrent.atomic.AtomicLong();
        ReplayHost(NativeHost live,String key,long token){this.live=live;this.key=key;this.token=token;}
        void enqueue(byte[] pcm){for(int i=0;i<pcm.length;i+=1280)queue.add(Arrays.copyOfRange(pcm,i,Math.min(pcm.length,i+1280)));}
        public String voiceOptions(){return "{\"wake\":"+callMode+",\"provider\":\"bailian\",\"speaker\":\"longanhuan_v3\"}";}
        public long speechStop(){return outputEpoch.incrementAndGet();}
        public long speechReserve(long token){return outputEpoch.incrementAndGet();}
        public String speechKey(){return key;}
        public boolean speechBegin(long epoch,int rate,long token){return epoch==outputEpoch.get();}
        public boolean speechChunk(long epoch,String pcm,long token) throws Exception{byte[] bytes=Base64.decode(pcm,Base64.NO_WRAP);Thread.sleep(Math.max(1,bytes.length/48));if(epoch!=outputEpoch.get())return false;speechBytes+=bytes.length;return true;}
        public void speechFinish(long epoch){}
        public boolean speechAllowed(){return callMode;}
        public String voiceKey(){return key;}
        public boolean backgroundExecution(){return false;}
        public boolean voiceActive(){return active;}
        public String audio() throws Exception {
            if(!active)return "";long now=SystemClock.elapsedRealtime();if(next<now-80)next=now;next+=40;Thread.sleep(Math.max(0,next-now));
            byte[] data=ready?queue.poll():null;if(data==null)data=new byte[1280];return Base64.encodeToString(data,Base64.NO_WRAP);
        }
        public void event(String value,long token) throws Exception {
            JSONObject event=new JSONObject(value);String kind=event.getString("kind"),text=event.optString("text");
            if(kind.equals("input_complete")){completed++;if(event.optBoolean("standby"))rearmed++;}
            if(kind.equals("listening")){ready=text.equals("正在听");if(ready)readyCount++;}
            if(kind.equals("asr") && event.optBoolean("final"))lastFinal=text;
            if(kind.equals("answer")){if(answers.isEmpty())firstAnswerSpeechBytes=speechBytes;answers.add(text);}
            if(kind.equals("send"))sends++;
            if(kind.equals("state") && text.equals("等待指令"))pauses++;
            if(kind.equals("audio_level")){JSONArray a=event.optJSONArray("levels");if(a!=null)for(int i=0;i<a.length();i++)peak=Math.max(peak,(float)a.optDouble(i));}
            live.event(value,token);
        }
        public void cancelMotion(long epoch){live.cancelMotion(epoch);}
        public String inventory() throws Exception{return live.inventory();}
        public String capture() throws Exception{return live.capture();}
        public String window() throws Exception{return live.window();}
        public String resolve(String p){return live.resolve(p);}
        public boolean launch(String c,long t,String w) throws Exception{mutations++;return live.launch(c,t,w);}
        public boolean navigate(int c,long t,String w) throws Exception{mutations++;return live.navigate(c,t,w);}
        public String editor() throws Exception{return live.editor();}
        public boolean input(String text,long t) throws Exception{mutations++;return live.input(text,t);}
        public String gesture(String json,long t) throws Exception{mutations++;return live.gesture(json,t);}
    }
}
