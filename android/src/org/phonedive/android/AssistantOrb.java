package org.phonedive.android;

import android.content.Context;
import android.graphics.*;
import android.os.SystemClock;
import android.view.View;

/** A single transparent expression atlas for the home screen and floating controller.
 * All coordinates are local to a 240-unit artboard. No GIF timer or video decoder. */
final class AssistantOrb extends View {
    enum Mood { READY, SLEEP, LISTEN, WORK, TALK, ASK, DONE }
    static Mood current() {
        if (Runner.speaking) return Mood.TALK;
        if (Runner.running) return Mood.WORK;
        if (Runner.listening && Runner.wakeStandby) return Mood.SLEEP;
        if ("question".equals(Runner.answerKind)) return Mood.ASK;
        if (Runner.listening) return Mood.LISTEN;
        return "answer".equals(Runner.answerKind) ? Mood.DONE : Mood.READY;
    }

    private static Bitmap sheet;
    // The same drooling tile is used with the mic off and while waiting for a wake word.
    private static final int[] CELLS={8,8,4,5,1,6,7};
    private static final String[] LABELS={"豆姐大睡中，点按语音输入","豆姐大睡中，语音待命","在听","操作中","说话中","等你确认","完成了"};
    private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG|Paint.FILTER_BITMAP_FLAG);
    private final Rect source=new Rect();
    private final RectF bounds=new RectF();
    private final Path star=new Path();
    private final boolean hero;
    private final long birth=SystemClock.uptimeMillis();
    private long snoreUntil;
    private Mood previous;
    private float volume;
    AssistantOrb(Context context){this(context,false);}
    AssistantOrb(Context context,boolean hero){
        super(context);this.hero=hero;
        setSoundEffectsEnabled(false);
        if(sheet==null)sheet=BitmapFactory.decodeResource(getResources(),R.drawable.doujie_atlas);
        star.moveTo(0,-1);star.quadTo(0,0,.82f,0);star.quadTo(0,0,0,1);
        star.quadTo(0,0,-.82f,0);star.quadTo(0,0,0,-1);
    }
    void snore(){
        if(sleeping(current())){
            snoreUntil=SystemClock.uptimeMillis()+1950;invalidate();
        }
    }
    private void glint(Canvas c,float x,float y,float radius,int color){
        c.save();c.translate(x,y);c.scale(radius,radius);paint.setColor(color);c.drawPath(star,paint);c.restore();
    }
    static boolean sleeping(Mood m){return m==Mood.READY || m==Mood.SLEEP;}
    static int cell(Mood m,float volume){
        if(m==Mood.TALK)return volume<.085f?0:volume<.44f?1:2;
        return CELLS[m.ordinal()];
    }
    @Override protected void onDraw(Canvas c){
        if(getWidth()==0 || getHeight()==0)return;
        Mood m=current();
        long now=SystemClock.elapsedRealtime(),clock=SystemClock.uptimeMillis();
        float t=(clock-birth)*.001f;
        if(previous!=m){
            previous=m;snoreUntil=0;volume=0;
            if(hero)setContentDescription(LABELS[m.ordinal()]);
        }
        float level=m==Mood.TALK && now-Runner.outputAt<250?Runner.outputLevel:
            m==Mood.LISTEN && now-Runner.audioAt<200?Runner.audioLevel:0;
        volume+=(Math.min(1,level*2.4f)-volume)*.53f;
        int tile=cell(m,volume);
        boolean asleep=sleeping(m), snoring=asleep && clock<snoreUntil;
        float bob=(float)Math.sin(t*(asleep?1.5:2.55));
        float k=Math.min(getWidth(),getHeight())/240f;
        c.save();c.translate(getWidth()*.5f,getHeight()*.5f);c.scale(k,k);c.translate(-120,-120);
        if(hero){
            paint.setColor(0x88ffffff);c.drawCircle(120,120,105,paint);
            paint.setColor(0x18595570);c.drawOval(63,216,177,229,paint);
        }else{
            paint.setColor(0xfff5f7ff);c.drawCircle(120,120,118,paint);
        }
        // Source cell coordinates compensate the 8px horizontal offset of the sheet.
        int w=sheet.getWidth()/3,h=sheet.getHeight()/3,col=tile%3,row=tile/3;
        int sx=col==0?10:(col==1?415:830),sy=row*h+4;
        source.set(sx,sy,sx+w-12,sy+h-12);
        float size=hero?211:228;
        float y=120+(hero?bob*2.3f:bob)-volume*2;
        bounds.set(120-size/2,y-size/2,120+size/2,y+size/2);
        paint.setColor(Color.WHITE);c.drawBitmap(sheet,source,bounds,paint);
        if(m==Mood.LISTEN||m==Mood.TALK){
            paint.setColor(m==Mood.TALK?0xffd84e43:0xff5348a5);
            for(int i=0;i<3;i++){
                float length=4+volume*(10+7*(float)Math.sin(16*t+i*1.6));
                c.drawRoundRect(196+9*i,60-length,201+9*i,60+length,3,3,paint);
            }
        }else if(m==Mood.WORK){
            float phase=(t*1.65f)%1;
            paint.setColor(0xff8df9dd);paint.setStyle(Paint.Style.STROKE);paint.setStrokeWidth(3);
            paint.setAlpha((int)(255*(1-phase)));c.drawCircle(124,192,3+10*phase,paint);
            paint.setStyle(Paint.Style.FILL);paint.setAlpha(255);
        }else if(asleep){
            paint.setColor(0xff544b85);
            paint.setFakeBoldText(true);
            paint.setTextSize(snoring?31:24);
            c.drawText("z",187,56+bob*4,paint);
            paint.setTextSize(snoring?24:18);
            c.drawText("z",202,37+bob*4,paint);
            if(snoring){paint.setTextSize(16);c.drawText("z",217,20+bob*3,paint);}
        }else if(hero || m==Mood.DONE){
            glint(c,27,60,11+bob*3,0xff766aca);glint(c,209,38,9-bob*3,0xff298f89);
        }
        c.restore();
        if(isShown())postInvalidateDelayed(asleep?120:42);
    }
}
