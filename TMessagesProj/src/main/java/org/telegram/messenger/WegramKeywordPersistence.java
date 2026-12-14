package org.telegram.messenger;

import android.content.SharedPreferences;

import java.util.HashMap;
import java.util.Map;
import java.util.function.BooleanSupplier;

/** Confirms the durable result of a keyword settings write on the owning storage queue. */
public final class WegramKeywordPersistence {
    public enum Result { SAVED, FAILED, UNKNOWN, STALE }

    private static final String WRITE_MARKER = "wegram_keyword_disk_write";

    static final class ReadFence<T> {
        record Stamp<T>(T previous) {}

        // Keep stamps only while there is an in-flight reader or writer. The owner, rather
        // than the slot, identifies the preferences file across account re-login.
        private final Map<Long, Owner> active = new HashMap<>();

        synchronized Owner acquire(long ownerId) {
            Owner owner = active.computeIfAbsent(ownerId, Owner::new);
            owner.users++;
            return owner;
        }

        final class Owner implements AutoCloseable {
            private final long id;
            private int users;
            private volatile Stamp<T> stamp = new Stamp<>(null);

            private Owner(long id) {
                this.id = id;
            }

            Stamp<T> current() {
                return stamp;
            }

            void begin(T previous) {
                stamp = new Stamp<>(previous);
            }

            void end() {
                stamp = new Stamp<>(null);
            }

            @Override
            public void close() {
                synchronized (ReadFence.this) {
                    if (--users == 0) {
                        active.remove(id);
                    }
                }
            }
        }
    }

    private WegramKeywordPersistence() {}

    static Result save(SharedPreferences preferences, SharedPreferences.Editor next,
            SharedPreferences.Editor previous, BooleanSupplier active) {
        if (!active.getAsBoolean()) return Result.STALE;
        if (commit(preferences, next) && active.getAsBoolean()) return Result.SAVED;

        // SharedPreferences can update its in-memory values even when commit returns false.
        // Only a successful disk write of the previous values confirms that they were restored.
        boolean restored = commit(preferences, previous);
        if (!active.getAsBoolean()) return Result.STALE;
        return restored ? Result.FAILED : Result.UNKNOWN;
    }

    private static boolean commit(SharedPreferences preferences, SharedPreferences.Editor values) {
        try {
            // Force a write even when the in-memory values already match, including on older Android versions.
            boolean marker = !preferences.getBoolean(WRITE_MARKER, false);
            return values.putBoolean(WRITE_MARKER, marker).commit();
        } catch (RuntimeException error) {
            return false;
        }
    }
}
