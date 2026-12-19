package org.telegram.ui;

import static org.telegram.messenger.LocaleController.getString;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.text.InputFilter;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.FrameLayout;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.DialogObject;
import org.telegram.messenger.FileLog;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.messenger.UserObject;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.WegramContactFolders;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.ActionBar;
import org.telegram.ui.ActionBar.ActionBarMenuItem;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.SimpleActionBarMenu;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Components.EditTextBoldCursor;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.text.Collator;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.function.Supplier;

public final class WegramContactFoldersActivity extends ContactFolderPage {

    private static final int ROW_NEW = 1;
    private static final int ROW_EXPORT = 2;
    private static final int ROW_IMPORT = 3;
    private static final int REQUEST_EXPORT = 8040;
    private static final int REQUEST_IMPORT = 8041;
    private static final int MAX_BACKUP_BYTES = 4 * 1024 * 1024;
    private boolean backupInProgress;

    public WegramContactFoldersActivity(int account) {
        super(account);
    }

    WegramContactFoldersActivity(int account, List<WegramContactFolders.Folder> displayed) {
        this(account);
        // The contact strip already has an immutable snapshot for the active login.
        // Keep the first card in place while onResume verifies it against storage.
        folders = displayed;
        animateFolderRows = false;
    }

    public static void showAssignment(BaseFragment parent, long userId, Runnable onChanged) {
        int account = parent.getCurrentAccount();
        WegramContactFolders store = WegramContactFolders.forAccount(account);
        if (store == null || !store.isActive() || !store.canAssign(parent.getMessagesController().getUser(userId))) return;
        store.loadFolders(folders -> {
            if (folders == null || parent.isFinished || parent.isPaused() || parent.getContext() == null || !store.isActive()) return;
            if (folders.isEmpty()) {
                parent.presentFragment(new WegramContactFoldersActivity(account));
            } else {
                parent.presentFragment(new AssignmentPage(account, userId, onChanged));
            }
        });
    }

    @Override
    protected CharSequence getTitle() {
        return text(R.string.WgContactFolders);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        LinkedHashSet<Long> members = new LinkedHashSet<>();
        int id = 100;
        for (WegramContactFolders.Folder folder : folders) {
            int visibleMembers = 0;
            for (long userId : folder.userIds) {
                members.add(userId);
                if (store.canAssign(getMessagesController().getUser(userId))) visibleMembers++;
            }
            UItem row = UItem.asButton(id++, R.drawable.msg_folders, folder.name, Integer.toString(visibleMembers));
            row.object = folder;
            items.add(row);
        }
        items.add(UItem.asButton(ROW_NEW, R.drawable.msg_add, text(R.string.WgContactFolderAdd)).accent());
        items.add(UItem.asShadow(null));
        items.add(UItem.asHeader(text(R.string.WgContactFolderBackup)));
        items.add(UItem.asButton(ROW_EXPORT, text(R.string.WgContactFolderExport)));
        items.add(UItem.asButton(ROW_IMPORT, text(R.string.WgContactFolderImport)));
        items.add(UItem.asShadow(text(R.string.WgContactFolderBackupHelp)));
        // A late count change also changes UItem identity. It is not a folder insertion.
        loadUnavailableMembers(members, () -> refreshRows(false));
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (!store.isActive()) return;
        if (item.object instanceof WegramContactFolders.Folder) {
            showOptions(((WegramContactFolders.Folder) item.object).id);
        } else if (item.id == ROW_NEW) {
            editName(null);
        } else if (item.id == ROW_EXPORT || item.id == ROW_IMPORT) {
            startBackupPicker(item.id == ROW_EXPORT);
        }
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        if (!(item.object instanceof WegramContactFolders.Folder) || !store.isActive()) return false;
        showOptions(((WegramContactFolders.Folder) item.object).id);
        return true;
    }

