package org.phonedive.android;

import android.app.Instrumentation;
import android.content.Intent;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;
import android.os.SystemClock;
import org.json.JSONObject;
import org.json.JSONArray;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.lang.reflect.Field;
import java.util.concurrent.atomic.AtomicLong;

/** Independent device assertions, in a separate test APK. No test endpoint in the app. */
public final class DeviceTests extends Instrumentation {
    private Bundle arguments;
    private final StringBuilder checks = new StringBuilder();
    @Override public void onCreate(Bundle args) { super.onCreate(args); arguments=args; start(); }
    private void verify(boolean condition, String name) throws Exception {
        if (!condition) throw new Exception("FAIL " + name);
        checks.append("PASS ").append(name).append('\n');
        Bundle progress=new Bundle();progress.putString("stream","PASS " + name + "\n");sendStatus(1,progress);
    }
    private long token() throws Exception {
        Field f = Runner.class.getDeclaredField("generation"); f.setAccessible(true);
        return ((AtomicLong)f.get(null)).get();
    }
    private int node(PhoneService.Screen s, String word) throws Exception {
        JSONArray nodes = s.tree.getJSONArray("nodes");
        for (int i=0;i<nodes.length();i++) {
            JSONObject n=nodes.getJSONObject(i);
            if (n.getString("text").equals(word) || n.getString("description").equals(word)) return n.getInt("id");
        }
        throw new Exception("missing fixture node " + word);
    }
    private JSONObject action(String op, int id, String text) throws Exception {
        return new JSONObject().put("op",op).put("node",id).put("text",text).put("reason","device test")
            .put("x",0).put("y",0).put("x2",0).put("y2",0);
    }
    private void lab() throws Exception {
        getTargetContext().startActivity(new Intent(getTargetContext(),LabActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        Thread.sleep(1200);
        runOnMainSync(()->{
            LabActivity.current.scroller.scrollTo(0,0);
            LabActivity.current.editor.setText("");
            LabActivity.current.entered="";LabActivity.current.clicked=false;
        });
        Thread.sleep(300);
    }

    private android.view.accessibility.AccessibilityNodeInfo find(android.view.accessibility.AccessibilityNodeInfo root, String text, boolean toggle) {
        if (root==null) return null;
        android.graphics.Rect bounds=new android.graphics.Rect();root.getBoundsInScreen(bounds);
        if (root.isVisibleToUser() && !bounds.isEmpty() && ((toggle && root.isCheckable()) || (!toggle && (text.equals(String.valueOf(root.getText())) || text.equals(String.valueOf(root.getContentDescription()))))))
            return android.view.accessibility.AccessibilityNodeInfo.obtain(root);
        for(int i=0;i<root.getChildCount();i++) {
            android.view.accessibility.AccessibilityNodeInfo child=root.getChild(i);
            android.view.accessibility.AccessibilityNodeInfo match=find(child,text,toggle);
            if(child!=null)child.recycle();
            if(match!=null)return match;
        }
        return null;
    }
    private android.view.accessibility.AccessibilityNodeInfo ui(String text, boolean toggle) throws Exception {
        for(int i=0;i<25;i++) {
            android.view.accessibility.AccessibilityNodeInfo root=getUiAutomation(android.app.UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES).getRootInActiveWindow();
            android.view.accessibility.AccessibilityNodeInfo match=find(root,text,toggle);
            if(root!=null)root.recycle();
            if(match==null) {
                android.app.UiAutomation automation=getUiAutomation(android.app.UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES);
                android.accessibilityservice.AccessibilityServiceInfo info=automation.getServiceInfo();
                info.flags|=android.accessibilityservice.AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS;automation.setServiceInfo(info);
                for(android.view.accessibility.AccessibilityWindowInfo window:automation.getWindows()) {
                    android.view.accessibility.AccessibilityNodeInfo r=window.getRoot();
                    if(r!=null){match=find(r,text,toggle);r.recycle();}
                    window.recycle();if(match!=null)break;
                }
            }
            if(match!=null)return match;
            Thread.sleep(200);
        }
        throw new Exception("test setup UI missing: " + text);
    }
    private void press(android.view.accessibility.AccessibilityNodeInfo node) throws Exception {
        android.graphics.Rect r=new android.graphics.Rect();node.getBoundsInScreen(r);
        android.view.accessibility.AccessibilityNodeInfo target=android.view.accessibility.AccessibilityNodeInfo.obtain(node);node.recycle();
        for(int level=0;target!=null && level<8;level++) {
            if(target.isClickable() && target.performAction(android.view.accessibility.AccessibilityNodeInfo.ACTION_CLICK)) {
                target.recycle();Thread.sleep(700);return;
            }
            android.view.accessibility.AccessibilityNodeInfo parent=target.getParent();target.recycle();target=parent;
        }
        if(target!=null)target.recycle();
        if(r.isEmpty())throw new Exception("test setup UI not visible");
        android.app.UiAutomation automation=getUiAutomation(android.app.UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES);
        long time=SystemClock.uptimeMillis();
        android.view.MotionEvent down=android.view.MotionEvent.obtain(time,time,android.view.MotionEvent.ACTION_DOWN,r.centerX(),r.centerY(),0);
        down.setSource(android.view.InputDevice.SOURCE_TOUCHSCREEN);
        boolean ok=automation.injectInputEvent(down,true);Thread.sleep(80);
        android.view.MotionEvent up=android.view.MotionEvent.obtain(time,SystemClock.uptimeMillis(),android.view.MotionEvent.ACTION_UP,r.centerX(),r.centerY(),0);
        up.setSource(android.view.InputDevice.SOURCE_TOUCHSCREEN);
        ok=automation.injectInputEvent(up,true) && ok;down.recycle();up.recycle();
        if(!ok)throw new Exception("test setup UI touch failed");
        Thread.sleep(700);
    }
    private void rebindThroughSettings() throws Exception {
        getTargetContext().startActivity(new Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        Thread.sleep(800);
        android.view.accessibility.AccessibilityNodeInfo root=getUiAutomation(android.app.UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES).getRootInActiveWindow();
        android.view.accessibility.AccessibilityNodeInfo existing=find(root,"",true);
        if(root!=null)root.recycle();
        if(existing==null) {press(ui("PhoneDive 手机助手",false));Thread.sleep(500);}
        else existing.recycle();
        android.view.accessibility.AccessibilityNodeInfo toggle=ui("",true);
        if(toggle.isChecked()) {
            press(toggle);press(ui("Turn off",false));toggle=ui("",true);
        }
        press(toggle);press(ui("Allow",false));
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        try {
            if(arguments.getString("mode","").equals("configure-tts")) {
                configureTts(getTargetContext());result.putString("stream",checks.toString());finish(-1,result);return;
            }
            if(arguments.getString("mode","").equals("configure-model")) {
                configureModel(getTargetContext());result.putString("stream",checks.toString());finish(-1,result);return;
            }
            if(arguments.getString("setup","").equals("settings-ui"))rebindThroughSettings();
            long deadline = SystemClock.elapsedRealtime()+90000;
            while (PhoneService.instance==null && SystemClock.elapsedRealtime()<deadline) Thread.sleep(200);
            PhoneService service=PhoneService.instance;
            verify(service!=null,"accessibility service connected");
            service.runner.stop("开始设备测试");
            if(!com.chaquo.python.Python.isStarted())com.chaquo.python.Python.start(new com.chaquo.python.android.AndroidPlatform(getTargetContext()));
            com.chaquo.python.PyObject module=com.chaquo.python.Python.getInstance().getModule("phonedive_android");
            verify(module.get("Conversation").get("__module__").toString().equals("phonedive.native_session"),"APK imports exact desktop Conversation class");
            verify(module.get("Android").get("__module__").toString().equals("phonedive.native_android"),"APK imports exact desktop Android executor class");

            if (arguments.getString("mode","").equals("workspace-preview")) {
                DisplayChecks.preview(service,arguments,token());
                verify(true,"secondary capture through app switch, hidden feed empty and task running");
            } else if (arguments.getString("mode","").equals("pixel-adapter")) {
                nativeAdapter(service);
            } else if (arguments.getString("mode","").equals("ui-preview")) {
                preview(service);
            } else if (arguments.getString("mode","").equals("quiet-voice")) {
                new QuietVoiceTests(this,service,arguments).run();
            } else if (arguments.getString("mode","").equals("cloud")) {
                cloud(service);
            } else {
                lab();
                try (PhoneService.Screen s=service.observe()) {
                    verify(s.owner.equals("org.phonedive.android"),"foreground tree package");
                    verify(s.image.getWidth()>100 && s.image.getHeight()>100,"public API screenshot dimensions");
                    java.util.Set<Integer> colors=new java.util.HashSet<>();
                    for(int y=10;y<s.image.getHeight();y+=17)for(int x=10;x<s.image.getWidth();x+=19)colors.add(s.image.getPixel(x,y));
                    verify(colors.size()>8,"screenshot has rendered content");
                    try(PhoneService.Screen fresh=service.observe()) {
                        JSONObject click=action("click",node(s,"核对文字"),"");
                        android.graphics.Bitmap immutable=fresh.image;
                        fresh.image=immutable.copy(android.graphics.Bitmap.Config.ARGB_8888,true);immutable.recycle();
                        fresh.image.eraseColor(android.graphics.Color.MAGENTA);
                        verify(!PhoneService.same(s,fresh),"animated image invalidates coordinate proposals");
                        verify(PhoneService.freshAction(click,s,fresh)!=null,"unchanged node survives unrelated image animation");
                        verify(PhoneService.freshAction(action("tap",-1,""),s,fresh)==null,"coordinate action rejected on changed image");
                        fresh.owner="different.app";
                        verify(PhoneService.freshAction(click,s,fresh)==null,"node proposal rejected after foreground app change");
                        fresh.owner=s.owner;
                        int target=node(fresh,"核对文字");
                        JSONObject row=fresh.tree.getJSONArray("nodes").getJSONObject(target);
                        String text=row.getString("text");row.put("text","changed target");
                        verify(PhoneService.freshAction(click,s,fresh)==null,"changed target label rejected despite stable node identity");
                        row.put("text",text);
                        String context=fresh.contexts.get(target);fresh.contexts.set(target,"changed parent");
                        verify(PhoneService.freshAction(click,s,fresh)==null,"changed target ancestry rejected");
                        fresh.contexts.set(target,context);
                    }
                    verify(service.execute(action("input",node(s,"测试中文输入"),"你好小溜 Android 123"),s,token()),"Chinese ACTION_SET_TEXT accepted");
                }
                Thread.sleep(400);
                try (PhoneService.Screen s=service.observe()) {
                    verify(s.tree.toString().contains("你好小溜 Android 123"),"Chinese text read back in fresh tree");
                    verify(service.execute(action("click",node(s,"核对文字"),""),s,token()),"node click accepted");
                }
                Thread.sleep(400);
                verify(LabActivity.current.clicked && LabActivity.current.entered.equals("你好小溜 Android 123"),"click changed real activity state with exact input");
                try (PhoneService.Screen s=service.observe()) {
                    android.graphics.Rect r=new android.graphics.Rect(); s.nodes.get(node(s,"长按测试")).getBoundsInScreen(r);
                    JSONObject a=action("long_press",-1,"").put("x",r.centerX()*1000/s.image.getWidth()).put("y",r.centerY()*1000/s.image.getHeight());
                    verify(service.gesture(a,s,token()),"long press gesture completed");
                }
                verify(LabActivity.current.held,"long press changed activity state");
                try (PhoneService.Screen s=service.observe()) {
                    verify(service.gesture(action("swipe",-1,"").put("x",500).put("y",850).put("x2",500).put("y2",350),s,token()),"swipe gesture completed");
                }
                Thread.sleep(450);
                verify(LabActivity.current.scrollY>100,"swipe changed scroll position");
                try (PhoneService.Screen s=service.observe()) {
                    verify(service.execute(action("home",-1,""),s,token()),"global home accepted");
                }
                Thread.sleep(700);
                try (PhoneService.Screen s=service.observe()) {
                    verify(!s.owner.equals("org.phonedive.android"),"observed other application after home");
                    verify(service.execute(action("launch",-1,"com.android.settings"),s,token()),"launch other app accepted");
                }
                Thread.sleep(900);
                try (PhoneService.Screen s=service.observe()) {
                    verify(s.owner.equals("com.android.settings"),"Settings app tree and screenshot observed");
                    verify(service.execute(action("back",-1,""),s,token()),"global back accepted");
                }
                lab();
                try (PhoneService.Screen s=service.observe()) {
                    int editable=node(s,"测试中文输入");
                    long stale=token(); service.runner.stop("停止测试");
                    boolean rejected=false;
                    try {service.execute(action("input",editable,"must not appear"),s,stale);}
                    catch (Exception e) {Throwable cause=e;while(cause.getCause()!=null)cause=cause.getCause();rejected=cause instanceof InterruptedException;}
                    verify(rejected,"old generation rejected before dispatch");
                }
                try (PhoneService.Screen s=service.observe()) {
                    verify(!s.tree.toString().contains("must not appear"),"cancelled input absent from fresh screen");
                }
                runOnMainSync(()->LabActivity.current.editor.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD));
                Thread.sleep(400);
                boolean privateBlocked=false;
                try(PhoneService.Screen s=service.observe()){
                    StringBuilder debug=new StringBuilder("Password fixture observed owner=").append(s.owner)
                        .append(" activityInputType=").append(LabActivity.current.editor.getInputType()).append(" shown=").append(LabActivity.current.editor.isShown());
                    for(android.view.accessibility.AccessibilityNodeInfo n:s.nodes)if(n.isEditable())debug.append(" nodeInputType=").append(n.getInputType()).append(" password=").append(n.isPassword());
                    Bundle d=new Bundle();d.putString("stream",debug.toString()+"\n");sendStatus(1,d);
                }catch(Exception e){privateBlocked=Runner.safeError(e).contains("密码");Bundle d=new Bundle();d.putString("stream","Password fixture rejection="+Runner.safeError(e)+"\n");sendStatus(1,d);}
                verify(privateBlocked,"password page blocked before model upload");
                runOnMainSync(()->LabActivity.current.editor.setInputType(android.text.InputType.TYPE_CLASS_TEXT));
                runOnMainSync(()->LabActivity.current.getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE));
                Thread.sleep(500);
                boolean secureBlocked=false;
                try(PhoneService.Screen s=service.observe()){}catch(Exception e){secureBlocked=Runner.safeError(e).startsWith("截图");}
                verify(secureBlocked,"FLAG_SECURE screenshot rejected without fallback");
                runOnMainSync(()->LabActivity.current.getWindow().clearFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE));
                nativeAdapter(service);
                android.content.SharedPreferences prefs=getTargetContext().getSharedPreferences("settings",0);
                long oldQuiet=prefs.getLong("quietUntil",0);boolean oldSpeak=prefs.getBoolean("speakReplies",true);
                prefs.edit().putLong("quietUntil",System.currentTimeMillis()+3600000).putBoolean("speakReplies",true).commit();
                PhoneService.mainVisible=true;
                long quietEpoch=service.speech.reserve(new Object());
                verify(service.speech.quiet() && !service.speech.begin(quietEpoch,24000),"quiet period rejects playback before AudioTrack creation");
                service.speech.stop();
                verify(!service.speech.begin(quietEpoch,24000),"stale speech epoch cannot restart playback");
                PhoneService.mainVisible=false;prefs.edit().putLong("quietUntil",oldQuiet).putBoolean("speakReplies",oldSpeak).commit();
                CharSequence styled=AnswerText.render("版本是 **15**。\n\n- 未修改设置");
                verify(styled.toString().equals("版本是 15。\n\n• 未修改设置") && ((android.text.Spanned)styled).getSpans(0,styled.length(),android.text.style.StyleSpan.class).length==1,
                    "answer renders emphasis and list without raw Markdown markers");
                Vault.save(getTargetContext(),"fixture-secret-only");
                verify(Vault.load(getTargetContext()).equals("fixture-secret-only"),"Android Keystore credential roundtrip");
                getTargetContext().getSharedPreferences("vault",0).edit().clear().commit();
                if (!arguments.getString("keyFile", "").isEmpty()) cloud(service);
            }
            result.putString("stream",checks.toString()); finish(-1,result);
        } catch (Exception e) {
            result.putString("stream",checks + "FAILED: " + e.getClass().getSimpleName() + ": " + e.getMessage()); finish(0,result);
        }
    }

