/* SPDX-License-Identifier: GPL-2.0-or-later */
package org.telegram.messenger;

/** Strict account selection for an authenticated push payload. No selected-account fallback. */
public final class PushAccountRouter {
    private PushAccountRouter() {
    }

    public static long parseUserId(Object value) {
        final long userId;
        if (value instanceof Integer || value instanceof Long) {
            userId = ((Number) value).longValue();
        } else if (value instanceof String) {
            String text = (String) value;
            if (text.isEmpty() || text.length() > 19) {
                return 0;
            }
            for (int i = 0; i < text.length(); i++) {
                char c = text.charAt(i);
                if (c < '0' || c > '9') {
                    return 0;
                }
            }
            try {
                userId = Long.parseLong(text);
            } catch (NumberFormatException ignored) {
                return 0;
            }
        } else {
            return 0;
        }
        return userId > 0 ? userId : 0;
    }

    public static int findAccount(Object value) {
        long userId = parseUserId(value);
        if (userId == 0) {
            return -1;
        }
        for (int account = 0; account < UserConfig.MAX_ACCOUNT_COUNT; account++) {
            UserConfig config = UserConfig.getInstance(account);
            if (config.isClientActivated() && config.getClientUserId() == userId) {
                return account;
            }
        }
        return -1;
    }

    public static boolean isCurrent(int account, long userId, String sessionId) {
        if (!UserConfig.isValidAccount(account)) {
            return false;
        }
        UserConfig config = UserConfig.getInstance(account);
        return config.getClientUserId() == userId && config.getNotificationSessionId().equals(sessionId);
    }
}
