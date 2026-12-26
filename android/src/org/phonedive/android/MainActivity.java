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
    private Design.VoiceWave voiceWave;
    private View pause;
    private final Handler handler=new Handler(Looper.getMainLooper());
    private boolean keyboardOpen, pendingStandby;
    private long homeDeadline;
    private TextView callButton, standbyButton;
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
        getWindow().setStatusBarColor(Color.TRANSPARENT);getWindow().setNavigationBarColor(Color.TRANSPARENT);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_NOTHING);
        getWindow().getDecorView().setSoundEffectsEnabled(false);
        root=vertical();root.setClipChildren(false);root.setBackground(new android.graphics.drawable.GradientDrawable(android.graphics.drawable.GradientDrawable.Orientation.TL_BR,new int[]{0xfff9fbff,0xffeaeafe,0xffe0f5f4}));root.setFocusableInTouchMode(true);setContentView(root);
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
        scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.setClipToPadding(false);scroll.setVerticalScrollBarEnabled(false);
        root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        body=vertical();body.setClipChildren(false);body.setPadding(dp(24),dp(12),dp(24),dp(18));scroll.addView(body,new ScrollView.LayoutParams(-1,-1));
        editingHint=text("准备好了，\n告诉我你的目标。",26,Design.INK);editingHint.setTypeface(Typeface.create("sans-serif-medium",0));editingHint.setPadding(0,dp(30),0,0);editingHint.setVisibility(View.GONE);body.addView(editingHint);
        hero=vertical();hero.setClipChildren(false);hero.setGravity(Gravity.CENTER_VERTICAL);body.addView(hero,new LinearLayout.LayoutParams(-1,-1));
        hero.setGravity(Gravity.CENTER);
        presence=new AssistantOrb(this,true);
        presence.setOnClickListener(v->toggleVoice());
        presence.setHapticFeedbackEnabled(false);presence.setOnLongClickListener(v->{presence.joke();return true;});
        hero.addView(presence,new LinearLayout.LayoutParams(dp(236),dp(236)));gap(hero,12);
        headline=text("",26,Design.INK);headline.setTypeface(Typeface.create("sans-serif-medium",0));
        headline.setGravity(Gravity.CENTER);headline.setLetterSpacing(-.025f);
        hero.addView(headline);gap(hero,9);
        subtitle=text("",14,Design.SECONDARY);subtitle.setGravity(Gravity.CENTER);
        hero.addView(subtitle);gap(hero,26);
        LinearLayout hints=row();
        hints.addView(suggestion("scan","帮我圈出来","看看当前页面，如果我想继续操作，应该点哪个位置？帮我圈出来，不要直接点。"));
        hints.addView(new Space(this),new LinearLayout.LayoutParams(dp(10),1));
        hints.addView(suggestion("search","看看机票","打开携程，进入机票页面，告诉我出发地和目的地。只查询，不预订。"));
        hero.addView(hints,new LinearLayout.LayoutParams(-2,-2));
        conversation=vertical();conversation.setVisibility(View.GONE);body.addView(conversation,new LinearLayout.LayoutParams(-1,-2));gap(conversation,20);
        TextView you=text("你的任务",11,Design.SECONDARY);conversation.addView(you);gap(conversation,10);
        userMessage=text("",19,Design.INK);userMessage.setTypeface(Typeface.create("sans-serif-medium",0));userMessage.setLineSpacing(dp(6),1);conversation.addView(userMessage);gap(conversation,26);
        LinearLayout active=row();
        active.addView(new AssistantOrb(this,false),new LinearLayout.LayoutParams(dp(84),dp(84)));
        active.setGravity(Gravity.CENTER);conversation.addView(active);gap(conversation,14);
        progress=row();progress.setPadding(dp(14),dp(12),dp(10),dp(12));progress.setBackground(Design.surface(this,Design.SOFT,18,false));
        progressText=text("",13,Design.ACCENT);progress.addView(progressText,new LinearLayout.LayoutParams(0,-2,1));
        pause=icon("stop","停止当前操作",Color.TRANSPARENT,Design.ACCENT,v->{if(PhoneService.instance!=null)PhoneService.instance.runner.stop("已停下，随时可以继续");});progress.addView(pause);conversation.addView(progress);
        stageFeedback=text("",15,Design.INK);stageFeedback.setPadding(dp(4),dp(16),dp(4),0);stageFeedback.setTextIsSelectable(true);stageFeedback.setVisibility(View.GONE);conversation.addView(stageFeedback);
        answerBlock=vertical();answerBlock.setPadding(0,dp(30),0,dp(10));LinearLayout answerHeader=row();
        Design.Icon mark=new Design.Icon(this,"check",Design.ACCENT);answerHeader.addView(mark,new LinearLayout.LayoutParams(dp(28),dp(28)));
        answerLabel=text("PhoneDive",12,Design.ACCENT);answerHeader.addView(answerLabel,new LinearLayout.LayoutParams(0,-2,1));answerHeader.addView(icon("voice","朗读结果",Color.TRANSPARENT,Design.ACCENT,v->{if(PhoneService.instance!=null)PhoneService.instance.runner.speakAnswer();}));answerBlock.addView(answerHeader);gap(answerBlock,12);
        answer=text("",17,Design.INK);answer.setLineSpacing(dp(7),1);answer.setTextIsSelectable(true);answerBlock.addView(answer);conversation.addView(answerBlock);
        LinearLayout dock=vertical();dock.setClipChildren(false);dock.setPadding(dp(18),dp(8),dp(18),dp(10));
        voiceWave=new Design.VoiceWave(this);voiceWave.setVisibility(View.GONE);dock.addView(voiceWave,new LinearLayout.LayoutParams(-1,dp(42)));
        voiceHint=text("",12,Design.SECONDARY);voiceHint.setGravity(Gravity.CENTER);voiceHint.setPadding(0,0,0,dp(12));voiceHint.setVisibility(View.GONE);dock.addView(voiceHint);
        LinearLayout actions=row();
        callButton=action("开启通话",true,v->toggleVoice());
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
        model=text("",11,Design.SECONDARY);model.setGravity(Gravity.CENTER);model.setOnClickListener(v->settingsMenu());
        dock.addView(model,new LinearLayout.LayoutParams(-1,dp(26)));root.addView(dock);
        if(state!=null)task.setText(state.getString("draft",""));
    }
    private View suggestion(String symbol,String title,String prompt){
        LinearLayout card=row();card.setPadding(dp(12),dp(10),dp(14),dp(10));
        card.setBackground(Design.touch(this,0x99ffffff,22,true));card.setSoundEffectsEnabled(false);
        card.addView(new Design.Icon(this,symbol,Design.ACCENT),new LinearLayout.LayoutParams(dp(19),dp(19)));
        card.addView(new Space(this),new LinearLayout.LayoutParams(dp(6),1));
        card.addView(text(title,13,Design.INK));
        card.setOnClickListener(v->{task.setText(prompt);task.setSelection(task.length());task.requestFocus();((InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).showSoftInput(task,InputMethodManager.SHOW_IMPLICIT);});
        return card;
    }
    private void render(){
        boolean ready=PhoneService.instance!=null, busy=Runner.running, listening=Runner.listening;
        connection.setText(!ready?"○ 连接手机":listening?(!Runner.voiceReady?"● 连接语音中":Runner.speaking?"● 正在回复":Runner.wakeStandby?"● 语音待命":"● 正在听"):busy?"● 正在处理":"● 已连接");
        boolean content=busy || !Runner.heard.isEmpty() || !Runner.answer.isEmpty();
        editingHint.setVisibility(!content && keyboardOpen?View.VISIBLE:View.GONE);
        hero.setVisibility(content || keyboardOpen?View.GONE:View.VISIBLE);conversation.setVisibility(content?View.VISIBLE:View.GONE);
        presence.invalidate();
        android.content.SharedPreferences p=getSharedPreferences("settings",0);
        if(homeDeadline!=0){
            if(SystemClock.elapsedRealtime()>=homeDeadline)homeDeadline=0;
            else if(listening && Runner.wakeStandby && hasWindowFocus()){
                homeDeadline=0;
                startActivity(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME));
            }
        }
        callButton.setText(!listening || Runner.wakeStandby?"开启通话":"结束通话");
        standbyButton.setText(listening && Runner.wakeStandby?"关闭待命":"后台待命");
        String wakePhrase=p.getString("wakePhrase","你好豆包");
        headline.setText(listening?(Runner.wakeStandby?"叫我一声就来":"嗯，我在听"):"这次想让我做什么？");
        subtitle.setText(listening?(Runner.wakeStandby?"说「"+wakePhrase+"」唤醒我":"随时补充要求，说「停止」就停下"):"说一声，我来帮你操作手机");
        userMessage.setText(Runner.heard.isEmpty()?"正在接收你的要求…":Runner.heard);
        progressText.setText(busy?(PhoneService.instance!=null && PhoneService.instance.secondaryActive?"副屏 · ":"")+shortStatus(Runner.status):Runner.answerKind.equals("question")?"等待你确认":Runner.answerKind.equals("answer")?"本轮已完成":Runner.status);
        pause.setVisibility(busy?View.VISIBLE:View.GONE);
        stageFeedback.setVisibility(Runner.feedback.isEmpty()?View.GONE:View.VISIBLE);if(!Runner.feedback.equals(stageFeedback.getText().toString()))stageFeedback.setText(Runner.feedback);
        answerBlock.setVisibility(Runner.answer.isEmpty()?View.GONE:View.VISIBLE);if(!Runner.answer.equals(answer.getTag())){answer.setText(AnswerText.render(Runner.answer));answer.setTag(Runner.answer);}
        answerLabel.setText(Runner.answerKind.equals("question")?"需要你确认":Runner.answerKind.equals("error")?"连接提示":"豆姐  ·  处理结果");
        voiceWave.setVisibility(listening?View.VISIBLE:View.GONE);voiceWave.invalidate();
        voiceHint.setVisibility(listening || !Runner.speechNotice.isEmpty()?View.VISIBLE:View.GONE);voiceHint.setText(!Runner.speechNotice.isEmpty()?Runner.speechNotice:!Runner.voiceReady?"正在建立语音连接…":Runner.speaking?"正在回复 · 你可以直接说话打断":Runner.wakeStandby?"持续语音待命 · 说「"+wakePhrase+"」唤醒": "正在聆听，可以继续补充\n说「停止」暂停操作 · 点击 × 结束对话");
        model.setText(System.currentTimeMillis()<getSharedPreferences("settings",0).getLong("quietUntil",0)?modelName()+" · 静默至08:30":modelName()+" · 手机助手");
    }
    private String shortStatus(String value){if(value.startsWith("结果："))return "已完成";if(value.startsWith("需要你确认："))return "等待你确认";return PhoneService.clip(value,70);}
    private void submit(){if(!ready())return;String words=task.getText().toString().trim();if(words.isEmpty()){task.requestFocus();return;}PhoneService.instance.runner.start(words);task.setText("");hideKeyboard();root.requestFocus();
        if(!words.matches("(?s).*(后台|副屏|虚拟屏).*"))moveTaskToBack(true);}
    private void hideKeyboard(){((InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(task.getWindowToken(),0);}
    @Override public boolean dispatchKeyEvent(android.view.KeyEvent event){
        if(event.getAction()==android.view.KeyEvent.ACTION_DOWN && event.isCtrlPressed()){
            if(event.getKeyCode()==android.view.KeyEvent.KEYCODE_L){task.requestFocus();((InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).showSoftInput(task,InputMethodManager.SHOW_IMPLICIT);return true;}
            if(event.getKeyCode()==android.view.KeyEvent.KEYCODE_ENTER){submit();return true;}
            if(event.getKeyCode()==android.view.KeyEvent.KEYCODE_D){startActivity(new Intent(this,LabActivity.class));return true;}
        }
        return super.dispatchKeyEvent(event);
    }
    private void newTask(){if(PhoneService.instance!=null)PhoneService.instance.runner.stop("新任务已就绪");Runner.heard="";Runner.answer="";Runner.answerKind="";task.setText("");hideKeyboard();root.requestFocus();render();}
    private boolean ready(){if(PhoneService.instance==null || !getSharedPreferences("settings",0).getBoolean("consent",false)){disclosure();return false;}try{if(Vault.load(this,getSharedPreferences("settings",0).getString("modelProvider","terra").equals("deepseek")?"deepseek":"key").isEmpty()){settings();return false;}}catch(Exception e){settings();return false;}return true;}
    private void toggleVoice(){
        if(Runner.listening){
            if(Runner.wakeStandby && PhoneService.instance!=null)PhoneService.instance.runner.voiceMode(false);
            else VoiceService.end(true);
            return;
        }
        if(!ready())return;
        pendingStandby=false;
        if(getSharedPreferences("settings",0).getBoolean("voiceConsent",false)){requestVoice();return;}
        message("和豆姐通话","通话期间音频持续发往百炼实时识别，转写和必要的屏幕画面交给所选模型。语音和模型服务可能计费。点击结束通话或通知中的关闭麦克风可停止收音。","开启通话",()->{
            getSharedPreferences("settings",0).edit().putBoolean("voiceConsent",true).apply();requestVoice();
        });
    }
    private void startStandby(){
        if(Runner.listening && Runner.wakeStandby){VoiceService.end(true);return;}
        if(!ready())return;
        if(Runner.running){Toast.makeText(this,"请先暂停当前任务，再进入待命",Toast.LENGTH_SHORT).show();return;}
        Runnable start=()->{
            getSharedPreferences("settings",0).edit().putBoolean("standbyConsent",true).apply();
            pendingStandby=true;
            if(Runner.listening){
                PhoneService phone=PhoneService.instance;
                if(phone!=null){phone.runner.voiceMode(true);homeDeadline=SystemClock.elapsedRealtime()+8000;}
            }else requestVoice();
        };
        if(getSharedPreferences("settings",0).getBoolean("standbyConsent",false)){start.run();return;}
        message("在桌面等你叫我","待命期间麦克风会持续收音，音频发送至百炼云端识别唤醒词，可能产生费用。唤醒后可直接说任务。说「拜拜」退回待命，仍会收音。\n\n要完全关闭，请点悬浮窗的停止键或通知里的「关闭麦克风」。","同意并回到桌面",start);
    }
    private void requestVoice(){
        try{if(Vault.load(this,"asr").isEmpty()){settings();return;}}catch(Exception e){settings();return;}
        if(checkSelfPermission(android.Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED){
            String mic=android.Manifest.permission.RECORD_AUDIO;
            requestPermissions(Build.VERSION.SDK_INT>=33?new String[]{mic,android.Manifest.permission.POST_NOTIFICATIONS}:new String[]{mic},7);
            return;
        }
        startForegroundService(new Intent(this,VoiceService.class).setAction(pendingStandby?"standby":"call"));
        if(pendingStandby)homeDeadline=SystemClock.elapsedRealtime()+8000;
    }
    @Override public void onRequestPermissionsResult(int request,String[] permissions,int[] results){
        super.onRequestPermissionsResult(request,permissions,results);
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
    private void settingsMenu(){hideKeyboard();root.requestFocus();LinearLayout box=sheetContent("偏好与连接");final Dialog[] d={null};box.addView(menuRow("模型与语音配置",modelName()+" / 百炼",()->{d[0].dismiss();settings();}));gap(box,8);box.addView(menuRow("语音与播报","承接语、播报音色与夜间静默",()->{d[0].dismiss();voiceSettings();}));gap(box,8);box.addView(menuRow("手机连接",PhoneService.instance!=null?"无障碍服务已连接":"需要开启无障碍服务",()->{d[0].dismiss();disclosure();}));gap(box,8);box.addView(menuRow("后台执行","连接独立副屏，主屏留给你",()->{d[0].dismiss();message("让豆姐在副屏操作","电脑授权连接这台手机后，用 scrcpy --new-display=576x1280/224 --no-audio 打开副屏。保持连接。\n\n说「后台打开时钟」或在文字任务后加「在后台执行」。说「前台执行」可切回主屏。部分应用不支持多屏，断开时请重新连接。\n\n后台待命只负责听唤醒词，和副屏是两个独立开关。","知道了",()->{});}));gap(box,8);box.addView(menuRow("本地诊断","无账号的操作测试页",()->{d[0].dismiss();startActivity(new Intent(this,LabActivity.class));}));gap(box,8);box.addView(menuRow("流畅画面采集",ScreenStreamService.instance!=null?"实时采集已连接 · 点击停止":"授权屏幕共享，减少截图等待",()->{d[0].dismiss();screenStream();}));gap(box,8);box.addView(menuRow("导出完整诊断","包含截图和动作文本，仅保存在本机",()->{d[0].dismiss();Intent export=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/zip").addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_TITLE,"PhoneDive-debug-"+System.currentTimeMillis()+".zip");startActivityForResult(export,502);}));gap(box,18);box.addView(text("PhoneDive "+appVersion()+"  ·  任务始终由你掌控",11,Design.SECONDARY));d[0]=sheet(box,false);}
    private View menuRow(String title,String caption,Runnable click){LinearLayout box=vertical();box.setPadding(dp(16),dp(16),dp(16),dp(16));box.setBackground(Design.touch(this,Design.SURFACE,18,true));box.addView(text(title,16,Design.INK));gap(box,7);box.addView(text(caption,12,Design.SECONDARY));box.setOnClickListener(v->click.run());box.setSoundEffectsEnabled(false);return box;}
    private EditText keyField(String hint){EditText field=new EditText(this);field.setSingleLine(true);field.setTextSize(14);field.setTextColor(Design.INK);field.setHintTextColor(Design.SECONDARY);field.setHint(hint);field.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);field.setPadding(dp(14),dp(14),dp(14),dp(14));field.setBackground(Design.surface(this,Design.SURFACE,14,true));field.setSoundEffectsEnabled(false);return field;}
    private String modelName(){return getSharedPreferences("settings",0).getString("modelProvider","terra").equals("deepseek")?"DeepSeek Flash 1214":"Terra";}
    private void settings(){
        android.content.SharedPreferences prefs=getSharedPreferences("settings",0);
        LinearLayout box=sheetContent("模型与语音");
        Spinner provider=new Spinner(this);provider.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"官方 DeepSeek Flash 1214 · 非思考","OpenAI GPT‑6.1 Terra"}));
        provider.setSelection(prefs.getString("modelProvider","terra").equals("deepseek")?0:1);box.addView(provider);gap(box,8);
        box.addView(text("各提供商密钥分别加密保存，留空保留。切换会结束当前会话。",12,Design.SECONDARY));gap(box,20);
        EditText key=keyField("所选模型的 API Key · 留空保留");box.addView(key);gap(box,18);
        provider.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){public void onItemSelected(AdapterView<?> p,View v,int position,long id){key.setText("");key.setHint(position==0?"DeepSeek API Key · 留空保留":"OpenAI API Key · 留空保留");}public void onNothingSelected(AdapterView<?> p){}});
        box.addView(text("百炼语音 API Key · 可选",12,Design.SECONDARY));gap(box,8);EditText speech=keyField("输入语音 API Key");box.addView(speech);gap(box,12);
        TextView note=text("DeepSeek 直连 api.deepseek.com；关闭思考模式。语音继续使用原配置。",11,Design.SECONDARY);box.addView(note);gap(box,24);final Dialog[] d={null};
        box.addView(action("保存配置",true,v->{try{
            String selected=provider.getSelectedItemPosition()==0?"deepseek":"terra",slot=selected.equals("deepseek")?"deepseek":"key";
            String value=key.getText().toString().trim(),audioKey=speech.getText().toString().trim();
            if(value.isEmpty() && Vault.load(this,slot).isEmpty()){note.setText("请填写所选模型的 API Key");return;}
            boolean changed=!selected.equals(prefs.getString("modelProvider","terra")) || !value.isEmpty() || !audioKey.isEmpty();
            if(!value.isEmpty())Vault.save(this,slot,value);if(!audioKey.isEmpty())Vault.save(this,"asr",audioKey);
            if(changed && PhoneService.instance!=null)PhoneService.instance.runner.stop("模型配置已更新，请发起新任务");
            prefs.edit().putString("modelProvider",selected).apply();key.setText("");speech.setText("");d[0].dismiss();render();Toast.makeText(this,"配置已保存",Toast.LENGTH_SHORT).show();
        }catch(Exception error){note.setText("保存失败，请重试");}}));gap(box,8);box.addView(action("取消",false,v->{key.setText("");speech.setText("");d[0].dismiss();}));d[0]=sheet(box,true);
    }
    private void voiceSettings(){
        hideKeyboard();root.requestFocus();android.content.SharedPreferences prefs=getSharedPreferences("settings",0);
        LinearLayout box=sheetContent("语音与播报");
        TextView intro=text("连续对话、随时补充、说话即可打断。让手机真正变成 AI 伙伴。",14,Design.SECONDARY);box.addView(intro);gap(box,16);
        Switch wake=new Switch(this);wake.setText("自定义后台唤醒词");wake.setTextColor(Design.INK);wake.setTextSize(14);wake.setChecked(prefs.getBoolean("wakeMode",false));wake.setSoundEffectsEnabled(false);box.addView(wake);gap(box,8);
        EditText wakeWord=new EditText(this);wakeWord.setSingleLine(true);wakeWord.setHint("唤醒词（默认：你好豆包）");wakeWord.setText(prefs.getString("wakePhrase","你好豆包"));wakeWord.setTextColor(Design.INK);wakeWord.setTextSize(13);wakeWord.setPadding(dp(12),dp(10),dp(12),dp(10));wakeWord.setBackground(Design.surface(this,Design.SURFACE,12,true));wakeWord.setVisibility(wake.isChecked()?View.VISIBLE:View.GONE);box.addView(wakeWord);gap(box,6);
        box.addView(text("点击通话直接开聊。后台待命时说「你好豆包」唤醒，说「再见」退回待命，通知栏可完全关闭收音。",11,Design.SECONDARY));gap(box,14);
        wake.setOnCheckedChangeListener((b,checked)->wakeWord.setVisibility(checked?View.VISIBLE:View.GONE));
        Switch replies=new Switch(this);replies.setText("播报必要澄清与最终结果");replies.setTextColor(Design.INK);replies.setTextSize(14);replies.setChecked(prefs.getBoolean("speakReplies",true));replies.setSoundEffectsEnabled(false);box.addView(replies);gap(box,10);
        Switch milestones=new Switch(this);milestones.setText("克制播报阶段成果（不打断任务）");milestones.setTextColor(Design.INK);milestones.setTextSize(14);milestones.setChecked(prefs.getBoolean("speakMilestones",false));milestones.setSoundEffectsEnabled(false);box.addView(milestones);gap(box,16);
        box.addView(text("播报服务与音色",12,Design.SECONDARY));gap(box,8);
        Spinner provider=new Spinner(this);ArrayAdapter<String> choices=new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"豆包 · 复刻音色 / TTS 3.0","豆包官方 · Vivi 2.0","百炼 · 安欢（自然女声）"});provider.setAdapter(choices);int initChoice=prefs.getString("ttsProvider","doubao").equals("bailian")?2:prefs.getString("ttsModel","seed-tts-2.0").equals("doubao-seed-tts-3.0")?0:1;provider.setSelection(initChoice);provider.setBackground(Design.surface(this,Design.SURFACE,14,true));provider.setPadding(dp(12),dp(10),dp(12),dp(10));provider.setSoundEffectsEnabled(false);box.addView(provider);gap(box,12);
        EditText voice=new EditText(this);voice.setSingleLine(true);voice.setHint("TTS 3.0 复刻音色 ID");voice.setTextColor(Design.INK);voice.setTextSize(13);voice.setPadding(dp(12),dp(10),dp(12),dp(10));voice.setBackground(Design.surface(this,Design.SURFACE,12,true));voice.setSoundEffectsEnabled(false);voice.setText(prefs.getString("ttsClonedVoice",prefs.getString("ttsModel","").equals("doubao-seed-tts-3.0")?prefs.getString("ttsVoice",""):""));voice.setVisibility(initChoice==0?View.VISIBLE:View.GONE);box.addView(voice);gap(box,10);
        EditText key=keyField("豆包语音 API Key · 留空保留");key.setVisibility(initChoice==2?View.GONE:View.VISIBLE);box.addView(key);gap(box,8);
        provider.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){public void onItemSelected(AdapterView<?> p,View v,int pos,long id){voice.setVisibility(pos==0?View.VISIBLE:View.GONE);key.setVisibility(pos==2?View.GONE:View.VISIBLE);}public void onNothingSelected(AdapterView<?> p){}});
        box.addView(text("TTS 3.0 使用你在火山控制台复刻的音色；留空密钥会保留已有配置。百炼使用已保存的百炼语音 Key。",11,Design.SECONDARY));gap(box,16);
        TextView quiet=text(System.currentTimeMillis()<prefs.getLong("quietUntil",0)?"静默至早上08:30，当前不会发声":"可临时关闭播报，保留文字和操作能力。",12,Design.ACCENT);box.addView(quiet);gap(box,10);
        box.addView(action("保持静默至早上 08:30",false,v->{prefs.edit().putLong("quietUntil",SpeechOutput.nextMorning()).apply();if(PhoneService.instance!=null)PhoneService.instance.speech.stop();Runner.speaking=false;Runner.speechNotice="静默至早上08:30，结果会保留在屏幕上";quiet.setText("静默至早上08:30，当前不会发声");}));gap(box,16);
        final Dialog[] dialog={null};box.addView(action("保存语音设置",true,v->{try{int choice=provider.getSelectedItemPosition();String cloned=voice.getText().toString().trim();if(choice==0 && cloned.isEmpty()){quiet.setText("请填写火山控制台中的复刻音色 ID");return;}if(!key.getText().toString().trim().isEmpty())Vault.save(this,"tts",key.getText().toString().trim());String selected=choice==2?"bailian":"doubao";String phrase=wakeWord.getText().toString().trim();if(!wake.isChecked() || phrase.isEmpty())phrase="你好豆包";prefs.edit().putBoolean("wakeMode",wake.isChecked()).putString("wakePhrase",phrase).putBoolean("speakReplies",replies.isChecked()).putBoolean("speakMilestones",milestones.isChecked()).putString("ttsProvider",selected).putString("ttsModel",choice==0?"doubao-seed-tts-3.0":"seed-tts-2.0").putString("ttsClonedVoice",cloned).putString("ttsVoice",choice==0?cloned:choice==1?"zh_female_vv_uranus_bigtts":"longanhuan_v3").apply();key.setText("");dialog[0].dismiss();render();}catch(Exception error){quiet.setText("保存失败，请重试");}}));gap(box,8);box.addView(action("返回",false,v->{key.setText("");dialog[0].dismiss();}));
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(false);scroll.addView(box);LinearLayout wrapper=vertical();wrapper.addView(scroll,new LinearLayout.LayoutParams(-1,Math.min(dp(740),getResources().getDisplayMetrics().heightPixels-dp(80))));dialog[0]=sheet(wrapper,true);
    }

    private void history(){hideKeyboard();root.requestFocus();LinearLayout box=sheetContent("本次执行记录");ScrollView log=new ScrollView(this);TextView entries=text(Runner.transcript.isEmpty()?"还没有执行记录。发起任务后，进展会显示在这里。":Runner.transcript.trim(),13,Design.SECONDARY);entries.setLineSpacing(dp(7),1);entries.setTextIsSelectable(true);log.addView(entries);box.addView(log,new LinearLayout.LayoutParams(-1,dp(340)));gap(box,20);final Dialog[] d={null};box.addView(action("返回",true,v->d[0].dismiss()));d[0]=sheet(box,false);}
    @Override public void onResume(){super.onResume();PhoneService.mainVisible=true;if(PhoneService.instance!=null)PhoneService.instance.showControls(false);handler.post(refresh);}
    @Override public void onPause(){super.onPause();homeDeadline=0;PhoneService.mainVisible=false;if(PhoneService.instance!=null)PhoneService.instance.showControls(true);handler.removeCallbacks(refresh);}
    @Override public void onSaveInstanceState(Bundle out){super.onSaveInstanceState(out);out.putString("draft",task.getText().toString());out.putBoolean("pendingStandby",pendingStandby);}
}
