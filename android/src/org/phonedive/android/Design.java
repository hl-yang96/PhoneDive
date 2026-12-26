package org.phonedive.android;

import android.content.Context;
import android.graphics.*;
import android.graphics.drawable.*;
import android.view.View;

/** Shared visual tokens and original, resolution-independent line icons. */
final class Design {
    static final int PAPER=0xffdce8ef, SURFACE=0xffe8f1f7, INK=0xff292746,
        SECONDARY=0xff605f79, LINE=0xfff5fbff, SOFT=0xcfffffff,
        ACCENT=0xff5348a5, LILAC=0xffd9e4f0;
    static int dp(Context c,float n){return Math.round(n*c.getResources().getDisplayMetrics().density);}
    static GradientDrawable surface(Context c,int fill,float radius,boolean border){
        GradientDrawable out=new GradientDrawable();
        if(fill==SURFACE || fill==PAPER){out.setOrientation(GradientDrawable.Orientation.TL_BR);out.setColors(new int[]{0xfff0f7fb,fill==PAPER?PAPER:0xffdde9f1});}
        else out.setColor(fill);
        out.setCornerRadius(dp(c,radius));
        if(border)out.setStroke(dp(c,1),0xbfffffff);return out;
    }
    static void elevate(View view,float radius){
        Context c=view.getContext();view.setElevation(dp(c,10));
        view.setOutlineAmbientShadowColor(0xff6b829c);view.setOutlineSpotShadowColor(0xff6b829c);
        view.setOutlineProvider(new android.view.ViewOutlineProvider(){
            @Override public void getOutline(View v,Outline outline){outline.setRoundRect(0,0,v.getWidth(),v.getHeight(),dp(c,radius));}
        });
    }

    static android.graphics.drawable.Drawable touch(Context c,int fill,float radius,boolean border){
        GradientDrawable mask=surface(c,0xffffffff,radius,false);
        return new RippleDrawable(android.content.res.ColorStateList.valueOf(0x1420221f),surface(c,fill,radius,border),mask);
    }
    static final class Icon extends View {
        final String kind;final int color;final Paint p=new Paint(3);
        Icon(Context c,String kind,int color){super(c);this.kind=kind;this.color=color;setSoundEffectsEnabled(false);}
        @Override protected void onDraw(Canvas c){
            super.onDraw(c);float scale=Math.min(getWidth(),getHeight())/48f;
            c.save();c.translate((getWidth()-24*scale)/2,(getHeight()-24*scale)/2);c.scale(scale,scale);
            p.setColor(color);p.setStrokeWidth(1.65f);p.setStyle(Paint.Style.STROKE);p.setStrokeCap(Paint.Cap.ROUND);p.setStrokeJoin(Paint.Join.ROUND);
            Path a=new Path();
            switch(kind){
                case "send": c.drawLine(12,19,12,5,p);a.moveTo(6.5f,10.5f);a.lineTo(12,5);a.lineTo(17.5f,10.5f);c.drawPath(a,p);break;
                case "mic":c.drawRoundRect(9,3,15,14,3,3,p);c.drawArc(6,6,18,18,0,180,false,p);c.drawLine(12,18,12,21,p);c.drawLine(9,21,15,21,p);break;
                case "voice":for(int i=0;i<5;i++){float h=new float[]{5,11,17,10,5}[i];c.drawLine(4+i*4,12-h/2,4+i*4,12+h/2,p);}break;
                case "settings":c.drawLine(4,7,20,7,p);c.drawLine(4,17,20,17,p);p.setStyle(Paint.Style.FILL);c.drawCircle(9,7,3,p);c.drawCircle(16,17,3,p);break;
                case "history":c.drawArc(4,4,20,20,220,310,false,p);a.moveTo(3,4);a.lineTo(3,9);a.lineTo(8,9);c.drawPath(a,p);c.drawLine(12,7,12,12,p);c.drawLine(12,12,16,14,p);break;
                case "plus":c.drawLine(12,5,12,19,p);c.drawLine(5,12,19,12,p);break;
                case "search":c.drawCircle(10.5f,10.5f,6.5f,p);c.drawLine(15.5f,15.5f,20,20,p);break;
                case "scan":for(int i=0;i<4;i++){c.save();c.rotate(i*90,12,12);a.reset();a.moveTo(4,9);a.lineTo(4,4);a.lineTo(9,4);c.drawPath(a,p);c.restore();}c.drawLine(8,10,16,10,p);c.drawLine(8,14,14,14,p);break;
                case "stop":p.setStyle(Paint.Style.FILL);c.drawRoundRect(6,6,18,18,3,3,p);break;
                case "close":c.drawLine(6,6,18,18,p);c.drawLine(18,6,6,18,p);break;
                case "check":a.moveTo(5,12);a.lineTo(10,17);a.lineTo(19,7);c.drawPath(a,p);break;
                default:c.drawCircle(12,12,7,p);
            }
            c.restore();
        }
    }
    static final class VoiceWave extends View {
        final Paint paint=new Paint(3);float displayed;
        VoiceWave(Context c){super(c);setContentDescription("麦克风实时音量");}
        @Override protected void onDraw(Canvas canvas){
            super.onDraw(canvas);
            float value=Runner.speaking && android.os.SystemClock.elapsedRealtime()-Runner.outputAt<220?Runner.outputLevel:Runner.listening && Runner.voiceReady && android.os.SystemClock.elapsedRealtime()-Runner.audioAt<180?Runner.audioLevel:0;
            displayed+=(value-displayed)*.5f;
            float unit=Math.min(getResources().getDisplayMetrics().density,getWidth()/72f),step=9*unit,width=4*unit;
            float[] profile={.35f,.65f,1,.8f,.55f,.9f,.4f};
            float start=getWidth()/2f-(profile.length-1)*step/2;
            paint.setColor(INK);
            for(int i=0;i<profile.length;i++){
                float h=(4+displayed*30*profile[i])*unit;
                canvas.drawRoundRect(start+i*step-width/2,getHeight()/2f-h/2,start+i*step+width/2,getHeight()/2f+h/2,width,width,paint);
            }
            if(Runner.listening && isShown())postInvalidateDelayed(45);
        }
    }

    /** A quiet sculptural mark. Motion represents working state, never an audio meter. */
    static final class Presence extends View {
        final Paint p=new Paint(3);boolean working;long origin=android.os.SystemClock.uptimeMillis();
        Presence(Context c){super(c);setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);}
        void working(boolean on){if(working!=on){working=on;invalidate();}}
        @Override protected void onDraw(Canvas c){
            super.onDraw(c);float size=Math.min(getWidth(),getHeight()),x=getWidth()/2f,y=getHeight()/2f;
            p.setStyle(Paint.Style.FILL);p.setShader(new RadialGradient(x,y,size*.46f,new int[]{0xfff2f8fc,0xffdeebf2,0x00dce8ef},new float[]{0,.58f,1},Shader.TileMode.CLAMP));
            c.drawCircle(x,y,size*.47f,p);p.setShader(null);
            c.save();c.translate(x,y);c.scale(size/160,size/160);
            if(working)c.rotate((android.os.SystemClock.uptimeMillis()-origin)/90f);
            p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(1.2f);p.setColor(0xff40556b);
            for(int i=0;i<6;i++){c.save();c.rotate(i*30);c.drawOval(-21,-42,21,42,p);c.restore();}
            p.setStyle(Paint.Style.FILL);p.setColor(INK);c.drawCircle(0,0,3,p);c.restore();
            if(working && isShown())postInvalidateDelayed(48);
        }
    }
}
