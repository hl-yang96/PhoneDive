package org.phonedive.android;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** Account-free fixture for real accessibility screenshot/input/gesture checks. */
public final class LabActivity extends Activity {
    static volatile LabActivity current;
    volatile String entered = "";
    volatile boolean clicked, held;
    volatile int scrollY;
    EditText editor;
    ScrollView scroller;
    Button frameProbe;
    boolean probing;
    @Override public void onCreate(Bundle state) {
        super.onCreate(state); current = this;
        ScrollView scroll = new ScrollView(this);scroller=scroll;
        scroll.setOnScrollChangeListener((v,x,y,oldX,oldY)->scrollY=y);
        LinearLayout content = new LinearLayout(this); content.setOrientation(LinearLayout.VERTICAL); content.setPadding(24,50,24,40);
        content.setBackgroundColor(Color.WHITE); scroll.addView(content); setContentView(scroll);
        TextView title = new TextView(this); title.setText("PhoneDive 能力测试"); title.setTextSize(25); content.addView(title);
        android.view.View animation=new android.view.View(this){
            final android.graphics.Paint paint=new android.graphics.Paint(3);
            @Override protected void onDraw(android.graphics.Canvas canvas){
                paint.setColor(0xff718b9b);
                float x=probing?(android.os.SystemClock.uptimeMillis()%1600)/1600f*(getWidth()-32)+16:16;
                canvas.drawCircle(x,16,7,paint);
                if(probing)postInvalidateOnAnimation();
            }
        };content.addView(animation,new LinearLayout.LayoutParams(-1,32));
        frameProbe=new Button(this);frameProbe.setText("采集帧率与延迟（8秒）");frameProbe.setSoundEffectsEnabled(false);
        frameProbe.setOnClickListener(v->{
            if(probing)return;
            probing=true;animation.invalidate();frameProbe.setEnabled(false);
            if(PhoneService.instance!=null)PhoneService.instance.runner.stop("开始静音采集测试");
            new Thread(()->{
                try{
                    Thread.sleep(600);
                    if(PhoneService.instance==null)throw new IllegalStateException("请先开启无障碍服务");
                    if(!com.chaquo.python.Python.isStarted())com.chaquo.python.Python.start(new com.chaquo.python.android.AndroidPlatform(this));
                    String report=com.chaquo.python.Python.getInstance().getModule("phonedive_diagnostics").callAttr("frame_rate_probe",new NativeHost(PhoneService.instance),new java.io.File(getFilesDir(),"frame-rate-benchmark.json").getAbsolutePath()).toString();
                    runOnUiThread(()->{frameProbe.setText(report);});
                }catch(Exception error){runOnUiThread(()->frameProbe.setText("采集测试未完成："+error.getClass().getSimpleName()));}
                finally{runOnUiThread(()->{probing=false;frameProbe.setEnabled(true);});}
            },"PhoneDive-frame-probe").start();
        });content.addView(frameProbe);
        Button timing=new Button(this);timing.setSoundEffectsEnabled(false);timing.setText("查看最近任务耗时");
        timing.setOnClickListener(v->{
            timing.setEnabled(false);
            new Thread(()->{
                String report;
                try{
                    if(!com.chaquo.python.Python.isStarted())com.chaquo.python.Python.start(new com.chaquo.python.android.AndroidPlatform(getApplicationContext()));
                    report=com.chaquo.python.Python.getInstance().getModule("phonedive_diagnostics")
                        .callAttr("timing_summary",getFilesDir().getAbsolutePath(),android.os.SystemClock.elapsedRealtime()).toString();
                }catch(Exception ignored){report="暂时无法读取耗时记录";}
                String detail=report;
                runOnUiThread(()->{
                    timing.setEnabled(true);
                    if(isFinishing() || isDestroyed())return;
                    TextView body=new TextView(this);body.setText(detail);body.setTextSize(14);
                    body.setTextIsSelectable(true);body.setPadding(42,30,42,30);body.setLineSpacing(6,1);
                    ScrollView log=new ScrollView(this);log.addView(body);
                    new android.app.AlertDialog.Builder(this).setTitle("本机耗时").setView(log)
                        .setPositiveButton("关闭",null).show();
                });
            },"PhoneDive-local-timings").start();
        });content.addView(timing);
        EditText input = new EditText(this); editor=input; input.setHint("测试中文输入"); input.setContentDescription("测试中文输入"); content.addView(input);
        TextView result = new TextView(this); result.setText("等待核对"); result.setTextSize(20);
        Button confirm = new Button(this); confirm.setText("核对文字"); confirm.setOnClickListener(v->{ entered=input.getText().toString(); clicked=true; result.setText("已核对："+entered); }); content.addView(confirm);
        Button hold = new Button(this); hold.setText("长按测试"); hold.setOnLongClickListener(v->{ held=true; result.setText("长按成功"); return true; }); content.addView(hold);
        content.addView(result);
        Button benchmark=new Button(this);benchmark.setText("图像校验性能测试");benchmark.setSoundEffectsEnabled(false);
        benchmark.setOnClickListener(v->{benchmark.setEnabled(false);new Thread(()->{
            try{
                if(PhoneService.instance==null)throw new IllegalStateException("请先开启无障碍服务");
                if(!com.chaquo.python.Python.isStarted())com.chaquo.python.Python.start(new com.chaquo.python.android.AndroidPlatform(this));
                String report=com.chaquo.python.Python.getInstance().getModule("phonedive_diagnostics").callAttr("benchmark",new NativeHost(PhoneService.instance),new java.io.File(getFilesDir(),"matcher-benchmark.json").getAbsolutePath()).toString();
                runOnUiThread(()->result.setText(report));
            }catch(Exception error){runOnUiThread(()->result.setText("性能测试未完成："+error.getClass().getSimpleName()));}
            finally{runOnUiThread(()->benchmark.setEnabled(true));}
        },"PhoneDive-benchmark").start();});content.addView(benchmark);
        for (int i=1;i<=32;i++) { TextView row = new TextView(this); row.setText("滚动测试条目 " + i); row.setTextSize(20); row.setPadding(0,20,0,20); content.addView(row); }
    }
    @Override public boolean dispatchKeyEvent(android.view.KeyEvent event){
        if(event.getAction()==android.view.KeyEvent.ACTION_DOWN && event.isCtrlPressed()){
            if(event.getKeyCode()==android.view.KeyEvent.KEYCODE_F){frameProbe.performClick();return true;}
            if(event.getKeyCode()==android.view.KeyEvent.KEYCODE_S){
                if(ScreenStreamService.instance!=null){stopService(new android.content.Intent(this,ScreenStreamService.class));return true;}
                android.media.projection.MediaProjectionManager manager=getSystemService(android.media.projection.MediaProjectionManager.class);
                startActivityForResult(android.os.Build.VERSION.SDK_INT>=34?manager.createScreenCaptureIntent(android.media.projection.MediaProjectionConfig.createConfigForDefaultDisplay()):manager.createScreenCaptureIntent(),501);return true;
            }
        }
        return super.dispatchKeyEvent(event);
    }
    @Override protected void onActivityResult(int request,int result,android.content.Intent data){
        super.onActivityResult(request,result,data);
        if(request==501 && result==RESULT_OK && data!=null)startForegroundService(new android.content.Intent(this,ScreenStreamService.class).putExtra("result",result).putExtra("consent",data));
    }
    @Override public void onDestroy() { if(current==this)current=null; super.onDestroy(); }
}
