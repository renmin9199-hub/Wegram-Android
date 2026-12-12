/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Wegram project contribution: signed service directory parsing and validation.
 * See COPYRIGHT.md in the repository root for provenance and rights-holder status.
 */

package org.telegram.ui;

import android.util.Base64;

import com.google.gson.Strictness;
import com.google.gson.stream.JsonReader;
import com.google.gson.stream.JsonToken;

import java.io.IOException;
import java.io.StringReader;
import java.math.BigDecimal;
import java.net.URI;
import java.net.URISyntaxException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.regex.Pattern;

/** Validates and decodes the Chelp service directory using its pinned signing identity. */
final class WegramServiceDirectory {
    static final String ENDPOINT = "https://chelp.app/api/services.json";
    static final int MAX_DOCUMENT_BYTES = 256 * 1024;

    private static final String ISSUER = "https://chelp.app";
    private static final String KEY_ID = "petZyaL_09_2iTxzDSUJaGmWR5WnRDygaTip4HlS7Pc";
    private static final String PUBLIC_KEY = "gUO0JT70ung0GTbaMTbW_51E7Pp4JKGmlqAkzim7CP4";
    private static final long LIFETIME_SECONDS = 24 * 60 * 60;
    private static final long MAX_CLOCK_SKEW_SECONDS = 60;
    private static final long MAX_SAFE_INTEGER = (1L << 53) - 1;
    private static final int MAX_SERVICES = 256;
    private static final int MAX_JSON_DEPTH = 12;
    private static final int BASE64_FLAGS = Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING;
    private static final String HEX = "0123456789abcdef";

    private static final Pattern SIGNATURE_VALUE = Pattern.compile("[A-Za-z0-9_-]{86}");
    private static final Pattern SERVICE_ID = Pattern.compile("[a-z0-9_-]{1,64}");
    private static final Pattern BOT_ID = Pattern.compile("[1-9][0-9]{0,18}");
    private static final Pattern TELEGRAM_NAME = Pattern.compile("[A-Za-z0-9_]{1,32}");
    private static final Pattern START_PARAM = Pattern.compile("[A-Za-z0-9_-]+");

    private WegramServiceDirectory() {
    }

    /** Reads a signed snapshot, including expired ones used as a rollback watermark. */
    static Snapshot readSigned(byte[] document, long nowSeconds) throws IOException {
        try {
            return readSigned(document, nowSeconds, WegramServiceDirectory::verifyEd25519);
        } catch (UnsatisfiedLinkError error) {
            throw new IOException("Chelp directory signature verifier unavailable", error);
        }
    }

    interface SignatureVerifier {
        boolean verify(byte[] payload, byte[] publicKey, byte[] signature) throws IOException;
    }

    // The host regression harness supplies the JDK's Ed25519 provider. Android uses BoringSSL.
    static Snapshot readSigned(byte[] document, long nowSeconds, SignatureVerifier verifier) throws IOException {
        if (document.length == 0 || document.length > MAX_DOCUMENT_BYTES) {
            throw invalid();
        }
        final String json = StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(document)).toString();
        final Map<String, Object> envelope;
        try (JsonReader reader = new JsonReader(new StringReader(json))) {
            reader.setStrictness(Strictness.STRICT);
            envelope = object(readJson(reader, 0));
            if (reader.peek() != JsonToken.END_DOCUMENT) {
                throw invalid();
            }
        } catch (IllegalStateException e) {
            throw invalid();
        }
        final Map<String, Object> signature = object(envelope.get("signature"));
        final String value = string(signature.get("value"), 86);
        if (!"Ed25519".equals(signature.get("algorithm")) || !KEY_ID.equals(signature.get("keyId"))
                || !SIGNATURE_VALUE.matcher(value).matches()) {
            throw invalid();
        }

