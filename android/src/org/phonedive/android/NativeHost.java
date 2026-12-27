package org.phonedive.android;

import android.content.Intent;
import android.content.pm.ResolveInfo;
import android.graphics.Rect;
import android.os.Bundle;
import android.util.Base64;
import android.view.accessibility.AccessibilityNodeInfo;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;

/** Only Android observation and mutation primitives. No prompts or model policy. */
public class NativeHost {
    private final PhoneService service;
    private volatile long motionEpoch;
    private volatile TaskDisplay secondary;
    public String selectDisplay(boolean background,long token) throws Exception {
        return service.onMain(()->{
            service.runner.check(token);
            TaskDisplay target=background?new TaskDisplay(service,TaskDisplay.available(service)):null;
            service.preview.bind(target);
            secondary=target;
            service.secondaryActive=target!=null;
            expectedEditor="";
            if(background)service.glow(false);
            return background?"display:"+target.id:"primary";
        });
    }

    public boolean backgroundExecution(){
        return service.getSharedPreferences("settings",0).getBoolean("backgroundExecution",false);
    }
    public boolean displayAlive(){
        TaskDisplay target=secondary;
        if(target==null)return false;
        try{target.requireLive();return true;}catch(IllegalStateException lost){return false;}
    }
    public void cancelMotion(long epoch){motionEpoch=epoch;}
    NativeHost(PhoneService service) { this.service=service; }
    public void event(String json,long token) {service.runner.event(json,token);}

    public String deviceContext() throws Exception {return DeviceContext.snapshot(service);}
    public String modelOptions() throws Exception {
        android.content.SharedPreferences prefs=service.getSharedPreferences("settings",0);
        String provider=prefs.getString("modelProvider","terra");
        boolean fast="terra".equals(provider) && prefs.getBoolean("terraFast",false);
        JSONObject options=new JSONObject().put("provider",provider).put("fast",fast);
        RuntimeStats.event(service,"model_config",new JSONObject(options.toString()).put("thinking",false));
        return options.toString();
    }
    public String voiceOptions() throws Exception {
        android.content.SharedPreferences p=service.getSharedPreferences("settings",0);
        return new JSONObject()
            .put("wake",VoiceService.standbyRequested())
            .put("wakePhrase",p.getString("wakePhrase","你好豆姐"))
            .put("speakMilestones",p.getBoolean("speakMilestones",false))
            .put("provider",p.getString("ttsProvider","doubao"))
            .put("model",p.getString("ttsModel","seed-tts-2.0"))
            .put("speaker",p.getString("ttsVoice",p.getString("ttsProvider","doubao").equals("bailian")?"longanhuan_v3":"zh_female_vv_uranus_bigtts")).toString();
    }
    public void highlight(int x,int y,int frameW,int frameH,String label){if(secondary==null)service.showGuide(x,y,frameW,frameH,label);}
    public void showTap(int x,int y,int endX,int endY,int frameW,int frameH,boolean swipe){if(secondary==null)service.showRipple(x,y,endX,endY,frameW,frameH,swipe);}
    public boolean nudgeOverlay(int frameW,int frameH,int x,int y){return secondary==null && service.nudgeOverlay(frameW,frameH,x,y);}
    public String speechKey() throws Exception{return Vault.load(service,service.getSharedPreferences("settings",0).getString("ttsProvider","doubao").equals("bailian")?"asr":"tts");}
    public boolean speechAllowed(){return service.speech.allowed();}
    public long speechStop(){return service.speech.stopFor(this);}
    public long speechReserve(long token) throws Exception{service.runner.check(token);return service.speech.reserve(this);}
    public boolean speechBegin(long epoch,int rate,long token) throws Exception{service.runner.check(token);return service.speech.begin(epoch,rate);}
    public boolean speechChunk(long epoch,String pcm,long token) throws Exception{service.runner.check(token);return service.speech.write(epoch,pcm);}
    public void speechFinish(long epoch){service.speech.finish(epoch);}
    public void endVoiceSession(){VoiceService.end(true);}

    public String voiceKey() throws Exception {return Vault.load(service,"asr");}
    public boolean voiceActive(){return VoiceService.active();}
    public String audio() throws Exception {return VoiceService.poll();}

