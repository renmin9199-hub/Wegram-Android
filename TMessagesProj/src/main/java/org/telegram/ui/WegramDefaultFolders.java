package org.telegram.ui;

import android.content.Context;
import android.content.SharedPreferences;
import android.text.InputFilter;
import android.view.inputmethod.EditorInfo;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.DialogObject;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.WegramLocal;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.Components.EditTextBoldCursor;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;

final class WegramDefaultFolders {
    static final int GROUPS_TAB_ID = Integer.MAX_VALUE - 1;
    static final int CHANNELS_TAB_ID = Integer.MAX_VALUE - 2;
    private static final int MAX_NAME_LENGTH = 12;

    private WegramDefaultFolders() {}

    static boolean isLocalId(int tabId) {
        return tabId == GROUPS_TAB_ID || tabId == CHANNELS_TAB_ID;
    }

    static boolean isGroups(int tabId) {
        return tabId == GROUPS_TAB_ID;
    }

    static boolean isVisible(int account, int tabId, boolean existingNativeCategory) {
        Session session = isLocalId(tabId) ? sessionFor(account) : null;
        return session != null && !existingNativeCategory && !preferences(session).contains(key(tabId, "removed"));
    }

    static String getTitle(Context context, int account, int tabId) {
        if (!isLocalId(tabId)) {
            return "";
        }
        Session session = sessionFor(account);
        if (session != null) {
            String custom = preferences(session).getString(key(tabId, "name"), "");
            if (!custom.isEmpty()) {
                return custom;
            }
        }
        return WegramUi.text(context, isGroups(tabId) ? R.string.WgDefaultGroupsFolder : R.string.WgDefaultChannelsFolder);
    }

    /** Returns a zero-based insertion index measured in visible tabs. */
    static int getPosition(int account, int tabId, int visibleCount) {
        int end = Math.max(0, visibleCount);
        Session session = isLocalId(tabId) ? sessionFor(account) : null;
        if (session != null) {
            try {
                String stored = preferences(session).getString(key(tabId, "position"), null);
                if (stored != null) {
                    return Math.max(0, Math.min(end, Integer.parseInt(stored)));
                }
            } catch (NumberFormatException ignored) {
                // A malformed visual index is treated like an unplaced folder.
            }
        }
        return end;
    }

    static boolean setPosition(int account, int tabId, int position) {
        Session session = isLocalId(tabId) && position >= 0 ? sessionFor(account) : null;
        return session != null && save(session, key(tabId, "position"), Integer.toString(position));
    }

    static boolean setVisible(int account, int tabId, boolean visible) {
        Session session = isLocalId(tabId) ? sessionFor(account) : null;
        if (session == null || !isCurrent(session)) return false;
        String removed = key(tabId, "removed");
        if (!visible) return save(session, removed, "1");
        preferences(session).edit().remove(removed).apply();
        return true;
    }

    // The selector and All Chats share the native Dialog objects. Keep pins in a separate projection.
    static final class Pins {
        private final Session session;
        private final String storageKey;
        private final LinkedHashSet<Long> ids = new LinkedHashSet<>();

        Pins(int account, int tabId) {
            session = isLocalId(tabId) ? sessionFor(account) : null;
            storageKey = key(tabId, "pins");
            if (session == null) return;
            String raw = preferences(session).getString(storageKey, "");
            if (raw.isEmpty()) return;
            for (String value : raw.split(",")) {
                try {
                    long id = Long.parseLong(value);
                    if (DialogObject.isChatDialog(id)) ids.add(id);
                } catch (NumberFormatException ignored) {
                    // Ignore an invalid entry without losing the rest of the local order.
                }
            }
        }

        boolean contains(long id) {
            return ids.contains(id) && session != null && isCurrent(session);
        }

        boolean setPinned(List<Long> selected, boolean pinned) {
            if (session == null || !isCurrent(session)) return false;
            LinkedHashSet<Long> updated = new LinkedHashSet<>();
            if (pinned) {
                for (long id : selected) {
                    if (DialogObject.isChatDialog(id)) updated.add(id);
                }
            }
            updated.addAll(ids);
            if (!pinned) updated.removeAll(selected);
            StringBuilder serialized = new StringBuilder();
            for (long id : updated) {
                if (serialized.length() > 0) serialized.append(',');
                serialized.append(id);
            }
            if (!save(session, storageKey, serialized.toString())) return false;
            ids.clear();
            ids.addAll(updated);
            return true;
        }