    private void preview(PhoneService service) throws Exception {
        String state=arguments.getString("state","voice");
        Runner.feedback=state.equals("working")?"已找到目标页面，正在核对信息。":"";
        Runner.heard=state.equals("result")?"查看 Android 版本，只读，不修改设置。":"";
        Runner.answer=state.equals("result")?"这台手机运行 Android 15。\n\n已核对系统版本，没有修改任何设置。":"";
        Runner.answerKind=state.equals("result")?"answer":"";
        Runner.listening=state.equals("voice") || state.equals("standby") || state.equals("speaking");Runner.voiceReady=Runner.listening;Runner.wakeStandby=state.equals("standby");Runner.speaking=state.equals("speaking");
        Runner.running=state.equals("working") || state.equals("overlay");Runner.status=Runner.listening?"正在听":Runner.running?"正在查看屏幕…":"已完成";
        if(state.equals("overlay"))lab();else testPreviewActivity();service.overlay(true);service.glow(Runner.running);
        try{for(int i=0;i<150;i++){Runner.audioLevel=new float[]{0,.1f,.3f,.6f,.8f,.4f,.2f,0}[i%8];Runner.audioAt=SystemClock.elapsedRealtime();Runner.outputLevel=Runner.audioLevel;Runner.outputAt=Runner.audioAt;Thread.sleep(200);}}
        finally{Runner.listening=false;Runner.voiceReady=false;Runner.wakeStandby=false;Runner.speaking=false;Runner.running=false;Runner.audioLevel=0;Runner.outputLevel=0;service.glow(false);service.overlay(false);}
        verify(!VoiceService.active(),"visual preview never opens microphone or audio output");
    }
    private void testPreviewActivity(){getTargetContext().startActivity(new Intent(getTargetContext(),MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));}

