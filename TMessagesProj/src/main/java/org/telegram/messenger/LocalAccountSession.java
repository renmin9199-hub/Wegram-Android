package org.telegram.messenger;

/** An in-process account identity for callbacks. A reusable account slot alone is never an identity. */
public record LocalAccountSession(int account, long owner, long generation) {
    public static LocalAccountSession capture(int account) {
        if (account < 0 || account >= UserConfig.MAX_ACCOUNT_COUNT) return new LocalAccountSession(account, 0, 0);
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        return new LocalAccountSession(account, owner, config.getLocalDataSession(owner));
    }

    public boolean isCurrent() {
        return owner > 0 && generation != 0 && account >= 0 && account < UserConfig.MAX_ACCOUNT_COUNT
                && UserConfig.getInstance(account).getLocalDataSession(owner) == generation;
    }
}
