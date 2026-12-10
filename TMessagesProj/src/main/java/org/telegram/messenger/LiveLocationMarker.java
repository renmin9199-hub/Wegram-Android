/* SPDX-License-Identifier: GPL-2.0-or-later */

package org.telegram.messenger;

/** A restart hint for one authorization. The native database remains authoritative. */
final class LiveLocationMarker {
    private static final int PRESENT = 1;
    private static final int KNOWN = 2;
    private static final int STOP_REQUESTED = 4;

    final String session;
    private final int flags;

    private LiveLocationMarker(String session, int flags) {
        this.session = session;
        this.flags = flags;
    }

    static LiveLocationMarker unknown(String session) {
        return new LiveLocationMarker(session, 0);
    }

    static LiveLocationMarker forSession(String value, String session) {
        final LiveLocationMarker marker = decode(value);
        return marker != null && marker.session.equals(session) ? marker : unknown(session);
    }

    static LiveLocationMarker decode(String value) {
        if (value == null || value.length() < 3 || value.charAt(value.length() - 2) != ':') {
            return null;
        }
        final int flags = value.charAt(value.length() - 1) - '0';
        if (flags < 0 || flags > 7 || (flags & PRESENT) != 0 && (flags & KNOWN) == 0) {
            return null;
        }
        return new LiveLocationMarker(value.substring(0, value.length() - 2), flags);
    }

    String encode() {
        return session + ":" + flags;
    }

    boolean mayHaveRows() {
        return (flags & PRESENT) != 0;
    }

    boolean isKnownEmpty() {
        return (flags & (KNOWN | PRESENT)) == KNOWN;
    }

    boolean stopRequested() {
        return (flags & STOP_REQUESTED) != 0;
    }

    LiveLocationMarker requestStop() {
        return new LiveLocationMarker(session, flags | STOP_REQUESTED);
    }

    LiveLocationMarker withRows(boolean present) {
        return new LiveLocationMarker(session, present ? KNOWN | PRESENT | (flags & STOP_REQUESTED) : KNOWN);
    }
}