        final byte[] signatureBytes = Base64.decode(value, BASE64_FLAGS);
        if (signatureBytes.length != 64 || !value.equals(Base64.encodeToString(signatureBytes, BASE64_FLAGS))) {
            throw invalid();
        }
        final Map<String, Object> payload = object(envelope.get("payload"));
        final byte[] payloadBytes = canonicalBytes(payload);
        if (!verifier.verify(payloadBytes, Base64.decode(PUBLIC_KEY, BASE64_FLAGS), signatureBytes)) {
            throw invalid();
        }

        final long version = integer(payload.get("version"), 1, MAX_SAFE_INTEGER);
        final long issuedAt = integer(payload.get("issuedAt"), 1, MAX_SAFE_INTEGER);
        final long expiresAt = integer(payload.get("expiresAt"), 1, MAX_SAFE_INTEGER);
        if (!ISSUER.equals(payload.get("issuer")) || !Long.valueOf(1).equals(payload.get("schemaVersion"))
                || issuedAt - nowSeconds > MAX_CLOCK_SKEW_SECONDS || expiresAt - issuedAt != LIFETIME_SECONDS) {
            throw invalid();
        }

        List<?> rows = array(payload.get("services"));
        if (rows.size() > MAX_SERVICES) {
            throw invalid();
        }
        Map<String, Service> services = new TreeMap<>();
        List<Service> enabled = new ArrayList<>();
        for (Object row : rows) {
            Service service = new Service(object(row));
            if (services.put(service.id, service) != null) {
                throw invalid();
            }
            if (service.enabled) {
                enabled.add(service);
            }
        }
        Collections.sort(enabled, (left, right) -> {
            int order = Integer.compare(left.sortOrder, right.sortOrder);
            return order != 0 ? order : left.id.compareTo(right.id);
        });
        return new Snapshot(version, issuedAt, expiresAt, services, enabled, digest(canonicalBytes(rows)));
    }

    private static native boolean verifyEd25519(byte[] payload, byte[] publicKey, byte[] signature);

    static final class Snapshot {
        final long version;
        final long issuedAt;
        final long expiresAt;
        final List<Service> enabledServices;
        private final Map<String, Service> services;
        private final byte[] contentFingerprint;

        private Snapshot(long version, long issuedAt, long expiresAt, Map<String, Service> services,
                         List<Service> enabledServices, byte[] contentFingerprint) {
            this.version = version;
            this.issuedAt = issuedAt;
            this.expiresAt = expiresAt;
            this.services = Collections.unmodifiableMap(services);
            this.enabledServices = Collections.unmodifiableList(enabledServices);
            this.contentFingerprint = contentFingerprint;
        }

        Service getService(String id) {
            return services.get(id);
        }

        boolean isFresh(long nowSeconds) {
            return issuedAt - nowSeconds <= MAX_CLOCK_SKEW_SECONDS && nowSeconds < expiresAt;
        }

        boolean hasSameContent(Snapshot other) {
            return MessageDigest.isEqual(contentFingerprint, other.contentFingerprint);
        }
    }

    static final class Service {
        final String id;
        final String nameZh;
        final String nameEn;
        final String descriptionZh;
        final String descriptionEn;
        final String category;
        final long botId;
        final String botUsername;
        final String telegramUrl;
        final String miniAppUrl;
        final String startParam;
        final String miniAppShortName;
        final boolean mainApp;
        final int sortOrder;
        final boolean enabled;
        final String stage;

        private Service(Map<String, Object> row) throws IOException {
            id = matching(row.get("id"), SERVICE_ID, 64);
            Map<String, Object> name = object(row.get("name"));
            Map<String, Object> description = object(row.get("description"));
            nameZh = string(name.get("zh"), 128);
            nameEn = string(name.get("en"), 128);
            descriptionZh = string(description.get("zh"), 1024);
            descriptionEn = string(description.get("en"), 1024);
            category = string(row.get("category"), 16);
            switch (category) {
                case "operations":
                case "utilities":
                case "business":
                    break;
                default:
                    throw invalid();
            }
            try {
                botId = Long.parseLong(matching(row.get("botId"), BOT_ID, 19));
            } catch (NumberFormatException e) {
                throw invalid();
            }
            botUsername = matching(row.get("botUsername"), TELEGRAM_NAME, 32);
            telegramUrl = string(row.get("telegramUrl"), 2048);
            TelegramLink link = new TelegramLink(telegramUrl, botUsername);
            startParam = link.startParam;
            mainApp = link.mainApp;
            miniAppShortName = link.shortName;
            if (!row.containsKey("miniAppUrl")) {
                throw invalid();
            }
            miniAppUrl = row.get("miniAppUrl") == null ? null : string(row.get("miniAppUrl"), 2048);
            if (miniAppUrl != null) {
                httpsUri(miniAppUrl);
            }
            sortOrder = (int) integer(row.get("sortOrder"), Integer.MIN_VALUE, Integer.MAX_VALUE);
            if (!(row.get("enabled") instanceof Boolean)) {
                throw invalid();
            }
            enabled = (Boolean) row.get("enabled");
            stage = string(row.get("stage"), 16);
            if (!"production".equals(stage) && !"pilot".equals(stage)) {
                throw invalid();
            }
        }
    }

    private static final class TelegramLink {
        final String shortName;
        final String startParam;
        final boolean mainApp;

        TelegramLink(String url, String username) throws IOException {
            URI uri = httpsUri(url);
            String path = uri.getRawPath();
            if (!"t.me".equalsIgnoreCase(uri.getHost()) || uri.getRawFragment() != null || path.length() < 2) {
                throw invalid();
            }
            String[] segments = path.substring(1).split("/", -1);
            if (segments.length > 2 || !username.equalsIgnoreCase(segments[0])) {
                throw invalid();
            }
            shortName = segments.length == 2 && !segments[1].isEmpty() ? matching(segments[1], TELEGRAM_NAME, 32) : null;
            String query = uri.getRawQuery();
            String param = null;
            boolean startApp = false;
            if (query != null) {
                if (query.startsWith("start=") && shortName == null) {
                    param = matching(query.substring(6), START_PARAM, 64);
                } else if (query.equals("startapp") || query.startsWith("startapp=")) {
                    startApp = true;
                    if (query.length() > 9) {
                        param = matching(query.substring(9), START_PARAM, 512);
                    }
                } else {
                    throw invalid();
                }
            }
            startParam = param;
            mainApp = startApp && shortName == null;
        }
    }

    private static URI httpsUri(String value) throws IOException {
        try {
            URI uri = new URI(value);
            if (!"https".equalsIgnoreCase(uri.getScheme()) || uri.getHost() == null || uri.getRawUserInfo() != null
                    || (uri.getPort() != -1 && uri.getPort() != 443)) {
                throw invalid();
            }
            return uri;
        } catch (URISyntaxException e) {
            throw invalid();
        }
    }

    private static Object readJson(JsonReader reader, int depth) throws IOException {
        if (depth > MAX_JSON_DEPTH) {
            throw invalid();
        }
        switch (reader.peek()) {
            case BEGIN_OBJECT:
                Map<String, Object> fields = new TreeMap<>();
                reader.beginObject();
                while (reader.hasNext()) {
                    String name = reader.nextName();
                    if (fields.containsKey(name)) {
                        throw invalid();
                    }
                    fields.put(name, readJson(reader, depth + 1));
                }
                reader.endObject();
                return fields;
            case BEGIN_ARRAY:
                List<Object> entries = new ArrayList<>();
                reader.beginArray();
                while (reader.hasNext()) {
                    entries.add(readJson(reader, depth + 1));
                }
                reader.endArray();
                return entries;
            case STRING:
                return reader.nextString();
            case NUMBER:
                return readInteger(reader.nextString());
            case BOOLEAN:
                return reader.nextBoolean();
            case NULL:
                reader.nextNull();
                return null;
            default:
                throw invalid();
        }
    }

    // Schema v1 uses only safe integers. Canonicalize their equivalent JSON number spellings.
    private static long readInteger(String number) throws IOException {
        if (number.length() > 32) {
            throw invalid();
        }
        try {
            BigDecimal decimal = new BigDecimal(number);
            if (decimal.scale() < -32 || decimal.scale() > 32) {
                throw invalid();
            }
            long value = decimal.longValueExact();
            return integer(value, -MAX_SAFE_INTEGER, MAX_SAFE_INTEGER);
        } catch (ArithmeticException | NumberFormatException e) {
            throw invalid();
        }
    }

    private static byte[] canonicalBytes(Object data) throws IOException {
        StringBuilder out = new StringBuilder();
        appendCanonical(out, data);
        return out.toString().getBytes(StandardCharsets.UTF_8);
    }

    @SuppressWarnings("unchecked")
    private static void appendCanonical(StringBuilder out, Object value) throws IOException {
        if (value instanceof Map) {
            out.append('{');
            boolean first = true;
            for (Map.Entry<String, Object> field : ((Map<String, Object>) value).entrySet()) {
                if (!first) {
                    out.append(',');
                }
                first = false;
                appendString(out, field.getKey());
                out.append(':');
                appendCanonical(out, field.getValue());
            }
            out.append('}');
        } else if (value instanceof List) {
            out.append('[');
            boolean first = true;
            for (Object entry : (List<?>) value) {
                if (!first) {
                    out.append(',');
                }
                first = false;
                appendCanonical(out, entry);
            }
            out.append(']');
        } else if (value instanceof String) {
            appendString(out, (String) value);
        } else {
            out.append(value);
        }
    }

    private static void appendString(StringBuilder out, String value) throws IOException {
        out.append('"');
        for (int i = 0; i < value.length(); i++) {
            char ch = value.charAt(i);
            switch (ch) {
                case '"':
                case '\\':
                    out.append('\\').append(ch);
                    break;
                case '\b':
                    out.append("\\b");
                    break;
                case '\t':
                    out.append("\\t");
                    break;
                case '\n':
                    out.append("\\n");
                    break;
                case '\f':
                    out.append("\\f");
                    break;
                case '\r':
                    out.append("\\r");
                    break;
                default:
                    if (ch < 0x20) {
                        out.append("\\u00").append(HEX.charAt(ch >> 4)).append(HEX.charAt(ch & 15));
                    } else if (Character.isHighSurrogate(ch)) {
                        if (i + 1 == value.length() || !Character.isLowSurrogate(value.charAt(i + 1))) {
                            throw invalid();
                        }
                        out.append(ch).append(value.charAt(++i));
                    } else if (Character.isLowSurrogate(ch)) {
                        throw invalid();
                    } else {
                        out.append(ch);
                    }
            }
        }
        out.append('"');
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> object(Object value) throws IOException {
        if (!(value instanceof Map)) {
            throw invalid();
        }
        return (Map<String, Object>) value;
    }

    private static List<?> array(Object value) throws IOException {
        if (!(value instanceof List)) {
            throw invalid();
        }
        return (List<?>) value;
    }

    private static String string(Object value, int maxLength) throws IOException {
        if (!(value instanceof String) || ((String) value).length() > maxLength || ((String) value).trim().isEmpty()) {
            throw invalid();
        }
        return (String) value;
    }

    private static String matching(Object value, Pattern pattern, int maxLength) throws IOException {
        String text = string(value, maxLength);
        if (!pattern.matcher(text).matches()) {
            throw invalid();
        }
        return text;
    }

    private static long integer(Object value, long min, long max) throws IOException {
        if (!(value instanceof Long) || (Long) value < min || (Long) value > max) {
            throw invalid();
        }
        return (Long) value;
    }

    private static byte[] digest(byte[] bytes) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(bytes);
        } catch (NoSuchAlgorithmException e) {
            throw new AssertionError(e);
        }
    }

    private static IOException invalid() {
        return new IOException("Invalid Chelp service directory");
    }
}
