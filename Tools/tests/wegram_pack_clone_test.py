#!/usr/bin/env python3
"""Test the production sticker and emoji clone entry with deterministic UI and RPC doubles."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile


FIXTURE = r"""
import java.util.*;
import java.util.regex.Pattern;

public final class CloneFixture {
    static class R {
        static class drawable { static final int msg_copy = 1; }
        static class string {
            static final int WgCloneEmojiPack = 2, WgCloneStickerPack = 3, WgPackCloneUnavailable = 4;
        }
    }
    static class TLObject {}
    static class TLRPC {
        static class StickerSet { String short_name = "Pack_Name_42"; boolean emojis; }
        static class User extends TLObject { long id = 42; String username = "sticopybot"; boolean bot = true, min; }
        static class TL_contacts_resolveUsername extends TLObject { String username; }
        static class Peer { long user_id = 42; }
        static class TL_peerUser extends Peer {}
        static class TL_contacts_resolvedPeer extends TLObject {
            Peer peer = new TL_peerUser();
            List<User> users = List.of(new User());
            List<Object> chats = List.of();
        }
    }
    static class Utilities { interface Callback<T> { void run(T value); } }
    static class UserObject {
        static boolean isDeleted(TLRPC.User user) { return false; }
        static boolean hasPublicUsername(TLRPC.User user, String username) { return username.equals(user.username); }
    }
    static class UserConfig {
        static int selectedAccount;
        static UserConfig instance;
        long owner = 10, session = 55;
        static UserConfig getInstance(int account) { return instance; }
        long getClientUserId() { return owner; }
        long getLocalDataSession(long userId) { return userId == owner ? session : 0; }
    }
    static class MessagesController {
        static MessagesController instance;
        String linkPrefix = "t.me";
        TLRPC.User cached;
        int stored;
        static MessagesController getInstance(int account) { return instance; }
        TLObject getUserOrChat(String username) { return cached; }
        boolean checkCanOpenChat(Bundle args, BaseFragment host) { return true; }
        void putUsers(List<TLRPC.User> users, boolean fromCache) { stored++; }
        void putChats(List<?> chats, boolean fromCache) {}
    }
    static class MessagesStorage {
        static MessagesStorage getInstance(int account) { return new MessagesStorage(); }
        void putUsersAndChats(List<TLRPC.User> users, List<?> chats, boolean transaction, boolean queued) {}
    }
    static class AndroidUtilities {
        static final Map<Runnable, Long> timers = new LinkedHashMap<>();
        static void runOnUIThread(Runnable work) { work.run(); }
        static void runOnUIThread(Runnable work, long delay) { timers.put(work, delay); }
        static void cancelRunOnUIThread(Runnable work) { timers.remove(work); }
        static void expire() { for (Runnable work : List.copyOf(timers.keySet())) work.run(); }
    }
    static class ConnectionsManager {
        static final int RequestFlagFailOnServerErrors = 1;
        static ConnectionsManager instance;
        static ConnectionsManager getInstance(int account) { return instance; }
        interface Delegate { void run(TLObject result, Object error); }
        final Map<Integer, Delegate> callbacks = new HashMap<>();
        final List<Integer> cancelled = new ArrayList<>();
        int sent;
        Runnable onSubmit;
        int sendRequest(TLRPC.TL_contacts_resolveUsername request, Delegate delegate, int flags) {
            check("sticopybot".equals(request.username), "only the clone bot is resolved");
            int token = ++sent;
            callbacks.put(token, delegate);
            if (onSubmit != null) onSubmit.run();
            return token;
        }
        void cancelRequest(int token, boolean notifyServer) { cancelled.add(token); }
        void finish(int token) { callbacks.get(token).run(new TLRPC.TL_contacts_resolvedPeer(), null); }
        void fail(int token) { callbacks.get(token).run(null, new Object()); }
    }
    static class View {
        interface OnAttachStateChangeListener {
            void onViewAttachedToWindow(View view);
            void onViewDetachedFromWindow(View view);
        }
        final List<OnAttachStateChangeListener> listeners = new ArrayList<>();
        boolean attached = true;
        void addOnAttachStateChangeListener(OnAttachStateChangeListener listener) { listeners.add(listener); }
        void removeOnAttachStateChangeListener(OnAttachStateChangeListener listener) { listeners.remove(listener); }
        void detach() {
            attached = false;
            for (OnAttachStateChangeListener listener : List.copyOf(listeners)) listener.onViewDetachedFromWindow(this);
        }
    }
    static class BottomSheet {
        final View container = new View();
        boolean dismissed;
        boolean isDismissed() { return dismissed; }
        boolean attachedToParent() { return container.attached; }
        View getContainer() { return container; }
        Object getResourcesProvider() { return null; }
        Object getContext() { return this; }
        void dismiss() { dismissed = true; container.detach(); }
    }
    static class BaseFragment {
        int account = 1, opened;
        boolean isFinished;
        ChatActivity presented;
        int getCurrentAccount() { return account; }
        Object getParentActivity() { return this; }
        void presentFragment(ChatActivity chat) { opened++; presented = chat; }
    }
    static class ChatActivity extends BaseFragment {
        final Bundle arguments;
        boolean blocked;
        ChatActivity(Bundle arguments) { this.arguments = arguments; }
        void setCurrentAccount(int account) { this.account = account; }
        Object getCurrentEncryptedChat() { return null; }
        boolean isPeerNoForwards() { return blocked; }
    }
    static class LaunchActivity {
        static BaseFragment host;
        static BaseFragment getSafeLastFragment() { return host; }
    }
    static class Bundle extends HashMap<String, Object> {
        void putLong(String key, long value) { put(key, value); }
        void putString(String key, String value) { put(key, value); }
    }
    static class BulletinFactory {
        static int errors;
        static BulletinFactory of(View container, Object resources) { return new BulletinFactory(); }
        BulletinFactory createErrorBulletin(String text) { return this; }
        void show() { errors++; }
    }
    static class WegramStrings { static String getString(Object context, int resource) { return String.valueOf(resource); } }
    static class ActionBarMenuItem {
        final ActionBarMenuSubItem item = new ActionBarMenuSubItem();
        Object getContext() { return this; }
        Object getSubItem(int id) { return item; }
        void addSubItem(int id, int icon, String title) { item.setText(title); }
        void hideSubItem(int id) { setSubItemShown(id, false); }
        void setSubItemShown(int id, boolean visible) { item.visible = visible; }
    }
    static class ActionBarMenuSubItem {
        String label;
        boolean visible;
        void setText(String text) { label = text; }
    }