    private void nativeAdapter(PhoneService service) throws Exception {
        lab();
        NativeHost host=new NativeHost(service);
        JSONObject capture=new JSONObject(host.capture());
        String window=capture.getString("window");
        verify(window.equals(host.window()),"native frame binds current window identity");
        android.graphics.Bitmap captured=android.graphics.BitmapFactory.decodeByteArray(android.util.Base64.decode(capture.getString("image"),android.util.Base64.DEFAULT),0,android.util.Base64.decode(capture.getString("image"),android.util.Base64.DEFAULT).length);
        verify(Math.max(captured.getWidth(),captured.getHeight())<=1280,"production capture uses desktop 1280 pixel frame budget");
        verify(!capture.has("rows"),"production capture contains pixels without accessibility tree");
        NativeHost.FramePacket packet=host.captureFrame();JSONObject meta=new JSONObject(packet.metadata);
        verify(meta.getString("format").equals("RGBA") && packet.pixels.length==meta.getInt("width")*meta.getInt("height")*4,
            "native engine receives complete raw RGBA frame without JPEG/base64");
        android.graphics.Bitmap color=android.graphics.Bitmap.createBitmap(1,1,android.graphics.Bitmap.Config.ARGB_8888);
        color.eraseColor(0xff117be7);java.nio.ByteBuffer bytes=java.nio.ByteBuffer.allocate(4);color.copyPixelsToBuffer(bytes);color.recycle();
        verify((bytes.array()[0]&255)==17 && (bytes.array()[1]&255)==123 && (bytes.array()[2]&255)==231 && (bytes.array()[3]&255)==255,
            "Android bitmap byte order matches Python RGBA decoder");
        for(int i=0;i<8;i++)verify(new JSONObject(host.capture()).has("image"),"continuous pixel capture "+i+" succeeds without tree audit");
        JSONObject proposal;
        try(PhoneService.Screen screen=service.observe()) {
            android.graphics.Rect r=new android.graphics.Rect();
            screen.nodes.get(node(screen,"核对文字")).getBoundsInScreen(r);
            proposal=new JSONObject().put("size",new JSONArray().put(captured.getWidth()).put(captured.getHeight()))
                .put("start",new JSONArray().put(r.centerX()*(captured.getWidth()-1.0)/(screen.image.getWidth()-1)).put(r.centerY()*(captured.getHeight()-1.0)/(screen.image.getHeight()-1))).put("end",JSONObject.NULL)
                .put("hold",0).put("epoch",0).put("window",window);
        }
        JSONObject wrong=new JSONObject(proposal.toString()).put("window","different.app/0");
        verify(new JSONObject(host.gesture(wrong.toString(),token())).optBoolean("cancelled") && !LabActivity.current.clicked,
            "native adapter rejects changed window before touch");
        host.cancelMotion(1);
        verify(new JSONObject(host.gesture(proposal.toString(),token())).optBoolean("cancelled") && !LabActivity.current.clicked,
            "native adapter rejects revoked gesture epoch");
        service.glow(true);Thread.sleep(300);
        verify(host.window().equals(window),"compact assistant indicator does not take foreground window or input focus");
        proposal.put("epoch",1);
        verify(new JSONObject(host.gesture(proposal.toString(),token())).optBoolean("applied") && LabActivity.current.clicked,
            "native pixel gesture changes actual fixture state");
        service.glow(false);
        // A real button remains clickable even when the assistant stop capsule covers it.
        Runner.running=true;service.overlay(true);Thread.sleep(200);
        java.lang.reflect.Field overlayField=PhoneService.class.getDeclaredField("overlay");overlayField.setAccessible(true);
        android.view.View floating=(android.view.View)overlayField.get(service);
        verify(floating.getWidth()<=Design.dp(service,96) && floating.getHeight()<=Design.dp(service,48),"floating indicator stays within compact 96 by 48 dp budget");
        android.graphics.Rect button=new android.graphics.Rect();
        try(PhoneService.Screen screen=service.observe()){screen.nodes.get(node(screen,"核对文字")).getBoundsInScreen(button);}
        service.onMain(()->{android.view.WindowManager.LayoutParams layout=(android.view.WindowManager.LayoutParams)floating.getLayoutParams();int[] at=new int[2];floating.getLocationOnScreen(at);layout.y+=button.centerY()-(at[1]+floating.getHeight()/2);service.getSystemService(android.view.WindowManager.class).updateViewLayout(floating,layout);return true;});
        Thread.sleep(200);int[] at=new int[2];service.onMain(()->{floating.getLocationOnScreen(at);LabActivity.current.clicked=false;return true;});
        proposal.put("start",new JSONArray().put((at[0]+floating.getWidth()-Design.dp(service,24))*(captured.getWidth()-1.0)/(service.getResources().getDisplayMetrics().widthPixels-1)).put(button.centerY()*(captured.getHeight()-1.0)/(service.getResources().getDisplayMetrics().heightPixels-1)));
        JSONObject overlapResult=new JSONObject(host.gesture(proposal.toString(),token()));
        int[] afterAt=new int[2];service.onMain(()->{floating.getLocationOnScreen(afterAt);return true;});android.graphics.Point real=new android.graphics.Point();service.getSystemService(android.hardware.display.DisplayManager.class).getDisplay(0).getRealSize(real);
        Bundle overlapDebug=new Bundle();overlapDebug.putString("stream","Overlap diagnostic: "+overlapResult+" clicked="+LabActivity.current.clicked+" running="+Runner.running+" after="+afterAt[0]+","+afterAt[1]+" real="+real+" visibility="+floating.getVisibility()+" status="+Runner.status+" proposal="+proposal+" metrics="+service.getResources().getDisplayMetrics()+" button="+button.toShortString()+" overlay="+at[0]+","+at[1]+" size="+floating.getWidth()+","+floating.getHeight()+"\n");sendStatus(1,overlapDebug);
        verify(overlapResult.optBoolean("applied") && LabActivity.current.clicked && Runner.running,
            "AI gesture passes through overlapping floating stop without ending session");
        Runner.running=false;service.overlay(false);
        runOnMainSync(()->LabActivity.current.editor.requestFocus());
        Thread.sleep(250);
        verify(new JSONObject(host.editor()).has("identity"),"native adapter binds focused editable identity");
        verify(host.input("原生适配中文核对",token()),"native adapter accepts focused Chinese input");
        Thread.sleep(300);
        verify(service.onMain(()->LabActivity.current.editor.getText().toString()).equals("原生适配中文核对"),
            "native adapter Chinese input exact readback");
        Vault.save(getTargetContext(),"asr","fixture-asr-only");
        verify(Vault.load(getTargetContext(),"asr").equals("fixture-asr-only"),"separate encrypted ASR credential roundtrip");
    }

