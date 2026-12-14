package org.telegram.ui;

import android.content.ComponentName;
import android.content.Context;
import android.content.pm.PackageManager;

import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.R;
import org.telegram.utils.localization.WegramStrings;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

public class LauncherIconController {
    private static final String RETIRED_CRYSTAL_ALIAS = "org.telegram.messenger.CrystalIcon";
    private static final List<LauncherIcon> SELECTABLE_ICONS = Collections.unmodifiableList(Arrays.asList(
            LauncherIcon.DEFAULT, LauncherIcon.CHINESE_RED, LauncherIcon.WATER, LauncherIcon.LUXURY, LauncherIcon.AQUA,
            LauncherIcon.SPRING_GREEN, LauncherIcon.WARM_ORANGE, LauncherIcon.TURBO));

    public static List<LauncherIcon> getSelectableIcons() {
        return SELECTABLE_ICONS;
    }

    public static void tryFixLauncherIconIfNeeded() {
        tryFixLauncherIconIfNeeded(ApplicationLoader.applicationContext);
    }

    public static void tryFixLauncherIconIfNeeded(Context context) {
        PackageManager packageManager = context.getPackageManager();
        if (getEnabledAlias(context, packageManager) == null) {
            // A previous build may have left every supported alias disabled.
            packageManager.setComponentEnabledSetting(LauncherIcon.DEFAULT.getComponentName(context),
                    PackageManager.COMPONENT_ENABLED_STATE_ENABLED, PackageManager.DONT_KILL_APP);
        }
        disableRetiredCrystalAlias(context, packageManager);
    }

    private static LauncherIcon getEnabledAlias(Context context, PackageManager packageManager) {
        LauncherIcon defaultAlias = null;
        for (LauncherIcon icon : LauncherIcon.values()) {
            int state = packageManager.getComponentEnabledSetting(icon.getComponentName(context));
            if (state == PackageManager.COMPONENT_ENABLED_STATE_ENABLED) {
                return icon;
            }
            if (state == PackageManager.COMPONENT_ENABLED_STATE_DEFAULT && icon == LauncherIcon.DEFAULT) {
                defaultAlias = icon;
            }
        }
        return defaultAlias;
    }

    public static boolean isEnabled(LauncherIcon icon) {
        Context context = ApplicationLoader.applicationContext;
        LauncherIcon alias = getEnabledAlias(context, context.getPackageManager());
        return alias != null && alias.selectableIcon() == icon;
    }

    public static void setIcon(LauncherIcon icon) {
        Context context = ApplicationLoader.applicationContext;
        PackageManager packageManager = context.getPackageManager();
        LauncherIcon selectableIcon = icon.selectableIcon();
        packageManager.setComponentEnabledSetting(selectableIcon.getComponentName(context),
                PackageManager.COMPONENT_ENABLED_STATE_ENABLED, PackageManager.DONT_KILL_APP);
        for (LauncherIcon alias : LauncherIcon.values()) {
            if (alias != selectableIcon) {
                packageManager.setComponentEnabledSetting(alias.getComponentName(context),
                        PackageManager.COMPONENT_ENABLED_STATE_DISABLED, PackageManager.DONT_KILL_APP);
            }
        }
        disableRetiredCrystalAlias(context, packageManager);
    }

    private static void disableRetiredCrystalAlias(Context context, PackageManager packageManager) {
        ComponentName retiredAlias = new ComponentName(context.getPackageName(), RETIRED_CRYSTAL_ALIAS);
        if (packageManager.getComponentEnabledSetting(retiredAlias) == PackageManager.COMPONENT_ENABLED_STATE_ENABLED) {
            // A supported launcher is available before retiring the old one.
            packageManager.setComponentEnabledSetting(retiredAlias,
                    PackageManager.COMPONENT_ENABLED_STATE_DISABLED, PackageManager.DONT_KILL_APP);
        }
    }

    public enum LauncherIcon {
        DEFAULT("DefaultIcon", R.color.wegram_launcher_classic_background, R.drawable.wegram_launcher_classic_foreground,
                R.drawable.wegram_icon_classic_preview, R.string.WgLauncherIconClassic, false),
        VINTAGE("VintageIcon", R.color.wegram_launcher_classic_background, R.drawable.wegram_launcher_classic_foreground,
                R.drawable.wegram_icon_classic_preview, R.string.WgLauncherIconClassic, false),
        AQUA("AquaIcon", R.color.wegram_launcher_classic_background, R.drawable.wegram_launcher_classic_foreground,
                R.drawable.wegram_icon_purple_preview, R.string.WgLauncherIconViolet, false),
        PREMIUM("PremiumIcon", R.color.wegram_launcher_classic_background, R.drawable.wegram_launcher_classic_foreground,
                R.drawable.wegram_icon_gold_preview, R.string.WgLauncherIconLuxury, true),
        TURBO("TurboIcon", R.color.wegram_launcher_classic_background, R.drawable.wegram_launcher_classic_foreground,
                R.drawable.wegram_icon_space_preview, R.string.WgLauncherIconStarrySky, true),
        NOX("NoxIcon", R.color.wegram_launcher_classic_background, R.drawable.wegram_launcher_classic_foreground,
                R.drawable.wegram_icon_space_preview, R.string.WgLauncherIconStarrySky, true),
        WATER("WaterIcon", R.color.wegram_launcher_classic_background, R.drawable.wegram_launcher_classic_foreground,
                R.drawable.wegram_icon_water_preview, R.string.WgLauncherIconWater, false),
        LUXURY("LuxuryIcon", R.color.wegram_launcher_classic_background, R.drawable.wegram_launcher_classic_foreground,
                R.drawable.wegram_icon_gold_preview, R.string.WgLauncherIconLuxury, false),
        SPRING_GREEN("SpringGreenIcon", R.color.wegram_launcher_classic_background, R.drawable.wegram_launcher_classic_foreground,
                R.drawable.wegram_icon_spring_green_preview, R.string.WgLauncherIconSpringGreen, false),
        WARM_ORANGE("WarmOrangeIcon", R.color.wegram_launcher_classic_background, R.drawable.wegram_launcher_classic_foreground,
                R.drawable.wegram_icon_warm_orange_preview, R.string.WgLauncherIconWarmOrange, false),
        CHINESE_RED("ChineseRedIcon", R.color.wegram_launcher_classic_background, R.drawable.wegram_launcher_classic_foreground,
                R.drawable.wegram_icon_chinese_red_preview, R.string.WgLauncherIconChineseRed, false);

        public final String key;
        // Existing Telegram Premium showcase artwork metadata.
        public final int background;
        public final int foreground;
        public final int title;
        public final boolean premium;
        public final int preview;

        private ComponentName componentName;

        public ComponentName getComponentName(Context ctx) {
            if (componentName == null) {
                componentName = new ComponentName(ctx.getPackageName(), "org.telegram.messenger." + key);
            }
            return componentName;
        }

        private LauncherIcon selectableIcon() {
            if (this == VINTAGE) {
                return DEFAULT;
            }
            if (this == PREMIUM) {
                return LUXURY;
            }
            if (this == NOX) {
                return TURBO;
            }
            return this;
        }

        public String getDisplayName(Context context) {
            return WegramStrings.getString(context, title);
        }

        LauncherIcon(String key, int background, int foreground, int preview, int title, boolean premium) {
            this.key = key;
            this.background = background;
            this.foreground = foreground;
            this.preview = preview;
            this.title = title;
            this.premium = premium;
        }
    }
}
