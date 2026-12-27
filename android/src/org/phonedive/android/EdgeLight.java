package org.phonedive.android;

import android.content.Context;
import android.graphics.*;
import android.os.SystemClock;
import android.view.View;

/**
 * State-reactive, inward-fading aurora display border inspired by flagship AI phones.
 * Strictly non-touchable and invisible to accessibility traversal.
 */
final class EdgeLight extends View {
    private static final int[] OPERATING_COLORS = {
        0xff3ba8ff, 0xff7b6cff, 0xff28d7cf, 0xff62a8ff, 0xff3ba8ff
    };
    private static final int[] LISTENING_COLORS = {
        0xff20d2c4, 0xff42b8ff, 0xff2ee6a8, 0xff3ca7f5, 0xff20d2c4
    };
    private static final int[] SPEAKING_COLORS = {
        0xff8f72ff, 0xff5a9bff, 0xffc07eff, 0xff6f8eff, 0xff8f72ff
    };
    private static final int[] GUIDE_COLORS = {
        0xffffb84d, 0xffff8f4d, 0xffffd166, 0xffff9f5a, 0xffffb84d
    };

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Matrix matrix = new Matrix();
    private final long origin = SystemClock.uptimeMillis();
    private boolean active;
    private float intensity;
    private int mode; // 0=operating, 1=listening, 2=speaking, 3=guide
    private long guideUntil;

    EdgeLight(Context context) {
        super(context);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        setSoundEffectsEnabled(false);
    }

    void setState(boolean on, int newMode) {
        if (active != on || mode != newMode) {
            active = on;
            mode = newMode;
            invalidate();
        }
    }

    void clearGuide() {
        guideUntil=0;
        if(mode==3){active=false;mode=0;}
        invalidate();
    }

    void pulseGuide(long durationMs) {
        guideUntil = SystemClock.elapsedRealtime() + durationMs;
        mode = 3;
        active = true;
        invalidate();
    }

    @Override protected void onDraw(Canvas canvas) {
        if (getContext() instanceof PhoneService && ((PhoneService)getContext()).secondaryActive) {
            intensity=0f; return;
        }
        long elapsed = SystemClock.elapsedRealtime();
        boolean guideActive = elapsed < guideUntil;
        int currentMode = guideActive ? 3 :
            Runner.speaking ? 2 :
            Runner.listening && !Runner.wakeStandby && !Runner.running ? 1 :
            Runner.running ? 0 : mode;
        boolean shouldGlow = active || guideActive || Runner.running || Runner.speaking
            || (Runner.listening && Runner.voiceReady && !Runner.wakeStandby);

        float target = shouldGlow ? 1f : 0f;
        intensity += (target - intensity) * (shouldGlow ? 0.28f : 0.18f);
        if (intensity < 0.02f && !shouldGlow) {
            intensity = 0f;
            return;
        }

        int w = getWidth(), h = getHeight();
        if (w <= 0 || h <= 0) return;

        float d = getResources().getDisplayMetrics().density;
        int resource = getResources().getIdentifier("rounded_corner_radius_top", "dimen", "android");
        float radius = resource == 0 ? 30 * d : Math.max(24 * d, getResources().getDimension(resource));

        float audioBoost = 0f;
        if (currentMode == 2 && elapsed - Runner.outputAt < 220) {
            audioBoost = Math.min(1f, Runner.outputLevel);
        } else if (currentMode == 1 && Runner.voiceReady && elapsed - Runner.audioAt < 180) {
            audioBoost = Math.min(1f, Runner.audioLevel);
        }

        int[] palette = currentMode == 3 ? GUIDE_COLORS :
            currentMode == 2 ? SPEAKING_COLORS :
            currentMode == 1 ? LISTENING_COLORS : OPERATING_COLORS;

        float speed = currentMode == 0 ? 14f : currentMode == 2 ? 18f : 24f;
        float angle = (SystemClock.uptimeMillis() - origin) / speed;
        SweepGradient shader = new SweepGradient(w / 2f, h / 2f, palette, null);
        matrix.setRotate(angle, w / 2f, h / 2f);
        shader.setLocalMatrix(matrix);

        paint.setShader(shader);
        paint.setStyle(Paint.Style.STROKE);

        float boost = 1f + audioBoost * 0.65f;
        float[] widths = {22f, 16f, 11f, 7f, 4.5f, 2.5f, 1.2f};
        int[] alphas = {10, 18, 28, 44, 68, 108, 165};
        for (int i = 0; i < widths.length; i++) {
            paint.setStrokeWidth(2f * widths[i] * d * boost);
            int a = Math.min(255, Math.round(alphas[i] * intensity * (1f + audioBoost * 0.45f)));
            paint.setAlpha(a);
            canvas.drawRoundRect(0, 0, w, h, radius, radius, paint);
        }
        paint.setShader(null);
        postInvalidateDelayed(32);
    }
}
