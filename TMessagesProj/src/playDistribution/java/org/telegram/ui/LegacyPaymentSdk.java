package org.telegram.ui;

import java.util.function.BiConsumer;
import java.util.function.Consumer;

final class LegacyPaymentSdk {
    private LegacyPaymentSdk() {}

    static LegacyPaymentCard card(String number, Integer month, Integer year, String cvc, String name, String postCode, String country) {
        throw unavailable();
    }

    static String gatewayVersion() {
        throw unavailable();
    }

    static String readWalletToken(String payload, Consumer<String> onCardName) {
        throw unavailable();
    }

    static void tokenize(String key, LegacyPaymentCard card, Consumer<String> onToken, BiConsumer<Exception, Boolean> onError) {
        throw unavailable();
    }

    private static IllegalStateException unavailable() {
        return new IllegalStateException("Legacy card checkout is unavailable in the Google Play edition");
    }
}
