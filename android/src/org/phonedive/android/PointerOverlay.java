package org.phonedive.android;

import android.content.Context;
import android.graphics.*;
import android.os.SystemClock;
import android.view.View;

/**
 * Non-touchable visual overlay for:
 *  1) Interactive target circle-guide ("应该点哪个" -> circle + callout badge, never taps)
 *  2) Crisp live tap/swipe ripple feedback during AI operation demos
 */
final class PointerOverlay extends View {
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint textPaint = new Paint(Paint.ANTI_ALIAS_FLAG);

    private boolean guideVisible;
    private float guideX, guideY;
    private String guideLabel = "";
    private long guideStart, guideUntil;

    private boolean rippleVisible;
    private float ripX, ripY, ripEndX, ripEndY;
    private boolean ripSwipe;
    private long ripStart, ripUntil;

    PointerOverlay(Context context) {
        super(context);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        setSoundEffectsEnabled(false);
        textPaint.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        textPaint.setTextSize(Design.dp(context, 14));
        textPaint.setColor(Color.WHITE);
    }

    void showGuide(float x, float y, String label, long durationMs) {
        guideX = x;
        guideY = y;
        guideLabel = label == null || label.isEmpty() ? "点这里" : PhoneService.clip(label, 20);
        guideStart = SystemClock.elapsedRealtime();
        guideUntil = guideStart + durationMs;
        guideVisible = true;
        invalidate();
    }

    void showRipple(float x, float y, float endX, float endY, boolean isSwipe) {
        ripX = x;
        ripY = y;
        ripEndX = endX;
        ripEndY = endY;
        ripSwipe = isSwipe;
        ripStart = SystemClock.elapsedRealtime();
        ripUntil = ripStart + (isSwipe ? 155L : 110L);
        rippleVisible = true;
        invalidate();
    }

    void clear() {
        guideVisible = false;
        rippleVisible = false;
        invalidate();
    }

    boolean hasActive() {
        long now = SystemClock.elapsedRealtime();
        return (guideVisible && now < guideUntil) || (rippleVisible && now < ripUntil);
    }

    @Override protected void onDraw(Canvas canvas) {
        long now = SystemClock.elapsedRealtime();
        float d = getResources().getDisplayMetrics().density;
        boolean keepGoing = false;

        if (rippleVisible) {
            if (now >= ripUntil) {
                rippleVisible = false;
            } else {
                float p = Math.min(1f, (now - ripStart) / (float) (ripUntil - ripStart));
                float ease = 1f - (1f - p) * (1f - p);
                if (ripSwipe) {
                    paint.setStyle(Paint.Style.STROKE);
                    paint.setStrokeCap(Paint.Cap.ROUND);
                    paint.setStrokeWidth((5f - 2f * ease) * d);
                    paint.setColor(0xff42d4ff);
                    paint.setAlpha(Math.round(210 * (1f - p)));
                    float curX = ripX + (ripEndX - ripX) * ease;
                    float curY = ripY + (ripEndY - ripY) * ease;
                    canvas.drawLine(ripX, ripY, curX, curY, paint);
                    paint.setStyle(Paint.Style.FILL);
                    canvas.drawCircle(curX, curY, (10f + 8f * ease) * d, paint);
                } else {
                    paint.setStyle(Paint.Style.FILL);
                    paint.setColor(0xff38b6ff);
                    paint.setAlpha(Math.round(60 * (1f - p)));
                    canvas.drawCircle(ripX, ripY, (12f + 22f * ease) * d, paint);
                    paint.setStyle(Paint.Style.STROKE);
                    paint.setStrokeWidth(2.5f * d);
                    paint.setColor(0xff7ef4ff);
                    paint.setAlpha(Math.round(235 * (1f - p)));
                    canvas.drawCircle(ripX, ripY, (10f + 28f * ease) * d, paint);
                }
                keepGoing = true;
            }
        }

        if (guideVisible) {
            if (now >= guideUntil) {
                guideVisible = false;
            } else {
                float age = (now - guideStart) / 1000f;
                float fadeOut = Math.min(1f, (guideUntil - now) / 600f);
                float fadeIn = Math.min(1f, age / 0.18f);
                float alpha = fadeIn * fadeOut;
                float pulse = (float) (0.5 + 0.5 * Math.sin(age * 6.5));

                // Soft spotlight outer halo
                paint.setStyle(Paint.Style.STROKE);
                paint.setColor(0xffffb84d);
                paint.setStrokeWidth(10f * d);
                paint.setAlpha(Math.round(45 * alpha * (0.65f + 0.35f * pulse)));
                canvas.drawCircle(guideX, guideY, (34f + 8f * pulse) * d, paint);

                // Expanding sonar ring
                float ringPhase = (age * 1.15f) % 1f;
                paint.setStrokeWidth(2.2f * d);
                paint.setColor(0xffffd166);
                paint.setAlpha(Math.round(180 * alpha * (1f - ringPhase)));
                canvas.drawCircle(guideX, guideY, (24f + 28f * ringPhase) * d, paint);

                // Crisp primary target circle
                paint.setStrokeWidth(3.2f * d);
                paint.setColor(0xffffb84d);
                paint.setAlpha(Math.round(245 * alpha));
                canvas.drawCircle(guideX, guideY, (28f + 3f * pulse) * d, paint);

                // Inner dot
                paint.setStyle(Paint.Style.FILL);
                paint.setColor(0xffffffff);
                paint.setAlpha(Math.round(220 * alpha));
                canvas.drawCircle(guideX, guideY, 4.5f * d, paint);

                // Floating callout pill above (or below if near top)
                float textW = textPaint.measureText(guideLabel);
                float pillW = textW + 28f * d;
                float pillH = 34f * d;
                float px = Math.max(12f * d, Math.min(getWidth() - pillW - 12f * d, guideX - pillW / 2f));
                float py = guideY > 140f * d ? guideY - 46f * d - pillH : guideY + 46f * d;
                RectF rect = new RectF(px, py, px + pillW, py + pillH);
                paint.setStyle(Paint.Style.FILL);
                paint.setColor(0xe6141b2d);
                paint.setAlpha(Math.round(230 * alpha));
                canvas.drawRoundRect(rect, pillH / 2f, pillH / 2f, paint);
                paint.setStyle(Paint.Style.STROKE);
                paint.setStrokeWidth(1.2f * d);
                paint.setColor(0xffffc86b);
                paint.setAlpha(Math.round(190 * alpha));
                canvas.drawRoundRect(rect, pillH / 2f, pillH / 2f, paint);

                textPaint.setAlpha(Math.round(255 * alpha));
                Paint.FontMetrics fm = textPaint.getFontMetrics();
                float ty = py + (pillH - fm.bottom - fm.top) / 2f;
                canvas.drawText(guideLabel, px + 14f * d, ty, textPaint);
                keepGoing = true;
            }
        }

        if (keepGoing) {
            postInvalidateDelayed(24);
        }
    }
}
