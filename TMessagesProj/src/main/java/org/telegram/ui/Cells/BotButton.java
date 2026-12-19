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
import android.graphics.drawable.BitmapDrawable;
import android.graphics.drawable.ColorDrawable;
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
import org.telegram.ui.LinkManager;
import org.telegram.utils.wallpaper.drawable.MotionBackgroundDrawable;

import java.util.Arrays;

class BotButton {
    private static final ColorFilter WHITE_EMOJI_FILTER = new PorterDuffColorFilter(Color.WHITE, PorterDuff.Mode.SRC_IN);
    // At this luminance white and black have equal WCAG contrast.
    private static final double WHITE_BLACK_CONTRAST_CROSSOVER = 0.1791287847;
    private static InlinePalette inlinePalette;

    private static final class InlinePalette {
        final int generation;
        final boolean hasBackground;
        final boolean hasText;
        final int background;
        final int text;
        final int border;

        InlinePalette(int generation) {
            this.generation = generation;
            hasBackground = Theme.hasThemeKey(Theme.key_chat_inlineBotButtonBackground);
            hasText = Theme.hasThemeKey(Theme.key_chat_inlineBotButtonText);
            background = Theme.getCurrentColor(Theme.key_chat_inlineBotButtonBackground);
            text = Theme.getCurrentColor(Theme.key_chat_inlineBotButtonText);
            border = Theme.getCurrentColor(Theme.key_chat_inlineBotButtonBorder);
        }
    }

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
    private ColorFilter emojiForegroundFilter;
    private int selectorColor;
    private int measuredOfficialFill;
    private int measuredOfficialForeground;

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
        boolean invalidate = false;
        final float s = getPressScale();

        canvas.save();
        if (s != 1) {
            canvas.scale(s, s, rect.centerX(), rect.centerY());
        }
        final BotInlineKeyboard.BackgroundColor bgColor = getBackgroundColor();
        final boolean nativeStyle = bgColor != BotInlineKeyboard.BackgroundColor.NONE;
        final boolean officialPalette = usesOfficialPalette(bgColor, resourcesProvider);
        final InlinePalette palette = getOrdinaryPalette(bgColor, resourcesProvider);
        final boolean customBackground = palette != null && palette.hasBackground;
        final boolean customText = palette != null && palette.hasText;
        final boolean overrideText = customText || officialPalette;
        Arrays.fill(radii, dp(Math.min(6.75f, SharedConfig.bubbleRadius)));
        if (hasPositionFlag(MessageObject.POSITION_FLAG_LEFT | MessageObject.POSITION_FLAG_BOTTOM)) {
            radii[6] = radii[7] = dp(SharedConfig.bubbleRadius);
        }
        if (hasPositionFlag(MessageObject.POSITION_FLAG_RIGHT | MessageObject.POSITION_FLAG_BOTTOM)) {
            radii[4] = radii[5] = dp(SharedConfig.bubbleRadius);
        }

