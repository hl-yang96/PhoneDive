package org.phonedive.android;

import android.app.*;
import android.content.*;
import android.graphics.PixelFormat;
import android.hardware.display.*;
import android.media.ImageReader;
import android.os.Bundle;

/** Reports secondary activity admission without starting or interacting with any third-party app. */
public final class DisplayChecks extends Instrumentation {
    private Bundle options;
    @Override public void onCreate(Bundle args){super.onCreate(args);options=args;start();}
    // Uses a real secondary Clock on an emulator. No network, microphone or gestures on display 0.
    static void preview(PhoneService service,Bundle options,long token)throws Exception{
        NativeHost host=new NativeHost(service);
        host.selectDisplay(true,token);
        String win=host.window();
        if(!android.os.Build.MODEL.contains("sdk_gphone") || !win.contains("com.google.android.deskclock"))
            throw new AssertionError("Clock emulator fixture only");
        SharedPreferences prefs=service.getSharedPreferences("settings",0);
        boolean old=prefs.getBoolean("backgroundExecution",false);
        try{
            prefs.edit().putBoolean("backgroundExecution",true).commit();
            Runner.heard="看看现在几点，再打开秒表";
            Runner.running=true;
            Runner.publish("正在查看时钟");
            Intent main=new Intent(service,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            service.startActivity(main);
            Thread.sleep(1100);
            for(int i=0;i<30;i++){
                if(i==11){
                    service.startActivity(new Intent(android.provider.Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                    Thread.sleep(950);
                    if(PhoneService.mainVisible)throw new AssertionError("main did not pause");
                }
                if(i==19){
                    service.startActivity(main);Thread.sleep(850);
                    Runner.publish("正在核对结果");
                }
                NativeHost.FramePacket packet=host.captureFrame();
                if(!new org.json.JSONObject(packet.metadata).optString("source").startsWith("secondary-") || packet.pixels==null)
                    throw new AssertionError("not a secondary frame");
                if(!Runner.running || !host.window().contains("com.google.android.deskclock"))
                    throw new AssertionError("interrupted or wrong display");
                if(i>=11 && i<19 && service.preview.take()!=null)throw new AssertionError("retained hidden frame");
                if(i==14 && options.containsKey("tap")){
                    String[] pos=options.getString("tap").split(",");
                    org.json.JSONObject req=new org.json.JSONObject().put("window",host.window()).put("epoch",0)
                        .put("size",new org.json.JSONArray("[576,1280]"))
                        .put("start",new org.json.JSONArray().put(Integer.parseInt(pos[0])).put(Integer.parseInt(pos[1])));
                    if(!new org.json.JSONObject(host.gesture(req.toString(),token)).optBoolean("applied"))
                        throw new AssertionError("secondary action failed");
                }
                if(i==25 && !PhoneService.mainVisible)throw new AssertionError("main did not resume");
                Thread.sleep(440);
            }
        }finally{
            prefs.edit().putBoolean("backgroundExecution",old).commit();
            Runner.running=false;Runner.heard="";service.preview.bind(null);service.secondaryActive=false;
        }
    }
    private void inspect() throws Exception {
        for(int i=0;PhoneService.instance==null && i<100;i++)Thread.sleep(100);
        PhoneService service=PhoneService.instance;
        if(service==null)throw new AssertionError("Service is not bound");
        java.lang.reflect.Field f=Runner.class.getDeclaredField("generation");
        f.setAccessible(true);long token=((java.util.concurrent.atomic.AtomicLong)f.get(null)).get();
        NativeHost host=new NativeHost(service);
        String display=host.selectDisplay(true,token);
        String win=host.window();
        if(!win.contains("/"+display+":"))throw new AssertionError("Wrong display");
        if(!win.contains("com.google.android.deskclock") && !win.contains("org.phonedive.android"))
            throw new AssertionError("Expected clock or app on secondary");
        String result="capture";
        if(options.containsKey("agent")){
            if(!android.os.Build.FINGERPRINT.contains("generic") && !android.os.Build.MODEL.contains("sdk_gphone"))throw new AssertionError("emulator fixture only");
            java.io.File file=new java.io.File(service.getCacheDir(),"secondary-test.credential");
            String key=new String(java.nio.file.Files.readAllBytes(file.toPath()),java.nio.charset.StandardCharsets.UTF_8).trim();
            if(!file.delete() || key.isEmpty())throw new AssertionError("credential unavailable");
            if(!com.chaquo.python.Python.isStarted())com.chaquo.python.Python.start(new com.chaquo.python.android.AndroidPlatform(service));
            android.content.SharedPreferences prefs=service.getSharedPreferences("settings",0);
            String old=prefs.getString("modelProvider",null);
            com.chaquo.python.PyObject engine=null;
            try{
                prefs.edit().putString("modelProvider","deepseek").commit();
                Runner.answerKind="";Runner.answer="";
                engine=com.chaquo.python.Python.getInstance().getModule("phonedive_android").callAttr("Engine",host,key,token);
                key="";
                engine.callAttr("update","在后台执行，只在当前时钟应用中，切换到底部 Clock 时钟页，告诉我屏幕显示几点。不要设置闹钟，不要启动计时，不打开其他应用。",true,true);
                long deadline=android.os.SystemClock.elapsedRealtime()+45000;
                while(Runner.answerKind.isEmpty() && android.os.SystemClock.elapsedRealtime()<deadline)Thread.sleep(100);
                result="engine "+Runner.answerKind+" "+Runner.answer;
            }finally{
                if(engine!=null)engine.callAttr("close");
                prefs.edit().putString("modelProvider",old).commit();
            }
        }
        if(options.containsKey("disconnect")){
            Bundle ready=new Bundle();ready.putString("stream","BOUND "+win+"\n");sendStatus(1,ready);
            for(int i=0;i<120;i++){
                try{host.window();}catch(Exception lost){
                    try{host.capture();throw new AssertionError("capture fell through to primary");}catch(Exception expected){}
                    Bundle ok=new Bundle();ok.putString("stream","PASS lost display rejected capture\n");finish(-1,ok);return;
                }
                Thread.sleep(100);
            }
            throw new AssertionError("display still online");
        }
        if(options.containsKey("tap")){
            String[] xy=options.getString("tap").split(",");
            org.json.JSONObject args=new org.json.JSONObject().put("window",win).put("epoch",0)
                .put("size",new org.json.JSONArray("[576,1280]"))
                .put("start",new org.json.JSONArray().put(Integer.parseInt(xy[0])).put(Integer.parseInt(xy[1])));
            result=host.gesture(args.toString(),token);Thread.sleep(700);
        }
        if(options.containsKey("launch")){
            String pkg="org.phonedive.android";
            result="launch "+host.launch(host.resolve(pkg),token,win);Thread.sleep(1200);
        }
        org.json.JSONObject meta=new org.json.JSONObject(host.capture());
        if(!meta.optString("source").startsWith("secondary-"))throw new AssertionError("No secondary frame "+meta.optString("handoff"));
        try(java.io.FileOutputStream out=new java.io.FileOutputStream(new java.io.File(service.getCacheDir(),"secondary.jpg"))){
            out.write(android.util.Base64.decode(meta.getString("image"),android.util.Base64.NO_WRAP));
        }
        Bundle report=new Bundle();
        report.putString("stream","PASS "+display+" window="+win+" action="+result+" frame="+meta.getInt("width")+"x"+meta.getInt("height")+"\n");
        finish(-1,report);
    }
    @Override public void onStart(){
        Bundle report=new Bundle();
        if(options.containsKey("inspect")){
            try{inspect();}catch(Throwable e){report.putString("stream","FAIL "+e.toString());finish(0,report);}
            return;
        }
        Context ctx=getTargetContext();
        try(ImageReader reader=ImageReader.newInstance(576,1280,PixelFormat.RGBA_8888,3)){
            VirtualDisplay display=ctx.getSystemService(DisplayManager.class).createVirtualDisplay("PhoneDive check",576,1280,224,
                reader.getSurface(),DisplayManager.VIRTUAL_DISPLAY_FLAG_PUBLIC | DisplayManager.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY | DisplayManager.VIRTUAL_DISPLAY_FLAG_PRESENTATION);
            try {
                int id=display.getDisplay().getDisplayId();
                if(id<=0)throw new AssertionError("no secondary display");
                Thread.sleep(600);
                StringBuilder checks=new StringBuilder("display " + id + " active=" + display.getDisplay().isValid()+" flags="+display.getDisplay().getFlags()+"\n");
                for(String pkg:new String[]{ctx.getPackageName(),"com.android.settings","com.google.android.deskclock","com.google.android.calendar"}){
                    Intent launch=ctx.getPackageManager().getLaunchIntentForPackage(pkg);
                    if(launch!=null)checks.append(pkg).append(" allowed=").append(ctx.getSystemService(ActivityManager.class)
                        .isActivityStartAllowedOnDisplay(ctx,id,launch)).append("\n");
                }
                report.putString("stream",checks.toString());
            }finally{display.release();}
            finish(-1,report);
        }catch(Throwable error){report.putString("stream",error.toString());finish(0,report);}
    }
}
