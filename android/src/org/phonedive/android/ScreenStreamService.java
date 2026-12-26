package org.phonedive.android;

import android.app.*;
import android.content.*;
import android.content.pm.ServiceInfo;
import android.graphics.*;
import android.hardware.display.*;
import android.media.*;
import android.media.projection.*;
import android.os.*;
import android.view.WindowManager;
import java.nio.ByteBuffer;

/** Public MediaProjection transport. Consent belongs to the system activity.
 * Latest frame only, no audio, recording, shell or hidden APIs. */
public final class ScreenStreamService extends Service {
    static volatile ScreenStreamService instance;
    private final Object lock=new Object();
    private HandlerThread thread;
    private Handler handler;
    private MediaProjection projection;
    private VirtualDisplay display;
    private ImageReader reader;
    private Bitmap latest;
    private long sequence, capturedAt, processedAt;
    private int width,height;
    private volatile boolean closing;
    private boolean drainPending;
    static final int FRAME_INTERVAL_MS=33;
    private static final String CHANNEL="screen-stream";
    @Override public IBinder onBind(Intent intent){return null;}
    @Override public void onCreate(){super.onCreate();thread=new HandlerThread("PhoneDive-pixels");thread.start();handler=new Handler(thread.getLooper());}
    @Override public int onStartCommand(Intent intent,int flags,int id){
        if(intent==null){stopSelf();return START_NOT_STICKY;}
        NotificationChannel channel=new NotificationChannel(CHANNEL,"实时画面采集",NotificationManager.IMPORTANCE_LOW);
        channel.setSound(null,null);channel.enableVibration(false);getSystemService(NotificationManager.class).createNotificationChannel(channel);
        PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,MainActivity.class),PendingIntent.FLAG_IMMUTABLE);
        Notification notification=new Notification.Builder(this,CHANNEL).setSmallIcon(android.R.drawable.ic_menu_view)
            .setContentTitle("PhoneDive · 流畅画面已连接").setContentText("仅使用最新画面，可在系统状态栏停止共享").setContentIntent(open).setOngoing(true).setOnlyAlertOnce(true).setSound(null).setVibrate(new long[0]).build();
        startForeground(8,notification,ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
        try {
            if(projection!=null)return START_NOT_STICKY;
            Intent consent=intent.getParcelableExtra("consent");
            projection=getSystemService(MediaProjectionManager.class).getMediaProjection(intent.getIntExtra("result",Activity.RESULT_CANCELED),consent);
            if(projection==null)throw new IllegalStateException("missing consent");
            projection.registerCallback(new MediaProjection.Callback(){
                @Override public void onStop(){stopSelf();}
                @Override public void onCapturedContentResize(int w,int h){resize(w,h);}
            },handler);
            Rect bounds=getSystemService(WindowManager.class).getMaximumWindowMetrics().getBounds();
            resize(bounds.width(),bounds.height());
            instance=this;
            RuntimeStats.event(this,"stream_start",null);
        }catch(Exception error){Runner.publish("流畅画面未连接，请重新授权屏幕共享");stopSelf();}
        return START_NOT_STICKY;
    }
    private synchronized void resize(int w,int h){
        if(closing || w<=0 || h<=0)return;
        float scale=Math.min(1f,1280f/Math.max(w,h));
        int nw=Math.max(2,Math.round(w*scale)),nh=Math.max(2,Math.round(h*scale));
        if(reader!=null && width==nw && height==nh)return;
        width=nw;height=nh;
        ImageReader old=reader;
        reader=ImageReader.newInstance(width,height,PixelFormat.RGBA_8888,3);
        reader.setOnImageAvailableListener(this::image,handler);
        if(display==null)display=projection.createVirtualDisplay("PhoneDive-latest",width,height,getResources().getConfiguration().densityDpi,
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,reader.getSurface(),null,handler);
        else {display.resize(width,height,getResources().getConfiguration().densityDpi);display.setSurface(reader.getSurface());}
        if(old!=null)old.close();
        synchronized(lock){if(latest!=null)latest.recycle();latest=null;lock.notifyAll();}
    }
    private void image(ImageReader source){
        if(source!=reader || closing)return;
        long now=SystemClock.elapsedRealtime(),delay=FRAME_INTERVAL_MS-(now-processedAt);
        if(delay>0){
            // Drain at the deadline, including the final frame of a transition.
            // Dropping a throttled callback can otherwise retain a penultimate
            // frame forever when a static screen stops producing images.
            if(!drainPending){drainPending=true;handler.postDelayed(()->{drainPending=false;image(source);},delay);}
            return;
        }
        try(Image image=source.acquireLatestImage()){
            if(image==null)return;
            processedAt=now;
            Image.Plane plane=image.getPlanes()[0];
            int stride=plane.getPixelStride(),row=plane.getRowStride();
            if(stride!=4)return;
            int paddedWidth=row/stride;
            Bitmap padded=Bitmap.createBitmap(paddedWidth,image.getHeight(),Bitmap.Config.ARGB_8888);
            ByteBuffer buffer=plane.getBuffer();buffer.rewind();padded.copyPixelsFromBuffer(buffer);
            Bitmap bitmap=Bitmap.createBitmap(padded,0,0,image.getWidth(),image.getHeight());
            if(bitmap!=padded)padded.recycle();
            synchronized(lock){
                if(latest!=null)latest.recycle();latest=bitmap;capturedAt=now;sequence++;lock.notifyAll();
            }
        }catch(IllegalStateException ignored){}
        catch(Exception error){RuntimeStats.event(this,"capture_error",null);}
    }
    PhoneService.Screen next(long previous) throws Exception {
        synchronized(lock){
            long until=SystemClock.elapsedRealtime()+100;
            while(!closing && (latest==null || sequence==previous) && SystemClock.elapsedRealtime()<until)
                lock.wait(Math.max(1,until-SystemClock.elapsedRealtime()));
            if(closing || latest==null)throw new PhoneService.ObservationChanged("实时画面尚未到达");
            PhoneService.Screen screen=new PhoneService.Screen();
            screen.image=latest.copy(Bitmap.Config.ARGB_8888,false);screen.capturedAt=capturedAt;
            screen.captureId=sequence;screen.source="media_projection";
            return screen;
        }
    }
    @Override public void onDestroy(){
        closing=true;instance=null;
        PhoneService service=PhoneService.instance;
        if(service!=null && service.runner!=null)service.runner.pauseCurrent("屏幕共享已停止，任务已暂停");
        if(display!=null){display.release();display=null;}
        if(reader!=null){reader.close();reader=null;}
        if(projection!=null){projection.stop();projection=null;}
        synchronized(lock){if(latest!=null){latest.recycle();latest=null;}lock.notifyAll();}
        if(thread!=null)thread.quitSafely();
        RuntimeStats.event(this,"stream_stop",null);super.onDestroy();
    }
}
