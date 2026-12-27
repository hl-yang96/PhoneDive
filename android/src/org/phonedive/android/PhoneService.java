package org.phonedive.android;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.app.KeyguardManager;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Display;
import android.view.Gravity;
import android.view.WindowManager;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.FrameLayout;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;

/** Public Android APIs only. No shell, ADB, root, hidden API or local server. */
public final class PhoneService extends AccessibilityService {
    static volatile PhoneService instance;
    static volatile boolean mainVisible;
    final Handler main = new Handler(Looper.getMainLooper());
    Runner runner;
    SpeechOutput speech;
    private EdgeLight edge;
    private PointerOverlay pointer;
    private LinearLayout overlay;
    private TextView overlayDetail;
    private TextView subtitle;
    private final Runnable hideSubtitle=()->{
        if(subtitle!=null){
            subtitle.animate().cancel();
            if(subtitle.isAttachedToWindow())getSystemService(WindowManager.class).removeView(subtitle);
            subtitle=null;
        }
    };
    void clearCaption(){main.post(()->{main.removeCallbacks(hideSubtitle);hideSubtitle.run();});}
    void caption(String text,int lifetime,boolean result){
        if(text==null || text.trim().isEmpty())return;
        main.post(()->{
            if(instance!=this || mainVisible || getSystemService(android.app.KeyguardManager.class).isKeyguardLocked())return;
            main.removeCallbacks(hideSubtitle);
            if(subtitle==null){
                TextView label=new TextView(this);
                label.setTextColor(0xfffafaff);label.setTextSize(15);
                label.setTypeface(android.graphics.Typeface.create("sans-serif-medium",0));
                label.setGravity(Gravity.CENTER);label.setLineSpacing(Design.dp(this,3),1);
                label.setEllipsize(android.text.TextUtils.TruncateAt.END);
                label.setMaxWidth(Math.min(Design.dp(this,420),getResources().getDisplayMetrics().widthPixels-Design.dp(this,36)));
                label.setPadding(Design.dp(this,17),Design.dp(this,10),Design.dp(this,17),Design.dp(this,10));
                android.graphics.drawable.GradientDrawable bg=new android.graphics.drawable.GradientDrawable();
                bg.setColor(0xed222139);bg.setCornerRadius(Design.dp(this,20));bg.setStroke(Design.dp(this,1),0x45ffffff);
                label.setBackground(bg);
                label.setImportantForAccessibility(android.view.View.IMPORTANT_FOR_ACCESSIBILITY_NO);
                WindowManager.LayoutParams lp=new WindowManager.LayoutParams(-2,-2,WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE, PixelFormat.TRANSLUCENT);
                lp.gravity=Gravity.BOTTOM|Gravity.CENTER_HORIZONTAL;
                lp.y=Design.dp(this,18);
                try{getSystemService(WindowManager.class).addView(label,lp);}catch(RuntimeException unavailable){return;}
                subtitle=label;
                label.setAlpha(0f);label.setTranslationY(Design.dp(this,5));
                label.animate().alpha(1f).translationY(0).setDuration(140).start();
            }
            subtitle.setMaxLines(result?4:2);
            subtitle.setText(text.trim().replace('\n',' '));
            main.postDelayed(hideSubtitle,lifetime);
        });
    }
    private FrameLayout overlayAction;
    private AssistantOrb overlayOrb;
    void showControls(boolean show){main.post(()->{
        if(!show)hideSubtitle.run();
        if(overlay!=null)overlay.setVisibility(show?android.view.View.VISIBLE:android.view.View.GONE);
        if(edge!=null)edge.setVisibility(show?android.view.View.VISIBLE:android.view.View.GONE);
        if(pointer!=null && !show && !pointer.hasActive())pointer.setVisibility(android.view.View.GONE);
    });}
    private long lastCapture, lastTreeMs, lastPixelRequest;

    @Override public void onServiceConnected() {
        instance = this;
        runner = new Runner(this);
        speech = new SpeechOutput(this);
        Runner.publish("已连接。请在 PhoneDive 中输入任务。");
    }

    volatile boolean secondaryActive;
    final WorkspacePreview.Feed preview=new WorkspacePreview.Feed();
    private volatile long injectingUntil;
    @Override public void onAccessibilityEvent(AccessibilityEvent event) {
        // A main-screen touch during secondary startup is not a takeover.
        if (event.getEventType() == AccessibilityEvent.TYPE_TOUCH_INTERACTION_START && runner != null
            && !secondaryActive && !getSharedPreferences("settings",0).getBoolean("backgroundExecution",false)
            && SystemClock.elapsedRealtime()>injectingUntil)
            runner.pauseCurrent("操作已暂停，可继续说话或手动接管");
    }

    @Override public void onInterrupt() { if (runner != null) runner.pauseCurrent("系统暂时中断操作，语音保持连接"); }
    @Override public void onDestroy() {
        if (runner != null) runner.stop("无障碍服务已关闭");
        overlay(false);
        removeVisualLayers();
        if(speech!=null)speech.stop();
        instance = null;
        super.onDestroy();
    }

