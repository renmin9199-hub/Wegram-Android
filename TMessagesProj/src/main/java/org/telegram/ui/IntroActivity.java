/*
 * This is the source code of Telegram for Android v. 5.x.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2018.
 *
 * Wegram changes recorded through 2026-12-11: Wegram welcome screens, artwork selection and feature copy.
 * See COPYRIGHT.md in the repository root for the development record.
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
import org.telegram.messenger.BackgroundConnectionPolicy;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.EdgeToEdgeSupportMode;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.utils.localization.WegramStrings;

import java.util.Locale;

public class IntroActivity extends BaseFragment {
    private static final int SURFACE_COLOR = 0xFFF3F8FF;
    private static final int TITLE_COLOR = 0xFF17324D;
    private static final int BODY_COLOR = 0xFF40566E;
    private static final int MUTED_COLOR = 0xFF61758A;
    private static final int ACTION_COLOR = 0xFF0B75B9;
    private static final int PRESSED_COLOR = 0xFF0865A1;
    private static final int INACTIVE_DOT_COLOR = 0xFF8FA8BF;
    private static final int MAX_CONTENT_WIDTH_DP = 520;
    private static final int COPY_SIDE_PADDING_DP = 20;
    private static final int IMAGE_TITLE_GAP_DP = 18;
    private static final int TITLE_DESCRIPTION_GAP_DP = 10;
    private static final int SLIDE_BOTTOM_PADDING_DP = 12;
    private static final int MIN_ARTWORK_SIZE_DP = 148;
    private static final int MIN_SLIDE_VIEWPORT_DP = 216;
    private static final String PAGE_SETTING = "wegram_intro_page";
    private static final String LANGUAGE_SETTING = "wegram_intro_language";
    private static final Locale[] WELCOME_LOCALES = {Locale.SIMPLIFIED_CHINESE, Locale.TRADITIONAL_CHINESE, Locale.ENGLISH};

    private static final class Slide {
        final int art;
        final int title;
        final int description;

        Slide(int art, int title, int description) {
            this.art = art;
            this.title = title;
            this.description = description;
        }

        String titleText(Context context) {
            return title == R.string.WegramIntroPage1Title
                    ? context.getString(title, UserConfig.MAX_ACCOUNT_COUNT) : context.getString(title);
        }

        String descriptionText(Context context) {
            return description == R.string.WegramIntroPage1Description
                    ? context.getString(description, BackgroundConnectionPolicy.MAX_BACKGROUND_CONNECTIONS)
                    : context.getString(description);
        }
    }

    private static final Slide[] SLIDES = {
        new Slide(R.drawable.wegram_onboarding_01_accounts, R.string.WegramIntroPage1Title, R.string.WegramIntroPage1Description),
        new Slide(R.drawable.wegram_onboarding_02_replies_menus, R.string.WegramIntroPage2Title, R.string.WegramIntroPage2Description),
        new Slide(R.drawable.wegram_onboarding_03_contacts_forwarding_unread, R.string.WegramIntroPage3Title, R.string.WegramIntroPage3Description),
        new Slide(R.drawable.wegram_onboarding_04_huwei, R.string.WegramIntroPage4Title, R.string.WegramIntroPage4Description),
        new Slide(R.drawable.wegram_onboarding_05_chelp, R.string.WegramIntroPage5Title, R.string.WegramIntroPage5Description),
        new Slide(R.drawable.wegram_onboarding_06_themes, R.string.WegramIntroPage6Title, R.string.WegramIntroPage6Description)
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
    private TextView brandName;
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
        fragmentView = root;

        final IntroLayout content = new IntroLayout(context, root);
        root.addView(content, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        content.addView(createBrand(context), flowWidth(ViewGroup.LayoutParams.WRAP_CONTENT, 0));

        pager = new ViewPager(context);
        pager.setLayoutDirection(View.LAYOUT_DIRECTION_LTR);
        content.addView(pager, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0));
        pager.addOnPageChangeListener(new ViewPager.SimpleOnPageChangeListener() {
            @Override
            public void onPageSelected(int position) {
                final int page = toLogicalPage(position);
                final boolean changed = page != selectedPage;
                selectPage(page);
                if (changed) {
                    root.scrollTo(0, 0);
                    content.requestLayout();
                }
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

        languageButton = textView(context, 14, ACTION_COLOR, false);
        languageButton.setGravity(Gravity.CENTER);
        languageButton.setMinHeight(dp(48));
        languageButton.setPadding(dp(12), dp(8), dp(12), dp(8));
        languageButton.setFocusable(true);
        languageButton.setOnClickListener(v -> showLanguagePicker());
        options.addView(languageButton, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, 1));

        themeButton = new ImageView(context);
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
        final boolean dark = Theme.isCurrentThemeDark();
        final int activeColor = dark ? getUnanimatedColor(Theme.key_windowBackgroundWhiteBlueText) : ACTION_COLOR;
        final int inactiveColor = dark ? getUnanimatedColor(Theme.key_windowBackgroundWhiteGrayText) : INACTIVE_DOT_COLOR;
        for (int index = 0; index < SLIDES.length; index++) {
            final View dot = pageIndicator.getChildAt(index);
            final boolean active = index == selectedPage;
            final LinearLayout.LayoutParams params = (LinearLayout.LayoutParams) dot.getLayoutParams();
            final int dotWidth = dp(active ? 23 : 8);
            if (params.width != dotWidth) {
                params.width = dotWidth;
                dot.setLayoutParams(params);
            }
            final int color = active ? activeColor : inactiveColor;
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
            theme = Theme.getTheme(toDark ? "Night" : "wegram_frosted_glacier");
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
        final boolean dark = Theme.isCurrentThemeDark();
        final int surface = getSurfaceColor();
        final boolean surfaceChanged = !(fragmentView.getBackground() instanceof ColorDrawable)
                || ((ColorDrawable) fragmentView.getBackground()).getColor() != surface;
        if (surfaceChanged) {
            fragmentView.setBackgroundColor(surface);
            footer.setBackgroundColor(surface);
        }
        final int controlColor = dark ? getUnanimatedColor(Theme.key_windowBackgroundWhiteBlueText) : ACTION_COLOR;
        final int selectorColor = dark ? Theme.multAlpha(controlColor, 0.16f) : 0x160B75B9;
        if (languageButton.getBackground() == null || languageButton.getCurrentTextColor() != controlColor || surfaceChanged) {
            languageButton.setTextColor(controlColor);
            languageButton.setBackground(Theme.createSimpleSelectorRoundRectDrawable(dp(12), Color.TRANSPARENT, selectorColor));
            themeButton.setColorFilter(controlColor);
            themeButton.setBackground(Theme.createSimpleSelectorRoundRectDrawable(dp(12), Color.TRANSPARENT, selectorColor));
        }
        final int titleColor = dark ? getUnanimatedColor(Theme.key_windowBackgroundWhiteBlackText) : TITLE_COLOR;
        final int secondaryColor = dark ? getUnanimatedColor(Theme.key_windowBackgroundWhiteGrayText) : MUTED_COLOR;
        brandName.setTextColor(titleColor);
        disclosure.setTextColor(secondaryColor);
        for (int index = 0; index < pager.getChildCount(); index++) {
            final View page = pager.getChildAt(index);
            if (page instanceof NestedScrollView) {
                final View child = ((NestedScrollView) page).getChildAt(0);
                if (child instanceof SlideContent) {
                    ((SlideContent) child).updateColors(titleColor, dark ? secondaryColor : BODY_COLOR);
                }
            }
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
        return !Theme.isCurrentThemeDark();
    }

    @Override
    public int getNavigationBarColor() {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.O || Theme.isCurrentThemeDark() ? getSurfaceColor() : TITLE_COLOR;
    }

    private int getSurfaceColor() {
        return Theme.isCurrentThemeDark() ? getUnanimatedColor(Theme.key_windowBackgroundGray) : SURFACE_COLOR;
    }

    private static int getUnanimatedColor(int key) {
        return Theme.getColor(key, null, true);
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

    private View createBrand(Context context) {
        final LinearLayout brand = new LinearLayout(context);
        brand.setGravity(Gravity.CENTER_VERTICAL);
        brand.setPadding(dp(COPY_SIDE_PADDING_DP), dp(10), dp(COPY_SIDE_PADDING_DP), dp(14));
        final ImageView mark = new ImageView(context);
        mark.setImageResource(R.drawable.wegram_intro_logo);
        mark.setScaleType(ImageView.ScaleType.FIT_CENTER);
        mark.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        brand.addView(mark, new LinearLayout.LayoutParams(dp(48), dp(32)));

        brandName = textView(context, 23, TITLE_COLOR, true);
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
        return title;
    }

    private static TextView createSlideDescription(Context context) {
        final TextView description = textView(context, 16, BODY_COLOR, false);
        description.setLineSpacing(dp(2), 1);
        return description;
    }

    private class IntroLayout extends LinearLayout {
        private final IntroRoot root;
        private final TextView titleMeasure;
        private final TextView descriptionMeasure;
        private int squareSize;

        IntroLayout(Context context, IntroRoot root) {
            super(context);
            this.root = root;
            titleMeasure = createSlideTitle(context);
            descriptionMeasure = createSlideDescription(context);
            // TextView needs layout params when setText() invalidates a previous measurement.
            titleMeasure.setLayoutParams(flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 0));
            descriptionMeasure.setLayoutParams(flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, TITLE_DESCRIPTION_GAP_DP));
            setOrientation(VERTICAL);
            setGravity(Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        }

        @Override
        protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
            final int width = MeasureSpec.getSize(widthMeasureSpec);
            final int naturalHeight = MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED);
            final View brand = getChildAt(0);
            final View footer = getChildAt(2);
            brand.measure(MeasureSpec.makeMeasureSpec(width, MeasureSpec.AT_MOST), naturalHeight);
            footer.measure(widthMeasureSpec, naturalHeight);

            final int copyWidth = Math.max(0, Math.min(dp(MAX_CONTENT_WIDTH_DP), width) - 2 * dp(COPY_SIDE_PADDING_DP));
            final int copyWidthSpec = MeasureSpec.makeMeasureSpec(copyWidth, MeasureSpec.EXACTLY);
            int tallestCopy = 0;
            int currentCopy = 0;
            for (int page = 0; page < SLIDES.length; page++) {
                final Slide slide = SLIDES[page];
                titleMeasure.setText(slide.titleText(resourceContext));
                descriptionMeasure.setText(slide.descriptionText(resourceContext));
                titleMeasure.measure(copyWidthSpec, naturalHeight);
                descriptionMeasure.measure(copyWidthSpec, naturalHeight);
                final int copyHeight = titleMeasure.getMeasuredHeight() + descriptionMeasure.getMeasuredHeight()
                        + dp(IMAGE_TITLE_GAP_DP) + dp(TITLE_DESCRIPTION_GAP_DP) + dp(SLIDE_BOTTOM_PADDING_DP);
                tallestCopy = Math.max(tallestCopy, copyHeight);
                if (page == selectedPage) {
                    currentCopy = copyHeight;
                }
            }

            final int budget = root.viewportHeight > 0
                    ? Math.max(dp(MIN_SLIDE_VIEWPORT_DP), root.viewportHeight - brand.getMeasuredHeight() - footer.getMeasuredHeight())
                    : Integer.MAX_VALUE;
            // Scale both axes only once for all pages. Smaller viewports scroll rather than truncating translated text.
            squareSize = Math.min(copyWidth, Math.max(dp(MIN_ARTWORK_SIZE_DP), budget - tallestCopy));
            pager.getLayoutParams().height = Math.min(budget, squareSize + currentCopy);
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
            final Context context = container.getContext();
            final NestedScrollView scroll = new NestedScrollView(context);
            scroll.setFillViewport(true);
            scroll.setVerticalScrollBarEnabled(false);
            scroll.setTag(page);
            scroll.setImportantForAccessibility(page == selectedPage
                    ? View.IMPORTANT_FOR_ACCESSIBILITY_AUTO : View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
            final SlideContent slide = new SlideContent(context, SLIDES[page], (IntroLayout) container.getParent());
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

    private class SlideContent extends IntroColumn {
        private final ImageView artwork;
        private final IntroLayout layout;
        private final TextView title;
        private final TextView description;

        SlideContent(Context context, Slide slide, IntroLayout layout) {
            super(context);
            this.layout = layout;

            artwork = new ImageView(context);
            artwork.setImageResource(slide.art);
            artwork.setScaleType(ImageView.ScaleType.FIT_CENTER);
            artwork.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            addView(artwork, new LinearLayout.LayoutParams(0, 0));

            final LinearLayout textPanel = new LinearLayout(context);
            textPanel.setOrientation(LinearLayout.VERTICAL);
            textPanel.setPadding(dp(COPY_SIDE_PADDING_DP), dp(IMAGE_TITLE_GAP_DP), dp(COPY_SIDE_PADDING_DP), dp(SLIDE_BOTTOM_PADDING_DP));
            addView(textPanel, flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 0));

            title = createSlideTitle(context);
            title.setText(slide.titleText(resourceContext));
            ViewCompat.setAccessibilityHeading(title, true);
            textPanel.addView(title, flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, 0));

            description = createSlideDescription(context);
            description.setText(slide.descriptionText(resourceContext));
            textPanel.addView(description, flowWidth(ViewGroup.LayoutParams.MATCH_PARENT, TITLE_DESCRIPTION_GAP_DP));
            if (Theme.isCurrentThemeDark()) {
                updateColors(getUnanimatedColor(Theme.key_windowBackgroundWhiteBlackText),
                        getUnanimatedColor(Theme.key_windowBackgroundWhiteGrayText));
            }
        }

        private void updateColors(int titleColor, int descriptionColor) {
            title.setTextColor(titleColor);
            description.setTextColor(descriptionColor);
        }

        @Override
        protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
            final ViewGroup.LayoutParams params = artwork.getLayoutParams();
            params.width = params.height = layout.squareSize;
            super.onMeasure(widthMeasureSpec, heightMeasureSpec);
        }
    }
}