    // Explicit configuration helper in the removable test APK only. Never clears Vault.
    private void configureTts(android.content.Context context) throws Exception {
        // Test-APK only: stage through run-as stdin, never shell arguments or shared storage.
        java.io.File staged=new java.io.File(context.getFilesDir(),"tts-setup.json");
        JSONObject config;
        try {config=new JSONObject(new String(java.nio.file.Files.readAllBytes(staged.toPath()),java.nio.charset.StandardCharsets.UTF_8));}
        finally {staged.delete();}
        String key=config.getString("key"),speaker=config.getString("speaker");
        verify(!key.isEmpty() && !speaker.isEmpty(),"TTS setup has credential and selected voice");
        android.content.SharedPreferences vault=context.getSharedPreferences("vault",0),prefs=context.getSharedPreferences("settings",0);
        String oldASR=vault.getString("asr",""),oldModel=prefs.getString("modelProvider","");
        Vault.save(context,"tts",key);
        verify(prefs.edit().putString("ttsProvider","doubao").putString("ttsModel","doubao-seed-tts-3.0")
            .putString("ttsVoice",speaker).putString("ttsClonedVoice",speaker).putBoolean("speakReplies",true)
            .putLong("quietUntil",Math.max(config.getLong("quietUntil"),prefs.getLong("quietUntil",0))).commit(),"TTS 3.0 configuration persisted");
        verify(Vault.load(context,"tts").equals(key),"TTS key encrypted roundtrip");
        verify(oldASR.equals(vault.getString("asr","")) && oldModel.equals(prefs.getString("modelProvider","")),"ASR and planner configuration preserved");
        verify(new SpeechOutput(context).quiet() && !VoiceService.active(),"quiet period active without microphone");
        if(!com.chaquo.python.Python.isStarted())com.chaquo.python.Python.start(new com.chaquo.python.android.AndroidPlatform(context));
        String report=com.chaquo.python.Python.getInstance().getModule("phonedive_diagnostics").callAttr("speech_probe",Vault.load(context,"tts"),speaker,"doubao-seed-tts-3.0",new java.io.File(context.getFilesDir(),"tts3-probe.wav").getAbsolutePath(),config.getString("text")).toString();
        verify(new JSONObject(report).getLong("pcm_bytes")>0,"actual Android TTS 3.0 returned PCM to silent file sink");
        verify(new SpeechOutput(context).quiet() && !VoiceService.active(),"silent probe did not open microphone or playback");
        Bundle progress=new Bundle();progress.putString("stream",report+"\n");sendStatus(1,progress);key="";
    }

