/* SPDX-License-Identifier: GPL-2.0-or-later */
package org.telegram.messenger;

import java.util.Objects;

/** Tracks device availability and server acknowledgements for the process's current FCM token. */
final class FirebasePushState {
    private final Registration[] registrations;
    private boolean servicesAvailable;
    private String token;
    private long generation;

    FirebasePushState(int accounts) {
        registrations = new Registration[accounts];
    }

    synchronized void setServicesAvailable(boolean available) {
        if (servicesAvailable == available) {
            return;
        }
        servicesAvailable = available;
        if (!available) {
            token = null;
            generation++;
        }
    }

    synchronized long setToken(String token) {
        String availableToken = servicesAvailable && token != null && !token.isEmpty() ? token : null;
        if (!Objects.equals(this.token, availableToken)) {
            this.token = availableToken;
            generation++;
        }
        return availableToken != null ? generation : 0;
    }

    synchronized long generationFor(String token) {
        return servicesAvailable && this.token != null && this.token.equals(token) ? generation : 0;
    }

    synchronized boolean isReady(int account, long owner, long session) {
        if (!validAccount(account) || owner <= 0 || session <= 0 || token == null) {
            return false;
        }
        Registration registration = registrations[account];
        return registration != null && registration.generation == generation
                && registration.owner == owner && registration.session == session;
    }

    synchronized boolean recordRegistration(int account, long owner, long session, long generation, boolean success) {
        if (!validAccount(account) || owner <= 0 || session <= 0
                || token == null || generation != this.generation) {
            return false;
        }
        registrations[account] = success ? new Registration(generation, owner, session) : null;
        return true;
    }

    synchronized void clearAccount(int account) {
        if (validAccount(account)) {
            registrations[account] = null;
        }
    }

    private boolean validAccount(int account) {
        return account >= 0 && account < registrations.length;
    }

    private static final class Registration {
        final long generation;
        final long owner;
        final long session;

        Registration(long generation, long owner, long session) {
            this.generation = generation;
            this.owner = owner;
            this.session = session;
        }
    }
}
