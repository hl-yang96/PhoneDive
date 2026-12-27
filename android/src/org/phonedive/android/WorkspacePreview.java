package org.phonedive.android;

import android.content.Context;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.os.SystemClock;
import android.text.TextUtils;
import android.view.*;
import android.widget.*;
import java.nio.ByteBuffer;

/** Read-only monitor. The activity never starts, captures or controls a display. */
final class WorkspacePreview extends LinearLayout {
    // A single immutable model frame, with no reference to a View or Activity.
    // The producer just publishes its existing byte[]; the consumer owns the bitmap.
    static final class Frame {
        final int width,height;
        final long captured;
        final byte[] rgba;
        Frame(int w,int h,long when,byte[] pixels){
            width=w;height=h;captured=when;rgba=pixels;
        }
    }
    static final class Feed {
        private TaskDisplay target;
        private boolean visible;
        private Frame latest;

        synchronized void bind(TaskDisplay display){
            target=display;
            latest=null;
        }
        synchronized void show(boolean on){
            visible=on;
            if(!on)latest=null;
        }
        synchronized void offer(TaskDisplay display,int w,int h,long when,byte[] pixels){
            if(!visible || display==null || display!=target || !Runner.running ||
                w<=0 || h<=0 || pixels.length!=4L*w*h)return;
            latest=new Frame(w,h,when,pixels);
        }
        synchronized Frame take(){
            Frame frame=latest;
            latest=null;
            return frame;
        }
    }

    private final ImageView image;
    private final FrameLayout phone;
    private final TextView mode,status,hint;
    private final View dot;
    private Bitmap texture;
    private Feed feed;
    private long captured;
    private boolean large;
    private int dp(int n){return Design.dp(getContext(),n);}
    private TextView label(int sp,int ink){
        TextView t=new TextView(getContext());
        t.setTextColor(ink);t.setTextSize(sp);t.setIncludeFontPadding(false);
        t.setGravity(Gravity.CENTER);t.setSoundEffectsEnabled(false);
        return t;
    }
    private void gap(LinearLayout stack,int n){stack.addView(new Space(getContext()),new LayoutParams(1,dp(n)));}

    WorkspacePreview(Context c,View.OnClickListener stop){
        super(c);
        setOrientation(HORIZONTAL);setGravity(Gravity.CENTER_VERTICAL);
        setPadding(dp(15),dp(15),dp(12),dp(15));
        GradientDrawable surface=Design.surface(c,0xd5ffffff,26,true);
        surface.setOrientation(GradientDrawable.Orientation.TL_BR);
        surface.setColors(new int[]{0xe6ffffff,0xbff7faff,0xcdeff9fc});
        setBackground(surface);
        Design.elevate(this,26);

        phone=new FrameLayout(c);
        phone.setBackground(Design.surface(c,0xff282944,17,false));
        Design.elevate(phone,17);
        phone.setPadding(dp(3),dp(3),dp(3),dp(3));
        image=new ImageView(c);
        image.setScaleType(ImageView.ScaleType.FIT_CENTER);
        image.setBackground(Design.surface(c,0xffe3e8f3,14,false));
        image.setClipToOutline(true);
        phone.addView(image,new FrameLayout.LayoutParams(-1,-1));
        phone.setSoundEffectsEnabled(false);
        phone.setOnClickListener(v->{large=!large;resize();});
        addView(phone,new LayoutParams(dp(107),dp(230)));
        resize();
        LinearLayout details=new LinearLayout(c);
        details.setOrientation(VERTICAL);details.setGravity(Gravity.CENTER);
        LayoutParams right=new LayoutParams(0,-2,1);right.leftMargin=dp(10);
        addView(details,right);
        LinearLayout head=new LinearLayout(c);head.setGravity(Gravity.CENTER);
        dot=new View(c);head.addView(dot,new LayoutParams(dp(7),dp(7)));
        mode=label(12,Design.SECONDARY);
        mode.setPadding(dp(6),0,0,0);head.addView(mode);
        details.addView(head);
        gap(details,6);
        details.addView(new AssistantOrb(c,false),new LayoutParams(dp(65),dp(65)));
        gap(details,4);
        status=label(15,Design.INK);status.setMaxLines(2);status.setEllipsize(TextUtils.TruncateAt.END);
        status.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
        details.addView(status,new LayoutParams(-1,dp(44)));
        hint=label(12,Design.SECONDARY);hint.setText("可切换到其他应用");
        details.addView(hint);gap(details,14);
        LinearLayout button=new LinearLayout(c);
        button.setGravity(Gravity.CENTER);button.setSoundEffectsEnabled(false);
        button.setBackground(Design.touch(c,0x165348a5,22,false));
        button.setContentDescription("停止后台任务");button.setOnClickListener(stop);
        button.addView(new Design.Icon(c,"stop",Design.ACCENT),new LayoutParams(dp(28),dp(28)));
        TextView stopText=label(14,Design.ACCENT);stopText.setText("停止操作");
        button.addView(stopText);
        details.addView(button,new LayoutParams(dp(112),dp(44)));
        setVisibility(GONE);
    }
    private void resize(){
        LayoutParams lp=(LayoutParams)phone.getLayoutParams();
        int max=Math.max(dp(92),getResources().getDisplayMetrics().widthPixels-dp(218));
        int w=Math.min(dp(large?137:101),max);
        lp.width=w+dp(6);lp.height=Math.round(w*1280f/576)+dp(6);
        phone.setLayoutParams(lp);
        phone.setContentDescription(large?"缩小副屏预览":"放大副屏预览");
    }
    private void clearImage(){
        captured=0;
        image.setImageDrawable(null);
        texture=null;
    }
    void hide(){
        if(feed!=null)feed.show(false);
        feed=null;
        if(texture!=null)clearImage();
        if(large){large=false;resize();}
        setVisibility(GONE);
    }
    @Override protected void onDetachedFromWindow(){hide();super.onDetachedFromWindow();}

    void render(Feed source,String message){
        if(feed!=source){hide();feed=source;feed.show(true);}
        setVisibility(VISIBLE);
        Frame f=source.take();
        long now=SystemClock.elapsedRealtime();
        if(f!=null && now-f.captured<1800){
            if(texture==null || texture.getWidth()!=f.width || texture.getHeight()!=f.height){
                texture=Bitmap.createBitmap(f.width,f.height,Bitmap.Config.ARGB_8888);
                image.setImageBitmap(texture);
            }
            texture.copyPixelsFromBuffer(ByteBuffer.wrap(f.rgba));
            captured=f.captured;
            image.invalidate();
        }
        if(texture!=null && now-captured>=1800)clearImage();
        boolean live=texture!=null;
        String title=live?"副屏实况":"等待副屏画面";
        if(!title.contentEquals(mode.getText())){
            mode.setText(title);
            dot.setBackground(Design.surface(getContext(),live?0xff129e86:0xff9b98b7,4,false));
        }
        if(!message.contentEquals(status.getText()))status.setText(message);
    }
}
