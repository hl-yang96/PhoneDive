package org.phonedive.android;

import android.app.Instrumentation;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.os.Bundle;
import android.os.SystemClock;
import java.io.File;
import java.io.FileOutputStream;
import java.util.HashSet;

/** Silent renderer check. No microphone, speaker, model key, screen capture or vault reset. */
public final class AvatarChecks extends Instrumentation {
    @Override public void onCreate(Bundle args){super.onCreate(args);start();}
    @Override public void onStart(){
        Bundle report=new Bundle();
        try {
            Bitmap board=Bitmap.createBitmap(1260,1350,Bitmap.Config.ARGB_8888);
            Canvas c=new Canvas(board);
            c.drawColor(0xffeef0ff);
            Paint lab=new Paint(Paint.ANTI_ALIAS_FLAG);
            lab.setColor(0xff292746);lab.setTextAlign(Paint.Align.CENTER);lab.setTextSize(32);
            String[] titles={"豆姐大睡中","语音待命","听你说","操作中","说话中","等你确认","完成啦","长按酣睡","轻声说"};
            HashSet<Integer> checks=new HashSet<>();
            runOnMainSync(()->{
                for(int i=0;i<titles.length;i++){
                    Runner.listening=i==1||i==2||(i==4||i==8);
                    Runner.voiceReady=Runner.listening;
                    Runner.wakeStandby=i==1;Runner.running=i==3;Runner.speaking=(i==4||i==8);
                    Runner.answerKind=i==5?"question":i==6?"answer":"";
                    Runner.outputLevel=i==8?.10f:.48f;Runner.outputAt=SystemClock.elapsedRealtime();
                    if(AssistantOrb.current().ordinal()!=(i==7?0:i==8?4:i))throw new AssertionError("state "+i);
                    int x=i%3*420,y=i/3*450;
                    for(int side:new int[]{318,76}){
                        AssistantOrb orb=new AssistantOrb(getTargetContext(),side==318);
                        orb.layout(0,0,side,side);
                        Bitmap frame=Bitmap.createBitmap(side,side,Bitmap.Config.ARGB_8888);
                        Canvas tile=new Canvas(frame);
                        for(int pass=0;pass<16;pass++){if(i==7 && pass==1)orb.snore(); frame.eraseColor(0);orb.draw(tile);}
                        c.drawBitmap(frame,x+(side==318?51:282),y+(side==318?15:328),null);
                        int[] pixels=new int[side*side];frame.getPixels(pixels,0,side,0,0,side,side);
                        checks.add(java.util.Arrays.hashCode(pixels));frame.recycle();
                    }
                    c.drawText(titles[i],x+180,y+382,lab);
                }
                Runner.voiceReady=Runner.listening=Runner.speaking=Runner.running=Runner.wakeStandby=false;
                Runner.outputLevel=0;Runner.answerKind="";
            });
            for(AssistantOrb.Mood m:AssistantOrb.Mood.values()){
                boolean idle=m==AssistantOrb.Mood.READY || m==AssistantOrb.Mood.SLEEP;
                for(float level:new float[]{0,.2f,.9f}){
                    if((AssistantOrb.cell(m,level)==8)!=idle)throw new AssertionError("Wrong idle tile for "+m);
                }
            }
            Bitmap sheet=android.graphics.BitmapFactory.decodeResource(getTargetContext().getResources(),R.drawable.doujie_atlas);
            Bitmap icon=Bitmap.createBitmap(648,648,Bitmap.Config.ARGB_8888);
            new Canvas(icon).drawBitmap(sheet,new android.graphics.Rect(10,4,416,410),
                new android.graphics.Rect(119,119,529,529),new Paint(Paint.FILTER_BITMAP_FLAG));
            try(FileOutputStream out=new FileOutputStream(new File(getTargetContext().getCacheDir(),"doujie-icon.webp"))){
                icon.compress(Bitmap.CompressFormat.WEBP_LOSSLESS,100,out);
            }
            // Idle and standby intentionally share both sizes.
            if(checks.size()<16)throw new AssertionError("Visual states collapsed");
            try(FileOutputStream out=new FileOutputStream(new File(getTargetContext().getCacheDir(),"avatar-check.png"))){
                board.compress(Bitmap.CompressFormat.PNG,100,out);
            }
            report.putString("stream","PASS shared sleep tile and active moods in 2 sizes\n");
            finish(-1,report);
        }catch(Throwable e){report.putString("stream","FAIL "+e.toString());finish(0,report);}
    }
}
