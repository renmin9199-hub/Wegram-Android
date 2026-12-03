package org.telegram.ui.Adapters;

import static org.telegram.messenger.LocaleController.getString;

import android.content.Context;
import android.util.SparseBooleanArray;
import android.view.View;
import android.view.ViewGroup;

import androidx.annotation.NonNull;
import androidx.collection.LongSparseArray;
import androidx.recyclerview.widget.RecyclerView;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ContactsController;
import org.telegram.messenger.MessageObject;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.MessagesStorage;
import org.telegram.messenger.R;
import org.telegram.messenger.UserObject;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Cells.DialogCell;
import org.telegram.ui.Cells.GraySectionCell;
import org.telegram.ui.Cells.ProfileSearchCell;
import org.telegram.ui.Cells.TextCell;
import org.telegram.ui.Components.RecyclerListView;

import java.util.ArrayList;

/** Search inside the main Contacts tab. The contact picker keeps its own native adapter. */
public final class ContactHistorySearchAdapter extends RecyclerListView.SelectionAdapter {
    private static final int CONTACT_TITLE = 0;
    private static final int CONTACT = 1;
    private static final int MESSAGE_TITLE = 2;
    private static final int MESSAGE = 3;
    private static final int MORE = 4;
    private static final int PAGE_SIZE = 20;
    private static final int EMPTY_PAGES_PER_LOAD = 3;

    private final Context context;
    private final int account;
    private final int classGuid;
    private final Theme.ResourcesProvider resourcesProvider;
    private final LongSparseArray<TLRPC.User> selectedContacts;
    private final Runnable onProgress;
    private final ArrayList<TLRPC.User> contacts = new ArrayList<>();
    private final ArrayList<CharSequence> contactNames = new ArrayList<>();
    private final ArrayList<MessageObject> messages = new ArrayList<>();
    private final LongSparseArray<SparseBooleanArray> seenMessages = new LongSparseArray<>();

    private Runnable pendingSearch;
    private int generation;
    private int requestId;
    private boolean namesLoading;
    private boolean historyLoading;
    private boolean historyEnd = true;
    private boolean historyFailed;
    private String query = "";
    private int offsetId;
    private int offsetRate;
    private long offsetDialogId;
    private TLRPC.InputPeer offsetPeer = new TLRPC.TL_inputPeerEmpty();

    public ContactHistorySearchAdapter(Context context, int account, int classGuid,
                                       Theme.ResourcesProvider resourcesProvider,
                                       LongSparseArray<TLRPC.User> selectedContacts, Runnable onProgress) {
        this.context = context;
        this.account = account;
        this.classGuid = classGuid;
        this.resourcesProvider = resourcesProvider;
        this.selectedContacts = selectedContacts;
        this.onProgress = onProgress;
    }

    public void search(String text) {
        final int token = ++generation;
        if (pendingSearch != null) {
            AndroidUtilities.cancelRunOnUIThread(pendingSearch);
            pendingSearch = null;
        }
        if (requestId != 0) {
            ConnectionsManager.getInstance(account).cancelRequest(requestId, true);
            requestId = 0;
        }
        query = text == null ? "" : text.trim();
        contacts.clear();
        contactNames.clear();
        messages.clear();
        seenMessages.clear();
        offsetId = 0;
        offsetRate = 0;
        offsetDialogId = 0;
        offsetPeer = new TLRPC.TL_inputPeerEmpty();
        historyFailed = false;
        namesLoading = !query.isEmpty();
        historyLoading = namesLoading;
        historyEnd = !historyLoading;
        refresh();

        if (!query.isEmpty()) {
            final String requestedQuery = query;
            AndroidUtilities.runOnUIThread(pendingSearch = () -> {
                pendingSearch = null;
                loadContacts(requestedQuery, token);
                loadMessages(token, EMPTY_PAGES_PER_LOAD);
            }, 220);
        }
    }

