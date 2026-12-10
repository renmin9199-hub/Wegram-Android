#!/usr/bin/env python3
"""Run the production directory parser with JDK Ed25519 and the supplied signed Chelp fixture."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile


BASE64_STUB = """
package android.util;
public final class Base64 {
    public static final int URL_SAFE = 8;
    public static final int NO_PADDING = 1;
    public static final int NO_WRAP = 2;
    public static byte[] decode(String value, int flags) {
        return java.util.Base64.getUrlDecoder().decode(value);
    }
    public static String encodeToString(byte[] value, int flags) {
        return java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(value);
    }
}
"""

HARNESS = r"""
package org.telegram.ui;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.security.KeyFactory;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.Signature;
import java.security.spec.X509EncodedKeySpec;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Base64;
import java.util.Collections;
import java.util.List;

public class DirectoryHarness {
    private static final byte[] SPKI_PREFIX = {0x30, 0x2a, 0x30, 0x05, 0x06, 0x03, 0x2b, 0x65, 0x70, 0x03, 0x21, 0x00};
    private static final long FIXTURE_TIME = 1796720035;
    private static int assertions;

    private static boolean pinnedVerify(byte[] payload, byte[] publicKey, byte[] signature) throws IOException {
        try {
            byte[] der = Arrays.copyOf(SPKI_PREFIX, SPKI_PREFIX.length + publicKey.length);
            System.arraycopy(publicKey, 0, der, SPKI_PREFIX.length, publicKey.length);
            Signature check = Signature.getInstance("Ed25519");
            check.initVerify(KeyFactory.getInstance("Ed25519").generatePublic(new X509EncodedKeySpec(der)));
            check.update(payload);
            return check.verify(signature);
        } catch (Exception e) {
            throw new IOException(e);
        }
    }

    private static void require(boolean valid, String message) {
        if (!valid) throw new AssertionError(message);
        assertions++;
    }

    private static WegramServiceDirectory.Snapshot read(String document, long now) throws IOException {
        return WegramServiceDirectory.readSigned(bytes(document), now, DirectoryHarness::pinnedVerify);
    }

    private static byte[] bytes(String text) {
        return text.getBytes(StandardCharsets.UTF_8);
    }

    private static void reject(byte[] document, WegramServiceDirectory.SignatureVerifier verifier, String message) throws Exception {
        try {
            WegramServiceDirectory.readSigned(document, FIXTURE_TIME, verifier);
        } catch (IOException expected) {
            assertions++;
            return;
        }
        throw new AssertionError(message);
    }

    private static void reject(String document, String message) throws Exception {
        reject(bytes(document), DirectoryHarness::pinnedVerify, message);
    }

    private static String canonical(JsonElement json) {
        if (json.isJsonArray()) {
            List<String> entries = new ArrayList<>();
            for (JsonElement entry : json.getAsJsonArray()) entries.add(canonical(entry));
            return "[" + String.join(",", entries) + "]";
        }
        if (json.isJsonObject()) {
            JsonObject object = json.getAsJsonObject();
            List<String> keys = new ArrayList<>(object.keySet());
            Collections.sort(keys);
            List<String> entries = new ArrayList<>();
            for (String key : keys) entries.add("\"" + key + "\":" + canonical(object.get(key)));
            return "{" + String.join(",", entries) + "}";
        }
        return json.toString();
    }

    private static byte[] sign(JsonObject envelope, KeyPair testKey) throws Exception {
        Signature signer = Signature.getInstance("Ed25519");
        signer.initSign(testKey.getPrivate());
        signer.update(bytes(canonical(envelope.get("payload"))));
        envelope.getAsJsonObject("signature").addProperty("value", Base64.getUrlEncoder().withoutPadding().encodeToString(signer.sign()));
        return bytes(envelope.toString());
    }