    <T> T onMain(Callable<T> action) throws Exception {
        if (Looper.myLooper() == Looper.getMainLooper()) return action.call();
        CompletableFuture<T> future = new CompletableFuture<>();
        main.post(() -> { if (!future.isDone()) { try { future.complete(action.call()); } catch (Exception e) { future.completeExceptionally(e); } } });
        try { return future.get(5, TimeUnit.SECONDS); }
        catch (Exception e) { future.cancel(false); throw e; }
    }

    private void ensureVisualLayers() {
        WindowManager wm=getSystemService(WindowManager.class);
        if(edge==null){
            edge=new EdgeLight(this);
            WindowManager.LayoutParams ep=new WindowManager.LayoutParams(-1,-1,
                WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                    |WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN|WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
                PixelFormat.TRANSLUCENT);
            ep.gravity=Gravity.TOP|Gravity.LEFT;
            if(android.os.Build.VERSION.SDK_INT>=30)ep.setFitInsetsTypes(0);
            ep.layoutInDisplayCutoutMode=WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            wm.addView(edge,ep);
        }
        if(pointer==null){
            pointer=new PointerOverlay(this);
            WindowManager.LayoutParams pp=new WindowManager.LayoutParams(-1,-1,
                WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                    |WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN|WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
                PixelFormat.TRANSLUCENT);
            pp.gravity=Gravity.TOP|Gravity.LEFT;
            if(android.os.Build.VERSION.SDK_INT>=30)pp.setFitInsetsTypes(0);
            pp.layoutInDisplayCutoutMode=WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            wm.addView(pointer,pp);
        }
    }

    private void removeVisualLayers() {
        WindowManager wm=getSystemService(WindowManager.class);
        if(edge!=null){try{wm.removeView(edge);}catch(Exception ignored){}edge=null;}
        if(pointer!=null){try{wm.removeView(pointer);}catch(Exception ignored){}pointer=null;}
    }

    void glow(boolean on){
        main.post(()->{
            if(on)ensureVisualLayers();
            if(edge!=null){
                int mode=Runner.speaking?2:(Runner.listening && !Runner.wakeStandby && !Runner.running)?1:0;
                edge.setState(on,mode);
                edge.setVisibility(mainVisible && !on?android.view.View.GONE:android.view.View.VISIBLE);
            }
            if(overlayOrb!=null)overlayOrb.invalidate();
        });
    }

    void showGuide(int x,int y,int frameW,int frameH,String label){
        main.post(()->{
            ensureVisualLayers();
            android.graphics.Point display=new android.graphics.Point();
            getSystemService(WindowManager.class).getDefaultDisplay().getRealSize(display);
            float sx=frameW>1?x*(display.x-1)/(float)(frameW-1):x;
            float sy=frameH>1?y*(display.y-1)/(float)(frameH-1):y;
            pointer.setVisibility(android.view.View.VISIBLE);
            pointer.showGuide(sx,sy,label,6500L);
            if(edge!=null){edge.setVisibility(android.view.View.VISIBLE);edge.pulseGuide(4000L);}
        });
    }

    void showRipple(int x,int y,int endX,int endY,int frameW,int frameH,boolean swipe){
        main.post(()->{
            ensureVisualLayers();
            android.graphics.Point display=new android.graphics.Point();
            getSystemService(WindowManager.class).getDefaultDisplay().getRealSize(display);
            float sx=frameW>1?x*(display.x-1)/(float)(frameW-1):x;
            float sy=frameH>1?y*(display.y-1)/(float)(frameH-1):y;
            float ex=frameW>1?endX*(display.x-1)/(float)(frameW-1):endX;
            float ey=frameH>1?endY*(display.y-1)/(float)(frameH-1):endY;
            pointer.setVisibility(android.view.View.VISIBLE);
            pointer.showRipple(sx,sy,ex,ey,swipe);
        });
    }

    boolean nudgeOverlay(int frameW,int frameH,int x,int y){
        try {
            return onMain(()->{
                if(overlay==null || overlay.getVisibility()!=android.view.View.VISIBLE)return false;
                android.graphics.Point display=new android.graphics.Point();
                getSystemService(WindowManager.class).getDefaultDisplay().getRealSize(display);
                float tx=frameW>1?x*(display.x-1)/(float)(frameW-1):x;
                float ty=frameH>1?y*(display.y-1)/(float)(frameH-1):y;
                int[] at=new int[2];overlay.getLocationOnScreen(at);
                int pad=Design.dp(this,28);
                if(subtitle!=null){
                    int[] sub=new int[2];subtitle.getLocationOnScreen(sub);
                    if(tx>=sub[0]-pad && tx<=sub[0]+subtitle.getWidth()+pad && ty>=sub[1]-pad && ty<=sub[1]+subtitle.getHeight()+pad){
                        hideSubtitle.run();return true;
                    }
                }
                Rect bounds=new Rect(at[0]-pad,at[1]-pad,at[0]+overlay.getWidth()+pad,at[1]+overlay.getHeight()+pad);
                if(!bounds.contains((int)tx,(int)ty))return false;
                WindowManager.LayoutParams p=(WindowManager.LayoutParams)overlay.getLayoutParams();
                p.y=ty<display.y/2f?Math.round(display.y*0.68f):0;
                getSystemService(WindowManager.class).updateViewLayout(overlay,p);
                return true;
            });
        } catch(Exception ignored){return false;}
    }

