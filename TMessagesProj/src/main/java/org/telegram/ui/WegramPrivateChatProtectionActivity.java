/* SPDX-License-Identifier: GPL-2.0-or-later */

package org.telegram.ui;

import android.content.Context;
import android.os.Bundle;
import android.text.InputFilter;
import android.text.InputType;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.TextView;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.DialogObject;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.UserObject;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.WegramPrivateChatProtectionStore;
import org.telegram.messenger.WegramPrivateChatProtectionStore.Action;
import org.telegram.messenger.WegramPrivateChatProtectionStore.HistoryEntry;
import org.telegram.messenger.WegramPrivateChatProtectionStore.Settings;
import org.telegram.messenger.WegramPrivateChatProtectionStore.Snapshot;
import org.telegram.messenger.WegramPrivateChatProtectionStore.Target;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.Components.EditTextBoldCursor;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;
import org.telegram.utils.localization.WegramStrings;

import java.text.DateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.function.IntConsumer;

import static org.telegram.messenger.AndroidUtilities.dp;
import static org.telegram.messenger.LocaleController.getString;

final class WegramPrivateChatProtectionActivity extends UniversalFragment implements NotificationCenter.NotificationCenterDelegate {
    private static final int ENABLE = 1, NAME_RULES = 2, MESSAGE_RULES = 3, MASS_SPAM = 4, ACTION = 5;
    private static final int ALLOWLIST = 6, HISTORY = 7, RETRY = 9;
    private static final int CLEAR = 13;
    private static final int PICK_CHATS = 14, PICK_CONTACTS = 15, ADD_USERNAME = 16;
    private static final int ITEM_START = 1000;
    private static final int USERNAME_TIMEOUT_MS = 15000;
    private static final int HISTORY_REFRESH_WINDOW_MS = 400;

    private enum Page { SETTINGS, ALLOWLIST, HISTORY }
    private record HistoryIdentity(long userId, int messageId) {}

    private final Page page;
    private final Map<Object, Integer> dynamicRowIds = new HashMap<>();
    private final Set<Object> visibleRows = new HashSet<>();
    private long owner;
    private long session;
    private Snapshot snapshot;
    private boolean loading;
    private boolean writing;
    private boolean loadFailed;
    private boolean historyRefreshPending;
    private boolean historyRefreshScheduled;
    private boolean openingPage;
    private int nextItemId = ITEM_START;
    private int usernameRequest;
    private int usernameGeneration;
    private final Runnable historyRefresh = () -> {
        historyRefreshScheduled = false;
        if (historyRefreshPending) load();
    };
    private final Runnable usernameTimeout = () -> {
        cancelUsernameLookup();
        updateRows();
        error(R.string.WgProtectionUsernameFailed);
    };

    WegramPrivateChatProtectionActivity(int account) {
        this(account, Page.SETTINGS);
    }

    private WegramPrivateChatProtectionActivity(int account, Page page) {
        setCurrentAccount(account);
        this.page = page;
    }

    @Override
    public boolean onFragmentCreate() {
        UserConfig config = getUserConfig();
        owner = config.getClientUserId();
        session = config.getLocalDataSession(owner);
        if (!isCurrentSession() || !super.onFragmentCreate()) return false;
        if (page == Page.HISTORY) {
            getNotificationCenter().addObserver(this, NotificationCenter.wegramPrivateChatProtectionHistoryChanged);
        }
        return true;
    }

    @Override
    protected boolean useSimpleActionBar() {
        return true;
    }

    @Override
    public boolean isSupportEdgeToEdge() {
        return true;
    }

    @Override
    protected RecyclerListView getListViewForSimpleGlass() {
        return listView;
    }

    @Override
    public View createView(Context context) {
        setHasOwnBackground(true);
        View view = super.createView(context);
        listView.adapter.setApplyBackground(false);
        listView.setSections();
        listView.setSectionsDrawBackground(true);
        return view;
    }

    @Override
    public void onResume() {
        super.onResume();
        openingPage = false;
        if (page == Page.HISTORY) historyRefreshPending = true;
        load();
    }

    @Override
    public void onPause() {
        cancelHistoryRefresh();
        cancelUsernameLookup();
        super.onPause();
    }

