package org.phonedive.android;

import android.app.*;
import android.content.*;
import android.media.*;
import android.media.audiofx.AcousticEchoCanceler;
import android.os.*;
import android.util.Base64;
import java.util.Arrays;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;

/** Android PCM capture only. Desktop BailianVoice owns streaming ASR and revisions. */
public final class VoiceService extends Service {
    private static volatile VoiceService instance;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final ArrayBlockingQueue<byte[]> audio=new ArrayBlockingQueue<>(128);
    private volatile boolean sessionOn,capturing,standby,keepStandby;
    private AudioRecord recorder;
    private AcousticEchoCanceler echo;
    private Thread reader;
    public static boolean active(){VoiceService s=instance;return s!=null && s.sessionOn;}
    public static boolean standbyRequested(){VoiceService s=instance;return s!=null && s.standby;}
    static boolean standbyEnabled(){VoiceService s=instance;return s!=null && s.sessionOn && s.keepStandby;}
    static void enableStandby(){VoiceService s=instance;if(s!=null && s.sessionOn)s.keepStandby=true;}
    static void returnToStandby(){
        VoiceService s=instance;
        if(s==null || !s.keepStandby || !s.sessionOn)return;
        s.standby=true;
        s.audio.clear();
        modeChanged(true);
    }
    static void modeChanged(boolean waiting){
        VoiceService s=instance;
        if(s!=null)s.main.post(()->{
            if(instance==s && s.sessionOn){
                s.standby=waiting;
                s.getSystemService(NotificationManager.class).notify(101,s.notification());
            }
        });
    }
    private Notification notification(){
        PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,MainActivity.class),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        PendingIntent stop=PendingIntent.getService(this,1,new Intent(this,VoiceService.class).setAction("stop"),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        String phrase=getSharedPreferences("settings",0).getString("wakePhrase","你好豆姐");
        return new Notification.Builder(this,"voice").setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(standby?"豆姐正在待命 · 说「"+phrase+"」":"豆姐正在接收语音任务")
            .setContentText(keepStandby?"百炼云端识别 · 浮窗停止键会返回待命":"百炼云端识别中 · 点此返回应用").setContentIntent(open).setOngoing(true)
            .setOnlyAlertOnce(true)
            .addAction(new Notification.Action.Builder(null,"关闭麦克风",stop).build()).build();
    }
    public static String poll() throws InterruptedException {
        VoiceService s=instance;if(s==null || !s.sessionOn)return "";
        byte[] block=s.audio.poll(200,TimeUnit.MILLISECONDS);
        return block==null?"":Base64.encodeToString(block,Base64.NO_WRAP);
    }
    public static void capture(boolean on){VoiceService s=instance;if(s!=null)s.main.post(()->s.setCapture(on));}
    public static void end(boolean stopTask){VoiceService s=instance;if(s!=null)s.main.post(()->s.finish(stopTask));}
    @Override public IBinder onBind(Intent intent){return null;}
    @Override public int onStartCommand(Intent intent,int flags,int id) {
        instance=this;
        if(intent!=null && "stop".equals(intent.getAction())){finish(true);return START_NOT_STICKY;}
        if(sessionOn)return START_NOT_STICKY;
        try {
            if(Vault.load(this,"asr").isEmpty())throw new Exception("请先配置百炼语音 API Key");
            getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel("voice","语音输入",NotificationManager.IMPORTANCE_LOW));
            keepStandby=standby=intent!=null && "standby".equals(intent.getAction());
            startForeground(101,notification());
            int size=AudioRecord.getMinBufferSize(16000,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT);
            if(size<0)throw new Exception("麦克风暂时不可用");
            recorder=new AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION,16000,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT,Math.max(size,5120));
            if(recorder.getState()!=AudioRecord.STATE_INITIALIZED)throw new Exception("麦克风初始化失败");
            if(AcousticEchoCanceler.isAvailable()){echo=AcousticEchoCanceler.create(recorder.getAudioSessionId());if(echo!=null)echo.setEnabled(true);}
            if(!Runner.running && PhoneService.instance!=null && !"question".equals(Runner.answerKind))PhoneService.instance.runner.clearTurn();
            sessionOn=true;Runner.listening=true;Runner.voiceReady=false;Runner.wakeStandby=standby;Runner.speechNotice="";
            reader=new Thread(this::read,"PhoneDive-microphone");reader.start();
            // Buffer from the tap, including the recognizer handshake.
            setCapture(true);if(!sessionOn)return START_NOT_STICKY;
            Runner.publish("正在连接语音输入…");
            if(PhoneService.instance==null)throw new Exception("请启用无障碍服务");
            PhoneService.instance.overlay(true);
            PhoneService.instance.runner.beginVoice();
        }catch(Exception error){Runner.publish(Runner.safeError(error));finish(false);}
        return START_NOT_STICKY;
    }
    private void setCapture(boolean on){
        if(!sessionOn || recorder==null)return;
        try {
            if(on && !capturing){audio.clear();recorder.startRecording();capturing=true;}
            else if(!on && capturing){capturing=false;recorder.stop();audio.clear();}
        }catch(Exception error){Runner.publish("麦克风不可用，已结束收音");finish(false);}
    }
    private void read(){
        byte[] block=new byte[1280];
        while(sessionOn){
            if(!capturing){try{Thread.sleep(20);}catch(InterruptedException e){return;}continue;}
            AudioRecord current=recorder;if(current==null)return;
            int n;
            try{n=current.read(block,0,block.length);}catch(Exception error){if(sessionOn)main.post(()->finish(false));return;}
            if(!sessionOn)return;
            if(!capturing)continue;
            if(n<0){main.post(()->{Runner.publish("麦克风读取失败，请重新连接语音");finish(false);});return;}
            if(n>0 && !audio.offer(Arrays.copyOf(block,n))){
                audio.poll();audio.offer(Arrays.copyOf(block,n));
                RuntimeStats.event(this,"audio_backpressure",null);
            }
        }
    }
    private void closeAudio(){
        if(!sessionOn && recorder==null)return;
        RuntimeStats.event(this,"microphone_closed",null);
        sessionOn=false;capturing=false;Runner.listening=false;Runner.voiceReady=false;Runner.wakeStandby=false;Runner.audioLevel=0;Runner.audioAt=0;
        if(recorder!=null){try{recorder.stop();}catch(Exception ignored){}}
        if(reader!=null && reader!=Thread.currentThread()){try{reader.join(400);}catch(InterruptedException ignored){}}
        if(echo!=null){echo.release();echo=null;}
        if(recorder!=null){recorder.release();recorder=null;}
        audio.clear();
    }
    private void finish(boolean stopTask){
        closeAudio();
        PhoneService phone=PhoneService.instance;
        if(phone!=null){phone.runner.endVoice();if(stopTask)phone.runner.stop("已停止语音任务");}
        stopForeground(STOP_FOREGROUND_REMOVE);stopSelf();
    }
    @Override public void onDestroy(){boolean wasOn=sessionOn;closeAudio();if(instance==this)instance=null;PhoneService phone=PhoneService.instance;if(wasOn && phone!=null)phone.runner.endVoice();super.onDestroy();}
}
