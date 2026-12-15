package org.telegram.ui;

import android.content.Context;
import android.os.Bundle;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewGroup;
import android.widget.AbsListView;
import android.widget.*;
import org.telegram.messenger.*;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.*;
import org.telegram.ui.Cells.DialogCell;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;

public final class ManagedChatsActivity extends BaseFragment implements NotificationCenter.NotificationCenterDelegate {
    private final DialogsActivity origin;
    private final ArrayList<TLRPC.Dialog> rows = new ArrayList<>();
    private final long[] requestedOffset = {Long.MIN_VALUE, Long.MIN_VALUE};
    private final int[] cachedCount = {-1, -1};
    private final LocalAccountSession login;
    private boolean scanPending;
    private String query = "";
    private boolean counting;
    private int type, role;
    private BaseAdapter adapter;
    private ListView listView;
    private boolean touchingList, scrollingList, refreshPending, refreshScheduled;
    private final Runnable applyPendingRefresh = this::applyPendingRefresh;
    private final Runnable finishListTouch = () -> {
        touchingList = false;
        scheduleRefresh();
    };
    private NotificationCenter.ObserversGroup observers;
    private TextView status, typeButton, roleButton;
    private final int[] types = {R.string.FilterAllChats, R.string.FilterChannels, R.string.FilterGroups};
    private final int[] roles = {R.string.FilterAllChats, R.string.WgOwner, R.string.WgAdmin};
    public ManagedChatsActivity(DialogsActivity origin) {
        this.origin = origin;
        setCurrentAccount(origin.getCurrentAccount());
        login = LocalAccountSession.capture(currentAccount);
    }
    @Override
    public boolean onFragmentCreate() {
        observers = getNotificationCenter().createObserversGroup(this)
                .add(NotificationCenter.dialogsNeedReload)
                .add(NotificationCenter.didUpdateConnectionState)
                .add(NotificationCenter.updateInterfaces)
                .add(NotificationCenter.chatInfoDidLoad)
                .add(NotificationCenter.updateMentionsCount)
                .add(NotificationCenter.topicsDidLoaded)
                .add(NotificationCenter.notificationsSettingsUpdated)
                .add(NotificationCenter.newDraftReceived)
                .addGlobal(NotificationCenter.wegramUnreadFirstChanged);
        return super.onFragmentCreate();
    }

    @Override
    public void onFragmentDestroy() {
        observers.removeAllObservers();
        detachList();
        super.onFragmentDestroy();
    }

    @Override
    public void clearViews() {
        detachList();
        super.clearViews();
    }

