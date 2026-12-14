/*
 * This is the source code of Telegram for Android v. 5.x.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2018.
 *
 * Wegram changes recorded through 2026-12-14: Four-page welcome layout, artwork and feature copy.
 * See COPYRIGHT.md in the repository root for the development record.
 */

package org.telegram.ui;

import static org.telegram.messenger.AndroidUtilities.dp;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.ActivityInfo;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.content.res.Resources;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.ImageDecoder;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.os.Build;
import android.text.Layout;
import android.text.TextUtils;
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
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.BackgroundConnectionPolicy;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.EdgeToEdgeSupportMode;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.utils.localization.WegramStrings;

import java.io.IOException;
import java.util.Locale;

public class IntroActivity extends BaseFragment {
    // Both modes use a navy canvas under the transparent artwork.
    private static final int SURFACE_COLOR = 0xFF041125;
    private static final int DARK_SURFACE_COLOR = 0xFF020817;
    private static final int TITLE_COLOR = 0xFFF5F9FF;
    private static final int MUTED_COLOR = 0xFFA9BDD5;
    private static final int CONTROL_COLOR = 0xFF70C7FF;
    private static final int ACTION_COLOR = 0xFF0B75B9;
    private static final int PRESSED_COLOR = 0xFF0865A1;
    private static final int INACTIVE_DOT_COLOR = 0xFF607F9F;
    private static final int MAX_CONTENT_WIDTH_DP = 520;
    private static final int COPY_SIDE_PADDING_DP = 20;
    private static final int IMAGE_TITLE_GAP_DP = 6;
    private static final int SLIDE_BOTTOM_PADDING_DP = 8;
    private static final int MIN_ARTWORK_HEIGHT_DP = 128;
    private static final String PAGE_SETTING = "wegram_intro_page";
    private static final String LANGUAGE_SETTING = "wegram_intro_language";
    private static final Locale[] WELCOME_LOCALES = {Locale.SIMPLIFIED_CHINESE, Locale.TRADITIONAL_CHINESE, Locale.ENGLISH};

    private static final class Slide {
        final int art;
        final int title;
        final int altText;

        Slide(int art, int title, int altText) {
            this.art = art;
            this.title = title;
            this.altText = altText;
        }
    }

    private static final Slide[] SLIDES = {
        new Slide(R.drawable.wegram_onboarding_01_focus, R.string.WegramIntroPage1Title, R.string.WegramIntroPage1Alt),
        new Slide(R.drawable.wegram_onboarding_02_manage, R.string.WegramIntroPage2Title, R.string.WegramIntroPage2Alt),
        new Slide(R.drawable.wegram_onboarding_03_actions, R.string.WegramIntroPage3Title, R.string.WegramIntroPage3Alt),
        new Slide(R.drawable.wegram_onboarding_04_tools_themes, R.string.WegramIntroPage4Title, R.string.WegramIntroPage4Alt)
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
    private IntroColumn footer;
    private LinearLayout pageIndicator;
    private Button actionButton;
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

        // Short windows and large fonts share one vertical scroll range, including the footer.
        final IntroRoot root = new IntroRoot(context);
        root.setFillViewport(true);
        root.setVerticalScrollBarEnabled(false);
        fragmentView = root;
        ViewCompat.setOnApplyWindowInsetsListener(root, this::onInsetsInternal);

        final IntroLayout content = new IntroLayout(context, root);
        root.addView(content, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        content.addView(createBrand(context), flowWidth(ViewGroup.LayoutParams.WRAP_CONTENT, 0));

        pager = new ViewPager(context);
        pager.setLayoutDirection(View.LAYOUT_DIRECTION_LTR);
        content.addView(pager, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0));
        pager.addOnPageChangeListener(new ViewPager.SimpleOnPageChangeListener() {
            @Override
            public void onPageSelected(int position) {
                // Keep the footer within reach when a short window needs vertical scrolling.
                selectPage(toLogicalPage(position));
            }
        });

        final FrameLayout footerFrame = new FrameLayout(context);
        content.addView(footerFrame, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        footer = new IntroColumn(context);
        footer.setPadding(dp(24), dp(8), dp(24), dp(10));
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
        final GradientDrawable actionFill = new GradientDrawable();
        actionFill.setColor(ACTION_COLOR);
        actionFill.setCornerRadius(dp(16));
        actionButton.setBackground(new RippleDrawable(ColorStateList.valueOf(PRESSED_COLOR), actionFill, null));
        actionButton.setOnClickListener(v -> onActionClick());
        footer.addView(actionButton, flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 12));

        final LinearLayout options = new LinearLayout(context);
        options.setGravity(Gravity.CENTER);
        footer.addView(options, flowWidth(ViewGroup.LayoutParams.WRAP_CONTENT, 3));

        final int selectorColor = Theme.multAlpha(CONTROL_COLOR, 0.16f);
        languageButton = textView(context, 14, CONTROL_COLOR, false);
        languageButton.setBackground(Theme.createSimpleSelectorRoundRectDrawable(dp(12), Color.TRANSPARENT, selectorColor));
        languageButton.setGravity(Gravity.CENTER);
        languageButton.setMinHeight(dp(48));
        languageButton.setPadding(dp(12), dp(8), dp(12), dp(8));
        languageButton.setFocusable(true);
        languageButton.setOnClickListener(v -> showLanguagePicker());
        options.addView(languageButton, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, 1));