        ArrayList<TLRPC.Dialog> project(ArrayList<TLRPC.Dialog> rows) {
            if (ids.isEmpty() || session == null || !isCurrent(session)) return rows;
            HashMap<Long, TLRPC.Dialog> pins = new HashMap<>();
            for (TLRPC.Dialog row : rows) {
                if (ids.contains(row.id)) pins.put(row.id, row);
            }
            if (pins.isEmpty()) return rows;
            ArrayList<TLRPC.Dialog> result = new ArrayList<>(rows.size());
            for (long id : ids) {
                TLRPC.Dialog row = pins.get(id);
                if (row != null) result.add(row);
            }
            for (TLRPC.Dialog row : rows) {
                if (!pins.containsKey(row.id)) result.add(row);
            }
            return result;
        }
    }

    static void showRename(BaseFragment fragment, int tabId, Runnable onSave) {
        Session session = isLocalId(tabId) ? sessionFor(fragment.getCurrentAccount()) : null;
        Context context = fragment.getParentActivity();
        if (session == null || context == null) {
            return;
        }

        String initial = getTitle(context, session.account, tabId);
        LinearLayout box = new LinearLayout(context);
        box.setPadding(AndroidUtilities.dp(24), 0, AndroidUtilities.dp(24), 0);
        Theme.ResourcesProvider resources = fragment.getResourceProvider();
        EditTextBoldCursor field = new EditTextBoldCursor(context);
        field.setSingleLine(true);
        field.setTextSize(18);
        field.setBackground(Theme.createEditTextDrawable(context,
                Theme.getColor(Theme.key_dialogInputField, resources),
                Theme.getColor(Theme.key_dialogInputFieldActivated, resources)));
        ThemeBind.textColor(field, Theme.key_dialogTextBlack, resources);
        ThemeBind.hintTextColor(field, Theme.key_dialogTextHint, resources);
        ThemeBind.cursorColor(field, Theme.key_dialogTextBlack, resources);
        field.setHint(LocaleController.getString(R.string.FilterNameHint));
        field.setImeOptions(EditorInfo.IME_ACTION_DONE);
        field.setFilters(new InputFilter[]{new InputFilter.LengthFilter(MAX_NAME_LENGTH)});
        field.setText(initial);
        field.setSelection(field.length());
        box.addView(field, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        AlertDialog dialog = new AlertDialog.Builder(context, fragment.getResourceProvider())
                .setTitle(LocaleController.getString(R.string.Rename))
                .setView(box)
                .setNegativeButton(LocaleController.getString(R.string.Cancel), null)
                .setPositiveButton(LocaleController.getString(R.string.Save), null)
                .create();
        if (fragment.showDialog(dialog) == null) {
            return;
        }
        Runnable submit = () -> {
            if (!isCurrent(session)) {
                dialog.dismiss();
                return;
            }
            String name = field.getText().toString().replace('\r', ' ').replace('\n', ' ').trim();
            if (name.isEmpty()) {
                field.setError(LocaleController.getString(R.string.FilterNameHint));
                return;
            }
            if (name.equals(initial)) {
                dialog.dismiss();
                return;
            }
            if (!save(session, key(tabId, "name"), name)) {
                field.setError(WegramUi.text(context, R.string.WgDefaultFolderSaveFailed));
                return;
            }
            dialog.dismiss();
            onSave.run();
        };
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> submit.run());
        field.setOnEditorActionListener((v, action, event) -> {
            if (action != EditorInfo.IME_ACTION_DONE) {
                return false;
            }
            submit.run();
            return true;
        });
        field.requestFocus();
        AndroidUtilities.runOnUIThread(() -> {
            if (field.isAttachedToWindow() && dialog.isShowing()) {
                AndroidUtilities.showKeyboard(field);
            }
        }, 100);
    }

