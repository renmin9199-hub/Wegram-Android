package org.telegram.messenger;

import com.google.android.gms.safetynet.SafetyNet;

import java.util.function.Consumer;

public final class WegramLegacyAttestation {
    private WegramLegacyAttestation() {}

    public static void request(byte[] nonce, Consumer<String> onResult, Consumer<Exception> onFailure) {
        SafetyNet.getClient(ApplicationLoader.applicationContext).attest(nonce, BuildVars.SAFETYNET_KEY)
                .addOnSuccessListener(response -> onResult.accept(response.getJwsResult()))
                .addOnFailureListener(onFailure::accept);
    }
}
