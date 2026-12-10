package org.telegram.ui;

import com.stripe.android.Stripe;
import com.stripe.android.TokenCallback;
import com.stripe.android.exception.APIConnectionException;
import com.stripe.android.exception.APIException;
import com.stripe.android.model.Card;
import com.stripe.android.model.Token;
import com.stripe.android.net.StripeApiHandler;
import com.stripe.android.net.TokenParser;

import org.json.JSONException;

import java.util.Locale;
import java.util.function.BiConsumer;
import java.util.function.Consumer;

final class LegacyPaymentSdk {
    private LegacyPaymentSdk() {}

    private static final class StripeCard extends Card implements LegacyPaymentCard {
        StripeCard(String number, Integer month, Integer year, String cvc, String name, String postCode, String country) {
            super(number, month, year, cvc, name, null, null, null, null, postCode, country, null);
        }
    }

    static LegacyPaymentCard card(String number, Integer month, Integer year, String cvc, String name, String postCode, String country) {
        return new StripeCard(number, month, year, cvc, name, postCode, country);
    }

    static String gatewayVersion() {
        return StripeApiHandler.VERSION;
    }

    static String readWalletToken(String payload, Consumer<String> onCardName) throws JSONException {
        Token token = TokenParser.parseToken(payload);
        Card card = token.getCard();
        onCardName.accept(card.getBrand() + " *" + card.getLast4());
        return tokenJson(token);
    }

    static void tokenize(String key, LegacyPaymentCard card, Consumer<String> onToken, BiConsumer<Exception, Boolean> onError) throws Exception {
        new Stripe(key).createToken((StripeCard) card, new TokenCallback() {
            @Override
            public void onSuccess(Token token) {
                onToken.accept(tokenJson(token));
            }

            @Override
            public void onError(Exception error) {
                onError.accept(error, error instanceof APIConnectionException || error instanceof APIException);
            }
        });
    }

    private static String tokenJson(Token token) {
        return String.format(Locale.US, "{\"type\":\"%1$s\", \"id\":\"%2$s\"}", token.getType(), token.getId());
    }
}
