package org.phonedive.android;

import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.*;
import android.provider.Settings;
import android.text.*;
import android.view.*;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;

/** A focused assistant workspace: conversation first, controls within reach. */
public final class MainActivity extends Activity {
    private LinearLayout root,body,hero,conversation,answerBlock,progress;
    private ScrollView scroll;
    private TextView connection,headline,subtitle,userMessage,answer,answerLabel,progressText,voiceHint,model,stageFeedback;
    private EditText task;
    private FrameLayout send;
    private AssistantOrb presence;
    private LinearLayout active;
    private WorkspacePreview preview;
    private Design.VoiceWave voiceWave;
    private View pause;
    private final Handler handler=new Handler(Looper.getMainLooper());
    private boolean keyboardOpen, pendingStandby;
    private long homeDeadline, inputDeadline;
    private TextView callButton, standbyButton, primaryMode, secondaryMode;
    private TextView editingHint;
    private String appVersion(){try{return getPackageManager().getPackageInfo(getPackageName(),0).versionName;}catch(Exception ignored){return "";}}
    private int dp(float n){return Design.dp(this,n);}
    private final Runnable refresh=new Runnable(){public void run(){render();handler.postDelayed(this,300);}};
    private TextView text(String value,int size,int color){
        TextView v=new TextView(this);v.setText(value);v.setTextSize(size);v.setTextColor(color);
        v.setFontFeatureSettings("kern");v.setIncludeFontPadding(false);v.setLineSpacing(dp(3),1);
        v.setSoundEffectsEnabled(false);return v;
    }
    private LinearLayout vertical(){LinearLayout v=new LinearLayout(this);v.setOrientation(LinearLayout.VERTICAL);v.setClipChildren(false);v.setClipToPadding(false);return v;}
    private LinearLayout row(){LinearLayout v=new LinearLayout(this);v.setGravity(Gravity.CENTER_VERTICAL);v.setClipChildren(false);v.setClipToPadding(false);return v;}
    private void gap(LinearLayout parent,int h){parent.addView(new Space(this),new LinearLayout.LayoutParams(1,dp(h)));}
    private void margin(View view,int top){LinearLayout.LayoutParams p=(LinearLayout.LayoutParams)view.getLayoutParams();p.topMargin=dp(top);view.setLayoutParams(p);}
    private FrameLayout icon(String kind,String description,int fill,int color,View.OnClickListener action){
        FrameLayout hit=new FrameLayout(this);hit.setBackground(Design.touch(this,fill,24,false));hit.setContentDescription(description);hit.setSoundEffectsEnabled(false);
        hit.addView(new Design.Icon(this,kind,color),new FrameLayout.LayoutParams(-1,-1));hit.setOnClickListener(action);
        hit.setLayoutParams(new LinearLayout.LayoutParams(dp(48),dp(48)));return hit;
    }
    @Override public void onCreate(Bundle state){
        super.onCreate(state);pendingStandby=state!=null && state.getBoolean("pendingStandby");getWindow().setDecorFitsSystemWindows(false);
        android.content.SharedPreferences prefs=getSharedPreferences("settings",0);
        if("你好豆包".equals(prefs.getString("wakePhrase","")))prefs.edit().putString("wakePhrase","你好豆姐").apply();
        getWindow().setStatusBarColor(Color.TRANSPARENT);getWindow().setNavigationBarColor(Color.TRANSPARENT);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_NOTHING);
        getWindow().getDecorView().setSoundEffectsEnabled(false);
        root=vertical();root.setClipChildren(true);root.setBackground(new android.graphics.drawable.GradientDrawable(android.graphics.drawable.GradientDrawable.Orientation.TL_BR,new int[]{0xfff9fbff,0xffeaeafe,0xffe0f5f4}));root.setFocusableInTouchMode(true);setContentView(root);
        root.setOnApplyWindowInsetsListener((v,insets)->{android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars());android.graphics.Insets ime=insets.getInsets(WindowInsets.Type.ime());keyboardOpen=ime.bottom>bars.bottom;root.setPadding(bars.left,bars.top,bars.right,Math.max(bars.bottom,ime.bottom));if(voiceWave!=null)render();return insets;});
        getWindow().getDecorView().post(()->getWindow().getInsetsController().setSystemBarsAppearance(WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS|WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS,WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS|WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS));
        LinearLayout header=row();header.setPadding(dp(22),dp(12),dp(14),dp(8));
        TextView brand=text("豆姐",23,Design.INK);brand.setTypeface(Typeface.create("sans-serif-medium",0));brand.setLetterSpacing(-.035f);header.addView(brand,new LinearLayout.LayoutParams(0,-2,1));
        connection=text("连接手机",12,Design.ACCENT);
        connection.setPadding(dp(12),dp(8),dp(12),dp(8));connection.setBackground(Design.touch(this,0xaaFFFFFF,18,false));
        connection.setOnClickListener(v->{if(PhoneService.instance==null)disclosure();else settingsMenu();});
        header.addView(connection);header.addView(new Space(this),new LinearLayout.LayoutParams(dp(4),1));
        header.addView(icon("plus","新任务",Color.TRANSPARENT,Design.INK,v->newTask()));
        header.addView(icon("history","本次执行记录",Color.TRANSPARENT,Design.INK,v->history()));
        header.addView(icon("settings","设置",Color.TRANSPARENT,Design.INK,v->settingsMenu()));root.addView(header);
        scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.setClipToPadding(true);scroll.setVerticalScrollBarEnabled(false);
        root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        body=vertical();body.setClipChildren(false);body.setPadding(dp(24),dp(12),dp(24),dp(18));scroll.addView(body,new ScrollView.LayoutParams(-1,-1));
        editingHint=text("准备好了，\n告诉我你的目标。",26,Design.INK);editingHint.setTypeface(Typeface.create("sans-serif-medium",0));editingHint.setPadding(0,dp(30),0,0);editingHint.setVisibility(View.GONE);body.addView(editingHint);
        hero=vertical();hero.setClipChildren(false);hero.setGravity(Gravity.CENTER_VERTICAL);body.addView(hero,new LinearLayout.LayoutParams(-1,-1));
        hero.setGravity(Gravity.CENTER);
        presence=new AssistantOrb(this,true);
        presence.setOnClickListener(v->toggleVoice());
        presence.setHapticFeedbackEnabled(false);presence.setOnLongClickListener(v->{presence.snore();return true;});
        hero.addView(presence,new LinearLayout.LayoutParams(dp(236),dp(236)));gap(hero,12);
        headline=text("",26,Design.INK);headline.setTypeface(Typeface.create("sans-serif-medium",0));
        headline.setGravity(Gravity.CENTER);headline.setLetterSpacing(-.025f);
        hero.addView(headline);gap(hero,9);
        subtitle=text("",14,Design.SECONDARY);subtitle.setGravity(Gravity.CENTER);
        hero.addView(subtitle);gap(hero,26);
        conversation=vertical();conversation.setVisibility(View.GONE);body.addView(conversation,new LinearLayout.LayoutParams(-1,-2));gap(conversation,20);
        TextView you=text("你的任务",11,Design.SECONDARY);conversation.addView(you);gap(conversation,10);
        userMessage=text("",19,Design.INK);userMessage.setTypeface(Typeface.create("sans-serif-medium",0));userMessage.setLineSpacing(dp(6),1);conversation.addView(userMessage);gap(conversation,26);
        preview=new WorkspacePreview(this,v->{if(PhoneService.instance!=null)PhoneService.instance.runner.stopTurn();});
        conversation.addView(preview,new LinearLayout.LayoutParams(-1,-2));
        active=row();
        active.addView(new AssistantOrb(this,false),new LinearLayout.LayoutParams(dp(84),dp(84)));
        active.setGravity(Gravity.CENTER);conversation.addView(active);active.setPadding(0,0,0,dp(14));
        progress=row();progress.setPadding(dp(14),dp(12),dp(10),dp(12));progress.setBackground(Design.surface(this,Design.SOFT,18,false));
        progressText=text("",13,Design.ACCENT);progress.addView(progressText,new LinearLayout.LayoutParams(0,-2,1));
        pause=icon("stop","停止当前操作",Color.TRANSPARENT,Design.ACCENT,v->{if(PhoneService.instance!=null)PhoneService.instance.runner.stopTurn();});progress.addView(pause);conversation.addView(progress);
        stageFeedback=text("",15,Design.INK);stageFeedback.setPadding(dp(4),dp(16),dp(4),0);stageFeedback.setTextIsSelectable(true);stageFeedback.setVisibility(View.GONE);conversation.addView(stageFeedback);
        answerBlock=vertical();answerBlock.setPadding(0,dp(30),0,dp(10));LinearLayout answerHeader=row();
        Design.Icon mark=new Design.Icon(this,"check",Design.ACCENT);answerHeader.addView(mark,new LinearLayout.LayoutParams(dp(28),dp(28)));
        answerLabel=text("PhoneDive",12,Design.ACCENT);answerHeader.addView(answerLabel,new LinearLayout.LayoutParams(0,-2,1));answerHeader.addView(icon("voice","朗读结果",Color.TRANSPARENT,Design.ACCENT,v->{if(PhoneService.instance!=null)PhoneService.instance.runner.speakAnswer();}));answerBlock.addView(answerHeader);gap(answerBlock,12);
        answer=text("",17,Design.INK);answer.setLineSpacing(dp(7),1);answer.setTextIsSelectable(true);answerBlock.addView(answer);conversation.addView(answerBlock);
        LinearLayout dock=vertical();dock.setClipChildren(false);dock.setPadding(dp(18),dp(8),dp(18),dp(10));
        LinearLayout mode=row();
        mode.setBackground(Design.surface(this,0x1b515870,22,false));
        mode.setPadding(dp(4),dp(4),dp(4),dp(4));
        primaryMode=modeOption("前台执行",false);
        secondaryMode=modeOption("后台执行",true);
        mode.addView(primaryMode,new LinearLayout.LayoutParams(0,dp(38),1));
        mode.addView(secondaryMode,new LinearLayout.LayoutParams(0,dp(38),1));
        dock.addView(mode);gap(dock,12);paintMode();
        voiceWave=new Design.VoiceWave(this);voiceWave.setVisibility(View.GONE);dock.addView(voiceWave,new LinearLayout.LayoutParams(-1,dp(42)));
        voiceHint=text("",12,Design.SECONDARY);voiceHint.setGravity(Gravity.CENTER);voiceHint.setPadding(0,0,0,dp(12));voiceHint.setVisibility(View.GONE);dock.addView(voiceHint);
        LinearLayout actions=row();
        callButton=action("语音输入",true,v->toggleVoice());
        standbyButton=action("后台待命",false,v->startStandby());
        actions.addView(callButton,new LinearLayout.LayoutParams(0,dp(52),1.2f));
        actions.addView(new Space(this),new LinearLayout.LayoutParams(dp(10),1));
        actions.addView(standbyButton,new LinearLayout.LayoutParams(0,dp(52),1));
        dock.addView(actions);gap(dock,10);
        LinearLayout composer=row();composer.setPadding(dp(17),dp(6),dp(7),dp(6));
        composer.setBackground(Design.surface(this,0xebffffff,28,true));Design.elevate(composer,28);
        task=new EditText(this);task.setTextSize(16);task.setTextColor(Design.INK);task.setHintTextColor(Design.SECONDARY);
        task.setHint("输入手机任务…");task.setBackgroundColor(Color.TRANSPARENT);task.setMinLines(1);task.setMaxLines(3);
        task.setGravity(Gravity.CENTER_VERTICAL);task.setPadding(dp(2),dp(9),dp(8),dp(9));
        task.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_MULTI_LINE);task.setSoundEffectsEnabled(false);
        composer.addView(task,new LinearLayout.LayoutParams(0,-2,1));
        send=icon("send","发送任务",Design.INK,Color.WHITE,v->submit());
        composer.addView(send,new LinearLayout.LayoutParams(dp(44),dp(44)));
        dock.addView(composer);gap(dock,4);
        model=text("",11,Design.SECONDARY);model.setGravity(Gravity.CENTER);model.setOnClickListener(v->modelPicker());
        dock.addView(model,new LinearLayout.LayoutParams(-1,dp(26)));root.addView(dock);
        if(state!=null)task.setText(state.getString("draft",""));
    }
    private boolean backgroundExecution(){
        return getSharedPreferences("settings",0).getBoolean("backgroundExecution",false);
    }
    private TextView modeOption(String label,boolean background){
        TextView item=text(label,14,Design.INK);item.setGravity(Gravity.CENTER);
        item.setOnClickListener(v->{
            if(Runner.running || (Runner.listening && !Runner.wakeStandby)){
                Toast.makeText(this,"请先停止当前任务再切换",Toast.LENGTH_SHORT).show();return;
            }
            if(backgroundExecution()!=background){
                getSharedPreferences("settings",0).edit().putBoolean("backgroundExecution",background).apply();
                paintMode();
            }
            if(background)ensureDisplay();
            render();
        });
        return item;
    }
    private void paintMode(){
        boolean bg=backgroundExecution();
        for(TextView option:new TextView[]{primaryMode,secondaryMode}){
            boolean chosen=(option==secondaryMode)==bg;
            option.setSelected(chosen);
            option.setTypeface(Typeface.create(chosen?"sans-serif-medium":"sans-serif",0));
            option.setTextColor(chosen?Design.INK:Design.SECONDARY);
            option.setBackground(Design.touch(this,chosen?0xfffdfdff:Color.TRANSPARENT,19,chosen));
            option.setElevation(chosen?dp(2):0);
        }
    }
    private boolean ensureDisplay(){
        if(!backgroundExecution())return true;
        if(PhoneService.instance==null){disclosure();return false;}
        try{TaskDisplay.available(PhoneService.instance);return true;}
        catch(IllegalStateException missing){workspaceMenu();return false;}
    }
    private void render(){
        boolean ready=PhoneService.instance!=null, busy=Runner.running, listening=Runner.listening;
        connection.setText(!ready?"○ 连接手机":busy?"● 正在执行":listening?(!Runner.voiceReady?"● 连接语音中":Runner.speaking?"● 正在回复":Runner.wakeStandby?"● 语音待命":Runner.voiceDeciding?"● 正在理解":"● 正在听"):"● 已连接");
        boolean content=busy || !Runner.heard.isEmpty() || !Runner.answer.isEmpty();
        if(!content)scroll.scrollTo(0,0);
        editingHint.setVisibility(!content && keyboardOpen?View.VISIBLE:View.GONE);
        hero.setVisibility(content || keyboardOpen?View.GONE:View.VISIBLE);conversation.setVisibility(content?View.VISIBLE:View.GONE);
        PhoneService service=PhoneService.instance;
        boolean watching=busy && backgroundExecution() && service!=null && PhoneService.mainVisible && !keyboardOpen;
        if(watching){
            preview.render(service.preview,shortStatus(Runner.status));
        }else preview.hide();
        active.setVisibility(watching?View.GONE:View.VISIBLE);
        progress.setVisibility(watching?View.GONE:View.VISIBLE);
        presence.invalidate();
        android.content.SharedPreferences p=getSharedPreferences("settings",0);
        if(inputDeadline!=0){
            if(SystemClock.elapsedRealtime()>=inputDeadline)inputDeadline=0;
            else if(listening && hasWindowFocus()){
                inputDeadline=0;
                moveTaskToBack(true);
            }
        }
        if(homeDeadline!=0){
            if(SystemClock.elapsedRealtime()>=homeDeadline)homeDeadline=0;
            else if(listening && Runner.wakeStandby && hasWindowFocus()){
                homeDeadline=0;
                startActivity(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME));
            }
        }
        callButton.setText(!listening || Runner.wakeStandby?"语音输入":VoiceService.standbyEnabled()?"返回待命":"结束语音");
        standbyButton.setText(VoiceService.standbyEnabled()?"关闭待命":"后台待命");
        String wakePhrase=p.getString("wakePhrase","你好豆姐");
        headline.setText(listening && !Runner.wakeStandby?"嗯，我在听":"豆姐大睡中...");
        subtitle.setText(listening?(Runner.wakeStandby?"说「"+wakePhrase+"」唤醒我":"直接说任务，我会边听边操作"):"点头像说任务，或在下方输入文字");
        userMessage.setText(Runner.heard.isEmpty()?"正在接收你的要求…":Runner.heard);
        progressText.setText(busy?(PhoneService.instance!=null && PhoneService.instance.secondaryActive?"副屏 · ":"")+shortStatus(Runner.status):Runner.answerKind.equals("question")?(listening && Runner.voiceReady && !Runner.wakeStandby?"正在听，可以直接回答":"等待你确认"):Runner.answerKind.equals("reply")?"正在听，接着说吧":Runner.answerKind.equals("answer")?(listening && !Runner.wakeStandby?"已完成，可以接着说":"本轮已完成"):Runner.answerKind.equals("error")?"任务暂停":Runner.status);
        pause.setVisibility(busy?View.VISIBLE:View.GONE);
        stageFeedback.setVisibility(Runner.feedback.isEmpty()?View.GONE:View.VISIBLE);if(!Runner.feedback.equals(stageFeedback.getText().toString()))stageFeedback.setText(Runner.feedback);
        answerBlock.setVisibility(Runner.answer.isEmpty()?View.GONE:View.VISIBLE);if(!Runner.answer.equals(answer.getTag())){answer.setText(AnswerText.render(Runner.answer));answer.setTag(Runner.answer);}
        answerLabel.setText(Runner.answerKind.equals("question")?"需要你确认":Runner.answerKind.equals("error")?"连接提示":Runner.answerKind.equals("reply")?"豆姐":"豆姐  ·  处理结果");
        voiceWave.setVisibility(listening?View.VISIBLE:View.GONE);voiceWave.invalidate();
        voiceHint.setVisibility(listening || !Runner.speechNotice.isEmpty()?View.VISIBLE:View.GONE);voiceHint.setText(listening && !Runner.wakeStandby && !Runner.routeNotice.isEmpty()?Runner.routeNotice:!Runner.speechNotice.isEmpty()?Runner.speechNotice:!Runner.voiceReady?"正在建立语音连接…":Runner.speaking?"正在播报结果":Runner.wakeStandby?"持续语音待命 · 说「"+wakePhrase+"」唤醒": "持续聆听中 · 说「再见」结束语音");
        model.setText(System.currentTimeMillis()<getSharedPreferences("settings",0).getLong("quietUntil",0)?modelName()+" · 静默至08:30":modelName()+"  ·  切换模型");
    }
    private String shortStatus(String value){if(value.startsWith("结果："))return "已完成";if(value.startsWith("需要你确认："))return "等待你确认";return PhoneService.clip(value,70);}
    private void submit(){if(!ready() || !ensureDisplay())return;String words=task.getText().toString().trim();if(words.isEmpty()){task.requestFocus();return;}PhoneService.instance.runner.start(words);task.setText("");hideKeyboard();root.requestFocus();
        if(!backgroundExecution())moveTaskToBack(true);}
    private void hideKeyboard(){((InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(task.getWindowToken(),0);}
    @Override public boolean dispatchKeyEvent(android.view.KeyEvent event){
        if(event.getAction()==android.view.KeyEvent.ACTION_DOWN && event.isCtrlPressed()){
            if(event.getKeyCode()==android.view.KeyEvent.KEYCODE_L){task.requestFocus();((InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).showSoftInput(task,InputMethodManager.SHOW_IMPLICIT);return true;}
            if(event.getKeyCode()==android.view.KeyEvent.KEYCODE_ENTER){submit();return true;}
            if(event.getKeyCode()==android.view.KeyEvent.KEYCODE_D){startActivity(new Intent(this,LabActivity.class));return true;}
        }
        return super.dispatchKeyEvent(event);
    }
    private void newTask(){if(PhoneService.instance!=null)PhoneService.instance.runner.stopTurn();Runner.heard="";Runner.answer="";Runner.answerKind="";task.setText("");hideKeyboard();root.requestFocus();render();}
    private boolean ready(){if(PhoneService.instance==null || !getSharedPreferences("settings",0).getBoolean("consent",false)){disclosure();return false;}try{if(Vault.modelKey(this,getSharedPreferences("settings",0).getString("modelProvider","terra")).isEmpty()){settings();return false;}}catch(Exception e){settings();return false;}return true;}
    private void toggleVoice(){
        if((!Runner.listening || Runner.wakeStandby) && !ensureDisplay())return;
        if(Runner.listening){
            if(Runner.wakeStandby && PhoneService.instance!=null){PhoneService.instance.runner.voiceMode(false);if(!backgroundExecution())moveTaskToBack(true);}
            else if(VoiceService.standbyEnabled() && PhoneService.instance!=null)PhoneService.instance.runner.stopTurn();
            else VoiceService.end(true);
            return;
        }
        if(!ready())return;
        hideKeyboard();root.requestFocus();pendingStandby=false;
        if(getSharedPreferences("settings",0).getBoolean("voiceConsent",false)){requestVoice();return;}
        message("用语音操作手机","音频发往百炼实时识别，转写和必要的屏幕画面交给所选模型。边说边执行，任务结束后继续收音，可直接补充要求。说「再见」或点「结束语音」停止收音。服务可能计费。","语音输入",()->{
            getSharedPreferences("settings",0).edit().putBoolean("voiceConsent",true).apply();requestVoice();
        });
    }
    private void startStandby(){
        if(VoiceService.standbyEnabled()){homeDeadline=0;VoiceService.end(false);return;}
        if(!ready())return;
        if(!ensureDisplay())return;
        if(Runner.running){Toast.makeText(this,"请先暂停当前任务，再进入待命",Toast.LENGTH_SHORT).show();return;}
        Runnable start=()->{
            getSharedPreferences("settings",0).edit().putBoolean("standbyConsent",true).apply();
            pendingStandby=true;
            if(Runner.listening){
                PhoneService phone=PhoneService.instance;
                if(phone!=null){VoiceService.enableStandby();phone.runner.stopTurn();homeDeadline=SystemClock.elapsedRealtime()+8000;}
            }else requestVoice();
        };
        if(getSharedPreferences("settings",0).getBoolean("standbyConsent",false)){start.run();return;}
        message("在桌面等你叫我","待命期间麦克风会持续收音，音频发送至百炼云端识别唤醒词，可能产生费用。唤醒后可直接说任务。任务完成后可接着说，不用重复唤醒。说「再见」或点浮窗停止键返回待命。\n\n要完全关闭，请点应用内的「关闭待命」或通知里的「关闭麦克风」。","同意并回到桌面",start);
    }
    private void requestVoice(){
        try{if(Vault.load(this,"asr").isEmpty()){settings();return;}}catch(Exception e){settings();return;}
        if(checkSelfPermission(android.Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED){
            String mic=android.Manifest.permission.RECORD_AUDIO;
            requestPermissions(Build.VERSION.SDK_INT>=33?new String[]{mic,android.Manifest.permission.POST_NOTIFICATIONS}:new String[]{mic},7);
            return;
        }
        startForegroundService(new Intent(this,VoiceService.class).setAction(pendingStandby?"standby":"input"));
        if(pendingStandby)homeDeadline=SystemClock.elapsedRealtime()+8000;else if(!backgroundExecution())inputDeadline=SystemClock.elapsedRealtime()+5000;
    }
    @Override public void onRequestPermissionsResult(int request,String[] permissions,int[] results){
        super.onRequestPermissionsResult(request,permissions,results);
        if(request==81){
            if(DeviceContext.granted(this)){
                DeviceContext.configure(this,true,"");
                DeviceContext.refresh(this);
            }else Toast.makeText(this,"未开启定位，仍可手动设置城市",Toast.LENGTH_SHORT).show();
            if(!isFinishing() && !isDestroyed())contextMenu();
            return;
        }
        if(request==7 && results.length>0 && results[0]==PackageManager.PERMISSION_GRANTED)requestVoice();
    }
    private void disclosure(){message("连接你的手机","助手会在你发起任务后读取屏幕与界面文字，交给配置的模型服务，并执行点击、滑动和输入。\n\n你始终可以暂停或接管。密码、验证、权限和付款由你处理。","前往系统设置",()->{getSharedPreferences("settings",0).edit().putBoolean("consent",true).apply();startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS));});}
    private LinearLayout sheetContent(String title){LinearLayout box=vertical();box.setPadding(dp(24),dp(12),dp(24),dp(24));TextView heading=text(title,24,Design.INK);heading.setTypeface(Typeface.create("sans-serif-medium",0));box.addView(heading);gap(box,22);return box;}
    private Dialog sheet(LinearLayout box,boolean secure){Dialog d=new Dialog(this);d.setContentView(box);Window w=d.getWindow();w.setBackgroundDrawable(Design.surface(this,Design.PAPER,28,false));w.setDimAmount(.25f);w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);w.setNavigationBarColor(Design.PAPER);w.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);if(secure)w.addFlags(WindowManager.LayoutParams.FLAG_SECURE);w.setGravity(Gravity.BOTTOM);w.setLayout(-1,-2);d.setOnShowListener(v->{w.setLayout(-1,-2);});d.show();w.setLayout(-1,-2);return d;}
    private TextView action(String title,boolean primary,View.OnClickListener click){TextView v=text(title,15,primary?Design.SURFACE:Design.INK);v.setTypeface(Typeface.create("sans-serif-medium",0));v.setGravity(Gravity.CENTER);v.setPadding(dp(16),dp(15),dp(16),dp(15));v.setBackground(Design.touch(this,primary?Design.INK:Design.SOFT,18,false));v.setOnClickListener(click);v.setSoundEffectsEnabled(false);v.setLayoutParams(new LinearLayout.LayoutParams(-1,dp(52)));return v;}
    private void message(String title,String copy,String cta,Runnable accepted){LinearLayout box=sheetContent(title);TextView note=text(copy,15,Design.SECONDARY);note.setLineSpacing(dp(6),1);box.addView(note);gap(box,26);final Dialog[] d={null};box.addView(action(cta,true,v->{d[0].dismiss();accepted.run();}));gap(box,8);box.addView(action("暂时不用",false,v->d[0].dismiss()));d[0]=sheet(box,false);}
    private void screenStream(){
        if(ScreenStreamService.instance!=null){stopService(new Intent(this,ScreenStreamService.class));return;}
        android.media.projection.MediaProjectionManager manager=getSystemService(android.media.projection.MediaProjectionManager.class);
        Intent consent=android.os.Build.VERSION.SDK_INT>=34?
            manager.createScreenCaptureIntent(android.media.projection.MediaProjectionConfig.createConfigForDefaultDisplay()):manager.createScreenCaptureIntent();
        startActivityForResult(consent,501);
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==501 && result==RESULT_OK && data!=null)
            startForegroundService(new Intent(this,ScreenStreamService.class).putExtra("result",result).putExtra("consent",data));
        if(request==502 && result==RESULT_OK && data!=null && data.getData()!=null)Diagnostics.export(this,data.getData());
    }
    private void workspaceMenu(){
        LinearLayout box=sheetContent("后台执行");
        final Dialog[] dialog={null};
        boolean started=LocalWorkspace.started();
        Intent manager=getPackageManager().getLaunchIntentForPackage(LocalWorkspace.MANAGER);
        String status=LocalWorkspace.ready()?"本机副屏已连接":started?"正在连接本机副屏":manager==null?"未安装 Shizuku":"需要运行 Shizuku 并授权";
        box.addView(text(status,16,Design.ACCENT));gap(box,12);
        box.addView(text("未连接时不会操作主屏。连接后可以继续使用自己的手机，或回到首页选择「前台执行」。",14,Design.INK));gap(box,12);
        box.addView(text("手机独立模式（实验）\n在 Shizuku 13 或更新版中通过无线调试配对并启动，再回来开启。重启手机后需要重新启动服务。授权将允许豆姐使用系统调试权限创建副屏。部分应用不支持多屏。",14,Design.SECONDARY));gap(box,12);
        box.addView(text("也可以沿用电脑上的 scrcpy 副屏。一次只连接一块。连接后回到首页选择「后台执行」即可。",13,Design.SECONDARY));gap(box,18);
        if(started || manager!=null){
            box.addView(action(started?"关闭本机副屏":"授权并开启本机副屏",true,v->{
                dialog[0].dismiss();
                if(started)LocalWorkspace.stop();
                else if(PhoneService.instance==null)disclosure();
                else LocalWorkspace.start(this);
            }));gap(box,8);
        }
        if(!started){
            box.addView(action(manager==null?"查看 Shizuku 官方下载页":"打开 Shizuku",manager==null,v->{
                dialog[0].dismiss();
                try{startActivity(manager!=null?manager:new Intent(Intent.ACTION_VIEW,android.net.Uri.parse("https://shizuku.rikka.app/zh-hans/download/")));}
                catch(ActivityNotFoundException missing){Toast.makeText(this,"请用浏览器访问 shizuku.rikka.app",Toast.LENGTH_SHORT).show();}
            }));gap(box,8);
        }
        box.addView(action("返回",false,v->dialog[0].dismiss()));
        dialog[0]=sheet(box,false);
    }

    private void settingsMenu(){hideKeyboard();root.requestFocus();LinearLayout box=sheetContent("偏好与连接");final Dialog[] d={null};box.addView(menuRow("模型与语音配置",modelName()+" / 百炼",()->{d[0].dismiss();settings();}));gap(box,8);box.addView(menuRow("语音与播报","唤醒词、结果播报与静默",()->{d[0].dismiss();voiceSettings();}));gap(box,8);box.addView(menuRow("时间与城市",DeviceContext.description(this),()->{d[0].dismiss();contextMenu();}));gap(box,8);box.addView(menuRow("手机连接",PhoneService.instance!=null?"无障碍服务已连接":"需要开启无障碍服务",()->{d[0].dismiss();disclosure();}));gap(box,8);box.addView(menuRow("后台执行",LocalWorkspace.ready()?"本机副屏已连接":"本机副屏 · Shizuku 或电脑连接",()->{d[0].dismiss();workspaceMenu();}));gap(box,8);box.addView(menuRow("本地诊断","最近任务耗时与无账号操作测试",()->{d[0].dismiss();startActivity(new Intent(this,LabActivity.class));}));gap(box,8);box.addView(menuRow("流畅画面采集",ScreenStreamService.instance!=null?"实时采集已连接 · 点击停止":"授权屏幕共享，减少截图等待",()->{d[0].dismiss();screenStream();}));gap(box,8);box.addView(menuRow("导出完整诊断","包含截图和动作文本，仅保存在本机",()->{d[0].dismiss();Intent export=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/zip").addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_TITLE,"PhoneDive-debug-"+System.currentTimeMillis()+".zip");startActivityForResult(export,502);}));gap(box,18);box.addView(text("PhoneDive "+appVersion()+"  ·  任务始终由你掌控",11,Design.SECONDARY));d[0]=scrollSheet(box);}

    private Dialog scrollSheet(LinearLayout box){
        ScrollView list=new ScrollView(this);list.addView(box);
        LinearLayout wrapper=vertical();wrapper.addView(list,new LinearLayout.LayoutParams(-1,-2));
        return sheet(wrapper,false);
    }
    private void contextMenu(){
        LinearLayout box=sheetContent("时间与城市");
        final Dialog[] d={null};
        TextView now=text("",16,Design.INK);box.addView(now);gap(box,8);
        TextView city=text("",14,Design.ACCENT);box.addView(city);gap(box,16);
        box.addView(text("时间跟随手机。开启定位后，豆姐在前台通过系统的大致位置获取城市，城市名会发给任务模型。定位结果最多保留 30 分钟，不向模型提供坐标。",13,Design.SECONDARY));gap(box,16);
        box.addView(action("使用大致位置获取城市",true,v->{
            if(!DeviceContext.granted(this)){
                d[0].dismiss();
                requestPermissions(new String[]{DeviceContext.COARSE},81);
            }else{
                DeviceContext.configure(this,true,"");
                DeviceContext.refresh(this);
            }
        }));gap(box,18);
        EditText input=new EditText(this);
        input.setSingleLine(true);input.setTextSize(15);input.setTextColor(Design.INK);
        input.setHint("手动设置城市，例如北京");input.setHintTextColor(Design.SECONDARY);
        input.setBackground(Design.surface(this,Design.SOFT,14,true));input.setPadding(dp(16),dp(14),dp(16),dp(14));
        input.setText(DeviceContext.manual(this));box.addView(input);gap(box,10);
        box.addView(action("使用手动城市",false,v->{
            String name=DeviceContext.validCity(input.getText().toString());
            if(name.isEmpty()){input.setError("请填写城市名");return;}
            DeviceContext.configure(this,false,name);d[0].dismiss();
        }));gap(box,8);
        box.addView(action("不提供位置",false,v->{DeviceContext.configure(this,false,"");d[0].dismiss();}));
        d[0]=scrollSheet(box);
        Runnable tick=new Runnable(){public void run(){
            if(!d[0].isShowing())return;
            now.setText(java.time.ZonedDateTime.now().format(java.time.format.DateTimeFormatter.ofPattern("yyyy 年 M 月 d 日 EEEE  HH:mm  z",java.util.Locale.CHINA)));
            city.setText(DeviceContext.description(MainActivity.this));
            handler.postDelayed(this,1000);
        }};
        d[0].setOnDismissListener(x->handler.removeCallbacks(tick));tick.run();
    }

    private View menuRow(String title,String caption,Runnable click){LinearLayout box=vertical();box.setPadding(dp(16),dp(16),dp(16),dp(16));box.setBackground(Design.touch(this,Design.SURFACE,18,true));box.addView(text(title,16,Design.INK));gap(box,7);box.addView(text(caption,12,Design.SECONDARY));box.setOnClickListener(v->click.run());box.setSoundEffectsEnabled(false);return box;}
    private EditText keyField(String hint){EditText field=new EditText(this);field.setSingleLine(true);field.setTextSize(14);field.setTextColor(Design.INK);field.setHintTextColor(Design.SECONDARY);field.setHint(hint);field.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);field.setPadding(dp(14),dp(14),dp(14),dp(14));field.setBackground(Design.surface(this,Design.SURFACE,14,true));field.setSoundEffectsEnabled(false);return field;}
    private String modelName(){
        SharedPreferences prefs=getSharedPreferences("settings",0);
        if(Vault.QWEN4_35B.equals(prefs.getString("modelProvider","terra")))return "千问 4 35B-A3B";
        if("qwen".equals(prefs.getString("modelProvider","terra")))return "千问 3.8 Flash";
        if("deepseek".equals(prefs.getString("modelProvider","terra")))return "DeepSeek Flash 1214";
        return prefs.getBoolean("terraFast",false)?"GPT‑6.1 Terra · 快速":"GPT‑6.1 Terra · 标准";
    }
    private void selectModel(Dialog dialog,String provider,boolean fast){
        try{
            if(Vault.modelKey(this,provider).isEmpty()){
                Toast.makeText(this,"请先在模型与语音配置中保存对应的 API Key",Toast.LENGTH_LONG).show();
                return;
            }
            SharedPreferences prefs=getSharedPreferences("settings",0);
            boolean changed=!provider.equals(prefs.getString("modelProvider","terra")) || fast!=prefs.getBoolean("terraFast",false);
            if(changed){
                if(PhoneService.instance!=null)PhoneService.instance.runner.stop("模型配置已更新，请发起新任务");
                prefs.edit().putString("modelProvider",provider).putBoolean("terraFast",fast).apply();
            }
            dialog.dismiss();
            render();
        }catch(Exception error){Toast.makeText(this,"请检查模型配置",Toast.LENGTH_SHORT).show();}
    }
    private void modelPicker(){
        hideKeyboard();root.requestFocus();
        LinearLayout box=sheetContent("切换模型");
        final Dialog[] d={null};
        box.addView(text("当前使用 "+modelName()+"。切换会结束本次会话，保留语音配置。",13,Design.SECONDARY));gap(box,16);
        box.addView(menuRow("千问 4 35B-A3B","百炼 · 非思考 · 千分位坐标",()->selectModel(d[0],Vault.QWEN4_35B,false)));gap(box,8);
        box.addView(menuRow("千问 3.8 Flash","百炼 · 非思考 · 千分位坐标",()->selectModel(d[0],"qwen",false)));gap(box,8);
        box.addView(menuRow("GPT‑6.1 Terra · 快速","OpenAI Fast · 费用为标准档的 2 倍",()->selectModel(d[0],"terra",true)));gap(box,8);
        box.addView(menuRow("GPT‑6.1 Terra · 标准","OpenAI · 关闭额外推理",()->selectModel(d[0],"terra",false)));gap(box,8);
        box.addView(menuRow("DeepSeek Flash 1214","官方直连 · 非思考 · 图片像素坐标",()->selectModel(d[0],"deepseek",false)));gap(box,14);
        {
            String active=getSharedPreferences("settings",0).getString("modelProvider","terra");
            TextView status=text("用固定文本测试模型，不发送录音或手机画面。",12,Design.SECONDARY);
            box.addView(status);gap(box,8);
            box.addView(action("测试 "+modelName()+" 连接",false,v->{
                v.setEnabled(false);status.setText("正在测试连接…");
                boolean fast=getSharedPreferences("settings",0).getBoolean("terraFast",false);
                new Thread(()->{
                    String result;
                    try{
                        if(!com.chaquo.python.Python.isStarted())com.chaquo.python.Python.start(new com.chaquo.python.android.AndroidPlatform(getApplicationContext()));
                        result=com.chaquo.python.Python.getInstance().getModule("phonedive_diagnostics")
                            .callAttr("model_probe",Vault.modelKey(this,active),fast,active).toString();
                    }catch(Exception ex){result="连接未完成，请检查模型配置";}
                    String detail=result;
                    runOnUiThread(()->{if(d[0].isShowing()){status.setText(detail);v.setEnabled(true);}});
                },"Voice-route-probe").start();
            }));gap(box,8);
        }
        box.addView(action("返回",false,v->d[0].dismiss()));
        ScrollView list=new ScrollView(this);list.addView(box);
        LinearLayout wrapper=vertical();wrapper.addView(list,new LinearLayout.LayoutParams(-1,-2));
        d[0]=sheet(wrapper,false);
    }
    private void settings(){
        android.content.SharedPreferences prefs=getSharedPreferences("settings",0);
        LinearLayout box=sheetContent("模型与语音");
        Spinner provider=new Spinner(this);provider.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"官方 DeepSeek Flash 1214 · 非思考","GPT‑6.1 Terra · 标准","GPT‑6.1 Terra · 快速（2 倍费用）","百炼千问 3.8 Flash · 千分位坐标","百炼千问 4 35B-A3B · 千分位坐标"}));
        String active=prefs.getString("modelProvider","terra");
        provider.setSelection(Vault.QWEN4_35B.equals(active)?4:active.equals("qwen")?3:active.equals("deepseek")?0:prefs.getBoolean("terraFast",false)?2:1);box.addView(provider);gap(box,8);
        box.addView(text("密钥加密保存，留空保留。两款千问共用百炼密钥，未单独配置时使用百炼语音密钥。",12,Design.SECONDARY));gap(box,20);
        EditText key=keyField("所选模型的 API Key · 留空保留");box.addView(key);gap(box,18);
        provider.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){public void onItemSelected(AdapterView<?> p,View v,int position,long id){key.setText("");key.setHint((position==3 || position==4)?"百炼千问 API Key · 可选":position==0?"DeepSeek API Key · 留空保留":"OpenAI API Key · 留空保留");}public void onNothingSelected(AdapterView<?> p){}});
        box.addView(text("百炼语音 API Key · 可选",12,Design.SECONDARY));gap(box,8);EditText speech=keyField("输入语音 API Key");box.addView(speech);gap(box,12);
        TextView note=text("各模型均关闭额外推理。Terra 快速档费用为标准档的 2 倍。",11,Design.SECONDARY);box.addView(note);gap(box,24);final Dialog[] d={null};
        box.addView(action("保存配置",true,v->{try{
            String selected=provider.getSelectedItemPosition()==4?Vault.QWEN4_35B:provider.getSelectedItemPosition()==3?"qwen":provider.getSelectedItemPosition()==0?"deepseek":"terra",slot=Vault.modelSlot(selected);
            String value=key.getText().toString().trim(),audioKey=speech.getText().toString().trim();
            if(value.isEmpty() && Vault.modelKey(this,selected).isEmpty() && !("qwen".equals(slot) && !audioKey.isEmpty())){note.setText("请填写所选模型的 API Key");return;}
            boolean fast=provider.getSelectedItemPosition()==2;
            boolean changed=fast!=prefs.getBoolean("terraFast",false) || !selected.equals(prefs.getString("modelProvider","terra")) || !value.isEmpty() || !audioKey.isEmpty();
            if(!value.isEmpty())Vault.save(this,slot,value);if(!audioKey.isEmpty())Vault.save(this,"asr",audioKey);
            if(changed && PhoneService.instance!=null)PhoneService.instance.runner.stop("模型配置已更新，请发起新任务");
            prefs.edit().putString("modelProvider",selected).putBoolean("terraFast",fast).apply();key.setText("");speech.setText("");d[0].dismiss();render();Toast.makeText(this,"配置已保存",Toast.LENGTH_SHORT).show();
        }catch(Exception error){note.setText("保存失败，请重试");}}));gap(box,8);box.addView(action("取消",false,v->{key.setText("");speech.setText("");d[0].dismiss();}));d[0]=sheet(box,true);
    }
    private void voiceSettings(){
        hideKeyboard();root.requestFocus();android.content.SharedPreferences prefs=getSharedPreferences("settings",0);
        LinearLayout box=sheetContent("语音与播报");
        TextView intro=text("边说边操作。进度和需要确认的内容显示为字幕。",14,Design.SECONDARY);box.addView(intro);gap(box,16);
        Switch wake=new Switch(this);wake.setText("自定义后台唤醒词");wake.setTextColor(Design.INK);wake.setTextSize(14);wake.setChecked(prefs.getBoolean("wakeMode",false));wake.setSoundEffectsEnabled(false);box.addView(wake);gap(box,8);
        EditText wakeWord=new EditText(this);wakeWord.setSingleLine(true);wakeWord.setHint("唤醒词（默认：你好豆姐）");wakeWord.setText(prefs.getString("wakePhrase","你好豆姐"));wakeWord.setTextColor(Design.INK);wakeWord.setTextSize(13);wakeWord.setPadding(dp(12),dp(10),dp(12),dp(10));wakeWord.setBackground(Design.surface(this,Design.SURFACE,12,true));wakeWord.setVisibility(wake.isChecked()?View.VISIBLE:View.GONE);box.addView(wakeWord);gap(box,6);
        box.addView(text("开启待命后，说唤醒词再说任务。唤醒一次可连续说话，说「再见」返回待命。点「关闭待命」可停止收音。",11,Design.SECONDARY));gap(box,14);
        wake.setOnCheckedChangeListener((b,checked)->wakeWord.setVisibility(checked?View.VISIBLE:View.GONE));
        Switch replies=new Switch(this);replies.setText("语音任务完成后播报最终结果");replies.setTextColor(Design.INK);replies.setTextSize(14);replies.setChecked(prefs.getBoolean("speakReplies",true));replies.setSoundEffectsEnabled(false);box.addView(replies);gap(box,10);
        gap(box,6);
        box.addView(text("播报服务与音色",12,Design.SECONDARY));gap(box,8);
        Spinner provider=new Spinner(this);ArrayAdapter<String> choices=new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"豆包 · 复刻音色 / TTS 3.0","豆包官方 · Vivi 2.0","百炼 · 安欢（自然女声）"});provider.setAdapter(choices);int initChoice=prefs.getString("ttsProvider","doubao").equals("bailian")?2:prefs.getString("ttsModel","seed-tts-2.0").equals("doubao-seed-tts-3.0")?0:1;provider.setSelection(initChoice);provider.setBackground(Design.surface(this,Design.SURFACE,14,true));provider.setPadding(dp(12),dp(10),dp(12),dp(10));provider.setSoundEffectsEnabled(false);box.addView(provider);gap(box,12);
        EditText voice=new EditText(this);voice.setSingleLine(true);voice.setHint("TTS 3.0 复刻音色 ID");voice.setTextColor(Design.INK);voice.setTextSize(13);voice.setPadding(dp(12),dp(10),dp(12),dp(10));voice.setBackground(Design.surface(this,Design.SURFACE,12,true));voice.setSoundEffectsEnabled(false);voice.setText(prefs.getString("ttsClonedVoice",prefs.getString("ttsModel","").equals("doubao-seed-tts-3.0")?prefs.getString("ttsVoice",""):""));voice.setVisibility(initChoice==0?View.VISIBLE:View.GONE);box.addView(voice);gap(box,10);
        EditText key=keyField("豆包语音 API Key · 留空保留");key.setVisibility(initChoice==2?View.GONE:View.VISIBLE);box.addView(key);gap(box,8);
        provider.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){public void onItemSelected(AdapterView<?> p,View v,int pos,long id){voice.setVisibility(pos==0?View.VISIBLE:View.GONE);key.setVisibility(pos==2?View.GONE:View.VISIBLE);}public void onNothingSelected(AdapterView<?> p){}});
        box.addView(text("TTS 3.0 使用你在火山控制台复刻的音色；留空密钥会保留已有配置。百炼使用已保存的百炼语音 Key。",11,Design.SECONDARY));gap(box,16);
        TextView quiet=text(System.currentTimeMillis()<prefs.getLong("quietUntil",0)?"静默至早上08:30，当前不会发声":"可临时关闭播报，保留文字和操作能力。",12,Design.ACCENT);box.addView(quiet);gap(box,10);
        box.addView(action("保持静默至早上 08:30",false,v->{prefs.edit().putLong("quietUntil",SpeechOutput.nextMorning()).apply();if(PhoneService.instance!=null)PhoneService.instance.speech.stop();Runner.speaking=false;Runner.speechNotice="静默至早上08:30，结果会保留在屏幕上";quiet.setText("静默至早上08:30，当前不会发声");}));gap(box,16);
        final Dialog[] dialog={null};box.addView(action("保存语音设置",true,v->{try{int choice=provider.getSelectedItemPosition();String cloned=voice.getText().toString().trim();if(choice==0 && cloned.isEmpty()){quiet.setText("请填写火山控制台中的复刻音色 ID");return;}if(!key.getText().toString().trim().isEmpty())Vault.save(this,"tts",key.getText().toString().trim());String selected=choice==2?"bailian":"doubao";String phrase=wakeWord.getText().toString().trim();if(!wake.isChecked() || phrase.isEmpty())phrase="你好豆姐";prefs.edit().putBoolean("wakeMode",wake.isChecked()).putString("wakePhrase",phrase).putBoolean("speakReplies",replies.isChecked()).putString("ttsProvider",selected).putString("ttsModel",choice==0?"doubao-seed-tts-3.0":"seed-tts-2.0").putString("ttsClonedVoice",cloned).putString("ttsVoice",choice==0?cloned:choice==1?"zh_female_vv_uranus_bigtts":"longanhuan_v3").apply();key.setText("");dialog[0].dismiss();render();}catch(Exception error){quiet.setText("保存失败，请重试");}}));gap(box,8);box.addView(action("返回",false,v->{key.setText("");dialog[0].dismiss();}));
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(false);scroll.addView(box);LinearLayout wrapper=vertical();wrapper.addView(scroll,new LinearLayout.LayoutParams(-1,Math.min(dp(740),getResources().getDisplayMetrics().heightPixels-dp(80))));dialog[0]=sheet(wrapper,true);
    }

    private void history(){hideKeyboard();root.requestFocus();LinearLayout box=sheetContent("本次执行记录");ScrollView log=new ScrollView(this);TextView entries=text(Runner.transcript.isEmpty()?"还没有执行记录。发起任务后，进展会显示在这里。":Runner.transcript.trim(),13,Design.SECONDARY);entries.setLineSpacing(dp(7),1);entries.setTextIsSelectable(true);log.addView(entries);box.addView(log,new LinearLayout.LayoutParams(-1,dp(340)));gap(box,20);final Dialog[] d={null};box.addView(action("返回",true,v->d[0].dismiss()));d[0]=sheet(box,false);}
    @Override public void onResume(){super.onResume();DeviceContext.refresh(this);PhoneService.mainVisible=true;if(PhoneService.instance!=null)PhoneService.instance.showControls(false);handler.post(refresh);}
    @Override public void onPause(){super.onPause();DeviceContext.cancel();homeDeadline=inputDeadline=0;PhoneService.mainVisible=false;preview.hide();if(PhoneService.instance!=null)PhoneService.instance.showControls(true);handler.removeCallbacks(refresh);}
    @Override public void onSaveInstanceState(Bundle out){super.onSaveInstanceState(out);out.putString("draft",task.getText().toString());out.putBoolean("pendingStandby",pendingStandby);}
}