    private void configureModel(android.content.Context context) throws Exception {
        String path=arguments.getString("keyFile","");
        if(!path.matches("/data/local/tmp/phonedive-[a-z0-9-]+\\.key"))throw new Exception("invalid private key fixture path");
        String key;
        try(ParcelFileDescriptor fd=getUiAutomation(android.app.UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES).executeShellCommand("cat "+path);
            InputStream input=new ParcelFileDescriptor.AutoCloseInputStream(fd)) {
            ByteArrayOutputStream data=new ByteArrayOutputStream();byte[] buffer=new byte[4096];int n;
            while((n=input.read(buffer))!=-1)data.write(buffer,0,n);key=data.toString("UTF-8").trim();
        }
        if(key.isEmpty())throw new Exception("missing private credential fixture");
        android.content.SharedPreferences vault=context.getSharedPreferences("vault",0);
        String oldOpenAI=vault.getString("key",""),oldASR=vault.getString("asr","");
        Vault.save(context,"deepseek",key);
        context.getSharedPreferences("settings",0).edit().putString("modelProvider","deepseek").commit();
        verify(Vault.load(context,"deepseek").equals(key),"official DeepSeek credential encrypted roundtrip");
        verify(oldOpenAI.equals(vault.getString("key","")) && oldASR.equals(vault.getString("asr","")),"OpenAI and voice credentials preserved");
        verify(context.getSharedPreferences("settings",0).getString("modelProvider","").equals("deepseek"),"model selection saved as official DeepSeek");
        key="";
    }

