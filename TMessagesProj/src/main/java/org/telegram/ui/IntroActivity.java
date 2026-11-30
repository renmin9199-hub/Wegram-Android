/*
 * This is the source code of Telegram for Android v. 5.x.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2018.
 */

package org.telegram.ui;

import static org.telegram.messenger.AndroidUtilities.dp;

import android.animation.AnimatorSet;
import android.animation.ValueAnimator;
import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.ActivityInfo;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewTreeObserver;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.widget.NestedScrollView;
import androidx.viewpager.widget.PagerAdapter;
import androidx.viewpager.widget.ViewPager;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.EdgeToEdgeSupportMode;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.utils.localization.WegramStrings;

import java.util.Locale;

public class IntroActivity extends BaseFragment {
    private static final int NAVY_TOP = 0xFF07152E;
    private static final int NAVY_CENTER = 0xFF0A1C38;
    private static final int NAVY_BOTTOM = 0xFF08172E;
    private static final int PANEL_HIGHLIGHT = 0xFFFCFDFF;
    private static final int PANEL_SURFACE = 0xFFEAF2FF;
    private static final int TITLE_COLOR = 0xFF101D35;
    private static final int BODY_COLOR = 0xFF354761;
    private static final int LINK_COLOR = 0xFF2455A4;
    private static final int ACCENT_BLUE = 0xFF174FD1;
    private static final int ACCENT_AMBER = 0xFFA74B16;
    private static final int ACCENT_VIOLET = 0xFF5632C5;
    private static final int INACTIVE_DOT_COLOR = 0xFF7C90AE;
    private static final int ARTWORK_LABEL_BLUE = 0xF0123777;
    private static final int ARTWORK_LABEL_AMBER = 0xF066340D;
    private static final int ARTWORK_LABEL_GREEN = 0xF0145038;
    private static final int MAX_CONTENT_WIDTH_DP = 520;
    private static final int COPY_SIDE_PADDING_DP = 20;
    private static final String PAGE_SETTING = "wegram_intro_page";
    private static final String LANGUAGE_SETTING = "wegram_intro_language";
    private static final Locale[] WELCOME_LOCALES = {Locale.SIMPLIFIED_CHINESE, Locale.TRADITIONAL_CHINESE, Locale.ENGLISH};

    private static final class ArtworkLabel {
        final int text;
        final float x;
        final float y;
        final float maxWidth;
        final int background;

        ArtworkLabel(int text, float x, float y, float maxWidth, int background) {
            this.text = text;
            this.x = x;
            this.y = y;
            this.maxWidth = maxWidth;
            this.background = background;
        }
    }

    private static final class Slide {
        final int art;
        final int title;
        final int subtitle;
        final int description;
        final int accent;
        final String titleHighlight;
        final ArtworkLabel[] artworkLabels;

        Slide(int art, int title, int subtitle, int description, int accent, String titleHighlight, ArtworkLabel... artworkLabels) {
            this.art = art;
            this.title = title;
            this.subtitle = subtitle;
            this.description = description;
            this.accent = accent;
            this.titleHighlight = titleHighlight;
            this.artworkLabels = artworkLabels;
        }
    }

