package org.phonedive.android;

import android.content.Context;
import android.media.*;
import android.os.SystemClock;
import android.util.Base64;
import java.util.Calendar;

/** Bounded PCM output. Every write is fenced; silence is enforced before AudioTrack creation. */
final class SpeechOutput {
    private final Context context;
    private AudioTrack track;
    private long epoch,written,startedAt;
    private Object owner;
    SpeechOutput(Context context){this.context=context;}
    boolean quiet(){return System.currentTimeMillis()<context.getSharedPreferences("settings",0).getLong("quietUntil",0);}
    boolean allowed(){return !quiet() && context.getSharedPreferences("settings",0).getBoolean("speakReplies",true) && (VoiceService.active() || PhoneService.mainVisible || "answer".equals(Runner.answerKind));}
    static long nextMorning(){Calendar date=Calendar.getInstance();date.set(Calendar.HOUR_OF_DAY,8);date.set(Calendar.MINUTE,30);date.set(Calendar.SECOND,0);date.set(Calendar.MILLISECOND,0);if(date.getTimeInMillis()<=System.currentTimeMillis())date.add(Calendar.DATE,1);return date.getTimeInMillis();}
    synchronized long stop(){epoch++;release();owner=null;return epoch;}
    synchronized long reserve(Object who){epoch++;release();owner=who;return epoch;}
    synchronized long stopFor(Object who){if(owner==who){epoch++;release();}return epoch;}
    private void release(){if(track!=null){try{track.pause();track.flush();}catch(Exception ignored){}try{track.release();}catch(Exception ignored){}track=null;}written=0;}
    synchronized boolean begin(long expected,int rate){
        if(expected!=epoch || !allowed() || (rate!=24000 && rate!=16000))return false;
        startedAt=SystemClock.elapsedRealtime();
        release();int size=AudioTrack.getMinBufferSize(rate,AudioFormat.CHANNEL_OUT_MONO,AudioFormat.ENCODING_PCM_16BIT);
        if(size<0)return false;
        track=new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            .setAudioFormat(new AudioFormat.Builder().setSampleRate(rate).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
            .setTransferMode(AudioTrack.MODE_STREAM).setBufferSizeInBytes(Math.max(size,rate*2/5)).build();
        return track.getState()==AudioTrack.STATE_INITIALIZED;
    }
    boolean write(long expected,String encoded){
        byte[] pcm=Base64.decode(encoded,Base64.NO_WRAP);if(pcm.length>8192 || pcm.length%2!=0)return false;
        AudioTrack active;
        synchronized(this){if(expected!=epoch || track==null || !allowed())return false;active=track;}
        try {
            int offset=0;
            while(offset<pcm.length){
                synchronized(this){if(expected!=epoch || active!=track || !allowed())return false;}
                int n=active.write(pcm,offset,pcm.length-offset,AudioTrack.WRITE_BLOCKING);if(n<=0)return false;offset+=n;
                synchronized(this){
                    if(expected!=epoch || active!=track || !allowed())return false;
                    written+=n/2;
                    if(active.getPlayState()!=AudioTrack.PLAYSTATE_PLAYING){
                        active.play();
                        try{RuntimeStats.event(context,"tts_first",new org.json.JSONObject().put("elapsed_ms",SystemClock.elapsedRealtime()-startedAt));}
                        catch(org.json.JSONException ignored){}
                    }
                }
            }return true;
        }catch(Exception error){return false;}
    }
    void finish(long expected){
        long until=SystemClock.elapsedRealtime()+3000;
        while(SystemClock.elapsedRealtime()<until){
            synchronized(this){if(expected!=epoch || track==null)return;if(!allowed() || Integer.toUnsignedLong(track.getPlaybackHeadPosition())>=written){release();return;}}
            try{Thread.sleep(20);}catch(InterruptedException error){return;}
        }
        synchronized(this){if(expected==epoch)release();}
    }
}