    /* PRODUCTION */

    final WegramPackClone entry = new WegramPackClone();
    final BottomSheet preview = new BottomSheet();
    final TLRPC.StickerSet pack = new TLRPC.StickerSet();
    final ConnectionsManager network = new ConnectionsManager();
    final ChatActivity host = new ChatActivity(new Bundle());
    final MessagesController controller = new MessagesController();
    int closed;
    CloneFixture() {
        AndroidUtilities.timers.clear();
        ConnectionsManager.instance = network;
        MessagesController.instance = controller;
        LaunchActivity.host = host;
        UserConfig.instance = new UserConfig();
        UserConfig.selectedAccount = host.account;
        BulletinFactory.errors = 0;
    }
    void open() { entry.open(preview, host, 1, pack, () -> closed++); }
    static void check(boolean value, String description) {
        if (!value) throw new AssertionError(description);
    }
    void expectChat(String kind) {
        check(preview.isDismissed() && closed == 1 && host.opened == 1, "one navigation");
        ChatActivity chat = host.presented;
        check(chat.account == 1 && chat.arguments.equals(Map.of("user_id", 42L,
                "start_text", "https://t.me/" + kind + "/Pack_Name_42")), "account and manual-only prefill");
        check(AndroidUtilities.timers.isEmpty() && preview.container.listeners.isEmpty(), "lookup cleanup");
    }
    static void duplicateAndTimeout() {
        CloneFixture fixture = new CloneFixture();
        fixture.open();
        fixture.open();
        check(fixture.network.sent == 1
                && List.copyOf(AndroidUtilities.timers.values()).equals(List.of(15_000L)), "one lookup and timeout");
        AndroidUtilities.expire();
        AndroidUtilities.expire();
        check(fixture.network.cancelled.equals(List.of(1)) && BulletinFactory.errors == 1, "one timeout result");
        fixture.open();
        fixture.network.finish(1);
        check(fixture.host.opened == 0 && fixture.network.sent == 2, "old reply cannot displace retry");
        fixture.network.finish(2);
        fixture.network.finish(2);
        fixture.expectChat("addstickers");
    }
    static void dismissalAndContext() {
        for (int scenario = 0; scenario < 6; scenario++) {
            CloneFixture fixture = new CloneFixture();
            fixture.open();
            switch (scenario) {
                case 0 -> fixture.entry.cancel();
                case 1 -> fixture.preview.container.detach();
                case 2 -> UserConfig.selectedAccount = 0;
                case 3 -> UserConfig.instance.session++;
                case 4 -> fixture.host.blocked = true;
                case 5 -> LaunchActivity.host = new BaseFragment();
            }
            fixture.network.finish(1);
            check(fixture.host.opened == 0 && fixture.controller.stored == 0 && BulletinFactory.errors == 0,
                    "closed or stale context " + scenario);
            check(fixture.network.cancelled.size() == (scenario < 2 ? 1 : 0)
                    && AndroidUtilities.timers.isEmpty() && fixture.preview.container.listeners.isEmpty(),
                    "cancelled or completed lookup released " + scenario);
        }
    }
    static void synchronousAndFailure() {
        CloneFixture cached = new CloneFixture();
        cached.pack.emojis = true;
        cached.controller.cached = new TLRPC.User();
        cached.open();
        cached.expectChat("addemoji");
        check(cached.network.sent == 0, "cache avoids a network request");

        CloneFixture sync = new CloneFixture();
        sync.network.onSubmit = () -> sync.network.finish(1);
        sync.open();
        sync.expectChat("addstickers");
        check(sync.network.cancelled.isEmpty(), "synchronous success leaves no request or timeout");

        CloneFixture detached = new CloneFixture();
        detached.network.onSubmit = detached.preview.container::detach;
        detached.open();
        check(detached.network.cancelled.equals(List.of(1)) && AndroidUtilities.timers.isEmpty(), "cancel before token is assigned");

        CloneFixture failure = new CloneFixture();
        failure.open();
        failure.network.fail(1);
        failure.network.fail(1);
        AndroidUtilities.expire();
        check(BulletinFactory.errors == 1 && failure.host.opened == 0, "failure reported once");
        failure.open();
        TLRPC.TL_contacts_resolvedPeer wrong = new TLRPC.TL_contacts_resolvedPeer();
        wrong.users.get(0).username = "anotherbot";
        failure.network.callbacks.get(2).run(wrong, null);
        check(failure.controller.stored == 0 && BulletinFactory.errors == 2, "bot identity verified before storage");
    }
    public static void main(String[] args) {
        duplicateAndTimeout();
        dismissalAndContext();
        synchronousAndFailure();
        System.out.println("PASS production pack clone request, cancellation, timeout, account and prefill");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    components = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram/ui/Components"
    source = (components / "WegramPackClone.java").read_text(encoding="utf-8")
    source = re.sub(r"(?m)^(?:package|import) .*;\n", "", source)
    source = source.replace("final class WegramPackClone", "static final class WegramPackClone")
    for alert in ("StickersAlert", "EmojiPacksAlert"):
        code = (components / f"{alert}.java").read_text(encoding="utf-8")
        assert "packClone.open(this," in code and "packClone.cancel();" in code.split("public void dismiss() {", 1)[1]
    with tempfile.TemporaryDirectory(prefix="wegram-pack-clone-") as directory:
        fixture = Path(directory) / "CloneFixture.java"
        fixture.write_text(FIXTURE.replace("/* PRODUCTION */", source), encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", directory, fixture], check=True, timeout=35)
        subprocess.run([args.java, "-cp", directory, "CloneFixture"], check=True, timeout=35)


if __name__ == "__main__":
    main()
