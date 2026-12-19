/* SPDX-License-Identifier: GPL-2.0-or-later */
package org.telegram.messenger;

import android.os.SystemClock;

import org.telegram.tgnet.TLRPC;
import org.telegram.tgnet.tl.TL_update;

import java.io.PrintWriter;
import java.util.ArrayDeque;

/** Opt-in, process-local timing for the Android activity dump. No message or account identifiers. */
public final class WegramPushObservation {
    private static volatile WegramPushObservation active;
    private final long started = SystemClock.elapsedRealtime();
    private final ArrayDeque<String> events = new ArrayDeque<>();

    private static WegramPushObservation current() {
        WegramPushObservation trace = active;
        if (trace != null && SystemClock.elapsedRealtime() - trace.started >= 90 * 60_000L) {
            synchronized (WegramPushObservation.class) {
                if (active == trace) active = null;
            }
            return null;
        }
        return trace;
    }

    private synchronized void add(int slot, String source, long elapsed) {
        if (elapsed < started || slot < 0 || slot >= UserConfig.MAX_ACCOUNT_COUNT) return;
        if (events.size() == 256) events.removeFirst();
        events.addLast(elapsed + " " + slot + " " + source);
    }

    static void fcm(int slot, long receivedAt) {
        WegramPushObservation trace = current();
        if (trace != null) trace.add(slot, "fcm", receivedAt);
    }

    public static long nativeStart() {
        return active == null ? 0 : SystemClock.elapsedRealtime();
    }

    public static void nativeUpdate(int slot, TLRPC.Updates batch, long receivedAt) {
        if (receivedAt == 0) return;
        WegramPushObservation trace = current();
        if (trace == null) return;
        if (batch instanceof TLRPC.TL_updateShortMessage && !batch.out) {
            trace.add(slot, "mtproto", receivedAt);
        } else if (batch instanceof TLRPC.TL_updateShort) {
            if (privateMessage(batch.update)) trace.add(slot, "mtproto", receivedAt);
        } else {
            for (TLRPC.Update update : batch.updates) {
                if (privateMessage(update)) trace.add(slot, "mtproto", receivedAt);
            }
        }
    }

    private static boolean privateMessage(TLRPC.Update update) {
        if (!(update instanceof TL_update.TL_updateNewMessage)) return false;
        TLRPC.Message message = ((TL_update.TL_updateNewMessage) update).message;
        return message != null && !message.out && message.peer_id instanceof TLRPC.TL_peerUser;
    }

    static void stop() {
        active = null;
    }

    public static void dump(PrintWriter out, String command) {
        if ("wegram-push-stop".equals(command)) {
            stop();
            out.println("WG_PUSH stopped");
            return;
        }
        if ("wegram-push-start".equals(command)) active = new WegramPushObservation();
        WegramPushObservation trace = current();
        out.println("WG_PUSH elapsed=" + SystemClock.elapsedRealtime() + " selected=" + UserConfig.selectedAccount
                + " service=" + BackgroundConnectionPolicy.isServiceEnabled()
                + " started=" + (trace == null ? 0 : trace.started));
        for (int slot : UserConfig.getActivatedAccounts()) {
            out.println("WG_SLOT " + slot + " enabled=" + PushListenerController.allowsPushRegistration(slot)
                    + " ready=" + PushListenerController.isFirebaseReady(slot)
                    + " native=" + BackgroundConnectionPolicy.shouldUseNativePushConnection(slot));
        }
        if (trace != null) {
            synchronized (trace) {
                for (String event : trace.events) out.println("WG_EVENT " + event);
            }
        }
    }
}