    public String inventory() throws Exception {
        JSONObject out=new JSONObject();
        for(ResolveInfo info:service.getPackageManager().queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER),0))
            out.put(info.activityInfo.packageName,String.valueOf(info.loadLabel(service.getPackageManager())));
        return out.toString();
    }

    public String diagnosticsPath(){return (service.getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE)!=0?new java.io.File(service.getFilesDir(),"action-traces").getAbsolutePath():"";}
    private long lastStreamId=-1;
    public static final class FramePacket {
        public final String metadata;
        public final byte[] pixels;
        FramePacket(String metadata,byte[] pixels){this.metadata=metadata;this.pixels=pixels;}
    }
    public String capture() throws Exception {return capturePacket(true).metadata;}
    /** In-process RGBA transport: no JPEG/base64 roundtrip for the native engine. */
    public FramePacket captureFrame() throws Exception {return capturePacket(false);}
    private FramePacket capturePacket(boolean jpeg) throws Exception {
        long start=android.os.SystemClock.elapsedRealtime();
        TaskDisplay display=secondary;
        if(display!=null)display.requireLive();
        String owner=window();
        ScreenStreamService stream=display==null?ScreenStreamService.instance:null;
        PhoneService.Screen candidate=null;
        if(stream!=null){
            try {candidate=stream.next(lastStreamId);}
            catch(PhoneService.ObservationChanged noFrame){ /* use system screenshot below */ }
            if(candidate!=null){
                lastStreamId=candidate.captureId;
                // A virtual display can survive loss of its producer on some devices.
                // Never keep handing the actor the same old bitmap in that case.
                if(android.os.SystemClock.elapsedRealtime()-candidate.capturedAt>1500){
                    candidate.close();
                    candidate=null;
                }
            }
        }
        try(PhoneService.Screen screen=candidate==null?service.capturePixels(display==null?0:display.id):candidate) {
            if(display!=secondary)return new FramePacket("{}",null);
            if(display!=null)display.requireLive();
            long encode=android.os.SystemClock.elapsedRealtime();
            android.graphics.Bitmap bitmap=screen.image;
            int longest=Math.max(bitmap.getWidth(),bitmap.getHeight());
            android.graphics.Bitmap scaled=longest>1280?android.graphics.Bitmap.createScaledBitmap(bitmap,
                Math.max(1,Math.round(bitmap.getWidth()*1280f/longest)),Math.max(1,Math.round(bitmap.getHeight()*1280f/longest)),true):bitmap;
            int frameWidth=scaled.getWidth(),frameHeight=scaled.getHeight();
            byte[] pixels;
            try {
                if(jpeg){ByteArrayOutputStream image=new ByteArrayOutputStream();scaled.compress(android.graphics.Bitmap.CompressFormat.JPEG,92,image);pixels=image.toByteArray();}
                else {java.nio.ByteBuffer buffer=java.nio.ByteBuffer.allocate(scaled.getByteCount());scaled.copyPixelsToBuffer(buffer);pixels=buffer.array();}
            }
            finally {if(scaled!=bitmap)scaled.recycle();}
            if(display!=null && !jpeg && PhoneService.mainVisible)
                service.preview.offer(display,frameWidth,frameHeight,screen.capturedAt,pixels);
            RuntimeStats.event(service,"capture",new JSONObject().put("elapsed_ms",android.os.SystemClock.elapsedRealtime()-start)
                .put("source",screen.source).put("capture_id",screen.captureId).put("age_ms",android.os.SystemClock.elapsedRealtime()-screen.capturedAt).put("encode_ms",android.os.SystemClock.elapsedRealtime()-encode).put("nodes",0).put("tree_ms",0).put("screenshot_ms",screen.screenshotMs));
            JSONObject data=new JSONObject().put("window",owner)
                .put("capture_ms",android.os.SystemClock.elapsedRealtime()-start).put("encode_ms",android.os.SystemClock.elapsedRealtime()-encode)
                .put("captured_at_device_ms",screen.capturedAt).put("tree_ms",0).put("nodes",0)
                .put("capture_interval_ms",candidate==null?350:ScreenStreamService.FRAME_INTERVAL_MS)
                .put("capture_id",screen.source+":"+screen.captureId).put("source",screen.source)
                .put("overlays",display!=null?new JSONArray():service.overlayBounds(Math.max(1,Math.round(bitmap.getWidth()*Math.min(1f,1280f/longest))),Math.max(1,Math.round(bitmap.getHeight()*Math.min(1f,1280f/longest)))))
                .put("width",Math.max(1,Math.round(bitmap.getWidth()*Math.min(1f,1280f/longest))))
                .put("height",Math.max(1,Math.round(bitmap.getHeight()*Math.min(1f,1280f/longest))))
                .put("age_ms",android.os.SystemClock.elapsedRealtime()-screen.capturedAt);
            if(jpeg)data.put("image",Base64.encodeToString(pixels,Base64.NO_WRAP));
            else data.put("format","RGBA");
            return new FramePacket(data.toString(),jpeg?null:pixels);
        } catch(Exception error) {
            Throwable cause=error;while(cause.getCause()!=null)cause=cause.getCause();
            if(cause instanceof PhoneService.ObservationChanged)return new FramePacket("{}",null);
            return new FramePacket(new JSONObject().put("handoff",Runner.safeError(error)).toString(),null);
        }
    }

    private AccessibilityNodeInfo primaryRoot(){
        AccessibilityNodeInfo n=android.os.Build.VERSION.SDK_INT>=33?service.getRootInActiveWindow(0):service.getRootInActiveWindow();
        if(n==null)return TaskDisplay.primaryRoot(service);
        android.view.accessibility.AccessibilityWindowInfo w=n.getWindow();
        if(w!=null && w.getDisplayId()==0)return n;
        n.recycle();
        return TaskDisplay.primaryRoot(service);
    }
    public String window() throws Exception {
        return service.onMain(() -> {
            TaskDisplay target=secondary;
            if(target!=null)return target.identity();
            AccessibilityNodeInfo root=primaryRoot();if(root==null)return "";
            try{return root.getPackageName()+"/"+root.getWindowId();}finally{root.recycle();}
        });
    }
    public String resolve(String pkg) {
        Intent intent=service.getPackageManager().getLaunchIntentForPackage(pkg);
        return intent==null || intent.getComponent()==null ? "" : intent.getComponent().flattenToString();
    }

    public boolean launch(String component,long token,String expectedWindow) throws Exception {
        return service.onMain(() -> {
            service.runner.check(token);
            if(!window().equals(expectedWindow))return false;
            android.content.ComponentName parsed=android.content.ComponentName.unflattenFromString(component);
            if(parsed==null || !resolve(parsed.getPackageName()).equals(component))return false;
            Intent intent=service.getPackageManager().getLaunchIntentForPackage(parsed.getPackageName());
            TaskDisplay target=secondary;
            if(target!=null)target.launch(intent);
            else service.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return true;
        });
    }

    public boolean navigate(int code,long token,String expectedWindow) throws Exception {
        return service.onMain(() -> {
            service.runner.check(token);
            if(!window().equals(expectedWindow))return false;
            if(secondary!=null){
                // System navigation has no display parameter. Never send it to display 0.
                if(code==4)return secondary.back();
                return false;
            }
            if(code==3)return service.performGlobalAction(PhoneService.GLOBAL_ACTION_HOME);
            if(code==4)return service.performGlobalAction(PhoneService.GLOBAL_ACTION_BACK);
            if(code==187)return service.performGlobalAction(PhoneService.GLOBAL_ACTION_RECENTS);
            return false;
        });
    }

    private AccessibilityNodeInfo editorNode() {
        TaskDisplay target=secondary;
        AccessibilityNodeInfo root=target==null?primaryRoot():target.root();
        if(root==null)return null;
        AccessibilityNodeInfo node=root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);root.recycle();
        if(node==null)return null;
        if(!node.refresh() || !node.isEditable() || node.isPassword()) {node.recycle();return null;}
        return node;
    }
    private String editorIdentity(AccessibilityNodeInfo node) {
        Rect bounds=new Rect();node.getBoundsInScreen(bounds);
        return node.getPackageName()+":"+node.getWindowId()+":"+node.hashCode()+":"+node.getViewIdResourceName()+":"+bounds.toShortString();
    }
    private volatile String expectedEditor="";
    public String editor() throws Exception {
        return service.onMain(() -> {
            AccessibilityNodeInfo node=editorNode();
            if(node==null){expectedEditor="";return "{}";}
            try {expectedEditor=editorIdentity(node);return new JSONObject().put("identity",new JSONArray().put(expectedEditor)).toString();}
            finally {node.recycle();}
        });
    }
    public boolean input(String text,long token) throws Exception {
            return service.onMain(() -> {
                service.runner.check(token);
                AccessibilityNodeInfo node=editorNode();
                if(node==null)return false;
                try {
                    if(expectedEditor.isEmpty() || !expectedEditor.equals(editorIdentity(node)))return false;
                    String existing=node.isShowingHintText()?"":String.valueOf(node.getText()==null?"":node.getText());
                    int start=node.getTextSelectionStart(), end=node.getTextSelectionEnd();
                    String value=start>=0 && end>=start && end<=existing.length()
                        ? existing.substring(0,start)+text+existing.substring(end) : existing+text;
                    Bundle args=new Bundle();args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,value);
                    return node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT,args);
                } finally {node.recycle();}
            });
    }
    public String gesture(String json,long token) throws Exception {
        long started=android.os.SystemClock.elapsedRealtime();
        try {return new JSONObject().put("applied",performGesture(json,token)).toString();}
        catch(Exception error) {
            Throwable cause=error;while(cause.getCause()!=null)cause=cause.getCause();
            if(cause instanceof PhoneService.ObservationChanged)return "{\"retry\":true}";
            if(cause instanceof InterruptedException)return "{\"cancelled\":true}";
            return new JSONObject().put("handoff",Runner.safeError(error)).put("diagnostic",cause.getClass().getSimpleName()).toString();
        } finally {RuntimeStats.event(service,"gesture",new JSONObject().put("elapsed_ms",android.os.SystemClock.elapsedRealtime()-started));}
    }
    private boolean sameWindow(String expected){try{return expected.equals(window());}catch(Exception error){return false;}}

    private boolean performGesture(String json,long token) throws Exception {
        JSONObject args=new JSONObject(json);
        long epoch=args.getLong("epoch");
        TaskDisplay target=secondary;
        return service.dispatchPixels(args,token,()->epoch==motionEpoch && target==secondary && sameWindow(args.optString("window")),target==null?0:target.id);
    }
}