    private void showOptions(long id) {
        WegramContactFolders.Folder folder = findLoadedFolder(id);
        if (folder == null || getContext() == null) return;
        CharSequence[] options = {text(R.string.WgContactFolderRename), text(R.string.WgContactFolderMembers),
                text(R.string.WgContactFolderUp), text(R.string.WgContactFolderDown), getString(R.string.Delete)};
        showDialog(new AlertDialog.Builder(getContext(), getResourceProvider())
                .setTitle(folder.name)
                .setItems(options, (dialog, index) -> {
                    if (!store.isActive()) return;
                    switch (index) {
                        case 0:
                            editName(folder);
                            break;
                        case 1:
                            presentFragment(new MembersPage(currentAccount, folder.id));
                            break;
                        case 2:
                        case 3:
                            moveFolder(folder.id, index == 2 ? -1 : 1);
                            break;
                        case 4:
                            confirmDelete(folder);
                            break;
                    }
                }).create());
    }

    private void editName(WegramContactFolders.Folder folder) {
        Context context = getContext();
        if (context == null) return;
        Theme.ResourcesProvider resources = getResourceProvider();
        EditTextBoldCursor input = new EditTextBoldCursor(context);
        input.setSingleLine(true);
        input.setTextSize(17);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        input.setFilters(new InputFilter[]{new InputFilter.LengthFilter(WegramContactFolders.MAX_NAME_LENGTH)});
        input.setHint(text(R.string.WgContactFolderName));
        input.setBackground(Theme.createEditTextDrawable(context,
                Theme.getColor(Theme.key_dialogInputField, resources),
                Theme.getColor(Theme.key_dialogInputFieldActivated, resources)));
        ThemeBind.hintTextColor(input, Theme.key_dialogTextHint, resources);
        ThemeBind.textColor(input, Theme.key_dialogTextBlack, resources);
        ThemeBind.cursorColor(input, Theme.key_dialogTextBlack, resources);
        if (folder != null) {
            input.setText(folder.name);
            input.setSelection(input.length());
        }
        FrameLayout box = new FrameLayout(context);
        box.addView(input, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT,
                Gravity.TOP | Gravity.LEFT, 24, 6, 24, 6));
        AlertDialog dialog = new AlertDialog.Builder(context, resources)
                .setTitle(text(folder == null ? R.string.WgContactFolderAdd : R.string.WgContactFolderRename))
                .setView(box)
                .setNegativeButton(getString(R.string.Cancel), null)
                .setPositiveButton(getString(R.string.Save), null)
                .create();
        if (showDialog(dialog) == null) return;
        View save = dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        if (save == null) return;
        save.setOnClickListener(view -> {
            String name = input.getText().toString().trim();
            if (name.isEmpty()) {
                input.setError(text(R.string.WgContactFolderName));
                return;
            }
            saveOperation(() -> {
                if (folder == null) return store.createFolder(name, Collections.emptyList()) > 0;
                WegramContactFolders.Folder current = store.getFolder(folder.id);
                return current != null && store.updateFolder(current.id, name, current.userIds);
            }, saved -> {
                if (saved) {
                    dialog.dismiss();
                    reloadFolders();
                } else if (dialog.isShowing()) {
                    input.setError(text(R.string.WgContactFolderSaveError));
                }
            });
        });
        input.requestFocus();
        AndroidUtilities.runOnUIThread(() -> {
            if (dialog.isShowing()) AndroidUtilities.showKeyboard(input);
        }, 100);
    }

    private void moveFolder(long id, int delta) {
        saveOperation(() -> {
            ArrayList<Long> ids = new ArrayList<>();
            for (WegramContactFolders.Folder folder : store.getFolders()) ids.add(folder.id);
            int from = ids.indexOf(id);
            int to = from + delta;
            if (from < 0 || to < 0 || to >= ids.size()) return true;
            ids.add(to, ids.remove(from));
            return store.reorderFolders(ids);
        }, saved -> {
            if (saved) reloadFolders(); else showError();
        });
    }

    private void confirmDelete(WegramContactFolders.Folder folder) {
        AlertDialog dialog = new AlertDialog.Builder(getContext(), getResourceProvider())
                .setTitle(folder.name)
                .setMessage(text(R.string.WgContactFolderDeleteInfo))
                .setNegativeButton(getString(R.string.Cancel), null)
                .setPositiveButton(getString(R.string.Delete), (d, which) -> saveOperation(
                        () -> store.deleteFolder(folder.id), saved -> {
                            if (saved) reloadFolders(); else showError();
                        })).create();
        if (showDialog(dialog) != null) {
            dialog.makeRed(AlertDialog.BUTTON_POSITIVE);
        }
    }

    private void startBackupPicker(boolean export) {
        if (backupInProgress) return;
        Intent intent = new Intent(export ? Intent.ACTION_CREATE_DOCUMENT : Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType(export ? "application/json" : "*/*");
        if (export) intent.putExtra(Intent.EXTRA_TITLE, "Wegram-Contact-Folders.json");
        try {
            startActivityForResult(intent, export ? REQUEST_EXPORT : REQUEST_IMPORT);
        } catch (ActivityNotFoundException | SecurityException e) {
            FileLog.e(e);
            showError();
        }
    }

    @Override
    public void onActivityResultFragment(int requestCode, int resultCode, Intent data) {
        super.onActivityResultFragment(requestCode, resultCode, data);
        boolean export = requestCode == REQUEST_EXPORT;
        if ((!export && requestCode != REQUEST_IMPORT) || resultCode != Activity.RESULT_OK || data == null
                || data.getData() == null || getContext() == null || !store.isActive() || backupInProgress) return;
        Uri document = data.getData();
        ContentResolver resolver = getContext().getContentResolver();
        backupInProgress = true;
        if (export) {
            store.runAsync(store::exportBackup, contents -> Utilities.globalQueue.postRunnable(() -> {
                boolean written = contents != null && store.isActive() && writeDocument(resolver, document, contents);
                AndroidUtilities.runOnUIThread(() -> finishBackup(true, written));
            }));
        } else {
            Utilities.globalQueue.postRunnable(() -> {
                String contents = readBackup(resolver, document);
                store.runAsync(() -> store.restoreBackup(contents), restored -> finishBackup(false, restored));
            });
        }
    }

    private void finishBackup(boolean export, boolean success) {
        backupInProgress = false;
        if (!canShowResult()) return;
        if (!success) {
            showError();
            return;
        }
        if (!export) reloadFolders();
        showDialog(new AlertDialog.Builder(getContext(), getResourceProvider())
                .setMessage(text(export ? R.string.WgContactFolderExported : R.string.WgContactFolderImported))
                .setPositiveButton(getString(R.string.OK), null).create());
    }

    private static boolean writeDocument(ContentResolver resolver, Uri document, String contents) {
        try (OutputStream out = resolver.openOutputStream(document, "wt")) {
            if (out == null) return false;
            out.write(contents.getBytes(StandardCharsets.UTF_8));
            return true;
        } catch (IOException | RuntimeException ignored) {
            return false;
        }
    }

    private static String readBackup(ContentResolver resolver, Uri document) {
        try (InputStream in = resolver.openInputStream(document)) {
            return in == null ? null : readDocument(in);
        } catch (IOException | RuntimeException ignored) {
            return null;
        }
    }

    private static String readDocument(InputStream in) throws IOException {
        ByteArrayOutputStream buffer = new ByteArrayOutputStream();
        byte[] bytes = new byte[8192];
        int count;
        while ((count = in.read(bytes)) != -1) {
            if (buffer.size() + count > MAX_BACKUP_BYTES) throw new IOException("Contact folders backup too large");
            buffer.write(bytes, 0, count);
        }
        return new String(buffer.toByteArray(), StandardCharsets.UTF_8);
    }

    private static final class AssignmentPage extends ContactFolderPage {
        private final long userId;
        private final Runnable onChanged;
        private final LinkedHashSet<Long> selected = new LinkedHashSet<>();

        AssignmentPage(int account, long userId, Runnable onChanged) {
            super(account);
            this.userId = userId;
            this.onChanged = onChanged;
        }

        @Override
        protected void onFoldersLoaded() {
            for (WegramContactFolders.Folder folder : folders) {
                if (folder.userIds.contains(userId)) selected.add(folder.id);
            }
        }

        @Override
        protected CharSequence getTitle() {
            return text(R.string.WgContactFolderAssign);
        }

        @Override
        protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
            int id = 100;
            for (WegramContactFolders.Folder folder : folders) {
                UItem item = UItem.asCheck(id++, folder.name).setChecked(selected.contains(folder.id));
                item.object = folder;
                items.add(item);
            }
            if (!folders.isEmpty()) {
                items.add(UItem.asShadow(null));
            }
            if (foldersLoaded) {
                items.add(UItem.asButton(1, getString(R.string.Save)).accent());
                items.add(UItem.asShadow(null));
            }
        }

        @Override
        protected void onClick(UItem item, View view, int position, float x, float y) {
            if (!store.isActive()) return;
            if (item.id == 1) {
                LinkedHashSet<Long> selection = new LinkedHashSet<>(selected);
                saveOperation(() -> store.setFoldersForMember(userId, selection), saved -> {
                    if (saved) {
                        if (onChanged != null) onChanged.run();
                        finishFragment();
                    } else showError();
                });
            } else if (item.object instanceof WegramContactFolders.Folder) {
                long id = ((WegramContactFolders.Folder) item.object).id;
                if (!selected.add(id)) selected.remove(id);
                refreshRows();
            }
        }
    }

    private static final class MembersPage extends ContactFolderPage {
        private final long folderId;
        private final LinkedHashSet<Long> selected = new LinkedHashSet<>();
        private final ArrayList<TLRPC.User> contacts = new ArrayList<>();
        private final ArrayList<TLRPC.User> privateChats = new ArrayList<>();
        private final ArrayList<Long> missing = new ArrayList<>();
        private String query = "";

        MembersPage(int account, long folderId) {
            super(account);
            this.folderId = folderId;
        }

        @Override
        protected void onFoldersLoaded() {
            WegramContactFolders.Folder folder = findLoadedFolder(folderId);
            if (folder == null) {
                finishFragment();
                return;
            }
            selected.addAll(folder.userIds);
            updateCandidates();
            loadUnavailableMembers(selected, () -> {
                updateCandidates();
                refreshRows();
            });
        }

        private void updateCandidates() {
            contacts.clear();
            privateChats.clear();
            missing.clear();
            LinkedHashMap<Long, TLRPC.User> users = new LinkedHashMap<>();
            for (TLRPC.TL_contact contact : getContactsController().contacts) addUser(users, contact.user_id);
            contacts.addAll(users.values());
            for (TLRPC.Dialog dialog : getMessagesController().getAllDialogs()) {
                if (DialogObject.isUserDialog(dialog.id)) addUser(users, dialog.id);
            }
            for (long id : selected) addUser(users, id);
            LinkedHashSet<Long> listedContacts = new LinkedHashSet<>();
            for (TLRPC.User user : contacts) listedContacts.add(user.id);
            for (TLRPC.User user : users.values()) {
                if (!listedContacts.contains(user.id)) privateChats.add(user);
            }
            for (long id : selected) {
                if (!users.containsKey(id)) missing.add(id);
            }
            Locale locale = LocaleController.getInstance().getCurrentLocale();
            Collator collator = Collator.getInstance(locale != null ? locale : Locale.getDefault());
            contacts.sort((left, right) -> collator.compare(UserObject.getUserName(left), UserObject.getUserName(right)));
            privateChats.sort((left, right) -> collator.compare(UserObject.getUserName(left), UserObject.getUserName(right)));
        }

        private void addUser(LinkedHashMap<Long, TLRPC.User> users, long id) {
            if (!store.isMemberId(id) || users.containsKey(id)) return;
            TLRPC.User user = getMessagesController().getUser(id);
            if (store.canAssign(user)) users.put(id, user);
        }

        @Override
        public View createView(Context context) {
            View view = super.createView(context);
            SimpleActionBarMenu menu = simpleActionBar.createMenu();
            ActionBarMenuItem search = menu.addItem(1, R.drawable.outline_header_search);
            search.setIsSearchField(true).setActionBarMenuItemSearchListener(new ActionBarMenuItem.ActionBarMenuItemSearchListener() {
                @Override
                public void onTextChanged(EditText editText) {
                    query = editText.getText().toString().trim().toLowerCase(Locale.ROOT);
                    refreshRows();
                }

                @Override
                public void onSearchCollapse() {
                    query = "";
                    refreshRows();
                }
            });
            search.setSearchFieldHint(getString(R.string.Search));
            search.setContentDescription(getString(R.string.Search));
            menu.addItem(2, R.drawable.ic_ab_done).setContentDescription(getString(R.string.Save));
            simpleActionBar.setActionBarMenuOnItemClick(new ActionBar.ActionBarMenuOnItemClick() {
                @Override
                public void onItemClick(int id) {
                    if (id == -1) finishFragment();
                    else if (id == 2) saveMembers();
                }
            });
            return view;
        }

        @Override
        public boolean onBackPressed(boolean invoked) {
            if (simpleActionBar != null && simpleActionBar.isSearchFieldVisible()) {
                if (invoked) simpleActionBar.closeSearchField();
                return false;
            }
            return super.onBackPressed(invoked);
        }

        @Override
        protected CharSequence getTitle() {
            return text(R.string.WgContactFolderMembers);
        }

        @Override
        protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
            if (!foldersLoaded) return;
            int next = addMembers(items, contacts, getString(R.string.Contacts), 100);
            next = addMembers(items, privateChats, text(R.string.WgContactFolderPrivateChats), next);
            if (query.isEmpty() && !missing.isEmpty()) {
                if (!items.isEmpty()) items.add(UItem.asShadow(null));
                items.add(UItem.asHeader(text(R.string.WgContactFolderUnavailable)));
                for (long id : missing) {
                    UItem row = UItem.asCheck(next++, Long.toString(id)).setChecked(selected.contains(id));
                    row.object = id;
                    items.add(row);
                }
            }
            if (items.isEmpty()) {
                items.add(UItem.asShadow(text(R.string.WgContactFolderEmpty)));
            } else {
                items.add(UItem.asShadow(null));
            }
            if (query.isEmpty()) {
                items.add(UItem.asButton(1, getString(R.string.Save)).accent());
                items.add(UItem.asShadow(null));
            }
        }

        private int addMembers(ArrayList<UItem> items, List<TLRPC.User> candidates, String header, int next) {
            boolean addedHeader = false;
            String usernameQuery = query.startsWith("@") ? query.substring(1) : query;
            for (TLRPC.User user : candidates) {
                if (!store.canAssign(getMessagesController().getUser(user.id))) continue;
                String username = UserObject.getPublicUsername(user);
                if (!query.isEmpty() && !UserObject.getUserName(user).toLowerCase(Locale.ROOT).contains(query)
                        && (username == null || usernameQuery.isEmpty() || !username.toLowerCase(Locale.ROOT).contains(usernameQuery))) continue;
                if (!addedHeader) {
                    if (!items.isEmpty()) items.add(UItem.asShadow(null));
                    items.add(UItem.asHeader(header));
                    addedHeader = true;
                }
                items.add(UItem.asUserCheckbox(next++, user).setChecked(selected.contains(user.id)));
            }
            return next;
        }

        @Override
        protected void onClick(UItem item, View view, int position, float x, float y) {
            if (!store.isActive()) return;
            if (item.id == 1) {
                saveMembers();
                return;
            }
            if (item.object instanceof TLRPC.User) {
                long id = ((TLRPC.User) item.object).id;
                if (!selected.remove(id) && store.canAssign(getMessagesController().getUser(id))) selected.add(id);
                refreshRows();
            } else if (item.object instanceof Long) {
                Long id = (Long) item.object;
                if (!selected.add(id)) selected.remove(id);
                refreshRows();
            }
        }

        private void saveMembers() {
            if (!foldersLoaded) return;
            LinkedHashSet<Long> selection = new LinkedHashSet<>(selected);
            saveOperation(() -> {
                WegramContactFolders.Folder folder = store.getFolder(folderId);
                return folder != null && store.updateFolder(folderId, folder.name, selection);
            }, saved -> {
                if (saved) finishFragment(); else showError();
            });
        }
    }
}