        themeButton = new ImageView(context);
        themeButton.setColorFilter(CONTROL_COLOR);
        themeButton.setBackground(Theme.createSimpleSelectorRoundRectDrawable(dp(12), Color.TRANSPARENT, selectorColor));
        themeButton.setScaleType(ImageView.ScaleType.CENTER_INSIDE);
        themeButton.setPadding(dp(12), dp(12), dp(12), dp(12));
        themeButton.setFocusable(true);
        themeButton.setOnClickListener(v -> switchTheme());
        options.addView(themeButton, new LinearLayout.LayoutParams(dp(48), dp(48)));

        disclosure = textView(context, 12, MUTED_COLOR, false);
        footer.addView(disclosure, flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 0));

        refreshLanguage(true);
        onThemeColorsChanged();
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
        updatePageIndicator();
        pageIndicator.setContentDescription(resourceContext.getString(R.string.WegramIntroPagePosition, selectedPage + 1, SLIDES.length));
        actionButton.setText(resourceContext.getString(selectedPage == SLIDES.length - 1
                ? R.string.WegramIntroGetStarted : R.string.WegramIntroNext));
        updateSlideAccessibility();
    }

    private void updatePageIndicator() {
        for (int index = 0; index < SLIDES.length; index++) {
            final View dot = pageIndicator.getChildAt(index);
            final boolean active = index == selectedPage;
            final LinearLayout.LayoutParams params = (LinearLayout.LayoutParams) dot.getLayoutParams();
            final int dotWidth = dp(active ? 23 : 8);
            if (params.width != dotWidth) {
                params.width = dotWidth;
                dot.setLayoutParams(params);
            }
            final int color = active ? CONTROL_COLOR : INACTIVE_DOT_COLOR;
            final Integer previousColor = (Integer) dot.getTag();
            if (previousColor == null || previousColor != color) {
                final GradientDrawable background = new GradientDrawable();
                background.setCornerRadius(dp(4));
                background.setColor(color);
                dot.setBackground(background);
                dot.setTag(color);
            }
        }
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
        final Theme.ThemeInfo currentTheme = Theme.getActiveTheme();
        final boolean toDark = !currentTheme.isDark();
        final SharedPreferences preferences = ApplicationLoader.applicationContext.getSharedPreferences("themeconfig", Context.MODE_PRIVATE);
        final String targetKey = toDark ? "lastDarkTheme" : "lastDayTheme";
        Theme.ThemeInfo theme = Theme.getTheme(preferences.getString(targetKey, null));
        if (theme == null || theme.isDark() != toDark) {
            theme = toDark ? Theme.getCurrentNightTheme() : Theme.getCurrentTheme();
        }
        if (theme == null || theme.isDark() != toDark) {
            theme = Theme.getWegramDefaultTheme(toDark);
        }
        if (theme == null) {
            return;
        }
        final String currentKey = toDark ? "lastDayTheme" : "lastDarkTheme";
        if (!currentTheme.getKey().equals(preferences.getString(currentKey, null))) {
            preferences.edit().putString(currentKey, currentTheme.getKey()).apply();
        }
        Theme.selectedAutoNightType = Theme.AUTO_NIGHT_TYPE_NONE;
        Theme.saveAutoNightThemeConfig();
        Theme.cancelAutoNightThemeCallbacks();
        NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.needSetDayNightTheme,
                theme, false, null, -1, toDark, null);
    }

    private void updateThemeAction() {
        if (themeButton != null && resourceContext != null) {
            final boolean dark = Theme.isCurrentThemeDark();
            final String description = resourceContext.getString(dark ? R.string.WegramIntroLightTheme : R.string.WegramIntroDarkTheme);
            if (!TextUtils.equals(themeButton.getContentDescription(), description)) {
                themeButton.setImageResource(dark ? R.drawable.menu_day_mode_24 : R.drawable.menu_night_mode_24);
                themeButton.setContentDescription(description);
            }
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
        if (fragmentView == null || disclosure == null) {
            return;
        }
        final int surface = getSurfaceColor();
        final boolean surfaceChanged = !(fragmentView.getBackground() instanceof ColorDrawable)
                || ((ColorDrawable) fragmentView.getBackground()).getColor() != surface;
        if (surfaceChanged) {
            fragmentView.setBackgroundColor(surface);
            footer.setBackgroundColor(surface);
        }
        updatePageIndicator();
        updateThemeAction();
        if (surfaceChanged && fragmentView.isAttachedToWindow()) {
            fragmentView.post(() -> {
                if (getParentLayout() != null && getParentLayout().getLastFragment() == this) {
                    NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.needCheckSystemBarColors, true);
                }
            });
        }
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
        return getSurfaceColor();
    }

    private int getSurfaceColor() {
        return Theme.isCurrentThemeDark() ? DARK_SURFACE_COLOR : SURFACE_COLOR;
    }

    public IntroActivity setOnLogout() {
        isOnLogout = true;
        return this;
    }

    @Override
    public void onBecomeFullyVisible() {
        super.onBecomeFullyVisible();
        if (fragmentView instanceof IntroRoot) {
            ((IntroRoot) fragmentView).scheduleInsetUpdate();
        }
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

    private View createBrand(Context context) {
        final LinearLayout brand = new LinearLayout(context);
        brand.setGravity(Gravity.CENTER_VERTICAL);
        brand.setPadding(dp(COPY_SIDE_PADDING_DP), dp(10), dp(COPY_SIDE_PADDING_DP), dp(14));
        final ImageView mark = new ImageView(context);
        mark.setImageResource(R.drawable.wegram_intro_logo);
        mark.setScaleType(ImageView.ScaleType.FIT_CENTER);
        mark.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        brand.addView(mark, new LinearLayout.LayoutParams(dp(48), dp(32)));

        final TextView brandName = textView(context, 23, TITLE_COLOR, true);
        brandName.setText(R.string.WgChatListTitle);
        final LinearLayout.LayoutParams params =
                new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        params.setMarginStart(dp(9));
        brand.addView(brandName, params);
        return brand;
    }

    private static TextView createSlideTitle(Context context) {
        final TextView title = textView(context, 28, TITLE_COLOR, true);
        title.setBreakStrategy(Layout.BREAK_STRATEGY_BALANCED);
        title.setPadding(dp(COPY_SIDE_PADDING_DP), dp(IMAGE_TITLE_GAP_DP), dp(COPY_SIDE_PADDING_DP), dp(SLIDE_BOTTOM_PADDING_DP));
        return title;
    }

    private class IntroLayout extends LinearLayout {
        private final IntroRoot root;
        private final TextView titleMeasure;
        private int titleHeight;

        IntroLayout(Context context, IntroRoot root) {
            super(context);
            this.root = root;
            titleMeasure = createSlideTitle(context);
            // TextView needs layout params when setText() invalidates a previous measurement.
            titleMeasure.setLayoutParams(flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 0));
            setOrientation(VERTICAL);
            setGravity(Gravity.CENTER);
        }

        @Override
        protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
            final int width = MeasureSpec.getSize(widthMeasureSpec);
            final int naturalHeight = MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED);
            final View brand = getChildAt(0);
            final View footer = getChildAt(2);
            brand.measure(MeasureSpec.makeMeasureSpec(width, MeasureSpec.AT_MOST), naturalHeight);
            footer.measure(widthMeasureSpec, naturalHeight);

            // Reserve the same title slot on every page, including when a heading wraps.
            final int columnWidthSpec = IntroColumn.cappedWidth(widthMeasureSpec);
            titleHeight = 0;
            for (Slide slide : SLIDES) {
                titleMeasure.setText(resourceContext.getString(slide.title));
                titleMeasure.measure(columnWidthSpec, naturalHeight);
                titleHeight = Math.max(titleHeight, titleMeasure.getMeasuredHeight());
            }

            // Fit the full 3:4 illustration first. Only the outer scroll view handles overflow.
            final int available = root.viewportHeight - brand.getMeasuredHeight() - footer.getMeasuredHeight() - titleHeight;
            final int columnWidth = MeasureSpec.getSize(columnWidthSpec);
            final int fullHeight = Math.round(columnWidth * 4f / 3f);
            pager.getLayoutParams().width = columnWidth;
            pager.getLayoutParams().height = titleHeight + Math.min(fullHeight, Math.max(dp(MIN_ARTWORK_HEIGHT_DP), available));
            super.onMeasure(widthMeasureSpec, heightMeasureSpec);
        }
    }

    private class IntroRoot extends NestedScrollView implements ViewTreeObserver.OnPreDrawListener {
        private final int[] location = new int[2];
        private final int[] decorLocation = new int[2];
        private Insets dispatchedInsets = mSystemInsets;
        private boolean checkingInsets;
        private int viewportHeight;

        IntroRoot(Context context) {
            super(context);
        }

        @Override
        protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
            viewportHeight = Math.max(0, MeasureSpec.getSize(heightMeasureSpec) - getPaddingTop() - getPaddingBottom());
            super.onMeasure(widthMeasureSpec, heightMeasureSpec);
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
            final SlideContent slide = new SlideContent(container.getContext(), SLIDES[page], (IntroLayout) container.getParent());
            slide.setTag(page);
            slide.setImportantForAccessibility(page == selectedPage
                    ? View.IMPORTANT_FOR_ACCESSIBILITY_AUTO : View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
            slide.setLayoutDirection(rightToLeft ? View.LAYOUT_DIRECTION_RTL : View.LAYOUT_DIRECTION_LTR);
            container.addView(slide);
            return slide;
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

    // Only the pages owned by ViewPager hold bitmaps. Never decode a full slide during layout.
    private static final class IntroArtwork extends ImageView {
        private final int resourceId;
        private int requestedWidth;
        private Runnable pending;

        IntroArtwork(Context context, int resourceId) {
            super(context);
            this.resourceId = resourceId;
        }

        @Override
        protected void onAttachedToWindow() {
            super.onAttachedToWindow();
            requestArtwork(getWidth(), getHeight());
        }

        @Override
        protected void onSizeChanged(int w, int h, int oldw, int oldh) {
            super.onSizeChanged(w, h, oldw, oldh);
            requestArtwork(w, h);
        }

        @Override
        protected void onDetachedFromWindow() {
            cancelDecode();
            requestedWidth = 0;
            setImageDrawable(null);
            super.onDetachedFromWindow();
        }

        private void cancelDecode() {
            if (pending != null) {
                Utilities.themeQueue.cancelRunnable(pending);
                pending = null;
            }
        }

        private static int targetWidth(int width, int height, boolean limited) {
            // FIT_CENTER with 1440 x 1920 sources. Use stable buckets across inset changes.
            int visible = Math.min(width, height * 3 / 4);
            if (visible <= 360) return 360;
            if (limited || visible <= 720) return 720;
            return 1080;
        }

        private void requestArtwork(int width, int height) {
            if (width <= 0 || height <= 0 || !isAttachedToWindow()) {
                return;
            }
            final boolean limited = Build.VERSION.SDK_INT < 28 || Runtime.getRuntime().maxMemory() <= 192L * 1024 * 1024;
            final int target = targetWidth(width, height, limited);
            if (target == requestedWidth) {
                return;
            }
            cancelDecode();
            requestedWidth = target;
            final Resources resources = getResources();
            pending = new Runnable() {
                @Override
                public void run() {
                    final Bitmap bitmap = decode(resources, resourceId, target);
                    AndroidUtilities.runOnUIThread(() -> {
                        // A resize or a detach/reattach may already have superseded this request.
                        if (pending != this || !isAttachedToWindow()) {
                            // Only this request has seen the bitmap. Never recycle an image that reached the view.
                            if (bitmap != null) bitmap.recycle();
                            return;
                        }
                        pending = null;
                        if (bitmap != null) {
                            setImageBitmap(bitmap);
                        } else {
                            requestedWidth = 0;
                        }
                    });
                }
            };
            Utilities.themeQueue.postRunnable(pending);
        }

        private static Bitmap decode(Resources resources, int id, int target) {
            try {
                if (Build.VERSION.SDK_INT >= 28 && target > 720) {
                    return ImageDecoder.decodeBitmap(ImageDecoder.createSource(resources, id),
                            (decoder, info, source) -> {
                                decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
                                decoder.setTargetSize(target, target * 4 / 3);
                            });
                }
                BitmapFactory.Options options = new BitmapFactory.Options();
                options.inScaled = false;
                options.inJustDecodeBounds = true;
                BitmapFactory.decodeResource(resources, id, options);
                if (options.outWidth <= 0 || options.outHeight <= 0) return null;
                options.inJustDecodeBounds = false;
                int sample = 1;
                while (options.outWidth / sample > target || options.outHeight / sample > target * 4 / 3) {
                    sample *= 2;
                }
                options.inSampleSize = sample;
                Bitmap bitmap = BitmapFactory.decodeResource(resources, id, options);
                if (bitmap != null) {
                    return bitmap;
                }
            } catch (IOException | RuntimeException | OutOfMemoryError ignored) {
                // A device decoder may reject a large allocation. Try a small sampled WebP once.
            }
            return target > 360 ? decode(resources, id, 360) : null;
        }
    }

    private class SlideContent extends IntroColumn {
        private final IntroLayout layout;
        private final TextView title;

        SlideContent(Context context, Slide slide, IntroLayout layout) {
            super(context);
            this.layout = layout;

            final ImageView artwork = new IntroArtwork(context, slide.art);
            artwork.setScaleType(ImageView.ScaleType.FIT_CENTER);
            artwork.setContentDescription(slide.altText == R.string.WegramIntroPage1Alt
                    ? resourceContext.getString(slide.altText, UserConfig.MAX_ACCOUNT_COUNT, BackgroundConnectionPolicy.MAX_BACKGROUND_CONNECTIONS)
                    : resourceContext.getString(slide.altText));
            addView(artwork, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));

            title = createSlideTitle(context);
            title.setText(resourceContext.getString(slide.title));
            ViewCompat.setAccessibilityHeading(title, true);
            addView(title, flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 0));
        }

        @Override
        protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
            title.getLayoutParams().height = layout.titleHeight;
            super.onMeasure(widthMeasureSpec, heightMeasureSpec);
        }
    }
}