    private void loadContacts(String query, int token) {
        final MessagesStorage storage = MessagesStorage.getInstance(account);
        storage.getStorageQueue().postRunnable(() -> {
            final ArrayList<Object> result = new ArrayList<>();
            final ArrayList<CharSequence> names = new ArrayList<>();
            storage.localSearchContacts(query, result, names);
            AndroidUtilities.runOnUIThread(() -> {
                if (token != generation) return;
                final ContactsController controller = ContactsController.getInstance(account);
                final MessagesController users = MessagesController.getInstance(account);
                for (int i = 0; i < result.size(); i++) {
                    final TLRPC.User user = (TLRPC.User) result.get(i);
                    if (!controller.contactsLoaded || controller.contactsDict.containsKey(user.id)) {
                        users.putUser(user, true);
                        contacts.add(user);
                        contactNames.add(names.get(i));
                    }
                }
                namesLoading = false;
                refresh();
            });
        });
    }

    public void maybeLoadMore(int lastVisiblePosition) {
        if (!historyFailed && lastVisiblePosition >= 0 && lastVisiblePosition >= getItemCount() - 3) {
            loadMore();
        }
    }

    public void loadMore() {
        if (hasMoreRow()) {
            historyFailed = false;
            historyLoading = true;
            refresh();
            loadMessages(generation, EMPTY_PAGES_PER_LOAD);
        }
    }

    private void loadMessages(int token, int pagesRemaining) {
        final String requestedQuery = query;
        final ConnectionsManager connection = ConnectionsManager.getInstance(account);
        final TLRPC.TL_messages_searchGlobal request = new TLRPC.TL_messages_searchGlobal();
        request.users_only = true;
        request.q = requestedQuery;
        request.filter = new TLRPC.TL_inputMessagesFilterEmpty();
        request.offset_id = offsetId;
        request.offset_rate = offsetRate;
        request.offset_peer = offsetPeer;
        request.limit = PAGE_SIZE;
        requestId = connection.sendRequest(request, (response, error) -> AndroidUtilities.runOnUIThread(() -> {
            if (token != generation) return;
            requestId = 0;
            if (error != null || !(response instanceof TLRPC.messages_Messages)) {
                historyLoading = false;
                historyFailed = true;
                refresh();
                return;
            }
            final TLRPC.messages_Messages page = (TLRPC.messages_Messages) response;
            final int added = appendPage(page, requestedQuery);
            if (added == 0 && !historyEnd && pagesRemaining > 1) {
                loadMessages(token, pagesRemaining - 1);
                return;
            }
            historyLoading = false;
            refresh();
        }));
        connection.bindRequestToGuid(requestId, classGuid);
    }

    private int appendPage(TLRPC.messages_Messages page, String requestedQuery) {
        final int rawCount = page.messages.size();
        if (rawCount == 0) {
            historyEnd = true;
            return 0;
        }
        final MessagesController controller = MessagesController.getInstance(account);
        final ContactsController registered = ContactsController.getInstance(account);
        final LongSparseArray<TLRPC.Chat> chats = new LongSparseArray<>();
        final LongSparseArray<TLRPC.User> users = new LongSparseArray<>();
        for (TLRPC.Chat chat : page.chats) {
            chats.put(chat.id, chat);
        }
        for (TLRPC.User user : page.users) {
            users.put(user.id, user);
            if (registered.contactsDict.containsKey(user.id)) {
                controller.putUser(user, false);
            }
        }
        final TLRPC.Message last = page.messages.get(rawCount - 1);
        final long lastPeer = MessageObject.getPeerId(last.peer_id);
        historyEnd = rawCount < PAGE_SIZE || lastPeer == 0 || last.id <= 0
                || last.id == offsetId && page.next_rate == offsetRate && lastPeer == offsetDialogId;
        if (!historyEnd) {
            offsetId = last.id;
            offsetRate = page.next_rate;
            offsetDialogId = lastPeer;
            final TLRPC.User lastUser = users.get(lastPeer);
            offsetPeer = lastUser != null ? MessagesController.getInputPeer(lastUser) : controller.getInputPeer(last.peer_id);
            historyEnd = offsetPeer instanceof TLRPC.TL_inputPeerEmpty;
        }

        int added = 0;
        for (TLRPC.Message message : page.messages) {
            final long dialogId = MessageObject.getDialogId(message);
            if (dialogId <= 0 || !registered.contactsDict.containsKey(dialogId)
                    || message.id <= controller.deletedHistory.get(dialogId)) {
                continue;
            }
            SparseBooleanArray ids = seenMessages.get(dialogId);
            if (ids == null) {
                ids = new SparseBooleanArray();
                seenMessages.put(dialogId, ids);
            }
            if (!ids.get(message.id)) {
                ids.put(message.id, true);
                final MessageObject match = new MessageObject(account, message, users, chats, false, true);
                match.setQuery(requestedQuery);
                messages.add(match);
                added++;
            }
        }
        return added;
    }