        path.rewind();
        path.addRoundRect(rect, radii, Path.Direction.CW);
        final Paint servicePaint = customBackground ? null : Theme.getThemePaint(Theme.key_paint_chatActionBackground, resourcesProvider);
        final int semanticOverlay = nativeStyle ? getSemanticOverlay(bgColor, officialPalette, resourcesProvider) : Color.TRANSPARENT;
        final boolean hasGradientService = !customBackground
                && (resourcesProvider != null ? resourcesProvider.hasGradientService() : Theme.hasGradientService());
        final boolean officialDark = officialPalette
                && (resourcesProvider != null ? resourcesProvider.isDark() : Theme.isCurrentThemeDark());
        final int officialCompactText = officialPalette && compact
                ? Theme.getDefaultColor(officialDark ? Theme.key_chat_botButtonText : Theme.key_chat_compact_botButtonText)
                : Color.TRANSPARENT;
        final int foreground = customText ? palette.text : officialPalette
                ? (compact && !hasGradientService ? officialCompactText
                        : !compact && !officialDark ? getOfficialDayForeground(servicePaint, semanticOverlay, hasGradientService)
                        : Theme.getDefaultColor(Theme.key_chat_botButtonText))
                : title.paint.getColor();
        if (customBackground) {
            paint.setColor(palette.background);
            canvas.drawPath(path, paint);
        } else {
            canvas.drawPath(path, servicePaint);
            if (nativeStyle) {
                paint.setColor(semanticOverlay);
                canvas.drawPath(path, paint);
            }
            if (hasGradientService && (!nativeStyle || resourcesProvider != null && resourcesProvider.isDark())) {
                canvas.drawPath(path, Theme.chat_actionBackgroundGradientDarkenPaint);
            }
        }
        // Local approve/decline controls have no protocol style. Their monochrome icons
        // use the service title, not the palette reserved for ordinary inline bot keys.
        final boolean tintControl = buttonCustom != null && Theme.hasWegramLinkPalette(resourcesProvider)
                && (resourcesProvider == null || resourcesProvider.usesAppThemeForInlineBotButtons());
        final ColorFilter tint = customText || nativeStyle || tintControl ? getForegroundFilter(foreground) : null;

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
        final int borderColor = palette != null ? palette.border : Color.TRANSPARENT;
        if (Color.alpha(borderColor) != 0) {
            paint.setColor(borderColor);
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
            if (customBackground || customText) {
                loadingDrawable.setColors(Color.TRANSPARENT, Color.TRANSPARENT,
                        Theme.multAlpha(foreground, .35f), Theme.multAlpha(foreground, .9f));
            } else {
                final int loadingColor = compact
                        ? Theme.multAlpha(officialPalette ? officialCompactText
                                : Theme.getColor(Theme.key_chat_compact_botButtonText, resourcesProvider), .125f)
                        : getSelectorColor(null, officialPalette, resourcesProvider);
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
            if (buttonImpl instanceof BotInlineKeyboard.ButtonBot) {
                final int color = getSelectorColor(palette, officialPalette, resourcesProvider);
                if (selectorColor != color) {
                    selectorColor = color;
                    Theme.setSelectorDrawableColor(selectorDrawable, color, true);
                }
            }
            selectorDrawable.setBounds((int) rect.left, (int) rect.top, (int) rect.right, (int) rect.bottom);
            selectorDrawable.setAlpha(0xFF);
            selectorDrawable.draw(canvas);
        }
        canvas.restore();

        canvas.save();
        int iconWithMarginPx = iconDrawable != null || animatedEmojiDrawable != null ? dp(24 + 2) : 0;
        float titleX = rect.left + (rect.width() - (title.getWidth() + (iconDrawable != null ? dp(4): 0)) - iconWithMarginPx) / 2f;
        if (animatedEmojiDrawable != null) {
            final ColorFilter emojiTint = tint != null ? tint : WHITE_EMOJI_FILTER;
            if (emojiForegroundFilter != emojiTint) {
                emojiForegroundFilter = emojiTint;
                // AnimatedEmojiDrawable applies the filter only to native colorable documents, including after load.
                animatedEmojiDrawable.setColorFilter(emojiTint);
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
        if (!overrideText) {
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
                drawWithTint(canvas, drawable, tint);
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
            drawWithTint(canvas, Theme.chat_botCardDrawable, tint);
        }

        canvas.restore();

        return invalidate;
    }

    private BotInlineKeyboard.BackgroundColor getBackgroundColor() {
        return buttonImpl != null ? buttonImpl.getColor() : BotInlineKeyboard.BackgroundColor.NONE;
    }

    private static int getSemanticOverlay(BotInlineKeyboard.BackgroundColor color, boolean officialPalette, Theme.ResourcesProvider resourcesProvider) {
        final int key = switch (color) {
            case DANGER -> Theme.key_botKeyboard_button_danger;
            case SUCCESS -> Theme.key_botKeyboard_button_success;
            default -> Theme.key_botKeyboard_button_primary;
        };
        return Theme.multAlpha(officialPalette ? Theme.getDefaultColor(key) : Theme.getColor(key, resourcesProvider), .7f);
    }

    private int getOfficialDayForeground(Paint servicePaint, int semanticOverlay, boolean hasGradientService) {
        final int light = Theme.getDefaultColor(Theme.key_chat_botButtonText);
        final int dark = Theme.getDefaultColor(Theme.key_chat_compact_botButtonText);
        // A dialog wallpaper has its own paint. The app wallpaper estimate does not describe it.
        if (servicePaint != Theme.chat_actionBackgroundPaint) {
            return light;
        }
        final Drawable wallpaper = Theme.getCachedWallpaperNonBlocking();
        final int backdrop;
        if (wallpaper instanceof MotionBackgroundDrawable motion) {
            // The generic service backup for a motion wallpaper is always translucent black.
            // Use its gradient colors directly without reading pixels during drawing.
            int average = 0;
            for (int color : motion.getColors()) {
                if (color != 0) average = average == 0 ? color : AndroidUtilities.getAverageColor(average, color);
            }
            backdrop = average;
        } else if (Theme.THEME_BACKGROUND_SLUG.equals(Theme.getSelectedBackgroundSlug())) {
            // Without a shader the service fill can be dark even on the brightest day wallpaper.
            if (hasGradientService) return dark;
            backdrop = Color.WHITE;
        } else if (wallpaper instanceof ColorDrawable solid) {
            backdrop = solid.getColor();
        } else if (wallpaper instanceof BitmapDrawable && Theme.serviceMessageColorBackup != 0) {
            // The wallpaper loader already caches a darkened representative color for service messages.
            backdrop = Theme.serviceMessageColorBackup | 0xff000000;
        } else {
            return light;
        }
        if (Color.alpha(backdrop) != 255) {
            return light;
        }
        final int serviceFill = hasGradientService ? backdrop : ColorUtils.compositeColors(servicePaint.getColor(), backdrop);
        final int fill = ColorUtils.compositeColors(semanticOverlay, serviceFill);
        if (fill != measuredOfficialFill) {
            measuredOfficialFill = fill;
            measuredOfficialForeground = ColorUtils.calculateLuminance(fill) >= WHITE_BLACK_CONTRAST_CROSSOVER ? dark : light;
        }
        return measuredOfficialForeground;
    }

    private static boolean usesOfficialPalette(BotInlineKeyboard.BackgroundColor background, Theme.ResourcesProvider resourcesProvider) {
        if (background == BotInlineKeyboard.BackgroundColor.NONE
                || resourcesProvider != null && !resourcesProvider.usesAppThemeForInlineBotButtons()) {
            return false;
        }
        final Theme.ThemeInfo theme = Theme.getEffectiveTheme(resourcesProvider);
        return theme != null && theme.isWegramBuiltIn();
    }

    @Nullable
    private InlinePalette getOrdinaryPalette(BotInlineKeyboard.BackgroundColor background, Theme.ResourcesProvider resourcesProvider) {
        if (background != BotInlineKeyboard.BackgroundColor.NONE || !(buttonImpl instanceof BotInlineKeyboard.ButtonBot)
                || resourcesProvider != null && (!resourcesProvider.usesAppThemeForInlineBotButtons()
                || Theme.getEffectiveTheme(resourcesProvider) != Theme.getActiveTheme())) {
            return null;
        }
        final int generation = Theme.getThemeGenerationId();
        if (inlinePalette == null || inlinePalette.generation != generation) {
            inlinePalette = new InlinePalette(generation);
        }
        return inlinePalette;
    }

    void createSelectorDrawable(Theme.ResourcesProvider resourcesProvider) {
        final BotInlineKeyboard.BackgroundColor background = getBackgroundColor();
        selectorColor = getSelectorColor(getOrdinaryPalette(background, resourcesProvider),
                usesOfficialPalette(background, resourcesProvider), resourcesProvider);
        selectorDrawable = Theme.createRadSelectorDrawable(selectorColor, 6, 6);
    }

    private static int getSelectorColor(@Nullable InlinePalette palette, boolean officialPalette, Theme.ResourcesProvider resourcesProvider) {
        if (palette != null && palette.hasText) {
            return Theme.multAlpha(palette.text, .18f);
        }
        return officialPalette ? Theme.getDefaultColor(Theme.key_chat_serviceBackgroundSelector)
                : Theme.getColor(Theme.key_chat_serviceBackgroundSelector, resourcesProvider);
    }

    private ColorFilter getForegroundFilter(int foreground) {
        if (foregroundFilter == null || foregroundFilterColor != foreground) {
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