    public static void main(String[] args) throws Exception {
        String fixture = new String(Files.readAllBytes(Paths.get(args[0])), StandardCharsets.UTF_8);
        WegramServiceDirectory.Snapshot snapshot = read(fixture, FIXTURE_TIME);
        require(snapshot.version == 1 && snapshot.issuedAt == FIXTURE_TIME && snapshot.expiresAt == FIXTURE_TIME + 86400, "fixture metadata");
        require(snapshot.enabledServices.size() == 7, "seven verified services");
        require(snapshot.enabledServices.get(0).id.equals("console") && snapshot.enabledServices.get(6).id.equals("support"), "sorted services");
        require(snapshot.getService("console").botId == 9262411965L && "console".equals(snapshot.getService("console").startParam), "exact long ID and start payload");
        require(snapshot.getService("guard").botId == 9145228256L, "group shortcut ID");
        require(snapshot.getService("support").botId == 1070112670L && snapshot.getService("support").startParam == null, "clone override is not supplied by directory");
        require(snapshot.getService("draw").stage.equals("pilot") && snapshot.getService("stickers").miniAppUrl == null, "stage and null handling");
        require(snapshot.isFresh(FIXTURE_TIME - 60) && !snapshot.isFresh(FIXTURE_TIME - 61), "clock skew");
        require(snapshot.isFresh(snapshot.expiresAt - 1) && !snapshot.isFresh(snapshot.expiresAt), "expiry boundary");
        require(read(fixture, Long.MAX_VALUE).hasSameContent(snapshot), "expired but authentic watermark");
        try {
            WegramServiceDirectory.readSigned(bytes(fixture), FIXTURE_TIME);
            throw new AssertionError("missing native verifier must fail closed");
        } catch (IOException expected) {
            require(expected.getCause() instanceof UnsatisfiedLinkError, "missing native verifier reported");
        }
        String equivalent = fixture.replace("\"Chelp 运营控制台\"", "\"Chelp\\u0020运营控制台\"").replace("\"sortOrder\": 10,", "\"sortOrder\": 1e1,");
        require(!equivalent.equals(fixture) && read(equivalent, FIXTURE_TIME).hasSameContent(snapshot), "equivalent encoding canonicalizes");
        reject(fixture.replace("9262411965", "9262411966"), "reject tampered Bot ID");
        reject(fixture.replace("Ed25519", "EdDSA"), "reject wrong algorithm");
        reject(fixture.replace("petZyaL_", "retZyaL_"), "reject missing trust anchor");
        reject(fixture.replace("\"algorithm\": \"Ed25519\"", "\"algorithm\": \"tampered\", \"algorithm\": \"Ed25519\""), "reject duplicate member even with unchanged logical value");
        reject(fixture + "false", "reject trailing JSON");
        reject(fixture.replace("Chelp 运营控制台", "\\uD800"), "reject lone surrogate");
        reject(new byte[] {(byte) 0xc3, 0x21}, DirectoryHarness::pinnedVerify, "reject malformed UTF-8");
        reject(new byte[WegramServiceDirectory.MAX_DOCUMENT_BYTES + 1], DirectoryHarness::pinnedVerify, "reject oversize responses");
        try {
            read(fixture, FIXTURE_TIME - 61);
            throw new AssertionError("reject excessively future timestamp");
        } catch (IOException expected) {
            assertions++;
        }

        KeyPair testKey = KeyPairGenerator.getInstance("Ed25519").generateKeyPair();
        byte[] testDerKey = testKey.getPublic().getEncoded();
        byte[] testRawKey = Arrays.copyOfRange(testDerKey, testDerKey.length - 32, testDerKey.length);
        WegramServiceDirectory.SignatureVerifier testVerifier = (payload, key, signature) -> pinnedVerify(payload, testRawKey, signature);
        JsonObject envelope = JsonParser.parseString(fixture).getAsJsonObject();
        JsonObject payload = envelope.getAsJsonObject("payload");
        JsonArray rows = payload.getAsJsonArray("services");
        JsonObject console = rows.get(0).getAsJsonObject();
        JsonObject guard = rows.get(1).getAsJsonObject();
        payload.addProperty("version", 2);
        console.addProperty("enabled", false);
        guard.getAsJsonObject("name").addProperty("en", "Renamed guard");
        guard.addProperty("sortOrder", 55);
        guard.addProperty("telegramUrl", "https://t.me/huwei?startapp=dashboard");
        JsonObject added = rows.get(2).getAsJsonObject().deepCopy();
        added.addProperty("id", "new-repost");
        added.addProperty("sortOrder", 55);
        added.addProperty("telegramUrl", "https://t.me/zzzsbot/repost?startapp=queue");
        rows.remove(2);
        rows.add(added);
        byte[] updatedDocument = sign(envelope, testKey);
        reject(updatedDocument, DirectoryHarness::pinnedVerify, "never trust a key supplied alongside the response");
        WegramServiceDirectory.Snapshot updated = WegramServiceDirectory.readSigned(updatedDocument, FIXTURE_TIME, testVerifier);
        require(!updated.getService("console").enabled && !updated.enabledServices.contains(updated.getService("console")), "disable authorization and visibility");
        require(updated.getService("repost") == null && updated.getService("new-repost") != null, "removed and inserted IDs");
        require(updated.enabledServices.get(2) == updated.getService("guard") && updated.enabledServices.get(3) == updated.getService("new-repost"), "sort ties use service ID");
        require(updated.getService("guard").nameEn.equals("Renamed guard") && updated.getService("guard").mainApp, "renamed service with main Mini App");
        require(!updated.getService("new-repost").mainApp && "repost".equals(updated.getService("new-repost").miniAppShortName)
                && "queue".equals(updated.getService("new-repost").startParam), "named native Mini App");
        require(!updated.hasSameContent(snapshot), "changed signed content");
        payload.addProperty("issuedAt", FIXTURE_TIME + 60);
        payload.addProperty("expiresAt", FIXTURE_TIME + 60 + 86400);
        WegramServiceDirectory.Snapshot refreshed = WegramServiceDirectory.readSigned(sign(envelope, testKey), FIXTURE_TIME, testVerifier);
        require(refreshed.hasSameContent(updated) && refreshed.issuedAt > updated.issuedAt, "same content renewed signature");

        console.addProperty("telegramUrl", "https://t.me/huwei?start=console");
        reject(sign(envelope, testKey), testVerifier, "reject URL for a different bot even when signed");
        console.addProperty("telegramUrl", "https://t.me");
        reject(sign(envelope, testKey), testVerifier, "reject missing username path");
        console.addProperty("telegramUrl", "https://t.me/chelp");
        console.addProperty("miniAppUrl", "http://chelp.app/console/");
        reject(sign(envelope, testKey), testVerifier, "reject insecure Mini App URL");
        console.addProperty("miniAppUrl", "https://chelp.app/console/");
        rows.add(guard.deepCopy());
        reject(sign(envelope, testKey), testVerifier, "reject duplicate service IDs");
        System.out.println("PASS " + assertions + " assertions against WegramServiceDirectory with the pinned fixture and JDK Ed25519.");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java-home", type=Path, required=True)
    parser.add_argument("--gson", type=Path, required=True, help="Project Gson 2.11 JAR or its exploded class directory")
    parser.add_argument("--fixture", type=Path, required=True, help="Signed sample JSON or Chelp integration ZIP")
    parser.add_argument("--temp-root", type=Path)
    args = parser.parse_args()
    java_bin = (args.java_home / "bin").resolve()
    repo = Path(__file__).resolve().parents[2]
    source = repo / "TMessagesProj/src/main/java/org/telegram/ui/WegramServiceDirectory.java"
    if args.fixture.suffix.lower() == ".zip":
        with zipfile.ZipFile(args.fixture) as archive:
            fixture = archive.read("services.signed.example.json")
    else:
        fixture = args.fixture.read_bytes()
    suffix = ".exe" if os.name == "nt" else ""
    with tempfile.TemporaryDirectory(prefix="wegram-directory-", dir=args.temp_root) as temporary:
        temp = Path(temporary)
        (temp / "Base64.java").write_text(BASE64_STUB, encoding="utf-8")
        (temp / "DirectoryHarness.java").write_text(HARNESS, encoding="utf-8")
        (temp / "fixture.json").write_bytes(fixture)
        gson = args.gson.resolve()
        subprocess.run(
            [str(java_bin / ("javac" + suffix)), "-J-Duser.language=en", "-encoding", "UTF-8", "-cp", str(gson), "-d", str(temp),
             str(source), str(temp / "Base64.java"), str(temp / "DirectoryHarness.java")],
            check=True,
        )
        subprocess.run(
            [str(java_bin / ("java" + suffix)), "-cp", f"{temp}{os.pathsep}{gson}", "org.telegram.ui.DirectoryHarness", str(temp / "fixture.json")],
            check=True,
        )


if __name__ == "__main__":
    main()