    private static final Slide[] SLIDES = {
        new Slide(R.drawable.wegram_intro_art_01_welcome, R.string.WegramIntroPage1Title, R.string.WegramIntroPage1Subtitle,
                R.string.WegramIntroPage1Description, ACCENT_BLUE, "10",
                new ArtworkLabel(R.string.WegramIntroArtworkAccounts, .50f, .90f, .38f, ARTWORK_LABEL_BLUE)),
        new Slide(R.drawable.wegram_intro_art_02_accounts, R.string.WegramIntroPage2Title, R.string.WegramIntroPage2Subtitle,
                R.string.WegramIntroPage2Description, ACCENT_BLUE, null,
                new ArtworkLabel(R.string.WgManaged, .38f, .26f, .36f, ARTWORK_LABEL_BLUE),
                new ArtworkLabel(R.string.WegramIntroArtworkLocalNotes, .77f, .88f, .33f, ARTWORK_LABEL_BLUE)),
        new Slide(R.drawable.wegram_intro_art_03_unread, R.string.WegramIntroPage3Title, R.string.WegramIntroPage3Subtitle,
                R.string.WegramIntroPage3Description, ACCENT_BLUE, "Chelp",
                new ArtworkLabel(R.string.ChelpTitle, .84f, .27f, .31f, ARTWORK_LABEL_BLUE)),
        new Slide(R.drawable.wegram_intro_art_04_folders, R.string.WegramIntroPage4Title, R.string.WegramIntroPage4Subtitle,
                R.string.WegramIntroPage4Description, ACCENT_AMBER, "Huwei",
                new ArtworkLabel(R.string.HuweiTitle, .77f, .23f, .34f, ARTWORK_LABEL_AMBER)),
        new Slide(R.drawable.wegram_intro_art_05_menus, R.string.WegramIntroPage5Title, R.string.WegramIntroPage5Subtitle,
                R.string.WegramIntroPage5Description, ACCENT_BLUE, null,
                new ArtworkLabel(R.string.WgQuickReplies, .31f, .24f, .37f, ARTWORK_LABEL_BLUE),
                new ArtworkLabel(R.string.WegramIntroArtworkFavorites, .77f, .17f, .31f, ARTWORK_LABEL_BLUE)),
        new Slide(R.drawable.wegram_intro_art_06_tools, R.string.WegramIntroPage6Title, R.string.WegramIntroPage6Subtitle,
                R.string.WegramIntroPage6Description, ACCENT_VIOLET, null,
                new ArtworkLabel(R.string.WgThemeFrostedGlacier, .24f, .83f, .23f, ARTWORK_LABEL_BLUE),
                new ArtworkLabel(R.string.WgThemeMorningAmber, .49f, .83f, .23f, ARTWORK_LABEL_AMBER),
                new ArtworkLabel(R.string.WgThemeSpringGreen, .75f, .83f, .23f, ARTWORK_LABEL_GREEN))
    };

    private final int currentAccount = UserConfig.selectedAccount;
    private int selectedPage;
    private boolean rightToLeft;
    private boolean loginOpening;
    private boolean isOnLogout;
    private String languageTag;
    private String welcomeLanguageTag;
    private Context resourceContext;
    private ViewPager pager;
    private LinearLayout pageIndicator;
    private Button actionButton;
    private GradientDrawable actionFill;
    private TextView languageButton;
    private ImageView themeButton;
    private TextView disclosure;

    @Override
    public boolean onFragmentCreate() {
        final SharedPreferences preferences = MessagesController.getGlobalMainSettings();
        selectedPage = isOnLogout ? 0 : Math.max(0, Math.min(SLIDES.length - 1, preferences.getInt(PAGE_SETTING, 0)));
        welcomeLanguageTag = preferences.getString(LANGUAGE_SETTING, null);
        preferences.edit().putLong("intro_crashed_time", System.currentTimeMillis()).apply();
        return super.onFragmentCreate();
    }

