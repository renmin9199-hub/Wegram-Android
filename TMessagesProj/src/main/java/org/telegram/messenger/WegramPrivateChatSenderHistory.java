package org.telegram.messenger;

import org.telegram.tgnet.TLObject;
import org.telegram.tgnet.TLRPC;

import java.util.HashSet;
import java.util.Set;

/** Reads Telegram's provenance flags without changing its automatic response or send flows. */
final class WegramPrivateChatSenderHistory {
    static final int MAX_REMOTE_MESSAGES = 64;

    enum Evidence { AUTOMATED, MANUAL, UNKNOWN, NOT_OUTGOING }

    private WegramPrivateChatSenderHistory() {
    }

    static Evidence classify(TLRPC.Message message, boolean authoritative) {
        if (message == null || message instanceof TLRPC.TL_messageEmpty) {
            return Evidence.UNKNOWN;
        }
        if (!message.out || message instanceof TLRPC.TL_messageService) {
            return Evidence.NOT_OUTGOING;
        }
        if (message instanceof TLRPC.TL_message && (message.offline || message.via_business_bot_id != 0)) {
            return Evidence.AUTOMATED;
        }
        if (authoritative && message.getClass() == TLRPC.TL_message.class && message.id > 0 && message.send_state == 0
                && !message.legacy && message.guestchat_via_from == null && message.peer_id instanceof TLRPC.TL_peerUser) {
            // A manually selected quick reply, inline-bot result or scheduled send can still be user initiated.
            return Evidence.MANUAL;
        }
        return Evidence.UNKNOWN;
    }

    /** Returns the proven automatic outgoing IDs only when the complete private history was inspected. */
    static Set<Integer> verifyRemote(TLObject response, long owner, long peer, int triggerId) {
        if (!(response instanceof TLRPC.messages_Messages)) {
            return null;
        }
        TLRPC.messages_Messages history = (TLRPC.messages_Messages) response;
        if (history.messages == null || history.messages.size() > MAX_REMOTE_MESSAGES) {
            return null;
        }
        if (!(history instanceof TLRPC.TL_messages_messages)
                && (!(history instanceof TLRPC.TL_messages_messagesSlice) || history.inexact
                    || history.count != history.messages.size())) {
            return null;
        }
        Set<Integer> automated = new HashSet<>();
        Set<Integer> seenIds = new HashSet<>();
        boolean foundIncoming = false;
        for (TLRPC.Message message : history.messages) {
            Evidence evidence = classify(message, true);
            if (evidence == Evidence.UNKNOWN || evidence == Evidence.MANUAL || message.id <= 0 || !seenIds.add(message.id)) {
                return null;
            }
            if (message.peer_id == null || !(message.peer_id instanceof TLRPC.TL_peerUser)
                    || message.peer_id.user_id != peer && (message.peer_id.user_id != owner
                    || !(message.from_id instanceof TLRPC.TL_peerUser) || message.from_id.user_id != peer)) {
                return null;
            }
            if (evidence == Evidence.AUTOMATED) {
                automated.add(message.id);
            } else if (message.id == triggerId && !message.out && message instanceof TLRPC.TL_message) {
                foundIncoming = true;
            }
        }
        return foundIncoming ? automated : null;
    }

    /** A follow-up lookup proves only the explicitly requested late outgoing rows. */
    static Set<Integer> verifyExactAutomated(TLObject response, long peer, Set<Integer> requested) {
        if (!(response instanceof TLRPC.messages_Messages) || requested.isEmpty() || requested.size() > MAX_REMOTE_MESSAGES) {
            return null;
        }
        TLRPC.messages_Messages result = (TLRPC.messages_Messages) response;
        if (result.messages == null || result.messages.size() != requested.size() || result.inexact) {
            return null;
        }
        Set<Integer> verified = new HashSet<>();
        for (TLRPC.Message message : result.messages) {
            if (classify(message, true) != Evidence.AUTOMATED || message.id <= 0
                    || !(message.peer_id instanceof TLRPC.TL_peerUser) || message.peer_id.user_id != peer
                    || !requested.contains(message.id) || !verified.add(message.id)) {
                return null;
            }
        }
        return verified;
    }
}