    private void detachList() {
        if (listView != null) {
            listView.removeCallbacks(applyPendingRefresh);
            listView.removeCallbacks(finishListTouch);
            listView = null;
        }
        adapter = null;
        touchingList = scrollingList = refreshPending = refreshScheduled = false;
    }
    @Override public View createView(Context c) {
        actionBar.setBackButtonImage(R.drawable.ic_ab_back);
        actionBar.setTitle(WegramUi.text(c,R.string.WgManaged));
        actionBar.setActionBarMenuOnItemClick(new ActionBar.ActionBarMenuOnItemClick() {
            @Override public void onItemClick(int id) { if (id == -1) finishFragment(); }
        });
        query = "";
        ActionBarMenuItem search = actionBar.createMenu().addItem(0, R.drawable.outline_header_search);
        search.setIsSearchField(true).setActionBarMenuItemSearchListener(new ActionBarMenuItem.ActionBarMenuItemSearchListener() {
            @Override public void onTextChanged(EditText input) {
                setQuery(input.getText().toString());
            }
            @Override public void onSearchCollapse() {
                setQuery("");
            }
        });
        search.setSearchFieldHint(LocaleController.getString(R.string.Search));
        Theme.ResourcesProvider resources = getResourceProvider();
        LinearLayout root = new LinearLayout(c);
        root.setOrientation(LinearLayout.VERTICAL);
        ThemeBind.backgroundColor(root, Theme.key_wegram_dialogListBackground, resources);
        LinearLayout filters = new LinearLayout(c);
        ThemeBind.backgroundColor(filters, Theme.key_wegram_dialogListBackground, resources);
        root.addView(filters);
        typeButton = WegramUi.button(this,R.string.WgManaged);
        roleButton = WegramUi.button(this,R.string.WgOwner);
        for (TextView b : new TextView[]{typeButton,roleButton}) filters.addView(b,new LinearLayout.LayoutParams(0,AndroidUtilities.dp(42),1));
        View filterDivider = new View(c);
        ThemeBind.backgroundColor(filterDivider, Theme.key_divider, resources);
        root.addView(filterDivider, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 1));
        typeButton.setOnClickListener(v -> choose(true));
        roleButton.setOnClickListener(v -> choose(false));
        listView = new ListView(c) {
            @Override
            public boolean dispatchTouchEvent(MotionEvent event) {
                int action = event.getActionMasked();
                if (action == MotionEvent.ACTION_DOWN) {
                    removeCallbacks(finishListTouch);
                    touchingList = true;
                }
                boolean handled = super.dispatchTouchEvent(event);
                if (listView == this) {
                    if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
                        // AbsListView may dispatch its click after the pressed-state delay.
                        postDelayed(finishListTouch, ViewConfiguration.getPressedStateDuration());
                    } else if (action == MotionEvent.ACTION_DOWN && !handled) {
                        finishListTouch.run();
                    }
                }
                return handled;
            }
        };
        listView.setDividerHeight(0);
        root.addView(listView, new LinearLayout.LayoutParams(-1, 0, 1));
        adapter = new BaseAdapter() {
            @Override
            public int getCount() {
                return rows.size();
            }

            @Override
            public TLRPC.Dialog getItem(int position) {
                return rows.get(position);
            }

            @Override
            public long getItemId(int position) {
                return getItem(position).id;
            }

            @Override
            public boolean hasStableIds() {
                return true;
            }

            @Override
            public View getView(int position, View recycled, ViewGroup parent) {
                DialogCell cell = recycled instanceof DialogCell ? (DialogCell) recycled
                        : new DialogCell(origin, c, false, false, currentAccount, getResourceProvider());
                bindDialog(cell, getItem(position), position);
                return cell;
            }
        };
        listView.setAdapter(adapter);
        listView.setOnScrollListener(new AbsListView.OnScrollListener() {
            @Override
            public void onScrollStateChanged(AbsListView view, int state) {
                if (listView != view) {
                    return;
                }
                scrollingList = state != SCROLL_STATE_IDLE;
                if (!scrollingList) {
                    scheduleRefresh();
                }
            }

            @Override
            public void onScroll(AbsListView view, int firstVisibleItem, int visibleItemCount, int totalItemCount) {}
        });
        listView.setOnItemClickListener((parent, view, position, id) -> {
            if (!isCurrentOwner() || !(view instanceof DialogCell) || ((DialogCell) view).getDialogId() != id
                    || !DialogObject.isChatDialog(id) || !matches(getMessagesController().getChat(-id), type, role)) {
                return;
            }
            Bundle args = new Bundle();
            args.putLong("chat_id", -id);
            if (getMessagesController().checkCanOpenChat(args, this)) {
                BaseFragment chat = ChatObject.isForum(getMessagesController().getChat(-id))
                        ? new TopicsFragment(args) : new ChatActivity(args);
                chat.setCurrentAccount(currentAccount);
                presentFragment(chat);
            }
        });
        status = WegramUi.button(this,R.string.WgLoading);
        status.setGravity(Gravity.CENTER);
        root.addView(status,-1,AndroidUtilities.dp(44));
        status.setOnClickListener(v -> retryScan());
        fragmentView=root;
        readCacheCounts();
        refresh();
        return root;
    }
    private String label(int id) {
        return id == R.string.WgOwner || id == R.string.WgAdmin ? WegramUi.text(getContext(),id) : LocaleController.getString(id);
    }
    private void choose(boolean byType) {
        int[] ids = byType ? types : roles;
        String[] names = {label(ids[0]),label(ids[1]),label(ids[2])};
        showDialog(new AlertDialog.Builder(getContext(),getResourceProvider()).setItems(names,(d,i)->{
            if (byType) {
                type = i;
            } else {
                role = i;
            }
            requestRefresh();
        }).create());
    }
    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.didUpdateConnectionState) {
            if (account == currentAccount && scanPending && isCurrentOwner()
                    && getConnectionsManager().getConnectionState() == ConnectionsManager.ConnectionStateConnected) {
                retryScan();
            }
            return;
        }
        requestRefresh();
    }

    private void retryScan() {
        if (!isCurrentOwner()) return;
        requestedOffset[0] = requestedOffset[1] = Long.MIN_VALUE;
        readCacheCounts();
        requestRefresh();
    }

    private void setQuery(String value) {
        String next = value.trim().toLowerCase(Locale.ROOT);
        if (next.equals(query)) return;
        query = next;
        requestRefresh();
    }

    private static boolean matchesQuery(TLRPC.Chat chat, String query) {
        if (query.isEmpty()) return true;
        if (chat.title != null && chat.title.toLowerCase(Locale.ROOT).contains(query)) return true;
        String username = ChatObject.getPublicUsername(chat);
        return username != null && ("@" + username).toLowerCase(Locale.ROOT).contains(query);
    }

    @Override
    public void onResume() {
        super.onResume();
        requestRefresh();
    }

    @Override
    public void onPause() {
        super.onPause();
        if (listView != null) {
            listView.removeCallbacks(finishListTouch);
            listView.removeCallbacks(applyPendingRefresh);
        }
        touchingList = refreshScheduled = false;
    }

    private boolean isCurrentOwner() {
        return login.isCurrent()
                && currentAccount == UserConfig.selectedAccount && !isFinished;
    }

    private void requestRefresh() {
        refreshPending = true;
        scheduleRefresh();
    }

    private void scheduleRefresh() {
        if (listView != null && refreshPending && !refreshScheduled && !touchingList && !scrollingList && !isPaused()) {
            refreshScheduled = true;
            listView.postOnAnimation(applyPendingRefresh);
        }
    }

    private void applyPendingRefresh() {
        refreshScheduled = false;
        if (!refreshPending || listView == null || touchingList || scrollingList || isPaused()) {
            return;
        }
        refreshPending = false;
        refresh();
    }

    private void bindDialog(DialogCell cell, TLRPC.Dialog dialog, int position) {
        cell.useSeparator = position + 1 < rows.size();
        cell.setDialog(dialog, 0, dialog.folder_id);
    }

    private ArrayList<TLRPC.Dialog> getNativeRows() {
        MessagesController controller = getMessagesController();
        ArrayList<TLRPC.Dialog> managed = new ArrayList<>();
        HashSet<Long> included = new HashSet<>();
        // Seed equal-sort-key rows with the native order and add cached dialogs not yet in that list.
        for (TLRPC.Dialog dialog : controller.getAllDialogs()) {
            addIfManaged(managed, included, controller.dialogs_dict.get(dialog.id));
        }
        for (int i = 0; i < controller.dialogs_dict.size(); i++) {
            TLRPC.Dialog dialog = controller.dialogs_dict.valueAt(i);
            if (!included.contains(dialog.id)) {
                addIfManaged(managed, included, dialog);
            }
        }
        controller.sortDialogsList(managed);
        return managed;
    }

    private void addIfManaged(ArrayList<TLRPC.Dialog> managed, HashSet<Long> included, TLRPC.Dialog dialog) {
        if (dialog == null || !DialogObject.isChatDialog(dialog.id)) return;
        TLRPC.Chat chat = getMessagesController().getChat(-dialog.id);
        if (matches(chat, type, role) && matchesQuery(chat, query) && included.add(dialog.id)) {
            managed.add(dialog);
        }
    }

    private static int positionOf(List<TLRPC.Dialog> dialogs, long id) {
        for (int i = 0; i < dialogs.size(); i++) {
            if (dialogs.get(i).id == id) {
                return i;
            }
        }
        return -1;
    }

    private static boolean sameOrder(List<TLRPC.Dialog> current, List<TLRPC.Dialog> next) {
        if (current.size() != next.size()) {
            return false;
        }
        for (int i = 0; i < current.size(); i++) {
            if (current.get(i).id != next.get(i).id) {
                return false;
            }
        }
        return true;
    }

    private void publishRows(ArrayList<TLRPC.Dialog> next) {
        int firstVisible = listView.getFirstVisiblePosition();
        View firstChild = listView.getChildAt(0);
        int offset = firstChild == null ? 0 : firstChild.getTop() - listView.getPaddingTop();
        boolean structureChanged = !sameOrder(rows, next);
        int anchor = -1;
        if (structureChanged && firstChild != null && (firstVisible > 0 || offset < 0)) {
            int visibleCount = listView.getChildCount();
            for (int i = 0; i < visibleCount && firstVisible + i < rows.size(); i++) {
                View child = listView.getChildAt(i);
                if (child instanceof DialogCell) {
                    anchor = positionOf(next, ((DialogCell) child).getDialogId());
                    if (anchor >= 0) {
                        offset = child.getTop() - listView.getPaddingTop();
                        break;
                    }
                }
            }
            if (anchor < 0 && !next.isEmpty()) {
                anchor = Math.min(firstVisible, next.size() - 1);
            }
        }

        rows.clear();
        rows.addAll(next);
        if (structureChanged) {
            adapter.notifyDataSetChanged();
            if (anchor >= 0) {
                listView.setSelectionFromTop(anchor, offset);
            } else if (firstChild != null && !rows.isEmpty()) {
                listView.setSelectionFromTop(0, 0);
            }
            return;
        }

        // An unread badge, preview, name or avatar can update without moving or invalidating other rows.
        for (int i = 0; i < listView.getChildCount(); i++) {
            int position = firstVisible + i;
            View child = listView.getChildAt(i);
            if (position >= 0 && position < rows.size() && child instanceof DialogCell) {
                DialogCell cell = (DialogCell) child;
                TLRPC.Dialog dialog = rows.get(position);
                if (cell.getDialogId() == dialog.id) {
                    bindDialog(cell, dialog, position);
                }
            }
        }
    }
    private void readCacheCounts() {
        if (counting) return;
        counting = true;
        MessagesStorage storage = getMessagesStorage();
        storage.getStorageQueue().postRunnable(() -> {
            if (!login.isCurrent()) return;
            int[] counts = {0, 0};
            try {
                org.telegram.SQLite.SQLiteCursor cursor = storage.getDatabase().queryFinalized(
                    "SELECT folder_id, COUNT(*) FROM dialogs WHERE folder_id IN (0,1) GROUP BY folder_id");
                try { while (cursor.next()) counts[cursor.intValue(0)] = cursor.intValue(1); }
                finally { cursor.dispose(); }
            } catch (Exception error) { FileLog.e(error); counts[0] = counts[1] = -1; }
            AndroidUtilities.runOnUIThread(() -> {
                counting = false;
                if (isFinished || !login.isCurrent()) return;
                System.arraycopy(counts, 0, cachedCount, 0, 2);
                requestRefresh();
            });
        });
    }
    static boolean matches(TLRPC.Chat chat, int type, int role) {
        if (chat == null || chat.monoforum || chat.migrated_to != null || ChatObject.isNotInChat(chat) || !ChatObject.hasAdminRights(chat)) return false;
        boolean channel = ChatObject.isChannelAndNotMegaGroup(chat);
        return (type == 0 || (type == 1) == channel) && (role == 0 || (role == 1) == chat.creator);
    }
    private void refresh(){
        if (getContext() == null || listView == null) {
            return;
        }
        if (!isCurrentOwner()) {
            publishRows(new ArrayList<>());
            if (!isFinished) {
                finishFragment();
            }
            return;
        }
        typeButton.setText(label(types[type]) + " ▾");
        roleButton.setText(label(roles[role]) + " ▾");
        ArrayList<TLRPC.Dialog> nativeRows = getNativeRows();
        ArrayList<TLRPC.Dialog> displayRows = UnreadFirstSettings.isEnabled()
                ? UnreadFirstProjection.arrange(nativeRows, dialog -> dialog.pinned,
                        dialog -> UnreadFirstOrder.tier(currentAccount, dialog))
                : nativeRows;
        publishRows(displayRows);
        boolean pending=false,loading=false;
        for(int f=0;f<=1;f++){
            if (cachedCount[f] < 0) { pending = true; loading |= counting; continue; }
            int localOffset = getMessagesController().getCachedDialogsOffset(f);
            boolean cache = localOffset < cachedCount[f];
            if (!cache && getMessagesController().isServerDialogsEndReached(f)) continue;
            pending = true;
            long position = cache ? Long.MIN_VALUE + 1 + localOffset :
                getUserConfig().getDialogLoadOffsets(f)[UserConfig.i_dialogsLoadOffsetId];
            if (!getMessagesController().isLoadingDialogs(f) && position != requestedOffset[f]) {
                requestedOffset[f] = position;
                getMessagesController().loadDialogs(f,-1,100,cache);
            }
            loading |= getMessagesController().isLoadingDialogs(f);
        }
        scanPending = pending;
        status.setVisibility(pending || rows.isEmpty()?View.VISIBLE:View.GONE);
        status.setText(WegramUi.text(getContext(),pending?(loading?R.string.WgLoading:R.string.WgUnknown):R.string.WgEmpty));
    }
}