    @Override
    public View createView(Context context) {
        actionBar.setAddToContainer(false);

        // Normally only a slide scrolls. In very short windows the footer also remains reachable.
        final IntroRoot root = new IntroRoot(context);
        root.setFillViewport(true);
        root.setVerticalScrollBarEnabled(false);
        root.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{NAVY_TOP, NAVY_CENTER, NAVY_BOTTOM}));
        fragmentView = root;

        final LinearLayout content = new LinearLayout(context);
        content.setOrientation(LinearLayout.VERTICAL);
        root.addView(content, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        pager = new ViewPager(context) {
            @Override
            protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
                final int height = Math.max(dp(236), MeasureSpec.getSize(heightMeasureSpec));
                super.onMeasure(widthMeasureSpec, MeasureSpec.makeMeasureSpec(height, MeasureSpec.EXACTLY));
            }
        };
        pager.setLayoutDirection(View.LAYOUT_DIRECTION_LTR);
        content.addView(pager, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        pager.addOnPageChangeListener(new ViewPager.SimpleOnPageChangeListener() {
            @Override
            public void onPageSelected(int position) {
                selectPage(toLogicalPage(position));
            }
        });

        final FrameLayout footerFrame = new FrameLayout(context);
        content.addView(footerFrame, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        final IntroColumn footer = new IntroColumn(context);
        footer.setPadding(dp(24), dp(8), dp(24), dp(10));
        footer.setBackgroundColor(PANEL_SURFACE);
        footerFrame.addView(footer, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER_HORIZONTAL));

        pageIndicator = new LinearLayout(context);
        pageIndicator.setGravity(Gravity.CENTER);
        pageIndicator.setFocusable(true);
        pageIndicator.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_YES);
        for (int position = 0; position < SLIDES.length; position++) {
            final View dot = new View(context);
            dot.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            final LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(dp(8), dp(8));
            params.setMargins(dp(4), 0, dp(4), 0);
            pageIndicator.addView(dot, params);
        }
        footer.addView(pageIndicator, flowWidth(ViewGroup.LayoutParams.WRAP_CONTENT, 0));

        actionButton = new Button(context);
        actionButton.setAllCaps(false);
        actionButton.setSingleLine(false);
        actionButton.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17);
        actionButton.setTypeface(AndroidUtilities.bold());
        actionButton.setTextColor(Color.WHITE);
        actionButton.setMinimumHeight(dp(54));
        actionButton.setPadding(dp(16), dp(12), dp(16), dp(12));
        actionButton.setStateListAnimator(null);
        actionFill = new GradientDrawable();
        actionFill.setCornerRadius(dp(16));
        actionButton.setBackground(new RippleDrawable(ColorStateList.valueOf(0x30FFFFFF), actionFill, null));
        actionButton.setOnClickListener(v -> onActionClick());
        footer.addView(actionButton, flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 12));

        final LinearLayout options = new LinearLayout(context);
        options.setGravity(Gravity.CENTER);
        footer.addView(options, flowWidth(ViewGroup.LayoutParams.WRAP_CONTENT, 3));

        languageButton = textView(context, 14, LINK_COLOR, false);
        languageButton.setGravity(Gravity.CENTER);
        languageButton.setMinHeight(dp(48));
        languageButton.setPadding(dp(12), dp(8), dp(12), dp(8));
        languageButton.setBackground(Theme.createSimpleSelectorRoundRectDrawable(dp(12), Color.TRANSPARENT, 0x1A2455A4));
        languageButton.setFocusable(true);
        languageButton.setOnClickListener(v -> showLanguagePicker());
        options.addView(languageButton, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        themeButton = new ImageView(context);
        themeButton.setImageResource(R.drawable.msg_theme);
        themeButton.setColorFilter(LINK_COLOR);
        themeButton.setScaleType(ImageView.ScaleType.CENTER_INSIDE);
        themeButton.setPadding(dp(12), dp(12), dp(12), dp(12));
        themeButton.setBackground(Theme.createSimpleSelectorRoundRectDrawable(dp(12), Color.TRANSPARENT, 0x1A2455A4));
        themeButton.setFocusable(true);
        themeButton.setOnClickListener(v -> switchTheme());
        options.addView(themeButton, new LinearLayout.LayoutParams(dp(48), dp(48)));

        disclosure = textView(context, 12, BODY_COLOR, false);
        footer.addView(disclosure, flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 0));

        refreshLanguage(true);
        ConnectionsManager.getInstance(currentAccount).updateDcSettings();
        LocaleController.getInstance().loadRemoteLanguages(currentAccount);
        return root;
    }

    private void refreshLanguage(boolean force) {
        if (pager == null) {
            return;
        }
        final Context base = pager.getContext();
        final Context localizedContext;
        if (welcomeLanguageTag == null) {
            localizedContext = WegramStrings.contextForLanguage(base);
        } else {
            final Configuration configuration = new Configuration(base.getResources().getConfiguration());
            configuration.setLocale(Locale.forLanguageTag(welcomeLanguageTag));
            localizedContext = base.createConfigurationContext(configuration);
        }
        final String newLanguageTag = localizedContext.getResources().getConfiguration().locale.toLanguageTag();
        final boolean localizedRtl = welcomeLanguageTag == null && LocaleController.isRTL;
        if (!force && newLanguageTag.equals(languageTag) && rightToLeft == localizedRtl) {
            return;
        }
        languageTag = newLanguageTag;
        resourceContext = localizedContext;
        rightToLeft = localizedRtl;
        final int page = selectedPage;
        pageIndicator.setLayoutDirection(rightToLeft ? View.LAYOUT_DIRECTION_RTL : View.LAYOUT_DIRECTION_LTR);
        languageButton.setText(resourceContext.getString(R.string.WegramIntroLanguage));
        disclosure.setText(resourceContext.getString(R.string.WegramIntroDisclosure));
        pager.setAdapter(new SlideAdapter());
        pager.setCurrentItem(toPhysicalPage(page), false);
        selectPage(page);
    }

    private void showLanguagePicker() {
        if (getParentActivity() == null || resourceContext == null) {
            return;
        }
        final CharSequence[] labels = {"简体中文", "繁體中文", "English",
                resourceContext.getString(R.string.WegramIntroAppLanguage)};
        final AlertDialog.Builder builder = new AlertDialog.Builder(getParentActivity());
        builder.setTitle(resourceContext.getString(R.string.WegramIntroLanguage));
        builder.setItems(labels, (dialog, index) -> {
            final SharedPreferences.Editor preferences = MessagesController.getGlobalMainSettings().edit();
            if (index == WELCOME_LOCALES.length) {
                welcomeLanguageTag = null;
                preferences.remove(LANGUAGE_SETTING).apply();
                refreshLanguage(false);
                updateThemeAction();
                presentFragment(new LanguageSelectActivity());
            } else {
                welcomeLanguageTag = WELCOME_LOCALES[index].toLanguageTag();
                preferences.putString(LANGUAGE_SETTING, welcomeLanguageTag).apply();
                refreshLanguage(false);
                updateThemeAction();
            }
        });
        showDialog(builder.create());
    }

    private void onActionClick() {
        if (loginOpening) {
            return;
        }
        if (selectedPage + 1 < SLIDES.length) {
            pager.setCurrentItem(toPhysicalPage(selectedPage + 1), false);
            return;
        }

        loginOpening = true;
        if (presentFragment(new LoginActivity(), true)) {
            MessagesController.getGlobalMainSettings().edit().remove(PAGE_SETTING).apply();
        } else {
            loginOpening = false;
        }
    }

    private void selectPage(int page) {
        if (selectedPage != page) {
            selectedPage = page;
            MessagesController.getGlobalMainSettings().edit().putInt(PAGE_SETTING, selectedPage).apply();
        }
        final int accent = SLIDES[selectedPage].accent;
        for (int index = 0; index < SLIDES.length; index++) {
            final View dot = pageIndicator.getChildAt(index);
            final boolean active = index == selectedPage;
            final LinearLayout.LayoutParams params = (LinearLayout.LayoutParams) dot.getLayoutParams();
            final int dotWidth = dp(active ? 23 : 8);
            if (params.width != dotWidth) {
                params.width = dotWidth;
                dot.setLayoutParams(params);
            }
            final GradientDrawable background = new GradientDrawable();
            background.setCornerRadius(dp(4));
            background.setColor(active ? accent : INACTIVE_DOT_COLOR);
            dot.setBackground(background);
        }

        pageIndicator.setContentDescription(resourceContext.getString(R.string.WegramIntroPagePosition, selectedPage + 1, SLIDES.length));
        actionButton.setText(resourceContext.getString(selectedPage == SLIDES.length - 1
                ? R.string.WegramIntroGetStarted : R.string.WegramIntroNext));
        actionFill.setColor(accent);
        updateSlideAccessibility();
    }

    private void updateSlideAccessibility() {
        for (int index = 0; index < pager.getChildCount(); index++) {
            final View child = pager.getChildAt(index);
            final Object indexTag = child.getTag();
            if (indexTag instanceof Integer) {
                child.setImportantForAccessibility((int) indexTag == selectedPage
                        ? View.IMPORTANT_FOR_ACCESSIBILITY_AUTO : View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
            }
        }
    }

    private int toPhysicalPage(int logicalPage) {
        return rightToLeft ? SLIDES.length - 1 - logicalPage : logicalPage;
    }

    private int toLogicalPage(int physicalPage) {
        return rightToLeft ? SLIDES.length - 1 - physicalPage : physicalPage;
    }

    private void switchTheme() {
        if (DialogsActivity.switchingTheme) {
            return;
        }
        final boolean toDark = !Theme.isCurrentThemeDark();
        final Theme.ThemeInfo theme = Theme.getTheme(toDark ? "Night" : "Blue");
        if (theme == null) {
            return;
        }
        Theme.selectedAutoNightType = Theme.AUTO_NIGHT_TYPE_NONE;
        Theme.saveAutoNightThemeConfig();
        Theme.cancelAutoNightThemeCallbacks();
        NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.needSetDayNightTheme,
                theme, false, null, -1, toDark, null);
        updateThemeAction();
    }

    private void updateThemeAction() {
        if (themeButton != null && resourceContext != null) {
            themeButton.setContentDescription(resourceContext.getString(Theme.isCurrentThemeDark()
                    ? R.string.WegramIntroLightTheme : R.string.WegramIntroDarkTheme));
        }
    }

    @SuppressLint("SourceLockedOrientationActivity")
    @Override
    public void onResume() {
        super.onResume();
        refreshLanguage(false);
        updateThemeAction();
        AndroidUtilities.lockOrientation(getParentActivity(), ActivityInfo.SCREEN_ORIENTATION_PORTRAIT);
    }

    @Override
    public void onPause() {
        super.onPause();
        AndroidUtilities.unlockOrientation(getParentActivity());
    }

    @Override
    public void onThemeColorsChanged() {
        updateThemeAction();
    }

    @Override
    public void onFragmentDestroy() {
        super.onFragmentDestroy();
        MessagesController.getGlobalMainSettings().edit().putLong("intro_crashed_time", 0).apply();
    }

    @Override
    public EdgeToEdgeSupportMode getEdgeToEdgeSupportMode() {
        return EdgeToEdgeSupportMode.FULL;
    }

    @Override
    public void onInsets(int left, int top, int right, int bottom) {
        if (fragmentView instanceof IntroRoot) {
            final IntroRoot root = (IntroRoot) fragmentView;
            root.dispatchedInsets = Insets.of(left, top, right, bottom);
            root.scheduleInsetUpdate();
        }
    }

    @Override
    public boolean isLightStatusBar() {
        return false;
    }

    @Override
    public int getNavigationBarColor() {
        return NAVY_BOTTOM;
    }

    public IntroActivity setOnLogout() {
        isOnLogout = true;
        return this;
    }

    @Override
    public AnimatorSet onCustomTransitionAnimation(boolean isOpen, Runnable callback) {
        if (isOnLogout) {
            final AnimatorSet transition = new AnimatorSet().setDuration(50);
            transition.playTogether(ValueAnimator.ofFloat());
            return transition;
        }
        return null;
    }

    private static TextView textView(Context context, int sizeSp, int color, boolean bold) {
        final TextView view = new TextView(context);
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp);
        view.setTextColor(color);
        view.setGravity(Gravity.CENTER);
        view.setTextDirection(View.TEXT_DIRECTION_FIRST_STRONG);
        if (bold) {
            view.setTypeface(AndroidUtilities.bold());
        }
        return view;
    }

    private static LinearLayout.LayoutParams flowWidth(int width, int topDp) {
        final LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(width, ViewGroup.LayoutParams.WRAP_CONTENT);
        params.topMargin = dp(topDp);
        return params;
    }

    private static TextView artworkLabelView(Context context, Context localizedContext, ArtworkLabel label) {
        final TextView view = textView(context, 12, Color.WHITE, true);
        view.setText(localizedContext.getString(label.text));
        view.setPadding(dp(6), dp(2), dp(6), dp(2));
        final GradientDrawable background = new GradientDrawable();
        background.setColor(label.background);
        background.setCornerRadius(dp(10));
        view.setBackground(background);
        return view;
    }

    private class IntroRoot extends NestedScrollView implements ViewTreeObserver.OnPreDrawListener {
        private final int[] location = new int[2];
        private final int[] decorLocation = new int[2];
        private Insets dispatchedInsets = mSystemInsets;
        private boolean checkingInsets;

        IntroRoot(Context context) {
            super(context);
        }

        @Override
        public void onAttachedToWindow() {
            super.onAttachedToWindow();
            ViewCompat.requestApplyInsets(this);
            scheduleInsetUpdate();
        }

        @Override
        protected void onDetachedFromWindow() {
            removeInsetCheck();
            super.onDetachedFromWindow();
        }

        @Override
        protected void onLayout(boolean changed, int left, int top, int right, int bottom) {
            super.onLayout(changed, left, top, right, bottom);
            if (changed) {
                scheduleInsetUpdate();
            }
        }

        @Override
        protected void onConfigurationChanged(Configuration newConfig) {
            super.onConfigurationChanged(newConfig);
            scheduleInsetUpdate();
            post(() -> {
                if (fragmentView == this) {
                    refreshLanguage(false);
                    updateThemeAction();
                }
            });
        }

        private void scheduleInsetUpdate() {
            if (!checkingInsets && isAttachedToWindow()) {
                checkingInsets = true;
                getViewTreeObserver().addOnPreDrawListener(this);
            }
        }

        private void removeInsetCheck() {
            if (checkingInsets) {
                getViewTreeObserver().removeOnPreDrawListener(this);
                checkingInsets = false;
            }
        }

        @Override
        public boolean onPreDraw() {
            removeInsetCheck();
            Insets safe = dispatchedInsets;
            final WindowInsetsCompat windowInsets = ViewCompat.getRootWindowInsets(this);
            final View decor = getRootView();
            if (windowInsets != null && decor.getWidth() > 0 && decor.getHeight() > 0) {
                // Measure overlap with the window bars even if an ancestor consumed the callback.
                // Areas already inset by the ancestor produce zero extra padding.
                final Insets bars = AndroidUtilities.getDefaultWindowInsets(windowInsets, false);
                getLocationInWindow(location);
                decor.getLocationInWindow(decorLocation);
                final int x = location[0] - decorLocation[0];
                final int y = location[1] - decorLocation[1];
                safe = Insets.of(
                        uncoveredInset(bars.left, x),
                        uncoveredInset(bars.top, y),
                        uncoveredInset(bars.right, decor.getWidth() - x - getWidth()),
                        uncoveredInset(bars.bottom, decor.getHeight() - y - getHeight()));
            }
            if (getPaddingLeft() == safe.left && getPaddingTop() == safe.top
                    && getPaddingRight() == safe.right && getPaddingBottom() == safe.bottom) {
                return true;
            }
            setPadding(safe.left, safe.top, safe.right, safe.bottom);
            return false;
        }

        private int uncoveredInset(int inset, int existingSpace) {
            return Math.max(0, inset - Math.max(0, existingSpace));
        }
    }

    private class SlideAdapter extends PagerAdapter {
        @Override
        public int getCount() {
            return SLIDES.length;
        }

        @NonNull
        @Override
        public Object instantiateItem(@NonNull ViewGroup container, int position) {
            final int page = toLogicalPage(position);
            final Context context = container.getContext();
            final NestedScrollView scroll = new NestedScrollView(context);
            scroll.setFillViewport(true);
            scroll.setVerticalScrollBarEnabled(false);
            scroll.setTag(page);
            scroll.setImportantForAccessibility(page == selectedPage
                    ? View.IMPORTANT_FOR_ACCESSIBILITY_AUTO : View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
            final SlideContent slide = new SlideContent(context, SLIDES[page]);
            slide.setLayoutDirection(rightToLeft ? View.LAYOUT_DIRECTION_RTL : View.LAYOUT_DIRECTION_LTR);
            scroll.addView(slide, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER_HORIZONTAL));
            container.addView(scroll);
            return scroll;
        }

        @Override
        public void destroyItem(@NonNull ViewGroup container, int position, @NonNull Object object) {
            container.removeView((View) object);
        }

        @Override
        public boolean isViewFromObject(@NonNull View view, @NonNull Object object) {
            return view == object;
        }
    }

    private static class IntroColumn extends LinearLayout {
        IntroColumn(Context context) {
            super(context);
            setOrientation(VERTICAL);
            setGravity(Gravity.CENTER_HORIZONTAL);
        }

        @Override
        protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
            super.onMeasure(cappedWidth(widthMeasureSpec), heightMeasureSpec);
        }

        private static int cappedWidth(int widthMeasureSpec) {
            final int width = Math.min(dp(MAX_CONTENT_WIDTH_DP), MeasureSpec.getSize(widthMeasureSpec));
            return MeasureSpec.makeMeasureSpec(width, MeasureSpec.EXACTLY);
        }
    }

    private static class ArtworkPane extends FrameLayout {
        private final ImageView image;
        private final ArtworkLabel[] labels;
        private final TextView[] badges;
        private final RectF imageBounds = new RectF();

        ArtworkPane(Context context, Context localizedContext, Slide slide) {
            super(context);
            image = new ImageView(context);
            image.setImageDrawable(localizedContext.getDrawable(slide.art));
            image.setScaleType(ImageView.ScaleType.FIT_CENTER);
            image.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            addView(image, new FrameLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT));

            labels = slide.artworkLabels;
            badges = new TextView[labels.length];
            for (int index = 0; index < labels.length; index++) {
                badges[index] = artworkLabelView(context, localizedContext, labels[index]);
                addView(badges[index], new FrameLayout.LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT));
            }
        }

        void setBadgesVisible(boolean visible) {
            for (TextView badge : badges) {
                badge.setVisibility(visible ? View.VISIBLE : View.GONE);
            }
        }

        float fittedHeight(int width, int height) {
            final Drawable drawable = image.getDrawable();
            if (drawable == null || drawable.getIntrinsicWidth() <= 0 || drawable.getIntrinsicHeight() <= 0) {
                return height;
            }
            return Math.min(height, (float) width * drawable.getIntrinsicHeight() / drawable.getIntrinsicWidth());
        }

        @Override
        protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
            super.onMeasure(widthMeasureSpec, heightMeasureSpec);
            final int width = getMeasuredWidth();
            final int height = getMeasuredHeight();
            final Drawable drawable = image.getDrawable();
            if (drawable == null || drawable.getIntrinsicWidth() <= 0 || drawable.getIntrinsicHeight() <= 0) {
                imageBounds.set(0, 0, width, height);
            } else {
                final float scale = Math.min((float) width / drawable.getIntrinsicWidth(),
                        (float) height / drawable.getIntrinsicHeight());
                final float fittedWidth = scale * drawable.getIntrinsicWidth();
                final float fittedHeight = scale * drawable.getIntrinsicHeight();
                final float left = (width - fittedWidth) * .5f;
                final float top = (height - fittedHeight) * .5f;
                imageBounds.set(left, top, left + fittedWidth, top + fittedHeight);
            }
            for (int index = 0; index < badges.length; index++) {
                if (badges[index].getVisibility() == View.VISIBLE) {
                    final int maxWidth = Math.round(imageBounds.width() * labels[index].maxWidth);
                    badges[index].measure(MeasureSpec.makeMeasureSpec(maxWidth, MeasureSpec.AT_MOST),
                            MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
                }
            }
        }

        @Override
        protected void onLayout(boolean changed, int left, int top, int right, int bottom) {
            super.onLayout(changed, left, top, right, bottom);
            for (int index = 0; index < badges.length; index++) {
                final TextView badge = badges[index];
                if (badge.getVisibility() == View.VISIBLE) {
                    final int width = badge.getMeasuredWidth();
                    final int height = badge.getMeasuredHeight();
                    final float x = imageBounds.left + imageBounds.width() * labels[index].x;
                    final float y = imageBounds.top + imageBounds.height() * labels[index].y;
                    final int badgeLeft = boundedBadgeStart(x, width, imageBounds.left, imageBounds.right);
                    final int badgeTop = boundedBadgeStart(y, height, imageBounds.top, imageBounds.bottom);
                    badge.layout(badgeLeft, badgeTop, badgeLeft + width, badgeTop + height);
                }
            }
        }

        private static int boundedBadgeStart(float center, int span, float first, float last) {
            return Math.max((int) Math.ceil(first), Math.min(Math.round(center - span * .5f), (int) last - span));
        }
    }

    private class SlideContent extends IntroColumn {
        private final ArtworkPane artwork;
        private final LinearLayout artworkLabelStrip;
        private final TextView title;
        private final TextView subtitle;
        private final TextView description;
        private boolean compactTypography;

        SlideContent(Context context, Slide slide) {
            super(context);
            final Context localizedContext = resourceContext;

            final LinearLayout brand = new LinearLayout(context);
            brand.setGravity(Gravity.CENTER_VERTICAL);
            final ImageView mark = new ImageView(context);
            mark.setImageResource(R.drawable.wegram_intro_logo);
            mark.setScaleType(ImageView.ScaleType.FIT_CENTER);
            mark.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            brand.addView(mark, new LinearLayout.LayoutParams(dp(51), dp(38)));

            final TextView name = textView(context, 24, Color.WHITE, true);
            name.setText(R.string.WgChatListTitle);
            final LinearLayout.LayoutParams nameParams = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            nameParams.setMarginStart(dp(9));
            brand.addView(name, nameParams);
            final LinearLayout.LayoutParams brandParams = flowWidth(ViewGroup.LayoutParams.WRAP_CONTENT, 12);
            brandParams.gravity = Gravity.START;
            brandParams.setMarginStart(dp(COPY_SIDE_PADDING_DP));
            brandParams.setMarginEnd(dp(COPY_SIDE_PADDING_DP));
            addView(brand, brandParams);

            artwork = new ArtworkPane(context, localizedContext, slide);
            final LinearLayout.LayoutParams artworkParams = flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 4);
            artworkParams.weight = 1;
            addView(artwork, artworkParams);

            artworkLabelStrip = new LinearLayout(context);
            artworkLabelStrip.setBaselineAligned(false);
            artworkLabelStrip.setGravity(Gravity.CENTER);
            artworkLabelStrip.setPadding(dp(10), 0, dp(10), dp(8));
            for (ArtworkLabel label : slide.artworkLabels) {
                final LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1);
                params.setMarginStart(dp(3));
                params.setMarginEnd(dp(3));
                artworkLabelStrip.addView(artworkLabelView(context, localizedContext, label), params);
            }
            artworkLabelStrip.setVisibility(View.GONE);
            addView(artworkLabelStrip, flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 4));

            final LinearLayout textPanel = new LinearLayout(context);
            textPanel.setOrientation(LinearLayout.VERTICAL);
            textPanel.setPadding(dp(COPY_SIDE_PADDING_DP), dp(18), dp(COPY_SIDE_PADDING_DP), dp(8));
            final GradientDrawable panelBackground = new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                    new int[]{PANEL_HIGHLIGHT, PANEL_SURFACE});
            final int radius = dp(26);
            panelBackground.setCornerRadii(new float[]{radius, radius, radius, radius, 0, 0, 0, 0});
            textPanel.setBackground(panelBackground);
            addView(textPanel, flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 0));

            title = textView(context, 29, TITLE_COLOR, true);
            final String titleText = localizedContext.getString(slide.title);
            final int highlightStart = slide.titleHighlight == null ? -1 : titleText.indexOf(slide.titleHighlight);
            if (highlightStart >= 0) {
                final SpannableString highlightedTitle = new SpannableString(titleText);
                highlightedTitle.setSpan(new ForegroundColorSpan(slide.accent), highlightStart,
                        highlightStart + slide.titleHighlight.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                title.setText(highlightedTitle);
            } else {
                title.setText(titleText);
            }
            ViewCompat.setAccessibilityHeading(title, true);
            textPanel.addView(title, flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 0));

            subtitle = textView(context, 16, TITLE_COLOR, true);
            subtitle.setText(localizedContext.getString(slide.subtitle));
            subtitle.setLineSpacing(dp(2), 1);
            textPanel.addView(subtitle, flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 7));

            description = textView(context, 15, BODY_COLOR, false);
            description.setText(localizedContext.getString(slide.description));
            description.setLineSpacing(dp(2), 1);
            textPanel.addView(description, flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 3));
        }

        @Override
        protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
            final int pageWidth = Math.min(dp(MAX_CONTENT_WIDTH_DP), MeasureSpec.getSize(widthMeasureSpec));
            final int innerWidth = Math.max(0, pageWidth - 2 * dp(COPY_SIDE_PADDING_DP));
            final int viewport = pager.getMeasuredHeight();
            updateTypography(innerWidth < dp(320) || (viewport > 0 && viewport < dp(430)));

            final int preferredHeight = Math.min(dp(342), pageWidth * 2 / 3);
            final ViewGroup.LayoutParams artworkParams = artwork.getLayoutParams();
            artworkParams.height = preferredHeight;
            super.onMeasure(widthMeasureSpec, MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));

            final LinearLayout.LayoutParams stripParams = (LinearLayout.LayoutParams) artworkLabelStrip.getLayoutParams();
            final int stripHeight = artworkLabelStrip.getVisibility() == View.VISIBLE
                    ? artworkLabelStrip.getMeasuredHeight() + stripParams.topMargin : 0;
            final int overflowWithoutStrip = viewport > 0 ? Math.max(0, getMeasuredHeight() - stripHeight - viewport) : 0;
            final int availableArtworkHeight = Math.max(0, preferredHeight - overflowWithoutStrip);
            final boolean showBadges = pageWidth >= dp(344) && getResources().getConfiguration().fontScale <= 1.2f
                    && (viewport == 0 || viewport >= dp(385)) && artwork.fittedHeight(pageWidth, availableArtworkHeight) >= dp(168);
            final int stripVisibility = showBadges ? View.GONE : View.VISIBLE;
            if (artworkLabelStrip.getVisibility() != stripVisibility) {
                artworkLabelStrip.setVisibility(stripVisibility);
                artwork.setBadgesVisible(showBadges);
                super.onMeasure(widthMeasureSpec, MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
            }

            final int minimumHeight = Math.min(preferredHeight, dp(114));
            if (viewport > 0 && getMeasuredHeight() > viewport) {
                final int excess = getMeasuredHeight() - viewport;
                artworkParams.height = Math.max(minimumHeight, preferredHeight - excess);
            }
            if (artworkParams.height != preferredHeight || MeasureSpec.getMode(heightMeasureSpec) != MeasureSpec.UNSPECIFIED) {
                super.onMeasure(widthMeasureSpec, heightMeasureSpec);
            }
        }

        private void updateTypography(boolean compact) {
            if (compactTypography == compact) {
                return;
            }
            compactTypography = compact;
            title.setTextSize(TypedValue.COMPLEX_UNIT_SP, compact ? 26 : 29);
            subtitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, compact ? 15 : 16);
            description.setTextSize(TypedValue.COMPLEX_UNIT_SP, compact ? 14 : 15);
            final int lineSpacing = dp(compact ? 1 : 2);
            subtitle.setLineSpacing(lineSpacing, 1);
            description.setLineSpacing(lineSpacing, 1);
        }
    }
}
