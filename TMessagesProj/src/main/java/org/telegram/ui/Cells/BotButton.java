package org.telegram.ui.Cells;

import static org.telegram.messenger.AndroidUtilities.dp;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffColorFilter;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.view.animation.OvershootInterpolator;

import androidx.annotation.Nullable;
import androidx.core.graphics.ColorUtils;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.BotInlineKeyboard;
import org.telegram.messenger.MessageObject;
import org.telegram.messenger.SharedConfig;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.utils.tlutils.TLKeyboardHelper;
import org.telegram.tgnet.TLRPC;
import org.telegram.tgnet.tl.TL_keyboard;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Components.AnimatedEmojiDrawable;
import org.telegram.ui.Components.LoadingDrawable;
import org.telegram.ui.Components.Text;
import org.telegram.ui.Components.glass.WegramCrystalGlass;
import org.telegram.ui.LinkManager;

import java.util.Arrays;

class BotButton {
    private static final ColorFilter WHITE_EMOJI_FILTER = new PorterDuffColorFilter(Color.WHITE, PorterDuff.Mode.SRC_IN);
    private static WegramCrystalGlass.ButtonMaterial crystalDockButtonMaterial;

    public final Runnable invalidateRunnable;

    public boolean isSeparator;
    public float x;
    public int y;
    public float width;
    public int height;
    public int positionFlags;
    public Text title;
    @Nullable
    public TL_keyboard.KeyboardInlineButton button;
    @Nullable
    public BotInlineKeyboard.ButtonCustom buttonCustom;
    public BotInlineKeyboard.Button buttonImpl;
    public TLRPC.TL_reactionCount reaction;
    public int angle;
    public float progressAlpha;
    public long lastUpdateTime;
    public boolean isInviteButton;
    public boolean isLocked;

    private final Path path = new Path();
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF loadingRect = new RectF();
    private final float[] radii = new float[8];
    private ColorFilter foregroundFilter;
    private int foregroundFilterColor;
    private int emojiForeground;
    private int lastContrastBackground;
    private int lastNativeForeground;
    private int semanticForeground;

    public LoadingDrawable loadingDrawable;
    public Drawable selectorDrawable;
    public Drawable iconDrawable;
    public AnimatedEmojiDrawable animatedEmojiDrawable;

    public boolean pressed;
    public float pressT;
    public ValueAnimator pressAnimator;

    public BotButton(Runnable invalidateRunnable) {
        this.invalidateRunnable = invalidateRunnable;
    }

    public boolean draw(
        Canvas canvas,
        RectF rect,
        boolean drawProgress,
        boolean drawBuyCard,
        boolean compact,
        Theme.ResourcesProvider resourcesProvider
    ) {
        return draw(canvas, rect, drawProgress, drawBuyCard, compact, resourcesProvider, false);
    }