    static void showRemove(BaseFragment fragment, int tabId, Runnable onRemove) {
        Session session = isLocalId(tabId) ? sessionFor(fragment.getCurrentAccount()) : null;
        Context context = fragment.getParentActivity();
        if (session == null || context == null) {
            return;
        }
        AlertDialog alert = new AlertDialog.Builder(context, fragment.getResourceProvider())
                .setTitle(LocaleController.getString(R.string.FilterDelete))
                .setMessage(LocaleController.getString(R.string.FilterDeleteAlert))
                .setNegativeButton(LocaleController.getString(R.string.Cancel), null)
                .setPositiveButton(LocaleController.getString(R.string.Delete), (dialog, which) -> {
                    if (isCurrent(session)) {
                        if (save(session, key(tabId, "removed"), "1")) {
                            onRemove.run();
                        } else {
                            BulletinFactory.of(fragment).createErrorBulletin(
                                    WegramUi.text(context, R.string.WgDefaultFolderSaveFailed)).show();
                        }
                    }
                })
                .create();
        if (fragment.showDialog(alert) != null) {
            alert.makeRed(AlertDialog.BUTTON_POSITIVE);
        }
    }

    static boolean matchesNativeCategory(MessagesController controller, MessagesController.DialogFilter filter, int tabId) {
        if (filter == null || !isLocalId(tabId)) {
            return false;
        }
        int category = isGroups(tabId) ? MessagesController.DIALOG_FILTER_FLAG_GROUPS : MessagesController.DIALOG_FILTER_FLAG_CHANNELS;
        int types = filter.flags & MessagesController.DIALOG_FILTER_FLAG_ALL_CHATS;
        int exclusions = MessagesController.DIALOG_FILTER_FLAG_EXCLUDE_MUTED
                | MessagesController.DIALOG_FILTER_FLAG_EXCLUDE_READ
                | MessagesController.DIALOG_FILTER_FLAG_EXCLUDE_ARCHIVED;
        if (types != category || (filter.flags & exclusions) != 0 || !filter.neverShow.isEmpty()) {
            return false;
        }
        for (long dialogId : filter.alwaysShow) {
            if (!DialogObject.isChatDialog(dialogId) || !matchesChat(controller.getChat(-dialogId), tabId)) {
                return false;
            }
        }
        return true;
    }

    static boolean containsGroups(MessagesController controller, MessagesController.DialogFilter filter) {
        if (filter == null) {
            return false;
        }
        if ((filter.flags & MessagesController.DIALOG_FILTER_FLAG_GROUPS) != 0) {
            return true;
        }
        for (long dialogId : filter.alwaysShow) {
            if (!filter.neverShow.contains(dialogId) && DialogObject.isChatDialog(dialogId)
                    && matchesChat(controller.getChat(-dialogId), GROUPS_TAB_ID)) {
                return true;
            }
        }
        return false;
    }

    static boolean matchesChat(TLRPC.Chat chat, int tabId) {
        int category = MessagesController.localChatCategory(chat);
        return isGroups(tabId) ? category == MessagesController.DIALOG_FILTER_FLAG_GROUPS
                : tabId == CHANNELS_TAB_ID && category == MessagesController.DIALOG_FILTER_FLAG_CHANNELS;
    }

    private static Session sessionFor(int account) {
        if (account != UserConfig.selectedAccount || !UserConfig.isAccountActivated(account)) {
            return null;
        }
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        long generation = config.getLocalDataSession(owner);
        return owner > 0 && generation != 0 ? new Session(account, owner, generation) : null;
    }

    private static boolean isCurrent(Session session) {
        return session.account == UserConfig.selectedAccount
                && UserConfig.getInstance(session.account).getLocalDataSession(session.owner) == session.generation;
    }

    private static SharedPreferences preferences(Session session) {
        // This owner-scoped section already participates in permanent account deletion.
        return WegramLocal.settings("chat_behavior", session.owner);
    }

    private static String key(int id, String setting) {
        return (isGroups(id) ? "local_default_groups_" : "local_default_channels_") + setting;
    }

    private static boolean save(Session session, String key, String value) {
        if (!isCurrent(session)) {
            return false;
        }
        SharedPreferences preferences = preferences(session);
        if (!value.equals(preferences.getString(key, null))) {
            preferences.edit().putString(key, value).apply();
        }
        return true;
    }

    private record Session(int account, long owner, long generation) {}
}