    private void cloud(PhoneService service) throws Exception {
        // Credential staging is test-harness only. The app has no shell or import endpoint.
        String path=arguments.getString("keyFile","");
        if (!path.matches("/data/local/tmp/phonedive-[a-z0-9-]+\\.key")) throw new Exception("invalid private key fixture path");
        String key;
        try (ParcelFileDescriptor fd=getUiAutomation(android.app.UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES).executeShellCommand("cat " + path);
             InputStream input=new ParcelFileDescriptor.AutoCloseInputStream(fd)) {
            ByteArrayOutputStream bytes=new ByteArrayOutputStream(); byte[] buffer=new byte[4096]; int n;
            while((n=input.read(buffer))!=-1)bytes.write(buffer,0,n);
            key=bytes.toString("UTF-8").trim();
        }
        if(key.isEmpty())throw new Exception("missing private credential fixture");
        Vault.save(getTargetContext(),key);
        getTargetContext().getSharedPreferences("settings",0).edit()
            .putString("model",arguments.getString("model","gpt-6.1-terra"))
            .putBoolean("consent",true).commit();
        lab();
        service.runner.start("当前在能力测试页。请在测试中文输入框输入“安卓自主运行验证”，点击核对文字，读回已核对的文字，然后完成。不要打开其他应用。");
        long until=SystemClock.elapsedRealtime()+150000;
        while(Runner.running && SystemClock.elapsedRealtime()<until)Thread.sleep(500);
        verify(!Runner.running,"phone-run cloud task ended without host interaction");
        verify(LabActivity.current != null && LabActivity.current.clicked
            && LabActivity.current.entered.equals("安卓自主运行验证"),"real model drove Chinese input and click on device");
        verify(Runner.answerKind.equals("answer") && !Runner.answer.isEmpty(),"model verified result from subsequent observation");
        Bundle trace=new Bundle();trace.putString("stream","Fixture model trace:\n" + Runner.transcript + "\n");sendStatus(1,trace);
        // Read-only real system-app task. No host actions are used between start and result.
        service.runner.start("打开系统设置，找到关于手机，查看并告诉我 Android 版本。只读取，不修改任何设置，读到后完成。");
        until=SystemClock.elapsedRealtime()+180000;
        while(Runner.running && SystemClock.elapsedRealtime()<until)Thread.sleep(500);
        verify(!Runner.running && Runner.answerKind.equals("answer") && !Runner.answer.isEmpty(),"real model completed read-only Settings task");
        try(PhoneService.Screen s=service.observe()) {
            verify(s.owner.equals("com.android.settings"),"real model left verified system app foreground");
            verify(Runner.answer.contains(android.os.Build.VERSION.RELEASE),"reported Android version matches independent OS value");
        }
        lab();
        service.runner.start("输入“不能出现的旧动作”并点击核对文字。");
        until=SystemClock.elapsedRealtime()+10000;
        while(Runner.running && !Runner.status.contains("规划下一步") && SystemClock.elapsedRealtime()<until)Thread.sleep(50);
        press(ui("暂停助手并接管",false));
        Thread.sleep(1500);
        verify(!Runner.running && LabActivity.current.entered.isEmpty(),"visible overlay stopped pending model work before input");
        if(!arguments.getString("keepKey", "").equals("true"))
            getTargetContext().getSharedPreferences("vault",0).edit().clear().commit();
    }
}