    public boolean draw(
        Canvas canvas,
        RectF rect,
        boolean drawProgress,
        boolean drawBuyCard,
        boolean compact,
        Theme.ResourcesProvider resourcesProvider,
        boolean messageInlineKeyboard
    ) {
        boolean invalidate = false;
        final float s = getPressScale();

        canvas.save();
        if (s != 1) {
            canvas.scale(s, s, rect.centerX(), rect.centerY());
        }
        final BotInlineKeyboard.BackgroundColor bgColor =
            buttonImpl != null ? buttonImpl.getColor() :
            BotInlineKeyboard.BackgroundColor.NONE;
        final boolean useWegramTheme = buttonImpl instanceof BotInlineKeyboard.ButtonBot
                && Theme.hasWegramInlineBotButtonPalette(resourcesProvider);
        final boolean useWegramDefault = useWegramTheme && bgColor == BotInlineKeyboard.BackgroundColor.NONE;
        final boolean useCrystalDockButton = messageInlineKeyboard && useWegramDefault && Theme.isWegramCrystalGlass(resourcesProvider);
        Arrays.fill(radii, dp(Math.min(6.75f, SharedConfig.bubbleRadius)));
        if (hasPositionFlag(MessageObject.POSITION_FLAG_LEFT | MessageObject.POSITION_FLAG_BOTTOM)) {
            radii[6] = radii[7] = dp(SharedConfig.bubbleRadius);
        }
        if (hasPositionFlag(MessageObject.POSITION_FLAG_RIGHT | MessageObject.POSITION_FLAG_BOTTOM)) {
            radii[4] = radii[5] = dp(SharedConfig.bubbleRadius);
        }

        path.rewind();
        path.addRoundRect(rect, radii, Path.Direction.CW);
        int foreground = 0;
        if (useWegramDefault) {
            foreground = Theme.getColor(Theme.key_wegram_inlineBotButtonText, resourcesProvider);
            if (useCrystalDockButton) {
                if (crystalDockButtonMaterial == null) {
                    crystalDockButtonMaterial = new WegramCrystalGlass.ButtonMaterial();
                }
                crystalDockButtonMaterial.draw(canvas, rect, radii, 1f, Utilities.clamp(pressT, 1f, 0f));
            } else {
                paint.setColor(Theme.getColor(Theme.key_wegram_inlineBotButtonBackground, resourcesProvider));
                canvas.drawPath(path, paint);
            }
        } else {
            final Paint servicePaint = Theme.getThemePaint(Theme.key_paint_chatActionBackground, resourcesProvider);
            canvas.drawPath(path, servicePaint);
            if (bgColor != BotInlineKeyboard.BackgroundColor.NONE) {
                final int colorKey;
                switch (bgColor) {
                    case DANGER: colorKey = Theme.key_botKeyboard_button_danger; break;
                    case SUCCESS: colorKey = Theme.key_botKeyboard_button_success; break;
                    default: colorKey = Theme.key_botKeyboard_button_primary; break;
                }
                final int overlay = Theme.multAlpha(Theme.getColor(colorKey, resourcesProvider), .7f);
                paint.setColor(overlay);
                canvas.drawPath(path, paint);
                if (useWegramTheme) {
                    // For a wallpaper shader use the service background's representative theme color.
                    final int serviceColor = servicePaint.getShader() == null ? servicePaint.getColor()
                            : Theme.getColor(Theme.key_chat_serviceBackground, resourcesProvider);
                    final int wallpaperColor = Theme.getColor(compact ? Theme.key_chat_compact_background
                            : Theme.key_chat_wallpaper, resourcesProvider) | 0xff000000;
                    final int background = ColorUtils.compositeColors(overlay, ColorUtils.compositeColors(serviceColor, wallpaperColor));
                    foreground = getSemanticForeground(background);
                }
            }
            final boolean hasGradientService = resourcesProvider != null ? resourcesProvider.hasGradientService() : Theme.hasGradientService();
            if (hasGradientService && (bgColor == BotInlineKeyboard.BackgroundColor.NONE || resourcesProvider != null && resourcesProvider.isDark())) {
                canvas.drawPath(path, Theme.chat_actionBackgroundGradientDarkenPaint);
            }
        }
        final ColorFilter tint = getForegroundFilter(foreground);

//        boolean drawProgress = (button instanceof TLRPC.TL_keyboardButtonCallback_layer228 || button instanceof TLRPC.TL_keyboardButtonGame || button instanceof TLRPC.TL_keyboardButtonBuy_layer228 || button instanceof TLRPC.TL_keyboardButtonUrlAuth_layer228) && SendMessagesHelper.getInstance(currentAccount).isSendingCallback(currentMessageObject, button)
//                || button instanceof TLRPC.TL_keyboardButtonRequestGeoLocation && SendMessagesHelper.getInstance(currentAccount).isSendingCurrentLocation(currentMessageObject, button)
//                || button instanceof TLRPC.TL_keyboardButtonUrl && delegate != null && delegate.isProgressLoading(this, ChatActivity.PROGRESS_BOT_BUTTON) && delegate.getProgressLoadingBotButtonUrl(this) == button.url;
//
//        if (button.buttonCustom != null && currentMessageObject != null) {
//            if (button.buttonCustom.id == BotInlineKeyboard.ButtonCustom.SUGGESTION_ACCEPT) {
//                drawProgress |= MessagesController.getInstance(currentAccount).isSendingSuggestedMessageApproval(currentMessageObject.getDialogId(), currentMessageObject.getId(), true);
//            } else if (button.buttonCustom.id == BotInlineKeyboard.ButtonCustom.SUGGESTION_DECLINE) {
//                drawProgress |= MessagesController.getInstance(currentAccount).isSendingSuggestedMessageApproval(currentMessageObject.getDialogId(), currentMessageObject.getId(), false);
//            }
//        }

        canvas.save();
        canvas.clipPath(path);
        if (useWegramDefault && !useCrystalDockButton) {
            paint.setColor(Theme.getColor(Theme.key_wegram_inlineBotButtonBorder, resourcesProvider));
            paint.setStyle(Paint.Style.STROKE);
            // The clip retains the inner half of the stroke and the native button bounds.
            paint.setStrokeWidth(AndroidUtilities.dpf2(2));
            canvas.drawPath(path, paint);
            paint.setStyle(Paint.Style.FILL);
        }
        if (drawProgress) {
            if (loadingDrawable == null) {
                loadingDrawable = new LoadingDrawable();
                loadingDrawable.setRadiiDp(5.5f);
                loadingDrawable.setAppearByGradient(true);
                loadingDrawable.strokePaint.setStrokeWidth(AndroidUtilities.dpf2(1.25f));
            } else if (loadingDrawable.isDisappeared() || loadingDrawable.isDisappearing()) {
                loadingDrawable.reset();
                loadingDrawable.resetDisappear();
            }
        } else if (loadingDrawable != null && !loadingDrawable.isDisappearing() && !loadingDrawable.isDisappeared()) {
            loadingDrawable.disappear();
        }

        if (loadingDrawable != null && (drawProgress || loadingDrawable.isDisappearing())) {
            loadingRect.set(rect);
            loadingRect.inset(AndroidUtilities.dpf2(.625f), AndroidUtilities.dpf2(.625f));
            loadingDrawable.setRadii(radii);
            loadingDrawable.setBounds(loadingRect);
            if (useWegramDefault) {
                loadingDrawable.setColors(Color.TRANSPARENT, Color.TRANSPARENT,
                        Theme.multAlpha(foreground, .35f), Theme.multAlpha(foreground, .9f));
            } else {
                final int loadingColor = compact ?
                    Theme.multAlpha(Theme.getColor(Theme.key_chat_compact_botButtonText, resourcesProvider), .125f) :
                    Theme.getColor(Theme.key_chat_serviceBackgroundSelector, resourcesProvider);
                loadingDrawable.setColors(
                    Theme.multAlpha(loadingColor, 1f),
                    Theme.multAlpha(loadingColor, 2.5f),
                    Theme.multAlpha(loadingColor, 3f),
                    Theme.multAlpha(loadingColor, 10f)
                );
            }
            loadingDrawable.setAlpha(0xFF);
            loadingDrawable.draw(canvas);
            invalidate = true;
        }

        if (selectorDrawable != null) {
            selectorDrawable.setBounds((int) rect.left, (int) rect.top, (int) rect.right, (int) rect.bottom);
            selectorDrawable.setAlpha(0xFF);
            selectorDrawable.draw(canvas);
        }
        canvas.restore();

        canvas.save();
        int iconWithMarginPx = iconDrawable != null || animatedEmojiDrawable != null ? dp(24 + 2) : 0;
        float titleX = rect.left + (rect.width() - (title.getWidth() + (iconDrawable != null ? dp(4): 0)) - iconWithMarginPx) / 2f;
        if (animatedEmojiDrawable != null) {
            if (emojiForeground != foreground) {
                emojiForeground = foreground;
                animatedEmojiDrawable.setColorFilter(tint != null ? tint : WHITE_EMOJI_FILTER);
            }
            final int top = (int) (rect.centerY() - dp(20) / 2f);
            animatedEmojiDrawable.setBounds(
                (int) titleX,
                top,
                (int) (titleX) + dp(20),
                top + dp(20)
            );
            animatedEmojiDrawable.setAlpha(isLocked ? 128 : 255);
            animatedEmojiDrawable.draw(canvas);
            titleX += iconWithMarginPx;
        } else if (iconDrawable != null) {
            final int top = (int) (rect.centerY() - dp(24) / 2f);
            iconDrawable.setBounds(
                    (int) titleX,
                    top,
                    (int) (titleX) + dp(24),
                    top + dp(24)
            );
            iconDrawable.setAlpha(isLocked ? 128 : 255);
            drawWithTint(canvas, iconDrawable, tint);
            titleX += iconWithMarginPx;
        }
        title.ellipsize(Math.max(1, rect.width() - dp(15) - iconWithMarginPx));
        final float titleAlpha = isLocked ? .5f : 1f;
        if (foreground == 0) {
            title.draw(canvas, titleX, rect.centerY(), titleAlpha);
        } else {
            final int previousColor = title.paint.getColor();
            final int previousLinkColor = title.paint.linkColor;
            try {
                title.draw(canvas, titleX, rect.centerY(), foreground, titleAlpha);
            } finally {
                title.paint.setColor(previousColor);
                title.paint.linkColor = previousLinkColor;
            }
        }
        canvas.restore();

        final TL_keyboard.TL_inlineButtonTypeUrl buttonTypeUrl = TLKeyboardHelper.getType(button, TL_keyboard.TL_inlineButtonTypeUrl.class);
        if (buttonCustom != null) {
            if (isLocked) {
                final Drawable drawable = Theme.getThemeDrawable(Theme.key_drawable_botLock, resourcesProvider);
                final int x = (int) rect.right - dp(3) - drawable.getIntrinsicWidth();
                BaseCell.setDrawableBounds(drawable, x, rect.top + dp(3));
                drawable.draw(canvas);
            }

        } else if (TLKeyboardHelper.isButtonWebView(button)) {
            final Drawable drawable = Theme.getThemeDrawable(Theme.key_drawable_botWebView, resourcesProvider);
            final int x = (int) rect.right - dp(3) - drawable.getIntrinsicWidth();
            BaseCell.setDrawableBounds(drawable, x, rect.top + dp(3));
            drawWithTint(canvas, drawable, tint);
        } else if (buttonTypeUrl != null) {
            final Drawable drawable;
            if (LinkManager.isWebAppLink(buttonTypeUrl.url)) {
                drawable = Theme.getThemeDrawable(Theme.key_drawable_botWebView, resourcesProvider);
            } else if (isInviteButton) {
                drawable = Theme.getThemeDrawable(Theme.key_drawable_botInvite, resourcesProvider);
            } else {
                drawable = Theme.getThemeDrawable(Theme.key_drawable_botLink, resourcesProvider);
            }
            int x = (int) rect.right - dp(3) - drawable.getIntrinsicWidth();
            BaseCell.setDrawableBounds(drawable, x, rect.top + dp(3));
            drawWithTint(canvas, drawable, tint);
        } else if (TLKeyboardHelper.isType(button, TL_keyboard.TL_inlineButtonTypeSwitchInline.class) || TLKeyboardHelper.isType(button, TL_keyboard.TL_buttonTypeRequestPeer.class)) {
            final Drawable drawable = Theme.getThemeDrawable(Theme.key_drawable_botInline, resourcesProvider);
            final int x = (int) rect.right - dp(3) - drawable.getIntrinsicWidth();
            BaseCell.setDrawableBounds(drawable, x, rect.top + dp(3));
            drawWithTint(canvas, drawable, tint);
        } else if (TLKeyboardHelper.isType(button, TL_keyboard.TL_inlineButtonTypeBuy.class) && drawBuyCard) {
            final int x = (int) rect.right - dp(5) - Theme.chat_botCardDrawable.getIntrinsicWidth();
            BaseCell.setDrawableBounds(Theme.chat_botCardDrawable, x, rect.top + dp(4));
            Theme.chat_botCardDrawable.draw(canvas);
        }

        canvas.restore();

        return invalidate;
    }