    private void refresh() {
        notifyDataSetChanged();
        onProgress.run();
    }

    public boolean isLoading() {
        return namesLoading || historyLoading;
    }

    private boolean hasMoreRow() {
        return !historyEnd && !historyLoading;
    }

    private int contactRows() {
        return contacts.isEmpty() ? 0 : contacts.size() + 1;
    }

    @Override
    public int getItemCount() {
        return contactRows() + (messages.isEmpty() ? 0 : messages.size() + 1) + (hasMoreRow() ? 1 : 0);
    }

    @Override
    public int getItemViewType(int position) {
        final int contactsEnd = contactRows();
        if (position < contactsEnd) return position == 0 ? CONTACT_TITLE : CONTACT;
        if (position < contactsEnd + (messages.isEmpty() ? 0 : messages.size() + 1)) {
            return position == contactsEnd ? MESSAGE_TITLE : MESSAGE;
        }
        return MORE;
    }

    public Object getItem(int position) {
        if (position < 0 || position >= getItemCount()) return null;
        switch (getItemViewType(position)) {
            case CONTACT: return contacts.get(position - 1);
            case MESSAGE: return messages.get(position - contactRows() - 1);
            default: return null;
        }
    }

    public boolean isMoreRow(int position) {
        return position >= 0 && position < getItemCount() && getItemViewType(position) == MORE;
    }

    @Override
    public boolean isEnabled(RecyclerView.ViewHolder holder) {
        final int type = holder.getItemViewType();
        return type == CONTACT || type == MESSAGE || type == MORE;
    }

    @NonNull
    @Override
    public RecyclerView.ViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int type) {
        final View view;
        switch (type) {
            case CONTACT: {
                final ProfileSearchCell contact = new ProfileSearchCell(context, account, resourcesProvider);
                contact.setCallCellStyle();
                view = contact;
                break;
            }
            case MESSAGE:
                view = new DialogCell(null, context, false, true, account, resourcesProvider) {
                    @Override
                    public boolean isForumCell() {
                        return false;
                    }
                };
                break;
            case MORE:
                view = new TextCell(context, 16, false);
                break;
            default: {
                final GraySectionCell header = new GraySectionCell(context, 26, resourcesProvider);
                header.setNoBackground(true);
                view = header;
                break;
            }
        }
        return new RecyclerListView.Holder(view);
    }

    @Override
    public void onBindViewHolder(@NonNull RecyclerView.ViewHolder holder, int position) {
        switch (holder.getItemViewType()) {
            case CONTACT_TITLE:
                ((GraySectionCell) holder.itemView).setText(getString(R.string.Contacts));
                break;
            case MESSAGE_TITLE:
                ((GraySectionCell) holder.itemView).setText(getString(R.string.SearchMessages));
                break;
            case CONTACT: {
                final ProfileSearchCell cell = (ProfileSearchCell) holder.itemView;
                final TLRPC.User user = contacts.get(position - 1);
                final CharSequence match = contactNames.get(position - 1);
                final String username = UserObject.getPublicUsername(user);
                final boolean usernameMatch = username != null && match.toString().startsWith("@" + username);
                cell.setData(user, null, usernameMatch ? null : match, usernameMatch ? match : null, false, false);
                cell.setChecked(selectedContacts.indexOfKey(user.id) >= 0, false);
                break;
            }
            case MESSAGE: {
                final DialogCell cell = (DialogCell) holder.itemView;
                final MessageObject match = messages.get(position - contactRows() - 1);
                cell.useSeparator = position - contactRows() < messages.size();
                cell.setDialog(match.getDialogId(), match, match.messageOwner.date, false, false);
                break;
            }
            default: {
                final TextCell more = (TextCell) holder.itemView;
                more.setColors(-1, Theme.key_windowBackgroundWhiteBlueText2);
                more.setText(getString(historyFailed ? R.string.Retry : R.string.ShowMore), false);
                break;
            }
        }
    }
}
