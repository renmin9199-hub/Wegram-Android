/* SPDX-License-Identifier: GPL-2.0-or-later */

package org.telegram.ui.Components;

import android.os.Bundle;
import android.view.View;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.MessagesStorage;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.UserObject;
import org.telegram.messenger.Utilities;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLObject;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.ActionBarMenuItem;
import org.telegram.ui.ActionBar.ActionBarMenuSubItem;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.BottomSheet;
import org.telegram.ui.ChatActivity;
import org.telegram.ui.LaunchActivity;
import org.telegram.utils.localization.WegramStrings;

import java.util.regex.Pattern;

final class WegramPackClone {
    static final int MENU_ID = 6;
    private static final String BOT_USERNAME = "sticopybot";
    private static final long RESOLVE_TIMEOUT_MS = 15_000;
    private static final Pattern PUBLIC_SHORT_NAME = Pattern.compile("[A-Za-z0-9_]{1,64}");

    private ResolveRequest pending;

    private final class ResolveRequest implements View.OnAttachStateChangeListener {
        final ConnectionsManager connections;
        final View container;
        Runnable timeout;
        int token;
        boolean cancelled;

        ResolveRequest(ConnectionsManager connections, View container) {
            this.connections = connections;
            this.container = container;
        }

        @Override
        public void onViewAttachedToWindow(View view) {
        }

        @Override
        public void onViewDetachedFromWindow(View view) {
            if (pending == this) {
                cancel();
            }
        }
    }

    static String exportLink(int account, TLRPC.StickerSet set) {
        return "https://" + MessagesController.getInstance(account).linkPrefix
                + (set.emojis ? "/addemoji/" : "/addstickers/") + set.short_name;
    }

    static void addOption(ActionBarMenuItem menu, boolean emoji) {
        menu.addSubItem(MENU_ID, R.drawable.msg_copy,
                WegramStrings.getString(menu.getContext(), label(emoji)));
        menu.hideSubItem(MENU_ID);
    }

    static void updateOption(ActionBarMenuItem menu, BaseFragment owner, int account, TLRPC.StickerSet set) {
        boolean visible = hasPublicLink(set) && findChatHost(owner, account) != null;
        if (visible && menu.getSubItem(MENU_ID) instanceof ActionBarMenuSubItem item) {
            item.setText(WegramStrings.getString(menu.getContext(), label(set.emojis)));
        }
        menu.setSubItemShown(MENU_ID, visible);
    }