    private int getSemanticForeground(int background) {
        final int nativeColor = title.paint.getColor();
        if (lastContrastBackground != background || lastNativeForeground != nativeColor) {
            lastContrastBackground = background;
            lastNativeForeground = nativeColor;
            if (ColorUtils.calculateContrast(nativeColor, background) >= 4.5) {
                semanticForeground = 0;
            } else {
                semanticForeground = ColorUtils.calculateContrast(Color.BLACK, background)
                        >= ColorUtils.calculateContrast(Color.WHITE, background) ? Color.BLACK : Color.WHITE;
            }
        }
        return semanticForeground;
    }

    private ColorFilter getForegroundFilter(int foreground) {
        if (foreground == 0) {
            return null;
        }
        if (foregroundFilterColor != foreground) {
            foregroundFilterColor = foreground;
            foregroundFilter = new PorterDuffColorFilter(foreground, PorterDuff.Mode.SRC_IN);
        }
        return foregroundFilter;
    }

    private static void drawWithTint(Canvas canvas, Drawable drawable, ColorFilter tint) {
        if (tint == null) {
            drawable.draw(canvas);
            return;
        }
        final ColorFilter oldTint = drawable.getColorFilter();
        drawable.setColorFilter(tint);
        try {
            drawable.draw(canvas);
        } finally {
            drawable.setColorFilter(oldTint);
        }
    }