abstract class ContactFolderPage extends UniversalFragment implements NotificationCenter.NotificationCenterDelegate {

    protected final WegramContactFolders store;
    protected List<WegramContactFolders.Folder> folders = Collections.emptyList();
    protected boolean foldersLoaded;
    protected boolean animateFolderRows = true;
    private boolean mutationInProgress;
    private final LinkedHashSet<Long> requestedMembers = new LinkedHashSet<>();

    ContactFolderPage(int account) {
        setCurrentAccount(account);
        store = WegramContactFolders.forAccount(account);
    }

    @Override
    public boolean onFragmentCreate() {
        if (store == null || !store.isActive() || !super.onFragmentCreate()) return false;
        getNotificationCenter().addObserver(this, NotificationCenter.appDidLogout);
        return true;
    }

    @Override
    public void onFragmentDestroy() {
        getNotificationCenter().removeObserver(this, NotificationCenter.appDidLogout);
        super.onFragmentDestroy();
    }

    @Override
    public void onResume() {
        super.onResume();
        if (!store.isActive()) finishFragment(); else reloadFolders();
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
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.appDidLogout && account == currentAccount) finishFragment();
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }

    protected String text(int resource) {
        return WegramUi.text(getContext(), resource);
    }

    protected void refreshRows() {
        refreshRows(animateFolderRows);
    }

    protected void refreshRows(boolean animated) {
        if (listView != null && store != null && store.isActive()) listView.adapter.update(animated);
    }

    protected boolean canShowResult() {
        return !isFinished && getContext() != null && store.isActive();
    }

    protected void reloadFolders() {
        store.loadFolders(snapshot -> {
            if (!canShowResult()) return;
            if (snapshot == null) {
                showError();
                return;
            }
            folders = snapshot;
            if (!foldersLoaded) {
                foldersLoaded = true;
                onFoldersLoaded();
            }
            if (!isFinished) refreshRows();
            animateFolderRows = true;
        });
    }

    protected void onFoldersLoaded() {
    }

    protected WegramContactFolders.Folder findLoadedFolder(long id) {
        for (WegramContactFolders.Folder folder : folders) {
            if (folder.id == id) return folder;
        }
        return null;
    }

    protected void saveOperation(Supplier<Boolean> operation, Utilities.Callback<Boolean> completion) {
        if (mutationInProgress || !canShowResult()) return;
        mutationInProgress = true;
        store.runAsync(operation, saved -> {
            mutationInProgress = false;
            if (canShowResult()) completion.run(saved);
        });
    }

    protected void loadUnavailableMembers(Iterable<Long> memberIds, Runnable callback) {
        ArrayList<Long> missing = new ArrayList<>();
        for (long id : memberIds) {
            if (store.isMemberId(id) && getMessagesController().getUser(id) == null && requestedMembers.add(id)) missing.add(id);
        }
        if (missing.isEmpty()) return;
        getMessagesStorage().getStorageQueue().postRunnable(() -> {
            ArrayList<TLRPC.User> loaded = getMessagesStorage().getUsers(missing);
            AndroidUtilities.runOnUIThread(() -> {
                if (isFinished || !store.isActive()) return;
                getMessagesController().putUsers(loaded, true);
                callback.run();
            });
        });
    }

    protected void showError() {
        if (getContext() != null && !isFinished) showDialog(new AlertDialog.Builder(getContext(), getResourceProvider())
                .setMessage(text(R.string.WgContactFolderSaveError)).setPositiveButton(getString(R.string.OK), null).create());
    }
}