    @Override
    public void onFragmentDestroy() {
        cancelHistoryRefresh();
        cancelUsernameLookup();
        if (page == Page.HISTORY) {
            getNotificationCenter().removeObserver(this, NotificationCenter.wegramPrivateChatProtectionHistoryChanged);
        }
        super.onFragmentDestroy();
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id != NotificationCenter.wegramPrivateChatProtectionHistoryChanged || account != currentAccount
                || !isCurrentSession() || isPaused()) return;
        historyRefreshPending = true;
        scheduleHistoryRefresh();
    }

    @Override
    protected CharSequence getTitle() {
        return text(switch (page) {
            case ALLOWLIST -> R.string.WgProtectionAllowlist;
            case HISTORY -> R.string.WgProtectionHistory;
            default -> R.string.WgProtectionTitle;
        });
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        visibleRows.clear();
        Context localized = WegramStrings.contextForLanguage(getContext());
        if (snapshot == null) {
            items.add(UItem.asShadow(loadFailed
                    ? localized.getString(R.string.WgProtectionLoadFailed) : getString(R.string.Loading)));
            if (loadFailed) {
                items.add(button(RETRY, getString(R.string.Retry),
                        isCurrentSession() && !loading && !writing && usernameRequest == 0));
                items.add(UItem.asShadow(null));
            }
        } else {
            boolean editable = canEdit();
            switch (page) {
                case SETTINGS -> fillSettings(items, snapshot.settings, localized, editable);
                case ALLOWLIST -> fillAllowlist(items, snapshot.settings.allowlist, localized, editable);
                case HISTORY -> fillHistory(items, snapshot, localized, editable);
            }
        }
        dynamicRowIds.keySet().retainAll(visibleRows);
    }

    private int rowId(Object identity) {
        visibleRows.add(identity);
        return dynamicRowIds.computeIfAbsent(identity, ignored -> nextItemId++);
    }

    private void fillSettings(ArrayList<UItem> items, Settings settings, Context localized, boolean editable) {
        items.add(WegramSettingsRows.toggle(ENABLE, localized.getString(R.string.WgProtectionEnable), settings.enabled)
                .setEnabled(editable));
        items.add(UItem.asShadow(localized.getString(R.string.WgProtectionDescription)));
        items.add(action(NAME_RULES, localized.getString(R.string.WgProtectionNameRules),
                localized.getString(R.string.WgProtectionRuleCount, rules(settings.nameRules).size()), editable));
        items.add(action(MESSAGE_RULES, localized.getString(R.string.WgProtectionMessageRules),
                localized.getString(R.string.WgProtectionRuleCount, rules(settings.messageRules).size()), editable));
        items.add(WegramSettingsRows.toggle(MASS_SPAM, localized.getString(R.string.WgProtectionMassSpam),
                settings.massSpamDetectionEnabled).setEnabled(editable && settings.enabled));
        items.add(action(ACTION, localized.getString(R.string.WgProtectionAction),
                localized.getString(actionLabel(settings.action)), editable));
        String explanation = localized.getString(R.string.WgProtectionMassSpamDescription);
        if (settings.enabled && settings.massSpamDetectionEnabled && settings.action != Action.DELETE_MESSAGES
                && !settings.massSpamDangerConsent) {
            explanation += "\n" + localized.getString(R.string.WgProtectionMassFallback);
        }
        items.add(UItem.asShadow(explanation));
        items.add(action(ALLOWLIST, localized.getString(R.string.WgProtectionAllowlist), null, editable));
        items.add(action(HISTORY, localized.getString(R.string.WgProtectionHistory), null, editable));
        items.add(UItem.asShadow(null));
    }

    private void fillAllowlist(ArrayList<UItem> items, Set<Long> entries, Context localized, boolean editable) {
        items.add(button(PICK_CHATS, localized.getString(R.string.WgProtectionPickChats), editable));
        items.add(button(PICK_CONTACTS, localized.getString(R.string.WgProtectionPickContacts), editable));
        items.add(button(ADD_USERNAME, localized.getString(R.string.WgProtectionAddUsername), editable));
        items.add(UItem.asShadow(localized.getString(R.string.WgProtectionAllowlistHint)));
        MessagesController messages = getMessagesController();
        for (long id : entries) {
            TLRPC.User user = messages.getUser(id);
            String label = user == null ? localized.getString(R.string.WgProtectionUserId, id)
                    : userLabel(localized, id, UserObject.getUserName(user), UserObject.getPublicUsername(user));
            UItem row = action(rowId(id), label, null, editable);
            row.object = id;
            items.add(row);
        }
        if (!entries.isEmpty()) {
            items.add(UItem.asShadow(null));
        }
    }

    private void fillHistory(ArrayList<UItem> items, Snapshot snapshot, Context localized, boolean editable) {
        long todaySuccessCount = snapshot.todaySuccessCount();
        items.add(WegramSettingsRows.header(localized.getString(R.string.WgProtectionHistoryToday, todaySuccessCount)));
        items.add(UItem.asButton(CLEAR, localized.getString(R.string.WgProtectionHistoryClear)).red().setEnabled(editable
                && (todaySuccessCount != 0 || !snapshot.history.isEmpty())));
        items.add(button(RETRY, getString(R.string.Refresh), editable));
        items.add(UItem.asShadow(localized.getString(R.string.WgProtectionHistoryHint)));
        if (snapshot.history.isEmpty()) {
            items.add(UItem.asShadow(localized.getString(R.string.WgProtectionHistoryEmpty)));
            return;
        }
        Locale locale = localized.getResources().getConfiguration().locale;
        DateFormat dateFormat = DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT, locale);
        Date date = new Date(0L);
        String nameMatch = localized.getString(R.string.WgProtectionHistoryNameMatch);
        String messageMatch = localized.getString(R.string.WgProtectionHistoryMessageMatch);
        String pending = localized.getString(R.string.WgProtectionPending);
        String failed = localized.getString(R.string.WgProtectionFailed);
        String success = localized.getString(R.string.WgProtectionSuccess);
        String partial = localized.getString(R.string.WgProtectionPartial);
        Map<Action, String> actionLabels = new EnumMap<>(Action.class);
        for (Action action : Action.values()) {
            actionLabels.put(action, localized.getString(actionLabel(action)));
        }
        for (HistoryEntry row : snapshot.history) {
            String rule;
            String target;
            if (row.match.isMassSpam()) {
                rule = localized.getString(R.string.WgProtectionMassSpam);
                target = localized.getString(switch (row.match.massSpamReason) {
                    case TEXT -> R.string.WgProtectionHistoryMassText;
                    case TARGET -> R.string.WgProtectionHistoryMassTarget;
                    case JOINT_TEXT -> R.string.WgProtectionHistoryJointText;
                    case JOINT_TARGET -> R.string.WgProtectionHistoryJointTarget;
                });
            } else {
                rule = TextUtils.isEmpty(row.match.rule)
                        ? localized.getString(R.string.WgProtectionHistoryRuleLine, row.match.line)
                        : localized.getString(R.string.WgProtectionHistoryRule, row.match.rule);
                target = row.match.target == Target.NAME ? nameMatch : messageMatch;
            }
            String status = switch (row.status) {
                case PENDING -> pending;
                case FAILED -> failed;
                case SUCCESS -> success;
                case PARTIAL -> partial;
            };
            date.setTime(row.date * 1000L);
            String detail = localized.getString(R.string.WgProtectionHistoryDetails, dateFormat.format(date),
                    status, rule, target + " · " + actionLabels.get(row.action));
            String identity = TextUtils.isEmpty(row.username)
                    ? localized.getString(R.string.WgProtectionUserId, row.userId) : "@" + row.username;
            String title = TextUtils.isEmpty(row.displayName) ? identity : row.displayName + " · " + identity;
            UItem item = WegramSettingsRows.action(rowId(new HistoryIdentity(row.userId, row.messageId)), title, detail);
            item.object = row.userId;
            items.add(item);
        }
        items.add(UItem.asShadow(null));
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (!isCurrentSession() || isPaused() || openingPage) return;
        if (item.id == RETRY && !writing) {
            load();
            return;
        }
        if (!canEdit() || (usesBoundRow(item) && !Integer.valueOf(item.id).equals(view.getTag()))) return;
        switch (page) {
            case SETTINGS -> clickSettings(item.id);
            case ALLOWLIST -> clickAllowlist(item);
            case HISTORY -> {
                if (item.id == CLEAR) confirm(R.string.WgProtectionHistoryClear, R.string.WgProtectionHistoryClearConfirm,
                        R.string.Clear, () -> clearHistory());
            }
        }
    }

    private boolean usesBoundRow(UItem item) {
        return page == Page.SETTINGS || item.id >= ITEM_START;
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        if (page != Page.HISTORY || !isCurrentSession() || isPaused() || snapshot == null || item.id < ITEM_START
                || !Integer.valueOf(item.id).equals(view.getTag()) || !(item.object instanceof Long userId)
                || userId <= 0 || userId == owner) return false;
        String copy = text(R.string.WgProtectionHistoryCopyUid);
        CharSequence[] choices = canEdit() && !snapshot.settings.allowlist.contains(userId)
                ? new CharSequence[]{copy, text(R.string.WgProtectionHistoryAllowUser)}
                : new CharSequence[]{copy};
        choose(item.text, choices, which -> {
            if (!isCurrentSession() || isPaused()) return;
            if (which == 0) {
                if (AndroidUtilities.addToClipboard(Long.toString(userId))) {
                    BulletinFactory.of(this).createCopyBulletin(text(R.string.WgProfileUserIdCopied)).show();
                }
            } else if (canEdit()) {
                updateAllowlist(snapshot, List.of(userId), true);
            }
        });
        return true;
    }

    private void clickSettings(int id) {
        Snapshot origin = snapshot;
        Settings settings = origin.settings;
        switch (id) {
            case ENABLE -> changeAction(origin, !settings.enabled, settings.action, settings.massSpamDetectionEnabled);
            case MASS_SPAM -> {
                if (settings.enabled) changeAction(origin, true, settings.action, !settings.massSpamDetectionEnabled);
            }
            case NAME_RULES -> openKeywords(true);
            case MESSAGE_RULES -> openKeywords(false);
            case ACTION -> {
                Action[] actions = { Action.DELETE_MESSAGES, Action.DELETE_CHAT, Action.BLOCK_AND_DELETE_CHAT };
                CharSequence[] labels = { text(actionLabel(actions[0])), text(actionLabel(actions[1])), text(actionLabel(actions[2])) };
                choose(R.string.WgProtectionAction, labels, which ->
                        changeAction(origin, settings.enabled, actions[which], settings.massSpamDetectionEnabled));
            }
            case ALLOWLIST -> open(Page.ALLOWLIST);
            case HISTORY -> open(Page.HISTORY);
        }
    }

    private void changeAction(Snapshot origin, boolean enabled, Action action, boolean detect) {
        Settings previous = origin.settings;
        boolean dangerous = action != Action.DELETE_MESSAGES;
        boolean consent = dangerous && previous.action == action && previous.dangerConsent;
        if (enabled && dangerous && !consent) {
            int warning = action == Action.DELETE_CHAT ? R.string.WgProtectionConfirmDeleteChat : R.string.WgProtectionConfirmBlockDelete;
            confirm(actionLabel(action), warning, R.string.Continue,
                    () -> confirmMassAction(origin, true, action, true, detect));
        } else {
            confirmMassAction(origin, enabled, action, consent, detect);
        }
    }

    private void confirmMassAction(Snapshot origin, boolean enabled, Action action, boolean consent, boolean detect) {
        Settings previous = origin.settings;
        boolean approved = previous.action == action && previous.massSpamDangerConsent;
        if (!enabled || !detect || action == Action.DELETE_MESSAGES || approved) {
            saveAction(origin, enabled, action, consent, detect, approved);
            return;
        }

        // A manual filter's consent never authorizes retrospective deletion in multiple chats.
        int warning = action == Action.DELETE_CHAT ? R.string.WgProtectionMassConfirmDelete : R.string.WgProtectionMassConfirmBlock;
        AlertDialog dialog = new AlertDialog.Builder(getContext(), getResourceProvider())
                .setTitle(text(R.string.WgProtectionMassSpam)).setMessage(text(warning))
                .setNegativeButton(text(R.string.WgProtectionMassOnlyMessages), (dismissed, which) -> {
                    if (canEdit() && !isPaused()) saveAction(origin, enabled, action, consent, detect, false);
                })
                .setPositiveButton(getString(R.string.Continue), (dismissed, which) -> {
                    if (canEdit() && !isPaused()) saveAction(origin, enabled, action, consent, detect, true);
                }).create();
        if (showDialog(dialog) != null) {
            dialog.makeRed(AlertDialog.BUTTON_POSITIVE);
        }
    }

    private void saveAction(Snapshot origin, boolean enabled, Action action, boolean consent, boolean detect, boolean approved) {
        Settings previous = origin.settings;
        save(origin, new Settings(enabled, action, consent,
                previous.nameRules, previous.messageRules, previous.allowlist, detect, approved));
    }

    private void openKeywords(boolean names) {
        int title = names ? R.string.WgProtectionNameRules : R.string.WgProtectionMessageRules;
        presentPage(new WegramKeywordSettingsActivity(currentAccount, title, true,
                WegramPrivateChatProtectionStore.MAX_RULES, WegramPrivateChatProtectionStore.MAX_RULE_LENGTH,
                new KeywordBackend(names)));
    }

    private record KeywordBackend(boolean names) implements WegramKeywordSettingsActivity.Backend {
        private WegramKeywordSettingsActivity.State state(Snapshot snapshot, long owner, long session) {
            if (snapshot == null || snapshot.owner != owner || snapshot.session != session) return null;
            return new WegramKeywordSettingsActivity.State(
                    rules(names ? snapshot.settings.nameRules : snapshot.settings.messageRules), snapshot.revision);
        }

        @Override
        public void load(int account, long owner, long session,
                         Utilities.Callback<WegramKeywordSettingsActivity.State> completion) {
            WegramPrivateChatProtectionStore.read(account, snapshot -> completion.run(state(snapshot, owner, session)));
        }

        @Override
        public void save(int account, long owner, long session, WegramKeywordSettingsActivity.State expected,
                         List<String> words, Utilities.Callback<WegramKeywordSettingsActivity.SaveResult> completion) {
            String source = TextUtils.join("\n", words);
            WegramPrivateChatProtectionStore.saveKeywordRules(account, owner, session, expected.revision(),
                    names ? Target.NAME : Target.MESSAGE, source, result -> {
                WegramKeywordSettingsActivity.SaveStatus status = result.error == null
                        ? WegramKeywordSettingsActivity.SaveStatus.SAVED : switch (result.error) {
                            case STALE -> WegramKeywordSettingsActivity.SaveStatus.STALE;
                            case STORAGE_UNKNOWN -> WegramKeywordSettingsActivity.SaveStatus.UNKNOWN;
                            case INVALID_PATTERN -> WegramKeywordSettingsActivity.SaveStatus.INVALID_REGEX;
                            case INVALID_LITERAL -> WegramKeywordSettingsActivity.SaveStatus.INVALID_LITERAL;
                            case TOO_MANY_RULES -> WegramKeywordSettingsActivity.SaveStatus.LIMIT;
                            case TOO_LONG -> WegramKeywordSettingsActivity.SaveStatus.TOO_LONG;
                            default -> WegramKeywordSettingsActivity.SaveStatus.FAILED;
                        };
                completion.run(new WegramKeywordSettingsActivity.SaveResult(status, state(result.snapshot, owner, session),
                        result.nameRule == names ? result.line : 0));
            });
        }
    }

    private void clickAllowlist(UItem item) {
        Snapshot origin = snapshot;
        switch (item.id) {
            case PICK_CHATS -> chooseChats(origin);
            case PICK_CONTACTS -> chooseContacts(origin);
            case ADD_USERNAME -> input(text(R.string.WgProtectionAddUsername), "", text(R.string.WgProtectionUsernameHint), 33,
                    R.string.WgProtectionUsernameFailed,
                    (field, dialog) -> resolveUsername(origin, field, dialog));
            default -> {
                if (item.object instanceof Long && origin.settings.allowlist.contains(item.object)) {
                    long id = (Long) item.object;
                    confirm(R.string.WgProtectionAllowlist, R.string.WgProtectionRemoveUser, R.string.Remove,
                            () -> updateAllowlist(origin, List.of(id), false));
                }
            }
        }
    }

    private void chooseChats(Snapshot origin) {
        Bundle args = new Bundle();
        args.putBoolean("onlySelect", true);
        args.putBoolean("checkCanWrite", false);
        args.putBoolean("allowGlobalSearch", false);
        args.putInt("dialogsType", DialogsActivity.DIALOGS_TYPE_USERS_ONLY);
        DialogsActivity picker = new DialogsActivity(args);
        picker.setCurrentAccount(currentAccount);
        picker.setDelegate((fragment, dialogs, message, param, notify, scheduleDate, repeat, topics) -> {
            List<Long> ids = new ArrayList<>();
            for (var dialog : dialogs) {
                if (DialogObject.isUserDialog(dialog.dialogId) && canAllow(getMessagesController().getUser(dialog.dialogId))) {
                    ids.add(dialog.dialogId);
                }
            }
            if (ids.isEmpty()) return false;
            updateAllowlist(origin, ids, true);
            picker.finishFragment();
            return true;
        });
        presentPage(picker);
    }

    private void chooseContacts(Snapshot origin) {
        Bundle args = new Bundle();
        args.putBoolean("onlyUsers", true);
        args.putBoolean("destroyAfterSelect", true);
        args.putBoolean("returnAsResult", true);
        args.putBoolean("allowUsernameSearch", false);
        args.putBoolean("allowBots", false);
        args.putBoolean("allowSelf", false);
        ContactsActivity picker = new ContactsActivity(args);
        picker.setCurrentAccount(currentAccount);
        picker.setDelegate((user, param, fragment) -> {
            if (canAllow(user)) updateAllowlist(origin, List.of(user.id), true);
        });
        presentPage(picker);
    }

    private void resolveUsername(Snapshot origin, EditTextBoldCursor field, AlertDialog dialog) {
        String username = field.getText().toString().trim();
        if (username.startsWith("@")) username = username.substring(1);
        if (!username.matches("[A-Za-z0-9_]{1,32}")) {
            field.setError(text(R.string.WgProtectionUsernameFailed));
            return;
        }
        if (!canEdit()) return;
        dialog.dismiss();
        TLRPC.TL_contacts_resolveUsername request = new TLRPC.TL_contacts_resolveUsername();
        request.username = username;
        final ConnectionsManager connection = getConnectionsManager();
        final int generation = ++usernameGeneration;
        usernameRequest = connection.sendRequest(request, (response, failure) -> AndroidUtilities.runOnUIThread(() -> {
            if (generation != usernameGeneration || usernameRequest == 0) return;
            usernameRequest = 0;
            AndroidUtilities.cancelRunOnUIThread(usernameTimeout);
            updateRows();
            if (!isCurrentSession() || isPaused()) return;
            if (failure == null && response instanceof TLRPC.TL_contacts_resolvedPeer) {
                TLRPC.TL_contacts_resolvedPeer peer = (TLRPC.TL_contacts_resolvedPeer) response;
                if (peer.peer instanceof TLRPC.TL_peerUser) {
                    for (TLRPC.User user : peer.users) {
                        if (user.id == peer.peer.user_id && canAllow(user)) {
                            getMessagesController().putUsers(peer.users, false);
                            updateAllowlist(origin, List.of(user.id), true);
                            return;
                        }
                    }
                }
            }
            error(R.string.WgProtectionUsernameFailed);
        }), ConnectionsManager.RequestFlagFailOnServerErrors);
        connection.bindRequestToGuid(usernameRequest, getClassGuid());
        AndroidUtilities.runOnUIThread(usernameTimeout, USERNAME_TIMEOUT_MS);
        updateRows();
    }

    private void cancelUsernameLookup() {
        AndroidUtilities.cancelRunOnUIThread(usernameTimeout);
        usernameGeneration++;
        if (usernameRequest != 0) {
            getConnectionsManager().cancelRequest(usernameRequest, true);
            usernameRequest = 0;
        }
    }

    private boolean canAllow(TLRPC.User user) {
        return user != null && user.id > 0 && user.id != owner && !user.bot && !UserObject.isDeleted(user);
    }

    private void updateAllowlist(Snapshot origin, List<Long> ids, boolean add) {
        Settings previous = origin.settings;
        Set<Long> entries = new LinkedHashSet<>(previous.allowlist);
        boolean changed = add ? entries.addAll(ids) : entries.removeAll(ids);
        if (changed) save(origin, new Settings(previous.enabled, previous.action, previous.dangerConsent,
                previous.nameRules, previous.messageRules, entries,
                previous.massSpamDetectionEnabled, previous.massSpamDangerConsent));
    }

    private void clearHistory() {
        if (!canEdit()) return;
        writing = true;
        updateRows();
        WegramPrivateChatProtectionStore.clearHistory(currentAccount, owner, session, success -> {
            writing = false;
            if (!isCurrentSession()) return;
            if (!success) error(R.string.WgProtectionSaveFailed);
            load();
        });
    }

    private void load() {
        if (!isCurrentSession() || isPaused() || loading || writing) return;
        cancelHistoryRefresh();
        historyRefreshPending = false;
        loading = true;
        loadFailed = false;
        if (page != Page.HISTORY || snapshot == null) updateRows();
        WegramPrivateChatProtectionStore.read(currentAccount, loaded -> {
            loading = false;
            if (!isCurrentSession() || isPaused()) return;
            loadFailed = loaded == null || loaded.owner != owner || loaded.session != session;
            snapshot = loadFailed ? null : loaded;
            updateRows();
            scheduleHistoryRefresh();
        });
    }

    private void scheduleHistoryRefresh() {
        if (!historyRefreshPending || historyRefreshScheduled || loading || writing
                || isPaused() || !isCurrentSession()) return;
        historyRefreshScheduled = true;
        AndroidUtilities.runOnUIThread(historyRefresh, HISTORY_REFRESH_WINDOW_MS);
    }

    private void cancelHistoryRefresh() {
        if (!historyRefreshScheduled) return;
        AndroidUtilities.cancelRunOnUIThread(historyRefresh);
        historyRefreshScheduled = false;
    }

    private void save(Snapshot origin, Settings next) {
        if (!canEdit() || origin.revision != snapshot.revision) {
            error(R.string.WgProtectionSettingsChanged);
            return;
        }
        writing = true;
        updateRows();
        WegramPrivateChatProtectionStore.save(currentAccount, owner, session, origin.revision, next, result -> {
            writing = false;
            if (!isCurrentSession()) return;
            if (result.error == null && result.snapshot != null) {
                snapshot = result.snapshot;
                updateRows();
                scheduleHistoryRefresh();
                return;
            }
            if (result.error == WegramPrivateChatProtectionStore.Error.STALE) {
                error(R.string.WgProtectionSettingsChanged);
                load();
            } else if (result.error == WegramPrivateChatProtectionStore.Error.INVALID_PATTERN) {
                error(R.string.WgProtectionRuleInvalid, result.line);
                updateRows();
            } else if (result.error == WegramPrivateChatProtectionStore.Error.INVALID_LITERAL) {
                error(R.string.WgKeywordInvalidLiteral);
                updateRows();
            } else if (result.error == WegramPrivateChatProtectionStore.Error.TOO_LONG
                    || result.error == WegramPrivateChatProtectionStore.Error.TOO_MANY_RULES) {
                error(R.string.WgProtectionRuleLimit);
                updateRows();
            } else {
                error(R.string.WgProtectionSaveFailed);
                updateRows();
            }
            scheduleHistoryRefresh();
        });
    }

    private boolean isCurrentSession() {
        return !isFinished && currentAccount == UserConfig.selectedAccount && owner != 0 && session != 0
                && getUserConfig().getLocalDataSession(owner) == session;
    }

    private boolean canEdit() {
        return isCurrentSession() && snapshot != null && (!loading || page == Page.HISTORY)
                && !writing && usernameRequest == 0;
    }

    private void updateRows() {
        if (listView != null && !isFinished && !isPaused()) listView.adapter.update(page == Page.HISTORY);
    }

    private void open(Page page) {
        presentPage(new WegramPrivateChatProtectionActivity(currentAccount, page));
    }

    private void presentPage(BaseFragment fragment) {
        openingPage = true;
        if (!presentFragment(fragment)) openingPage = false;
    }

    private String text(int id, Object... args) {
        return WegramStrings.contextForLanguage(getContext()).getString(id, args);
    }

    private static UItem button(int id, CharSequence label, boolean enabled) {
        return UItem.asButton(id, label).accent().setEnabled(enabled);
    }

    private static UItem action(int id, CharSequence label, CharSequence detail, boolean enabled) {
        return WegramSettingsRows.action(id, label, detail).setEnabled(enabled);
    }

    private static int actionLabel(Action action) {
        return switch (action) {
            case DELETE_MESSAGES -> R.string.WgProtectionDeleteMessages;
            case DELETE_CHAT -> R.string.WgProtectionDeleteChat;
            case BLOCK_AND_DELETE_CHAT -> R.string.WgProtectionBlockDelete;
        };
    }

    private static List<String> rules(String source) {
        List<String> rules = new ArrayList<>();
        for (String line : source.split("\\r\\n|[\\n\\r\\u2028\\u2029]")) {
            String rule = line.trim();
            if (!rule.isEmpty()) rules.add(rule);
        }
        return rules;
    }

    private static String userLabel(Context localized, long id, String name, String username) {
        String label = TextUtils.isEmpty(name) ? localized.getString(R.string.WgProtectionUserId, id) : name;
        return TextUtils.isEmpty(username) ? label : label + " · @" + username;
    }

    private void error(int message, Object... args) {
        if (getContext() != null && isCurrentSession() && !isPaused()) {
            BulletinFactory.of(this).createErrorBulletin(text(message, args)).show();
        }
    }

    private void choose(int title, CharSequence[] options, IntConsumer choice) {
        choose(text(title), options, choice);
    }

    private void choose(CharSequence title, CharSequence[] options, IntConsumer choice) {
        showDialog(new AlertDialog.Builder(getContext(), getResourceProvider()).setTitle(title)
                .setItems(options, (dialog, which) -> choice.accept(which))
                .setNegativeButton(getString(R.string.Cancel), null).create());
    }

    private void confirm(int title, int message, int action, Runnable accepted) {
        AlertDialog dialog = new AlertDialog.Builder(getContext(), getResourceProvider())
                .setTitle(text(title)).setMessage(text(message))
                .setNegativeButton(getString(R.string.Cancel), null)
                .setPositiveButton(getString(action), (dismissed, which) -> {
                    if (canEdit() && !isPaused()) accepted.run();
                }).create();
        if (showDialog(dialog) != null) {
            dialog.makeRed(AlertDialog.BUTTON_POSITIVE);
        }
    }

    private interface EditorSubmit {
        void submit(EditTextBoldCursor field, AlertDialog dialog);
    }

    private void input(CharSequence title, String initial, String hint, int maxLength, int limitError,
                       EditorSubmit submit) {
        Context context = getContext();
        if (context == null || !canEdit()) return;
        EditTextBoldCursor field = new EditTextBoldCursor(context);
        field.setSingleLine(true);
        field.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        field.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 16);
        field.setGravity(Gravity.START | Gravity.TOP);
        if (hint != null) field.setHint(hint);
        field.setFilters(new InputFilter[]{(source, start, end, dest, dstart, dend) -> {
            if ((long) dest.length() - (dend - dstart) + (end - start) <= maxLength) return null;
            field.setError(text(limitError));
            return dest.subSequence(dstart, dend);
        }});
        Theme.ResourcesProvider resources = getResourceProvider();
        field.setText(initial);
        field.setSelection(field.length());
        field.setBackground(Theme.createEditTextDrawable(context,
                Theme.getColor(Theme.key_dialogInputField, resources),
                Theme.getColor(Theme.key_dialogInputFieldActivated, resources)));
        ThemeBind.textColor(field, Theme.key_dialogTextBlack, resources);
        ThemeBind.hintTextColor(field, Theme.key_dialogTextHint, resources);
        ThemeBind.cursorColor(field, Theme.key_dialogTextBlack, resources);
        FrameLayout box = new FrameLayout(context);
        box.addView(field, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT,
                Gravity.TOP | Gravity.LEFT, 24, 0, 24, 0));
        AlertDialog dialog = new AlertDialog.Builder(context, getResourceProvider()).setTitle(title).setView(box)
                .setNegativeButton(getString(R.string.Cancel), null).setPositiveButton(getString(R.string.Save), null).create();
        if (showDialog(dialog) == null) return;
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            if (canEdit() && !isPaused()) submit.submit(field, dialog);
        });
        field.requestFocus();
        AndroidUtilities.runOnUIThread(() -> {
            if (dialog.isShowing()) AndroidUtilities.showKeyboard(field);
        }, 100);
    }
}