    public void setPressed(boolean pressed) {
        if (this.pressed != pressed) {
            this.pressed = pressed;
            invalidateRunnable.run();
            if (pressed) {
                if (pressAnimator != null) {
                    pressAnimator.removeAllListeners();
                    pressAnimator.cancel();
                }
            }
            if (!pressed && pressT != 0) {
                pressAnimator = ValueAnimator.ofFloat(pressT, 0);
                pressAnimator.addUpdateListener(animation -> {
                    pressT = (float) animation.getAnimatedValue();
                    invalidateRunnable.run();
                });
                pressAnimator.addListener(new AnimatorListenerAdapter() {
                    @Override
                    public void onAnimationEnd(Animator animation) {
                        super.onAnimationEnd(animation);
                        pressAnimator = null;
                    }
                });
                pressAnimator.setInterpolator(new OvershootInterpolator(2.0f));
                pressAnimator.setDuration(350);
                pressAnimator.start();
            }
        }
    }

    public boolean hasPositionFlag(int flag) {
        return (positionFlags & flag) == flag;
    }

    public float getPressScale() {
        if (pressed && pressT != 1f) {
            pressT += (float) Math.min(40, 1000f / AndroidUtilities.screenRefreshRate) / 100f;
            pressT = Utilities.clamp(pressT, 1f, 0);
            invalidateRunnable.run();
        }
        return 0.96f + 0.04f * (1f - pressT);
    }
}