    JSONArray overlayBounds(int w,int h) throws Exception {
        return onMain(()->{
            JSONArray out=new JSONArray();
            for(android.view.View item:new android.view.View[]{overlay,subtitle}){
                if(item==null || !item.isShown())continue;
                int[] at=new int[2];item.getLocationOnScreen(at);
                android.graphics.Point display=new android.graphics.Point();getSystemService(WindowManager.class).getDefaultDisplay().getRealSize(display);
                out.put(new JSONArray().put(Math.round(at[0]*w/(float)display.x)).put(Math.round(at[1]*h/(float)display.y))
                    .put(Math.round((at[0]+item.getWidth())*w/(float)display.x)).put(Math.round((at[1]+item.getHeight())*h/(float)display.y)));
            }
            return out;
        });
    }

    void overlay(boolean show) {
        main.post(() -> {
            WindowManager wm=getSystemService(WindowManager.class);
            if(show && overlay!=null){ensureVisualLayers();return;}
            if(overlay!=null){wm.removeView(overlay);overlay=null;overlayDetail=null;overlayAction=null;overlayOrb=null;}
            if(!show){
                hideSubtitle.run();
                if(edge!=null)edge.setState(false,0);
                if(pointer!=null)pointer.clear();
                return;
            }
            ensureVisualLayers();
            android.graphics.Point display=new android.graphics.Point();
            wm.getDefaultDisplay().getRealSize(display);

            overlay=new LinearLayout(this);overlay.setOrientation(LinearLayout.HORIZONTAL);overlay.setGravity(Gravity.CENTER_VERTICAL);
            overlay.setPadding(Design.dp(this,2),Design.dp(this,2),Design.dp(this,4),Design.dp(this,2));
            android.graphics.drawable.GradientDrawable bg=new android.graphics.drawable.GradientDrawable();
            bg.setColor(0xe3292746);bg.setCornerRadius(Design.dp(this,28));
            bg.setStroke(Design.dp(this,1),0x88ffffff);
            overlay.setBackground(bg);overlay.setElevation(Design.dp(this,10));overlay.setSoundEffectsEnabled(false);

            overlayOrb=new AssistantOrb(this,false);
            overlay.addView(overlayOrb,new LinearLayout.LayoutParams(Design.dp(this,46),Design.dp(this,46)));

            overlayDetail=new TextView(this);
            overlayDetail.setTextSize(12);
            overlayDetail.setTextColor(0xeef1f5f9);
            overlayDetail.setTypeface(android.graphics.Typeface.create("sans-serif-medium",0));
            overlayDetail.setSingleLine(true);
            overlayDetail.setEllipsize(android.text.TextUtils.TruncateAt.END);
            overlayDetail.setMaxWidth(Design.dp(this,92));
            overlayDetail.setPadding(Design.dp(this,6),0,Design.dp(this,4),0);
            overlayDetail.setVisibility(android.view.View.GONE);
            overlay.addView(overlayDetail,new LinearLayout.LayoutParams(-2,-2));

            overlayAction=new FrameLayout(this);overlayAction.setBackground(Design.touch(this,0x22ffffff,18,false));
            overlayAction.setContentDescription("停止本轮，已开启后台待命时保留唤醒");overlayAction.setSoundEffectsEnabled(false);
            overlayAction.addView(new Design.Icon(this,"stop",0xffe2e8f0),new FrameLayout.LayoutParams(Design.dp(this,26),Design.dp(this,26),Gravity.CENTER));
            overlayAction.setOnClickListener(v->runner.stopTurn());
            LinearLayout.LayoutParams stopLp=new LinearLayout.LayoutParams(Design.dp(this,36),Design.dp(this,36));
            stopLp.leftMargin=Design.dp(this,4);
            overlay.addView(overlayAction,stopLp);

            WindowManager.LayoutParams p=new WindowManager.LayoutParams(-2,-2,WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,PixelFormat.TRANSLUCENT);
            // Leave the scrollable body and picker columns visible. Controls
            // at the top can still use the existing move-and-reobserve path.
            p.gravity=Gravity.TOP|Gravity.RIGHT;p.x=Design.dp(this,6);p.y=0;
            final float[] down=new float[2];final int[] origin=new int[2];
            overlay.setOnTouchListener((v,e)->{
                switch(e.getActionMasked()){
                    case android.view.MotionEvent.ACTION_DOWN:down[0]=e.getRawX();down[1]=e.getRawY();origin[0]=p.x;origin[1]=p.y;return true;
                    case android.view.MotionEvent.ACTION_MOVE:
                        int maxX=Math.max(0,getResources().getDisplayMetrics().widthPixels-v.getWidth());
                        p.x=Math.max(0,Math.min(maxX,origin[0]-Math.round(e.getRawX()-down[0])));
                        p.y=Math.max(Design.dp(this,40),Math.min(getResources().getDisplayMetrics().heightPixels-v.getHeight()-Design.dp(this,76),origin[1]+Math.round(e.getRawY()-down[1])));
                        if(overlay==v)wm.updateViewLayout(v,p);return true;
                    case android.view.MotionEvent.ACTION_UP:
                        if(Math.abs(e.getRawX()-down[0])+Math.abs(e.getRawY()-down[1])<Design.dp(this,8)){
                            startActivity(new Intent(this,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                        } else {
                            // Magnetic snap to nearest left or right edge
                            int screenW=getResources().getDisplayMetrics().widthPixels;
                            int maxEdge=Math.max(0,screenW-v.getWidth()-Design.dp(this,10));
                            p.x=p.x>maxEdge/2?maxEdge:Design.dp(this,10);
                            if(overlay==v)wm.updateViewLayout(v,p);
                        }
                        return true;
                    default:return false;
                }
            });
            overlay.setVisibility(mainVisible?android.view.View.GONE:android.view.View.VISIBLE);
            wm.addView(overlay,p);
        });
    }

    void progress(String status) {
        main.post(() -> {
            if(overlayAction!=null)overlayAction.setContentDescription(VoiceService.standbyEnabled()?"停止本轮并返回待命":"停止本轮");
            if(overlayOrb!=null){
                overlayOrb.setContentDescription(Runner.speaking?"AI 正在说话":Runner.running?"豆姐正在操作":Runner.wakeStandby?"豆姐正在待命":Runner.listening?"正在听你说话":"查看任务结果");
                overlayOrb.invalidate();
            }
            if(overlayDetail!=null){
                String brief="";
                if(Runner.speaking)brief="回复中";
                // Keep the action capsule fixed-size. Changing action labels
                // otherwise occlude targets and look like screen transitions.
                else if(Runner.running)brief="";
                else if(Runner.listening && !Runner.wakeStandby)brief="在听";
                else if(Runner.listening && Runner.wakeStandby)brief="待命";
                overlayDetail.setText(brief);
                overlayDetail.setVisibility(android.view.View.GONE);
            }
            if(edge!=null){
                int mode=Runner.speaking?2:(Runner.listening && !Runner.wakeStandby && !Runner.running)?1:0;
                edge.setState(!secondaryActive && (Runner.running || Runner.speaking || (Runner.listening && Runner.voiceReady && !Runner.wakeStandby)),mode);
            }
        });
    }

    void clearGuides() {
        main.post(()->{
            if(pointer!=null){pointer.clear();pointer.setVisibility(android.view.View.GONE);}
            if(edge!=null)edge.clearGuide();
        });
    }

    static final class Screen implements AutoCloseable {
        Bitmap image;
        String owner;
        JSONObject tree;
        final List<AccessibilityNodeInfo> nodes = new ArrayList<>();
        final List<String> contexts = new ArrayList<>();
        boolean privatePage,freshBatch;
        long treeMs,screenshotMs,capturedAt,captureId;
        String source="accessibility";
        long at = SystemClock.elapsedRealtime();
        @Override public void close() {
            for (AccessibilityNodeInfo node : nodes) node.recycle();
            if (image != null) image.recycle();
        }
    }

    static final class ObservationChanged extends Exception {
        ObservationChanged(String message) { super(message); }
    }

    // Production video transport. No node traversal, OCR, overlay toggling or action audit.
    Screen capturePixels() throws Exception {return capturePixels(Display.DEFAULT_DISPLAY);}
    synchronized Screen capturePixels(int targetDisplay) throws Exception {
        if(getSystemService(KeyguardManager.class).isKeyguardLocked())throw new Exception("请本人解锁手机");
        long wait=350-(SystemClock.elapsedRealtime()-lastPixelRequest);
        if(wait>0)Thread.sleep(wait);
        Screen screen=new Screen();
        long started=SystemClock.elapsedRealtime();
        CompletableFuture<Bitmap> future=new CompletableFuture<>();
        onMain(()->{lastPixelRequest=SystemClock.elapsedRealtime();takeScreenshot(targetDisplay,getMainExecutor(),new TakeScreenshotCallback(){
            @Override public void onSuccess(ScreenshotResult result){
                try {
                    Bitmap hardware=Bitmap.wrapHardwareBuffer(result.getHardwareBuffer(),result.getColorSpace());
                    if(hardware==null)throw new Exception("截图为空");
                    Bitmap copy;
                    try {copy=hardware.copy(Bitmap.Config.ARGB_8888,false);}finally{hardware.recycle();}
                    if(!future.complete(copy))copy.recycle();
                }catch(Exception error){future.completeExceptionally(error);}
                finally{result.getHardwareBuffer().close();}
            }
            @Override public void onFailure(int code){future.completeExceptionally(code==ERROR_TAKE_SCREENSHOT_INTERVAL_TIME_SHORT
                ?new ObservationChanged("系统截图采样间隔"):new Exception("系统截图不可用（"+code+"）"));}
        });return true;});
        try {screen.image=future.get(5,TimeUnit.SECONDS);}
        catch(Exception error){future.cancel(false);screen.close();throw error;}
        finally{lastCapture=SystemClock.elapsedRealtime();}
        if(targetDisplay!=0)screen.source="secondary-"+targetDisplay;
        screen.capturedAt=lastCapture;screen.captureId=lastCapture;screen.screenshotMs=lastCapture-started;
        return screen;
    }

    boolean dispatchPixels(JSONObject args,long generation,java.util.function.BooleanSupplier current) throws Exception {
        return dispatchPixels(args,generation,current,Display.DEFAULT_DISPLAY);
    }
    boolean dispatchPixels(JSONObject args,long generation,java.util.function.BooleanSupplier current,int targetDisplay) throws Exception {
        JSONArray size=args.getJSONArray("size"),start=args.getJSONArray("start");
        JSONArray end=args.optJSONArray("end");
        double hold=args.optDouble("hold",0);
        if(size.getInt(0)<2 || size.getInt(1)<2 || hold<0 || !Double.isFinite(hold))return false;
        for(JSONArray p:new JSONArray[]{start,end})if(p!=null)
            for(int i=0;i<2;i++)if(!Double.isFinite(p.getDouble(i)) || p.getDouble(i)<0 || p.getDouble(i)>=size.getInt(i))return false;
        CompletableFuture<Boolean> done=new CompletableFuture<>();
        boolean horizontal=onMain(()->{
            runner.check(generation);
            if(!current.getAsBoolean())throw new InterruptedException();
            android.graphics.Point display=new android.graphics.Point();
            Display targetScreen=getSystemService(android.hardware.display.DisplayManager.class).getDisplay(targetDisplay);
            if(targetScreen==null || !targetScreen.isValid())throw new InterruptedException();
            targetScreen.getRealSize(display);
            float x=(float)(start.getDouble(0)*(display.x-1)/(size.getInt(0)-1));
            float y=(float)(start.getDouble(1)*(display.y-1)/(size.getInt(1)-1));
            float ex=end==null?x:(float)(end.getDouble(0)*(display.x-1)/(size.getInt(0)-1));
            float ey=end==null?y:(float)(end.getDouble(1)*(display.y-1)/(size.getInt(1)-1));
            PixelGesture motion=new PixelGesture(x,y,ex,ey,end!=null,hold,display.y);
            // Keep manual stop usable. Move the capsule only if it covers this gesture;
            // never hide/show it or delay every action/capture.
            boolean moved=false;
            if(targetDisplay==0 && overlay!=null && overlay.getVisibility()==android.view.View.VISIBLE){
                int[] at=new int[2];overlay.getLocationOnScreen(at);
                Rect bounds=new Rect(at[0],at[1],at[0]+overlay.getWidth(),at[1]+overlay.getHeight());
                Rect target=new Rect((int)x,(int)y,(int)x+1,(int)y+1);
                if(end!=null)target.union((int)(end.getDouble(0)*(display.x-1)/(size.getInt(0)-1)),(int)(end.getDouble(1)*(display.y-1)/(size.getInt(1)-1)));
                if(Rect.intersects(bounds,target)){
                    WindowManager.LayoutParams p=(WindowManager.LayoutParams)overlay.getLayoutParams();
                    p.y=at[1]<display.y/2?Math.max(0,display.y-overlay.getHeight()-Design.dp(this,80)):0;
                    getSystemService(WindowManager.class).updateViewLayout(overlay,p);
                    moved=true;
                }
            }
            RuntimeStats.event(this,"motion",new JSONObject().put("frame_w",size.getInt(0)).put("frame_h",size.getInt(1))
                .put("display_w",display.x).put("display_h",display.y).put("target_x",x).put("target_y",y)
                .put("end_x",ex).put("end_y",ey).put("duration_ms",motion.duration));
            Runnable dispatch=()->motion.dispatch(this,targetDisplay,generation,current,done);
            // A moved Android window needs a compositor turn before hit testing.
            // Ordinary gestures have no extra wait; manual stop stays interactive.
            if(moved)main.postDelayed(dispatch,100);else dispatch.run();
            return end!=null && !motion.braked;
        });
        boolean applied=done.get(Math.max(3,Math.round(hold)+2),TimeUnit.SECONDS);
        if(applied && horizontal)Thread.sleep(83);
        return applied;
    }

    void markInjected(long duration){
        injectingUntil=SystemClock.elapsedRealtime()+duration+200;
    }

    // Legacy node fixtures only; the shipped shared-engine adapter never calls these.
    synchronized Screen observe() throws Exception {
        if (getSystemService(KeyguardManager.class).isKeyguardLocked()) throw new Exception("请本人解锁手机");
        long delay = 400 - (SystemClock.elapsedRealtime() - lastCapture) - Math.min(400,lastTreeMs);if(delay>0)Thread.sleep(delay);
        long treeStart=SystemClock.elapsedRealtime();
        Screen screen = onMain(() -> {
            Screen s = new Screen();
            boolean batch=android.os.Build.VERSION.SDK_INT>=33 && clearCache();
            AccessibilityNodeInfo root=batch?getRootInActiveWindow(AccessibilityNodeInfo.FLAG_PREFETCH_DESCENDANTS_HYBRID|AccessibilityNodeInfo.FLAG_PREFETCH_UNINTERRUPTIBLE):getRootInActiveWindow();
            s.freshBatch=batch;
            if (root == null) throw new ObservationChanged("当前界面不可读取");
            s.owner = String.valueOf(root.getPackageName());
            JSONArray rows = new JSONArray();
            collect(root, rows, s, 0);
            root.recycle();
            String labels=rows.toString();
            if ((labels.contains("\"text\":\"Allow\"") && labels.contains("\"text\":\"Deny\""))
                || (labels.contains("\"text\":\"允许\"") && labels.contains("\"text\":\"拒绝\""))) s.privatePage=true;
            s.tree = new JSONObject().put("package", s.owner).put("nodes", rows);
            return s;
        });
        try {
            if (screen.privatePage) throw new Exception("密码或验证页面，请本人接管");
            // Android throttles accessibility screenshots; never spin on its error callback.
            screen.treeMs=SystemClock.elapsedRealtime()-treeStart;lastTreeMs=screen.treeMs;
            long remaining=400-(SystemClock.elapsedRealtime()-lastCapture);if(remaining>0)Thread.sleep(remaining);
            long screenshotStart=SystemClock.elapsedRealtime();
            CompletableFuture<Bitmap> future = new CompletableFuture<>();
            onMain(()->{if(overlay!=null)overlay.setAlpha(0);if(edge!=null)edge.setAlpha(0);return true;});
            main.postDelayed(() -> takeScreenshot(Display.DEFAULT_DISPLAY, getMainExecutor(), new TakeScreenshotCallback() {
                @Override public void onSuccess(ScreenshotResult result) {
                    try {
                        Bitmap hardware = Bitmap.wrapHardwareBuffer(result.getHardwareBuffer(), result.getColorSpace());
                        if (hardware == null) throw new Exception("截图为空");
                        Bitmap copy = hardware.copy(Bitmap.Config.ARGB_8888, false);
                        hardware.recycle();
                        if (!future.complete(copy)) copy.recycle();
                    } catch (Exception e) { future.completeExceptionally(e); }
                    finally { result.getHardwareBuffer().close(); }
                }
                @Override public void onFailure(int code) { future.completeExceptionally(code==ERROR_TAKE_SCREENSHOT_INTERVAL_TIME_SHORT?new ObservationChanged("截图采样间隔过短，请重新观察"):new Exception("截图不可用（" + code + "），请接管")); }
            }),32);
            try { screen.image = future.get(5, TimeUnit.SECONDS); }
            catch (Exception e) { future.cancel(false); throw e; }
            finally{onMain(()->{if(overlay!=null)overlay.setAlpha(1);if(edge!=null)edge.setAlpha(1);return true;});}
            screen.capturedAt=SystemClock.elapsedRealtime();lastCapture=screen.capturedAt;screen.screenshotMs=screen.capturedAt-screenshotStart;
            onMain(()->{
                AccessibilityNodeInfo current=getRootInActiveWindow();
                if(current==null)throw new ObservationChanged("当前窗口已变化");
                try{if(!current.refresh() || !screen.owner.equals(String.valueOf(current.getPackageName())) || screen.nodes.get(0).getWindowId()!=current.getWindowId())throw new ObservationChanged("截图期间前台窗口已变化");}
                finally{current.recycle();}return true;
            });
            // A full-display capture can succeed while FLAG_SECURE content is blacked
            // out. Do not upload its still-readable accessibility tree in that case.
            int black=0, samples=0;
            for(int y=100;y<930;y+=15)for(int x=20;x<980;x+=15) {
                int color=screen.image.getPixel(x*screen.image.getWidth()/1000,y*screen.image.getHeight()/1000);
                if(Color.red(color)<14 && Color.green(color)<14 && Color.blue(color)<14)black++;
                samples++;
            }
            if(black>samples*0.98)throw new Exception("截图内容被系统遮蔽或过暗，请本人接管");
            return screen;
        } catch (Exception e) { screen.close(); throw e; }
    }

    private void collect(AccessibilityNodeInfo node, JSONArray rows, Screen screen, int depth) throws Exception {
        collect(node,rows,screen,depth,new ArrayList<>());
    }
    private void collect(AccessibilityNodeInfo node, JSONArray rows, Screen screen, int depth,List<String> parents) throws Exception {
        if (depth > 40 || screen.nodes.size() >= 250) return;
        // Input-type changes may not invalidate the framework accessibility cache.
        // Never rely on a cached password flag when deciding whether to upload a screen.
        if ((!screen.freshBatch || node.isEditable() || node.isPassword() || String.valueOf(node.getClassName()).contains("EditText")) && !node.refresh())
            throw new ObservationChanged("当前界面已变化，请重新观察");
        if(depth>0 && !node.isVisibleToUser())return;
        Rect ownBounds=new Rect();node.getBoundsInScreen(ownBounds);
        String ownContext=new JSONObject().put("class",String.valueOf(node.getClassName())).put("resource",String.valueOf(node.getViewIdResourceName()))
            .put("text",clip(String.valueOf(node.getText()),220)).put("description",clip(String.valueOf(node.getContentDescription()),150)).put("bounds",ownBounds.toShortString()).toString();
        if (node.isVisibleToUser()) {
            String text = String.valueOf(node.getText() == null ? "" : node.getText());
            String desc = String.valueOf(node.getContentDescription() == null ? "" : node.getContentDescription());
            int input=node.getInputType();
            int variation=input & android.text.InputType.TYPE_MASK_VARIATION;
            int cls=input & android.text.InputType.TYPE_MASK_CLASS;
            boolean password = node.isPassword()
                || (cls==android.text.InputType.TYPE_CLASS_TEXT && (variation==android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD
                    || variation==android.text.InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD || variation==android.text.InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD))
                || (cls==android.text.InputType.TYPE_CLASS_NUMBER && variation==android.text.InputType.TYPE_NUMBER_VARIATION_PASSWORD);
            String combined = text + desc;
            if (password || combined.matches("(?is).*(输入密码|支付密码|短信验证码|人脸验证|安全验证|enter password|verification code|confirm payment).*"))
                screen.privatePage = true;
            Rect r = new Rect(); node.getBoundsInScreen(r);
            if (!text.isEmpty() || !desc.isEmpty() || node.isClickable() || node.isEditable() || node.isScrollable()) {
                int id = screen.nodes.size();
                screen.nodes.add(AccessibilityNodeInfo.obtain(node));
                JSONArray context=new JSONArray();for(String parent:parents)context.put(new JSONObject(parent));screen.contexts.add(context.toString());
                rows.put(new JSONObject().put("id", id).put("text", password ? "[private]" : clip(text, 220))
                    .put("description", password ? "" : clip(desc, 150)).put("class", String.valueOf(node.getClassName()))
                    .put("resource", String.valueOf(node.getViewIdResourceName()))
                    .put("bounds", new JSONArray(new int[]{r.left, r.top, r.right, r.bottom}))
                    .put("clickable", node.isClickable()).put("editable", node.isEditable()).put("scrollable", node.isScrollable()));
            }
        }
        List<String> nextParents=new ArrayList<>();nextParents.add(ownContext);for(int j=0;j<Math.min(3,parents.size());j++)nextParents.add(parents.get(j));
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo child = screen.freshBatch?node.getChild(i,AccessibilityNodeInfo.FLAG_PREFETCH_DESCENDANTS_HYBRID|AccessibilityNodeInfo.FLAG_PREFETCH_UNINTERRUPTIBLE):node.getChild(i);
            if (child != null) { collect(child, rows, screen, depth + 1,nextParents); child.recycle(); }
        }
    }



    static String clip(String s, int n) { return s.length() > n ? s.substring(0, n) : s; }

    static boolean same(Screen before, Screen after) {
        if (!before.owner.equals(after.owner) || before.image.getWidth() != after.image.getWidth()
            || before.image.getHeight() != after.image.getHeight()) return false;
        // Small clock/cursor changes are fine; page transitions invalidate proposals.
        int changed = 0, count = 0;
        for (int y = 100; y < 950; y += 25) for (int x = 20; x < 980; x += 25) {
            int px = x * before.image.getWidth() / 1000, py = y * before.image.getHeight() / 1000;
            int a = before.image.getPixel(px, py), b = after.image.getPixel(px, py);
            int d = Math.abs(Color.red(a)-Color.red(b)) + Math.abs(Color.green(a)-Color.green(b)) + Math.abs(Color.blue(a)-Color.blue(b));
            if (d > 100) changed++;
            count++;
        }
        return changed < count * 0.08;
    }

    // Node operations can survive unrelated animation, but must use the same fresh
    // framework node, unchanged label, bounds, role and ancestor context. Coordinate
    // operations and global/result proposals retain the whole-screen check.
    static JSONObject freshAction(JSONObject action, Screen before, Screen after) throws Exception {
        if (!before.owner.equals(after.owner) || before.image.getWidth()!=after.image.getWidth()
            || before.image.getHeight()!=after.image.getHeight()) return null;
        String op=action.getString("op");
        int id=action.optInt("node",-1);
        boolean targeted=op.equals("click") || op.equals("input") || op.equals("scroll") || op.equals("long_press");
        if (!targeted || id<0) return same(before,after) ? new JSONObject(action.toString()) : null;
        if (id>=before.nodes.size()) return null;
        AccessibilityNodeInfo original=before.nodes.get(id);
        JSONArray oldRows=before.tree.getJSONArray("nodes"), newRows=after.tree.getJSONArray("nodes");
        JSONObject oldRow=oldRows.getJSONObject(id);
        for(int i=0;i<after.nodes.size();i++) {
            if(!original.equals(after.nodes.get(i)))continue;
            JSONObject row=newRows.getJSONObject(i);
            if(!before.contexts.get(id).equals(after.contexts.get(i)))return null;
            for(String key:new String[]{"text","description","class","resource","bounds","clickable","editable","scrollable"})
                if(!String.valueOf(oldRow.opt(key)).equals(String.valueOf(row.opt(key))))return null;
            // Refresh the original as well: an input-type/password transition must
            // not be hidden by stable text or by an old framework cache.
            if(!original.refresh() || original.isPassword() || after.nodes.get(i).isPassword())return null;
            return new JSONObject(action.toString()).put("node",i);
        }
        return null;
    }

    boolean execute(JSONObject action, Screen s, long generation) throws Exception {
        String op = action.getString("op");
        int id = action.optInt("node", -1);
        return onMain(() -> {
            runner.check(generation);
            if (SystemClock.elapsedRealtime() - s.at > 30000) throw new Exception("页面观察已过期");
            AccessibilityNodeInfo root = getRootInActiveWindow();
            if (root == null) throw new ObservationChanged("当前界面不可读取");
            boolean owner = s.owner.equals(String.valueOf(root.getPackageName())); root.recycle();
            if (!owner) throw new Exception("前台应用已改变，请重试任务");
            if (op.equals("back")) return performGlobalAction(GLOBAL_ACTION_BACK);
            if (op.equals("home")) return performGlobalAction(GLOBAL_ACTION_HOME);
            if (op.equals("launch")) {
                String pkg = action.getString("text");
                Intent intent = getPackageManager().getLaunchIntentForPackage(pkg);
                if (intent == null) throw new Exception("未找到可启动的应用");
                startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); return true;
            }
            if (op.equals("wait")) return true;
            AccessibilityNodeInfo node = id >= 0 && id < s.nodes.size() ? s.nodes.get(id) : null;
            if (node != null && !node.refresh()) throw new Exception("界面元素已失效");
            if (node != null) {
                if (node.isPassword()) throw new Exception("密码输入需本人完成");
                String label = String.valueOf(node.getText()) + node.getContentDescription();
                if (label.matches("(?is).*(立即支付|确认支付|提交订单|确认购买|立即购买|转账|发送|删除|pay now|place order|send|delete).*"))
                    throw new Exception("提交、付款、发送或删除需本人接管");
            }
            if (op.equals("input")) {
                if (node == null || !node.isEditable()) throw new Exception("请选择当前可编辑元素");
                Bundle args = new Bundle(); args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, action.getString("text"));
                return node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args);
            }
            if (node != null && (op.equals("click") || op.equals("long_press") || op.equals("scroll"))) {
                int code=op.equals("click") ? AccessibilityNodeInfo.ACTION_CLICK : op.equals("long_press") ? AccessibilityNodeInfo.ACTION_LONG_CLICK
                    : action.optString("text").equals("backward") ? AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD : AccessibilityNodeInfo.ACTION_SCROLL_FORWARD;
                // Settings and many apps expose the label separately from its clickable row.
                AccessibilityNodeInfo target=AccessibilityNodeInfo.obtain(node);
                try {
                    for(int level=0; target!=null && level<6; level++) {
                        if(target.performAction(code))return true;
                        AccessibilityNodeInfo parent=target.getParent();target.recycle();target=parent;
                    }
                    return false;
                } finally {if(target!=null)target.recycle();}
            }
            throw new Exception("不支持的元素操作");
        });
    }

    private void overlayInput(boolean enabled){
        if(overlay==null)return;
        overlay.setVisibility(enabled && !mainVisible?android.view.View.VISIBLE:android.view.View.INVISIBLE);
        WindowManager.LayoutParams p=(WindowManager.LayoutParams)overlay.getLayoutParams();
        if(enabled)p.flags&=~WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;else p.flags|=WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;
        getSystemService(WindowManager.class).updateViewLayout(overlay,p);
    }

    boolean gesture(JSONObject action, Screen screen, long generation) throws Exception {
        return gesture(action,screen,generation,()->true);
    }

    boolean gesture(JSONObject action, Screen screen, long generation, java.util.function.BooleanSupplier current) throws Exception {
        int x = action.getInt("x"), y = action.getInt("y");
        int x2 = action.getInt("x2"), y2 = action.getInt("y2");
        for (int value : new int[]{x,y,x2,y2}) if (value < 0 || value > 1000) throw new Exception("坐标超出屏幕");
        String op = action.getString("op");
        CompletableFuture<Boolean> done = new CompletableFuture<>();
        onMain(() -> {
            runner.check(generation);
            if (!current.getAsBoolean())throw new InterruptedException();
            if (SystemClock.elapsedRealtime() - screen.at > 30000) throw new Exception("页面观察已过期");
            int px=x*(screen.image.getWidth()-1)/1000, py=y*(screen.image.getHeight()-1)/1000;
            for (AccessibilityNodeInfo node : screen.nodes) {
                Rect bounds=new Rect(); node.getBoundsInScreen(bounds);
                String label=String.valueOf(node.getText())+node.getContentDescription();
                if (bounds.contains(px,py) && (node.isPassword() || label.matches("(?is).*(立即支付|确认支付|提交订单|确认购买|立即购买|转账|发送|删除|pay now|place order|send|delete).*")))
                    throw new Exception("提交、付款、发送或删除需本人接管");
            }
            Path path = new Path();
            path.moveTo(x * (screen.image.getWidth()-1) / 1000f, y * (screen.image.getHeight()-1) / 1000f);
            if (op.equals("swipe")) path.lineTo(x2 * (screen.image.getWidth()-1) / 1000f, y2 * (screen.image.getHeight()-1) / 1000f);
            long duration = op.equals("swipe") ? 400 : op.equals("long_press") ? 650 : 70;
            injectingUntil=SystemClock.elapsedRealtime()+duration+200;
            overlayInput(false);
            main.postDelayed(()->{try{runner.check(generation);if(!current.getAsBoolean())throw new InterruptedException();
            injectingUntil=SystemClock.elapsedRealtime()+duration+200;
            boolean accepted = dispatchGesture(new GestureDescription.Builder()
                .addStroke(new GestureDescription.StrokeDescription(path, 0, duration)).build(), new GestureResultCallback() {
                    @Override public void onCompleted(GestureDescription gesture) { overlayInput(true);done.complete(true); }
                    @Override public void onCancelled(GestureDescription gesture) { overlayInput(true);done.complete(false); }
                }, main);
            if (!accepted){overlayInput(true);done.complete(false);}
            }catch(Exception error){overlayInput(true);done.completeExceptionally(error);}},40);
            return true;
        });
        return done.get(3, TimeUnit.SECONDS);
    }
}