    void open(BottomSheet preview, BaseFragment owner, int account, TLRPC.StickerSet set,
              Runnable onCloseByLink) {
        if (pending != null || !hasPublicLink(set) || preview.isDismissed() || !preview.attachedToParent()) {
            return;
        }
        BaseFragment host = findChatHost(owner, account);
        if (host == null) {
            return;
        }
        UserConfig config = UserConfig.getInstance(account);
        long userId = config.getClientUserId();
        long session = config.getLocalDataSession(userId);
        if (session == 0) {
            return;
        }
        MessagesController controller = MessagesController.getInstance(account);
        String link = exportLink(account, set);
        Utilities.Callback<TLRPC.User> openChat = bot -> {
            if (!canContinue(preview, owner, host, account, config, userId, session)) {
                return;
            }
            Bundle args = new Bundle();
            args.putLong("user_id", bot.id);
            args.putString("start_text", link);
            if (!controller.checkCanOpenChat(args, host)) {
                return;
            }
            ChatActivity chat = new ChatActivity(args);
            chat.setCurrentAccount(account);
            if (onCloseByLink != null) {
                onCloseByLink.run();
            }
            preview.dismiss();
            host.presentFragment(chat);
        };
        TLObject cached = controller.getUserOrChat(BOT_USERNAME);
        if (cached instanceof TLRPC.User user && isCloneBot(user)) {
            openChat.run(user);
            return;
        }

        // A shared resolver can hold other consumers for the same username. Own this
        // request so dismissing the preview cancels only its own lookup.
        ResolveRequest request = new ResolveRequest(ConnectionsManager.getInstance(account), preview.getContainer());
        pending = request;
        request.timeout = () -> {
            if (pending != request) {
                return;
            }
            cancel();
            if (canContinue(preview, owner, host, account, config, userId, session)) {
                showUnavailable(preview);
            }
        };
        request.container.addOnAttachStateChangeListener(request);
        TLRPC.TL_contacts_resolveUsername resolve = new TLRPC.TL_contacts_resolveUsername();
        resolve.username = BOT_USERNAME;
        int token = request.connections.sendRequest(resolve, (response, error) -> AndroidUtilities.runOnUIThread(() -> {
            if (pending != request) {
                return;
            }
            takePending();
            if (!canContinue(preview, owner, host, account, config, userId, session)) {
                return;
            }
            if (error == null && response instanceof TLRPC.TL_contacts_resolvedPeer result
                    && result.peer instanceof TLRPC.TL_peerUser) {
                for (TLRPC.User bot : result.users) {
                    if (bot.id == result.peer.user_id && isCloneBot(bot)) {
                        controller.putUsers(result.users, false);
                        controller.putChats(result.chats, false);
                        MessagesStorage.getInstance(account).putUsersAndChats(result.users, result.chats, false, true);
                        openChat.run(bot);
                        return;
                    }
                }
            }
            showUnavailable(preview);
        }), ConnectionsManager.RequestFlagFailOnServerErrors);
        if (pending == request) {
            request.token = token;
            AndroidUtilities.runOnUIThread(request.timeout, RESOLVE_TIMEOUT_MS);
        } else if (request.cancelled && token != 0) {
            request.connections.cancelRequest(token, true);
        }
    }

    void cancel() {
        ResolveRequest request = takePending();
        if (request != null) {
            request.cancelled = true;
            if (request.token != 0) {
                request.connections.cancelRequest(request.token, true);
            }
        }
    }

    private ResolveRequest takePending() {
        ResolveRequest request = pending;
        if (request != null) {
            pending = null;
            AndroidUtilities.cancelRunOnUIThread(request.timeout);
            request.container.removeOnAttachStateChangeListener(request);
        }
        return request;
    }

    private static boolean canContinue(BottomSheet preview, BaseFragment owner, BaseFragment host, int account,
                                       UserConfig config, long userId, long session) {
        return !preview.isDismissed() && preview.attachedToParent() && findChatHost(owner, account) == host
                && config.getLocalDataSession(userId) == session;
    }

    private static void showUnavailable(BottomSheet preview) {
        BulletinFactory.of(preview.getContainer(), preview.getResourcesProvider()).createErrorBulletin(
                WegramStrings.getString(preview.getContext(), R.string.WgPackCloneUnavailable)).show();
    }

    private static BaseFragment findChatHost(BaseFragment owner, int account) {
        if (account != UserConfig.selectedAccount || owner != null && owner.getCurrentAccount() != account) {
            return null;
        }
        BaseFragment host = LaunchActivity.getSafeLastFragment();
        if (host == null || host.isFinished || host.getCurrentAccount() != account || host.getParentActivity() == null) {
            return null;
        }
        if (isProtectedChat(owner) || isProtectedChat(host)) {
            return null;
        }
        return host;
    }

    private static boolean isProtectedChat(BaseFragment fragment) {
        return fragment instanceof ChatActivity chat
                && (chat.getCurrentEncryptedChat() != null || chat.isPeerNoForwards());
    }

    private static boolean hasPublicLink(TLRPC.StickerSet set) {
        return set != null && set.short_name != null && PUBLIC_SHORT_NAME.matcher(set.short_name).matches();
    }

    private static boolean isCloneBot(TLRPC.User user) {
        return user != null && user.id > 0 && user.bot && !user.min && !UserObject.isDeleted(user)
                && UserObject.hasPublicUsername(user, BOT_USERNAME);
    }

    private static int label(boolean emoji) {
        return emoji ? R.string.WgCloneEmojiPack : R.string.WgCloneStickerPack;
    }
}
