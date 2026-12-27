package org.phonedive.android;

import android.app.Instrumentation;
import android.os.Bundle;
import android.os.SystemClock;
import android.util.Base64;
import com.chaquo.python.Python;
import com.chaquo.python.PyObject;
import java.io.*;
import java.nio.file.Files;
import java.util.Arrays;
import java.util.concurrent.atomic.AtomicLong;
import org.json.JSONObject;

/** Test-APK only. An empty emulator, prerecorded 16k PCM, and an app-private one-use
 * FIFO are required. No AudioRecord, AudioTrack, Vault reads, or credential files. */
public final class VoiceReplay extends Instrumentation {
    @Override public void onCreate(Bundle args){super.onCreate(args);start();}
    private static long now(){return SystemClock.elapsedRealtime();}
    public static final class SilentHost extends NativeHost {
        final File cache;
        final JSONObject configuration;
        final long origin=now();
        final PhoneService phone;
        volatile boolean active=true;
        volatile int replies;
        volatile int prompts;
        volatile int finished;
        volatile long epoch;
        private ByteArrayInputStream input;
        private FileOutputStream output;
        private int samples;
        SilentHost(PhoneService service,JSONObject config) {
            super(service);phone=service;cache=service.getCacheDir();configuration=config;
        }
        @Override public String modelOptions(){return "{\"provider\":\"deepseek\"}";}
        @Override public String voiceOptions()throws Exception{
            return new JSONObject().put("wake",true).put("provider","doubao").put("model","doubao-seed-tts-3.0")
                .put("speaker",configuration.getString("speaker")).toString();
        }
        @Override public String speechKey()throws Exception{return configuration.getString("tts");}
        @Override public String voiceKey()throws Exception{return configuration.getString("asr");}
        @Override public boolean voiceActive(){return active;}
        @Override public boolean speechAllowed(){return true;}
        @Override public String diagnosticsPath(){return "";}
        @Override public boolean launch(String component,long token,String window)throws Exception{
            if(!component.startsWith("com.google.android.deskclock/"))return false;
            return super.launch(component,token,window);
        }
        @Override public String gesture(String json,long token)throws Exception{
            if(!window().startsWith("com.google.android.deskclock/"))return "{\"applied\":false}";
            return super.gesture(json,token);
        }
        synchronized void stamp(String data){
            try(FileWriter out=new FileWriter(new File(cache,"replay-events.txt"),true)){
                out.write((now()-origin)+" "+data+"\n");
            }catch(IOException ignored){}
        }
        @Override public void event(String json,long token) {
            super.event(json,token);
            try{
                JSONObject row=new JSONObject(json);
                String kind=row.getString("kind");
                if(kind.equals("answer")||kind.equals("question"))replies++;
                if(kind.equals("asr") && row.optBoolean("final"))prompts++;
                if(Arrays.asList("answer","question","asr","listening","error","dispatch","wake","speech_status","speaking").contains(kind))
                    stamp(kind+" "+row.optString("text")+" "+row.optString("standby")+row.optString("on"));
            }catch(Exception ignored){}
        }
        synchronized void play(String name)throws Exception {
            input=new ByteArrayInputStream(Files.readAllBytes(new File(cache,"replay-"+name+".pcm").toPath()));
            stamp("input "+name);
        }
        @Override public String audio()throws Exception {
            Thread.sleep(50);
            byte[] block=new byte[1600];
            synchronized(this){if(input!=null && input.read(block)<0)input=null;}
            return Base64.encodeToString(block,Base64.NO_WRAP);
        }
        @Override public synchronized long speechReserve(long token){return ++epoch;}
        @Override public synchronized long speechStop(){
            if(output!=null){try{output.close();}catch(Exception ignored){}output=null;}
            return ++epoch;
        }
        @Override public synchronized boolean speechBegin(long id,int rate,long token)throws Exception{
            if(id!=epoch || rate!=24000)return false;
            output=new FileOutputStream(new File(cache,"replay-answer-"+finished+".pcm"));samples=0;
            return true;
        }
        @Override public boolean speechChunk(long id,String data,long token)throws Exception{
            byte[] pcm=Base64.decode(data,Base64.DEFAULT);
            synchronized(this){
                if(id!=epoch||output==null)return false;
                if(samples==0)stamp("pcm "+finished);
                output.write(pcm);samples+=pcm.length/2;
            }
            Thread.sleep(pcm.length/48);
            return true;
        }
        @Override public synchronized void speechFinish(long id){
            if(id==epoch && samples>0){stamp("finish "+finished+" samples="+samples);finished++;}
        }
    }
    interface Condition {boolean ok();}
    void await(Condition test,int seconds,String step)throws Exception{
        long end=now()+seconds*1000;
        while(!test.ok() && now()<end)Thread.sleep(70);
        if(!test.ok())throw new AssertionError(step);
    }
    @Override public void onStart(){
        SilentHost host=null;PyObject engine=null;Bundle report=new Bundle();String result;
        try{
            if(!android.os.Build.MODEL.contains("sdk_gphone"))throw new AssertionError("emulator only");
            await(()->PhoneService.instance!=null,10,"accessibility");
            PhoneService s=PhoneService.instance;
            File fifo=new File(s.getCacheDir(),"replay-pipe");
            if(!android.system.OsConstants.S_ISFIFO(android.system.Os.stat(fifo.getPath()).st_mode))throw new AssertionError("requires fifo");
            JSONObject config;
            try(BufferedReader reader=new BufferedReader(new FileReader(fifo))){config=new JSONObject(reader.readLine());}
            finally{fifo.delete();}
            java.lang.reflect.Field f=Runner.class.getDeclaredField("generation");f.setAccessible(true);
            long token=((AtomicLong)f.get(null)).get();
            if(!Python.isStarted())Python.start(new com.chaquo.python.android.AndroidPlatform(s));
            File events=new File(s.getCacheDir(),"replay-events.txt");events.delete();
            final SilentHost h=new SilentHost(s,config);host=h;
            Runner.listening=true;Runner.voiceReady=false;Runner.running=false;Runner.wakeStandby=true;
            s.overlay(true);
            engine=Python.getInstance().getModule("phonedive_android").callAttr("Engine",h,config.getString("fast"),token);
            engine.callAttr("start_voice");
            await(()->Runner.voiceReady,18,"ASR connection");
            Thread.sleep(1250);h.play("wake");
            await(()->!Runner.wakeStandby,12,"wake without greeting");
            Thread.sleep(1250);h.play("clock");
            await(()->h.replies==1 && h.finished==1,35,"first answer");
            Thread.sleep(1200);h.play("again");
            await(()->h.replies==2 && h.finished==2,35,"followup");
            Thread.sleep(1200);h.play("bye");
            await(()->Runner.wakeStandby,10,"return to standby");
            Thread.sleep(1800);
            if(h.replies!=2||h.prompts!=2||h.finished!=2)throw new AssertionError("unexpected user turn or speech");
            result="PASS wake, 2 turns, 2 PCM streams, goodbye";
        }catch(Throwable e){
            result="FAIL "+(e instanceof AssertionError?e.getMessage():e.getClass().getSimpleName());
        }finally{
            if(host!=null){host.active=false;host.speechStop();host.phone.overlay(false);}
            if(engine!=null)engine.callAttr("close");
            Runner.listening=false;
        }
        report.putString("stream",result+"\n");finish(result.startsWith("PASS")?-1:0,report);
    }
}
