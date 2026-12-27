package org.phonedive.android;

import android.accessibilityservice.AccessibilityService.GestureResultCallback;
import android.accessibilityservice.GestureDescription;
import android.accessibilityservice.GestureDescription.StrokeDescription;
import android.graphics.Path;
import java.util.concurrent.CompletableFuture;
import java.util.function.BooleanSupplier;

/** Android samples a Path at constant speed. Use timed continuations for a slow release. */
final class PixelGesture {
    final boolean braked;
    final long duration;
    private final float[] xs, ys;
    private final long[] times;

    PixelGesture(float x, float y, float ex, float ey, boolean swipe, double hold, int displayHeight) {
        float dx=ex-x, dy=ey-y;
        long press=Math.max(1, Math.round(hold*1000));
        braked=swipe && Math.abs(dy)>Math.abs(dx) && Math.abs(dy)>=16;
        if (braked) {
            // Reserve two physical pixels for the final slow MOVE. A purely stationary
            // continuation can generate just UP and leave stale fling velocity behind.
            float tail=1-2/Math.abs(dy);
            xs=new float[]{x,x+tail*dx,ex};
            ys=new float[]{y,y+tail*dy,ey};
            // Scale by screen fraction, not physical resolution. About 140 ms
            // for a short drag and 260 ms for a page, then stop before lifting.
            float fraction=Math.min(.70f,Math.abs(dy)/displayHeight);
            long travel=100+Math.round(228*fraction);
            times=new long[]{Math.round(hold*1000)+travel,96};
        } else {
            xs=new float[]{x,ex};
            ys=new float[]{y,ey};
            times=new long[]{press+(swipe?154:0)};
        }
        long sum=0;
        for(long t:times)sum+=t;
        duration=sum;
    }

    void dispatch(PhoneService service,int display,long generation,BooleanSupplier current,
                  CompletableFuture<Boolean> done) {
        new GestureResultCallback() {
            int segment;
            StrokeDescription stroke;
            boolean releasing;

            void next() {
                try {
                    if(!releasing) {
                        try {
                            service.runner.check(generation);
                            if(done.isDone() || !current.getAsBoolean())throw new InterruptedException();
                        } catch(InterruptedException revoked) {
                            if(stroke==null)throw revoked;
                            // End only the existing pointer at its last position. Never
                            // start another gesture or move farther after cancellation.
                            releasing=true;
                        }
                    }
                    int i=segment;
                    Path path=new Path();
                    path.moveTo(xs[i],ys[i]);
                    if(!releasing && (xs[i]!=xs[i+1] || ys[i]!=ys[i+1]))path.lineTo(xs[i+1],ys[i+1]);
                    long time=releasing?1:times[i];
                    boolean more=!releasing && i+1<times.length;
                    stroke=stroke==null ? new StrokeDescription(path,0,time,more)
                        : stroke.continueStroke(path,0,time,more);
                    GestureDescription description=new GestureDescription.Builder()
                        .setDisplayId(display).addStroke(stroke).build();
                    service.markInjected(time);
                    if(!service.dispatchGesture(description,this,service.main))done.complete(false);
                } catch(Exception error) {
                    done.completeExceptionally(error);
                }
            }

            @Override public void onCompleted(GestureDescription gesture) {
                if(releasing)done.complete(false);
                else if(++segment<times.length)next();
                else done.complete(true);
            }

            @Override public void onCancelled(GestureDescription gesture) {
                done.complete(false);
            }
        }.next();
    }
}
