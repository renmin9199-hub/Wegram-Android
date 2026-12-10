package org.telegram.messenger;

import java.util.function.Consumer;

public final class WegramLegacyAttestation {
    private WegramLegacyAttestation() {}

    public static void request(byte[] nonce, Consumer<String> onResult, Consumer<Exception> onFailure) {
        onFailure.accept(new UnsupportedOperationException("Legacy attestation is unavailable in the Google Play edition"));
    }
}
