package org.telegram.ui;

import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.text.TextUtils;
import android.view.View;

import androidx.core.content.pm.PackageInfoCompat;

import org.telegram.messenger.FileLog;
import org.telegram.messenger.R;
import org.telegram.messenger.WegramLinks;
import org.telegram.messenger.browser.Browser;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Components.IconBackgroundColors;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;

import java.util.ArrayList;
import java.util.Locale;

final class WegramAboutActivity extends UniversalFragment {
    private static final int WEBSITE = 1;
    private static final int OPEN_SOURCE = 2;

    private PackageInfo installedPackage;
    private final boolean crystalHeader;

    WegramAboutActivity(int account) {
        setCurrentAccount(account);
        crystalHeader = Theme.isWegramCrystalGlass(getResourceProvider());
    }

    @Override
    protected boolean useSimpleActionBar() {
        return crystalHeader;
    }

    @Override
    protected RecyclerListView getListViewForSimpleGlass() {
        return crystalHeader ? listView : null;
    }

    @Override
    public View createView(Context context) {
        try {
            installedPackage = context.getPackageManager().getPackageInfo(context.getPackageName(), 0);
        } catch (PackageManager.NameNotFoundException e) {
            FileLog.e(e);
        }
        View view = super.createView(context);
        listView.setSections(true);
        WegramSettingsRows.useCrystalPageBackground(view, listView, getResourceProvider());
        listView.setSectionOutlineColorKey(Theme.key_divider);
        return view;
    }

    @Override
    protected CharSequence getTitle() {
        return text(R.string.WgAboutWegram);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        items.add(WegramSettingsRows.header("Wegram"));
        items.add(WegramSettingsRows.hint(installedVersionText()));
        items.add(WegramSettingsRows.header(text(R.string.WgAboutDeveloper)));
        items.add(WegramSettingsRows.hint(WegramLinks.DEVELOPER));
        items.add(infoLink(WEBSITE, IconBackgroundColors.BLUE, R.drawable.msg_openin,
                text(R.string.WgSupportWebsite), WegramLinks.SITE));
        items.add(UItem.asSpace(8));
        items.add(WegramSettingsRows.header(text(R.string.WgAboutLicense)));
        items.add(WegramSettingsRows.hint(text(R.string.WgAboutGplNotice)));
        items.add(infoLink(OPEN_SOURCE, IconBackgroundColors.GREEN, R.drawable.msg_link,
                text(R.string.WgOpenSource), null));
        items.add(UItem.asSpace(8));
        items.add(WegramSettingsRows.hint(text(R.string.WgAboutTelegramDisclaimer)));
    }

    private String installedVersionText() {
        if (installedPackage == null || TextUtils.isEmpty(installedPackage.versionName)) {
            return text(R.string.WgAboutVersionUnavailable);
        }
        return String.format(Locale.ROOT, text(R.string.WgAboutVersion),
                installedPackage.versionName, Long.toString(PackageInfoCompat.getLongVersionCode(installedPackage)));
    }

    private String text(int resource) {
        return WegramUi.text(getContext(), resource);
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (getParentActivity() != null && isBoundLink(item, view)) {
            if (item.id == WEBSITE) {
                Browser.openInExternalBrowser(getParentActivity(), WegramLinks.SITE, false);
            } else if (item.id == OPEN_SOURCE) {
                Browser.openInExternalBrowser(getParentActivity(), WegramLinks.SOURCE, false);
            }
        }
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }

    static UItem infoLink(int id, IconBackgroundColors iconColor, int icon, CharSequence title, CharSequence detail) {
        return SettingsActivity.SettingCell.Factory.of(id, iconColor.top, iconColor.bottom, icon, title, detail);
    }

    static boolean isBoundLink(UItem item, View view) {
        return item.instanceOf(SettingsActivity.SettingCell.Factory.class)
                && view instanceof SettingsActivity.SettingCell
                && TextUtils.equals(item.text, ((SettingsActivity.SettingCell) view).getTitle());
    }
}
