#!/usr/bin/env python3
"""Exercise the FCM token and registration policy on the host JVM."""

import argparse
from pathlib import Path
import subprocess
import tempfile


HARNESS = """
package org.telegram.messenger;

public class FirebasePushStateTest {
    private static int checks;

    private static void check(boolean condition, String message) {
        checks++;
        if (!condition) {
            throw new AssertionError(message);
        }
    }

    public static void main(String[] args) {
        FirebasePushState state = new FirebasePushState(10);
        check(state.setToken("tokenA") == 0, "token cannot be accepted without services");
        check(state.generationFor("tokenA") == 0, "no usable token");
        check(!state.recordRegistration(0, 100, 1, 0, true), "no tokenless registrations");
        state.setServicesAvailable(true);
        check(state.setToken("") == 0, "empty result does not confer readiness");
        long first = state.setToken("tokenA");
        check(first > 0 && state.generationFor("tokenA") == first, "first acquired token");
        for (int account = 0; account < 10; account++) {
            check(!state.isReady(account, 100 + account, 1), "token alone cannot register an account");
            boolean success = (account % 2 == 0);
            check(state.recordRegistration(account, 100 + account, 1, first, success),
                    "all current success and failure callbacks are accepted");
            check(state.isReady(account, 100 + account, 1) == success, "partial registration");
        }

        state.setServicesAvailable(true);
        check(state.setToken("tokenA") == first, "duplicate token notification keeps generation");
        check(state.isReady(8, 108, 1), "duplicate availability and token preserve acknowledgement");
        check(state.recordRegistration(8, 108, 1, first, false), "failed refresh updates its account");
        check(!state.isReady(8, 108, 1) && state.isReady(6, 106, 1), "failure is isolated");
        check(state.recordRegistration(8, 108, 1, first, true) && state.isReady(8, 108, 1), "registration recovers");
        check(!state.isReady(8, 208, 1) && !state.isReady(8, 108, 2), "ack is scoped to owner and session");
        check(!state.recordRegistration(10, 108, 1, first, true), "out of bounds slot");
        check(!state.recordRegistration(8, 0, 1, first, true), "logged-out owner");
        check(!state.recordRegistration(8, 108, 0, first, true), "missing live session");
        state.clearAccount(8);
        check(!state.isReady(8, 108, 1) && state.isReady(6, 106, 1), "logout clears exactly its own slot");
        check(state.recordRegistration(8, 108, 2, first, true) && state.isReady(8, 108, 2),
                "fresh session can register");

        long second = state.setToken("tokenB");
        check(second > first && state.generationFor("tokenA") == 0, "token rotation advances epoch");
        check(!state.isReady(6, 106, 1), "token rotation invalidates old confirmation");
        check(!state.recordRegistration(6, 106, 1, first, true), "late success cannot restore old token");
        check(state.recordRegistration(6, 106, 1, second, true), "new token can be acknowledged");
        check(!state.recordRegistration(6, 106, 1, first, false) && state.isReady(6, 106, 1),
                "old failure cannot clear new acknowledgement");
        check(state.setToken(null) == 0 && !state.isReady(6, 106, 1), "token failure enters fallback");
        long reacquired = state.setToken("tokenB");
        check(reacquired > second && !state.isReady(6, 106, 1), "reacquisition requires registration again");

        state.setServicesAvailable(false);
        state.setServicesAvailable(false);
        check(state.setToken("tokenB") == 0, "late token is ignored while services are unavailable");
        check(!state.recordRegistration(6, 106, 1, reacquired, true), "late ack after loss of services");
        state.setServicesAvailable(true);
        long restored = state.setToken("tokenB");
        check(restored == reacquired + 2, "service loss invalidates once and reacquisition advances once");
        check(state.recordRegistration(9, 109, 1, restored, true) && state.isReady(9, 109, 1),
                "tenth account can exit fallback after service recovery");
        System.out.println("PASS " + checks + " host assertions: FCM availability, token generation, and per-account acknowledgements.");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    source = root / "TMessagesProj/src/main/java/org/telegram/messenger/FirebasePushState.java"
    with tempfile.TemporaryDirectory(prefix="firebase-push-state-", dir=root / "Tools/tests") as temp:
        directory = Path(temp)
        harness = directory / "FirebasePushStateTest.java"
        harness.write_text(HARNESS, encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", str(directory),
                        str(source), str(harness)], check=True, timeout=120)
        subprocess.run([args.java, "-cp", str(directory), "org.telegram.messenger.FirebasePushStateTest"],
                       check=True, timeout=60)


if __name__ == "__main__":
    main()
