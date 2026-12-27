package org.phonedive.android;

import android.app.Instrumentation;
import android.content.Intent;
import android.graphics.Point;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.MotionEvent;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.lang.reflect.Field;
import java.util.concurrent.atomic.AtomicLong;
import org.json.JSONArray;
import org.json.JSONObject;

/** Measured against dispatchPixels (not the legacy gesture fixture). No model, accounts or audio. */
public final class ScrollChecks extends Instrumentation {
    private volatile int up, downs, ups;
    private volatile long downTime, upTime;
    private volatile boolean resumed;
    private boolean reference;
    @Override public void onCreate(Bundle args){
        super.onCreate(args);
        reference="true".equals(args.getString("reference"));
        start();
    }
    private void report(String text){
        Bundle b=new Bundle();b.putString("stream",text+"\n");sendStatus(1,b);
    }
    @Override public void onStart(){
        Bundle result=new Bundle();
        try{
            getTargetContext().startActivity(new Intent(getTargetContext(),LabActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            long until=SystemClock.elapsedRealtime()+10000;
            while((PhoneService.instance==null || LabActivity.current==null) && SystemClock.elapsedRealtime()<until)Thread.sleep(100);
            final PhoneService service=PhoneService.instance;
            final LabActivity lab=LabActivity.current;
            if(service==null || lab==null)throw new IllegalStateException("lab or accessibility unavailable");
            Field field=Runner.class.getDeclaredField("generation");field.setAccessible(true);
            final long generation=((AtomicLong)field.get(null)).get();
            Point screen=new Point();
            ScrollView view=lab.scroller;
            runOnMainSync(()->{
                lab.getDisplay().getRealSize(screen);
                LinearLayout list=(LinearLayout)view.getChildAt(0);
                list.removeAllViews();
                for(int i=0;i<240;i++){
                    TextView row=new TextView(lab);row.setText("  PhoneDive    ·    "+(i+1));row.setTextSize(20);
                    row.setHeight(screen.y/10);row.setBackgroundColor(i%2==0?0xffe8eaff:0xffffffff);
                    list.addView(row);
                }
                view.setOnTouchListener((v,e)->{
                    if(e.getActionMasked()==MotionEvent.ACTION_DOWN){downs++;downTime=e.getEventTime();}
                    if(e.getActionMasked()==MotionEvent.ACTION_UP){ups++;up=view.getScrollY();upTime=e.getEventTime();}
                    return false;
                });
                lab.getWindow().getDecorView().getViewTreeObserver().addOnWindowFocusChangeListener(f->resumed=f);
                resumed=lab.hasWindowFocus();
            });
            Thread.sleep(650);
            boolean valid=true;
            final int h=screen.y, mid=screen.x/2;
            for(int amt:new int[]{700,-700,483,-483,180,-180,700,-700,700,-700}){
                if(!resumed || lab!=LabActivity.current)throw new IllegalStateException("lost fixture focus");
                int start=Math.abs(amt)==700 ? (amt>0?850:150) : (amt>0?747:264);
                int from=Math.round((h-1)*start/1000f),to=Math.round((h-1)*(start-amt)/1000f);
                int base=h*10;
                runOnMainSync(()->view.scrollTo(0,base));
                Thread.sleep(120);
                if(view.getScrollY()!=base)throw new IllegalStateException("list still moving");
                downs=ups=0;
                JSONObject args=new JSONObject().put("size",new JSONArray(new int[]{screen.x,h}))
                    .put("start",new JSONArray(new int[]{mid,from})).put("end",new JSONArray(new int[]{mid,to}));
                long begin=SystemClock.elapsedRealtime();
                boolean ok=service.dispatchPixels(args,generation,()->resumed && lab==LabActivity.current && lab.hasWindowFocus());
                long elapsed=SystemClock.elapsedRealtime()-begin;
                Thread.sleep(reference?2400:800);
                int after=view.getScrollY(),distance=after-base;
                boolean match=ok && ups==1 && downs==1 && Math.abs(after-up)<60
                    && Math.abs(distance-(from-to))<Math.max(100,h/14);
                report("scroll requested="+(from-to)+" up="+(up-base)+" settled="+distance+
                       " drift="+(after-up)+" view="+view.getHeight()+" elapsed_ms="+elapsed+
                       " touch_ms="+(upTime-downTime)+" down/up="+downs+"/"+ups+" match="+match);
                valid &= match;
            }
            if(!reference && !valid)throw new AssertionError("distance, fling or contact count");
            result.putString("stream",reference?"REFERENCE complete":"PASS controlled scrolling");
            finish(-1,result);
        }catch(Throwable e){
            result.putString("stream","FAIL "+e.toString());finish(0,result);
        }
    }
}
