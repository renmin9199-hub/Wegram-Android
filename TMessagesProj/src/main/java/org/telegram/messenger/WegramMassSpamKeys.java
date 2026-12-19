package org.telegram.messenger;

import android.telephony.PhoneNumberUtils;

import org.telegram.tgnet.TLRPC;
import org.telegram.ui.Wallet.WalletEngine2;

import java.math.BigInteger;
import java.net.URI;
import java.net.URISyntaxException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Transient input to the installation-key HMAC. Never persist or log these strings. */
final class WegramMassSpamKeys {
    private static final int MAX_TEXT = 16_384, MAX_ENTITIES = 256, MAX_LINK = 2_048, MAX_TARGETS = 32;
    private static final Pattern NAME = Pattern.compile("[a-zA-Z][a-zA-Z0-9_]{3,30}[a-zA-Z0-9]");
    private static final Pattern REFERENCE = Pattern.compile(
            "(?i)(?:@|(?:t\\.me|telegram\\.me|telegram\\.dog)/(?:s/)?|[?&]domain=)([a-z0-9_]{1,32})(?![a-z0-9_])"
            + "|(?<![a-z0-9_])([1-9][0-9]{0,18})(?![a-z0-9_])");
    private static final Pattern INVITE = Pattern.compile("[a-zA-Z0-9_-]{4,128}");
    private static final Pattern POST = Pattern.compile("[1-9][0-9]{0,9}");
    private static final Pattern RESERVED = Pattern.compile(
            "share|joinchat|proxy|socks|login|confirmphone|addstickers|addemoji|addtheme|addlist|setlanguage|"
            + "invoice|giftcode|boost|contact|call|privatepost|resolve|settings|addattach|passport|stars|"
            + "iv|msg|msg_url|bg|auth|download|premium|m|a|c|s|nft");
    private static final Pattern SCHEME = Pattern.compile("^[A-Za-z][A-Za-z0-9+.-]*://");
    private static final Pattern BREAK = Pattern.compile("[，。！；、]+");
    private static final String DOMAIN = "(?:[a-zA-Z]|[0-9](?=[a-zA-Z0-9.-]{0,251}[/?#]))[a-zA-Z0-9.-]{0,251}\\.[a-zA-Z]{2,63}";
    private static final String TRON = "T[1-9A-HJ-NP-Za-km-z]{33}";
    private static final String TON = "(?:-?[0-9]{1,10}:[a-fA-F0-9]{64}|[A-Za-z0-9_+/-]{48})";
    private static final Pattern TON_ADDRESS = Pattern.compile(TON);
    private static final String EVM = "0x[a-fA-F0-9]{40}";
    private static final Pattern TOKENS = Pattern.compile(
            "(?<![a-zA-Z0-9_@./%+-])(?:((?:(?i:https?|tg|ton)://|"
            + DOMAIN + "(?![a-zA-Z0-9_@.-]))[^\\s\\p{Z}<>\"“”‘’、。！？，；【】《》]*)"
            + "|(@[a-zA-Z][a-zA-Z0-9_]{3,31})(?![a-zA-Z0-9_]|\\.[a-zA-Z])"
            + "|(" + TRON + "|" + EVM + "|" + TON + ")(?![a-zA-Z0-9_+/=-])"
            + "|(\\+[1-9][0-9() .-]{6,29}[0-9])(?![0-9a-zA-Z]))");
    private static final Pattern PHONE = Pattern.compile("\\+[1-9][0-9() .-]{6,29}[0-9]");
    private static final Pattern ORDER_PREFIX = Pattern.compile("[a-zA-Z]{1,6}$");
    private static final Pattern NUMBER_LABEL = Pattern.compile(
            "(?i)(?<![a-z])(?:order(?:\\s*(?:id|number|no\\.?))?|verification\\s*code|code|otp|id|tracking(?:\\s*number)?|"
            + "订单(?:编?号|号码)?|訂單(?:編?號|號碼)?|验证码|驗證碼|快递单号|运单号|编号|編號)[\\s#:=.-]*(?:(?:is\\b|为|為|是)[\\s#:=.-]*)?$");
    private static final Pattern GREETING = Pattern.compile(
            "(?i)(?:hi|hello|hey|good\\s*(?:morning|afternoon|evening|night)|nice\\s*to\\s*meet\\s*you|"
            + "how\\s*are\\s*you|how\\s*do\\s*you\\s*do|are\\s*you\\s*there|"
            + "[你您]好|早上好|晚上好|下午好|很高[兴興][认認][识識][你您])"
            + "(?:[\\s!,.?，。！、？~]*(?:there|dear|my\\s*friend|friend|today|how\\s*are\\s*you|"
            + "are\\s*you\\s*there|[请請][问問][你您]?在[吗嗎]|很高[兴興][认認][识識][你您])){0,2}");

    // Only complete stock, price or dispatch questions. Hidden destinations keep their token markers.
    private static final Pattern INQUIRY = Pattern.compile(
            "(?:[你您]好[,!。]? ?)?(?:[请請][问問][,。]? ?)?"
            + "(?:[这這]款|[这這][个個]|[这這]件)?(?:[产產]品|商品|[货貨]品)?(?:[现現]在)?"
            + "(?:(?:[还還])?有(?:[现現][货貨]|[库庫]存|[货貨])[吗嗎]|多少[钱錢]|(?:[价價]格|售[价價])是多少|"
            + "什[么麼][时時]候(?:可以|能)?[发發][货貨])"
            + "|(?:(?:hi|hello|hey)[,!]? )?(?:may i ask )?"
            + "(?:is (?:this(?: item| product)?|it) (?:still )?(?:in stock|available)|"
            + "do you (?:still )?have (?:this(?: item| product)?|it) in stock|"
            + "how much is (?:this(?: item| product)?|it)|what(?: is|'s|’s) the price(?: of this (?:item|product))?|"
            + "when (?:(?:can|will) you|you (?:can|will)) (?:ship|dispatch)(?: it| this(?: item| order)?)?|"
            + "when (?:can|will) (?:this(?: item| order)?|it) be shipped)(?: please|, please)?");

    private final Set<String> targets = new LinkedHashSet<>();
    private final StringBuilder body = new StringBuilder();
    private int candidates;

    static boolean externalSender(long sender) {
        // keys() already loaded the local identities. Do not start a sleeping account here.
        for (int slot : UserConfig.getActivatedAccounts()) {
            long id = UserConfig.getInstance(slot).getClientUserId();
            if (id <= 0 || id == sender) return false;
        }
        return true;
    }

    static List<String> keys(TLRPC.Message message) {
        if (message == null || message.message == null || message.message.isEmpty()
                || message.message.length() > MAX_TEXT || message.message.indexOf('\0') >= 0
                || message.entities != null && message.entities.size() > MAX_ENTITIES) {
            return Collections.emptyList();
        }
        WegramMassSpamKeys match = new WegramMassSpamKeys();
        if (!match.parse(message)) return Collections.emptyList();
        // A customer's reference to one of our own accounts is not a shared destination.
        // Never use the identical-text key as a second way to match that same reference.
        Set<String> local = new HashSet<>();
        long sender = message.from_id != null ? message.from_id.user_id
                : message.peer_id != null ? message.peer_id.user_id : 0;
        try {
            for (int slot : UserConfig.getActivatedAccounts()) {
                // Display-only config does not start network/storage for sleeping accounts.
                TLRPC.User user = UserConfig.getAccountForDisplay(slot).getCurrentUser();
                if (user == null || user.id == sender) return Collections.emptyList();
                local.add("id:" + user.id);
                if (user.username != null) local.add("user:" + user.username.toLowerCase(Locale.ROOT));
                if (user.usernames != null) {
                    for (TLRPC.TL_username alias : user.usernames) {
                        if (alias != null && alias.username != null) {
                            local.add("user:" + alias.username.toLowerCase(Locale.ROOT));
                        }
                    }
                }
            }
        } catch (RuntimeException unavailable) {
            return Collections.emptyList();
        }
        boolean own = match.targets.removeIf(key -> {
            if (!key.startsWith("target:tg:")) return false;
            int end = "target:tg:".length();
            while (end < key.length() && key.charAt(end) != '/' && key.charAt(end) != '?') end++;
            return local.contains(key.substring("target:tg:".length(), end));
        });
        Matcher refs = REFERENCE.matcher(match.body);
        while (!own && refs.find()) {
            own = refs.start(1) >= 0 ? local.contains("user:" + refs.group(1).toLowerCase(Locale.ROOT))
                    : local.contains("id:" + refs.group(2));
        }
        ArrayList<String> keys = new ArrayList<>(1 + match.targets.size());
        if (!own && eligible(stripDecoration(clean(message.message)))) {
            String comparable = stripDecoration(match.body.toString());
            if (!match.targets.isEmpty() || !INQUIRY.matcher(comparable).matches()) {
                keys.add("text:" + comparable);
            }
        }
        keys.addAll(match.targets);
        return keys;
    }

    private static String stripDecoration(String plain) {
        int left = 0, right = plain.length();
        while (left < right && decoration(plain.codePointAt(left))) left += Character.charCount(plain.codePointAt(left));
        while (right > left && decoration(plain.codePointBefore(right))) right -= Character.charCount(plain.codePointBefore(right));
        return plain.substring(left, right);
    }

    private boolean parse(TLRPC.Message message) {
        String source = message.message;
        // Native entity offsets count UTF-16 units before zero-width/width normalization.
        List<TLRPC.MessageEntity> spans = new ArrayList<>();
        if (message.entities != null) {
            for (TLRPC.MessageEntity e : message.entities) {
                if (e instanceof TLRPC.TL_messageEntityTextUrl || e instanceof TLRPC.TL_messageEntityMentionName
                        || e instanceof TLRPC.TL_messageEntityUrl || e instanceof TLRPC.TL_messageEntityEmail
                        || e instanceof TLRPC.TL_messageEntityMention || e instanceof TLRPC.TL_messageEntityPhone
                        || e instanceof TLRPC.TL_messageEntityTonAddress) {
                    if (e.offset < 0 || e.length <= 0 || e.offset > source.length() - e.length) return false;
                    spans.add(e);
                }
            }
        }
        Collections.sort(spans, (a, b) -> Integer.compare(a.offset, b.offset));
        int cursor = 0;
        for (TLRPC.MessageEntity e : spans) {
            if (e.offset < cursor || !scan(source.substring(cursor, e.offset))) return false;
            cursor = e.offset + e.length;
            String label = clean(source.substring(e.offset, cursor));
            if (e instanceof TLRPC.TL_messageEntityTextUrl) {
                if (e.url == null || e.url.isEmpty() || e.url.length() > MAX_LINK || e.url.indexOf('\0') >= 0) return false;
                String link = clean(e.url).trim();
                if (link.isEmpty()) return false;
                // The label is not another destination. Keep the actual link even for unsupported schemes.
                appendPlain(label);
                token(link, url(link), true);
            } else if (e instanceof TLRPC.TL_messageEntityMentionName) {
                long id = ((TLRPC.TL_messageEntityMentionName) e).user_id;
                if (id <= 0) return false;
                appendPlain(label);
                token("id:" + id, "tg:id:" + id, true);
            } else if (e instanceof TLRPC.TL_messageEntityPhone) {
                String prefix = source.substring(Math.max(0, e.offset - 40), e.offset);
                token(label, NUMBER_LABEL.matcher(clean(prefix)).find() ? null : phone(label), false);
            } else if (e instanceof TLRPC.TL_messageEntityTonAddress) {
                token(label, ton(label), false);
            } else if (e instanceof TLRPC.TL_messageEntityMention) {
                boolean valid = label.startsWith("@") && (e.offset == 0 || !isIdent(source.charAt(e.offset - 1)));
                token(label, valid ? username(label.substring(1), null) : null, false);
            } else if (e instanceof TLRPC.TL_messageEntityEmail) {
                token(label, null, false);
            } else {
                if (label.length() > MAX_LINK) return false;
                token(label, url(label), false);
            }
            if (body.length() > MAX_TEXT * 2 || targets.size() > MAX_TARGETS) return false;
        }
        return scan(source.substring(cursor)) && body.length() <= MAX_TEXT * 2;
    }

    private static boolean isIdent(char c) {
        return c == '_' || c == '.' || c == '-' || c == '+' || c == '%' ||
                c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' || c >= '0' && c <= '9';
    }

    private boolean scan(String source) {
        // Split prose separators before folding them to ASCII, where they are valid URL characters.
        Matcher breaks = BREAK.matcher(source);
        int pos = 0;
        while (breaks.find()) {
            if (breaks.start() != pos && !scanPart(clean(source.substring(pos, breaks.start())))) return false;
            appendPlain(clean(breaks.group()));
            pos = breaks.end();
        }
        return pos == source.length() || scanPart(clean(source.substring(pos)));
    }

    private boolean scanPart(String s) {
        Matcher m = TOKENS.matcher(s);
        int pos = 0;
        while (m.find()) {
            if (++candidates > MAX_ENTITIES || m.end() - m.start() > MAX_LINK) return false;
            appendPlain(s.substring(pos, m.start()));
            String raw = m.group();
            String key;
            if (m.start(1) >= 0) {
                raw = trimUrl(raw);
                key = url(raw);
            } else if (m.start(2) >= 0) {
                key = username(raw.substring(1), null);
            } else if (m.start(3) >= 0) {
                key = address(raw);
            } else {
                key = NUMBER_LABEL.matcher(s.substring(Math.max(0, m.start() - 40), m.start())).find()
                        ? null : phone(raw);
            }
            token(raw, key, false);
            if (targets.size() > MAX_TARGETS) return false;
            pos = m.start() + raw.length();
        }
        appendPlain(s.substring(pos));
        return true;
    }

    private void token(String raw, String key, boolean hidden) {
        if (key != null) targets.add("target:" + key);
        // Never lowercase an invitation, opaque path or wallet. NUL is excluded from user input.
        if (key != null && raw.startsWith("@")) raw = raw.toLowerCase(Locale.ROOT);
        body.append(hidden ? "\0H" : "\0V").append(raw).append('\0');
    }

    private void appendPlain(String value) {
        body.append(value.toLowerCase(Locale.ROOT));
    }

    private static String clean(String raw) {
        StringBuilder out = new StringBuilder(raw.length());
        boolean space = false;
        for (int i = 0; i < raw.length();) {
            int c = raw.codePointAt(i);
            i += Character.charCount(c);
            if (c >= 0xff01 && c <= 0xff5e) c -= 0xfee0;
            if (Character.getType(c) == Character.FORMAT || c == 0x034f
                    || c >= 0xfe00 && c <= 0xfe0f || c >= 0xe0100 && c <= 0xe01ef) continue;
            if (Character.isWhitespace(c) || Character.isSpaceChar(c)) {
                if (!space) out.append(' ');
                space = true;
            } else {
                out.appendCodePoint(c);
                space = false;
            }
        }
        return out.toString();
    }

    private static boolean decoration(int c) {
        if (c == 0 || c == '@' || c == '#' || c == '+' || c == '_') return false;
        return !Character.isLetterOrDigit(c) && Character.getType(c) != Character.NON_SPACING_MARK;
    }

    private static boolean eligible(String value) {
        int count = 0;
        boolean letter = false;
        for (int i = 0; i < value.length();) {
            int c = value.codePointAt(i);
            i += Character.charCount(c);
            if (Character.isLetterOrDigit(c) && (i == value.length() || value.charAt(i) != 0x20e3)) count++;
            if (Character.isLetter(c)) letter = true;
        }
        if (count < 8 || !letter || GREETING.matcher(value).matches()) return false;
        int p = 0;
        while (p < value.length() && !Character.isDigit(value.charAt(p))) p++;
        if (p == value.length()) return true;
        String prefix = value.substring(Math.max(0, p - 40), p).replace("+", "");
        return !NUMBER_LABEL.matcher(prefix).find()
                && !NUMBER_LABEL.matcher(ORDER_PREFIX.matcher(prefix).replaceFirst("")).find();
    }

    private static String trimUrl(String value) {
        int end = value.length();
        while (end > 0 && ".,;!)]}’".indexOf(value.charAt(end - 1)) >= 0) end--;
        return value.substring(0, end);
    }

    private static String username(String user, String post) {
        if (user == null || !NAME.matcher(user).matches()) return null;
        user = user.toLowerCase(Locale.ROOT);
        if (RESERVED.matcher(user).matches() || post != null && !POST.matcher(post).matches()) return null;
        return "tg:user:" + user + (post == null ? "" : "/" + post);
    }

    private static String invite(String hash) {
        if (!INVITE.matcher(hash).matches()) return null;
        return "tg:invite:" + hash;
    }

    // No URL fetching, DNS resolution, percent decoding, query sorting or redirect expansion.
    private static String url(String raw) {
        if (raw.regionMatches(true, 0, "tel:", 0, 4)) return phone(raw.substring(4));
        if (raw.startsWith("@")) return username(raw.substring(1), null);
        URI uri;
        try {
            uri = new URI(SCHEME.matcher(raw).find() ? raw : "https://" + raw);
        } catch (URISyntaxException invalid) {
            return null;
        }
        if (uri.getHost() == null || uri.getScheme() == null || uri.getRawUserInfo() != null
                || uri.getPort() > 65535 || uri.getPort() == 0 || uri.getRawAuthority().endsWith(":")) return null;
        String host = uri.getHost().toLowerCase(Locale.ROOT);
        String scheme = uri.getScheme().toLowerCase(Locale.ROOT);
        String path = uri.getRawPath();
        String query = canonicalQuery(uri.getRawQuery());
        String fragment = uri.getRawFragment() == null ? "" : "#" + uri.getRawFragment();
        if (scheme.equals("tg")) {
            if (uri.getPort() != -1 || !path.isEmpty() && !path.equals("/") || !fragment.isEmpty()) return null;
            if (host.equals("join") && query.startsWith("?invite=")) return invite(query.substring(8));
            if (!host.equals("resolve") || query.isEmpty()) return null;
            String user = null, post = null;
            for (String arg : query.substring(1).split("&", -1)) {
                if (arg.startsWith("domain=") && user == null) user = arg.substring(7);
                else if (arg.startsWith("post=") && post == null) post = arg.substring(5);
                else return null;
            }
            return username(user, post);
        }
        if (scheme.equals("ton") && host.equals("transfer") && uri.getPort() == -1 && path.startsWith("/")) {
            return ton(path.substring(1));
        }
        if (!scheme.equals("http") && !scheme.equals("https")) return null;
        int port = uri.getPort();
        if (port == (scheme.equals("https") ? 443 : 80)) port = -1;
        if (host.equals("t.me") || host.equals("telegram.me") || host.equals("telegram.dog")) {
            if (port != -1 || !path.startsWith("/") || !fragment.isEmpty()) return null;
            if (path.startsWith("/+") && query.isEmpty()) {
                String token = path.substring(2);
                return token.matches("[0-9]+") ? phone("+" + token) : invite(token);
            }
            if (path.startsWith("/joinchat/") && query.isEmpty()) return invite(path.substring(10));
            String name = path.startsWith("/s/") ? path.substring(3) : path.substring(1);
            if (name.endsWith("/")) name = name.substring(0, name.length() - 1);
            int i = name.indexOf('/');
            String key = i < 0 ? username(name, null) : username(name.substring(0, i), name.substring(i + 1));
            return key == null ? null : key + query;
        }
        if (host.indexOf('.') < 1 || host.endsWith(".")) return null;
        return "web:" + scheme + "://" + host + (port < 0 ? "" : ":" + port) + path + query + fragment;
    }

    private static String canonicalQuery(String query) {
        if (query == null || query.isEmpty()) return "";
        StringBuilder out = new StringBuilder();
        for (String param : query.split("&", -1)) {
            if (param.regionMatches(true, 0, "utm_", 0, 4)) continue;
            out.append(out.length() == 0 ? '?' : '&').append(param);
        }
        return out.toString();
    }

    private static String phone(String value) {
        if (!PHONE.matcher(value).matches()) return null;
        String digits = value.replaceAll("[() .-]", "");
        if (digits.length() < 9 || digits.length() > 16) return null;
        try {
            // A plus-prefixed number is independent of the device's SIM and default region.
            String e164 = PhoneNumberUtils.formatNumberToE164(digits, "ZZ");
            return digits.equals(e164) ? "tel:" + digits : null;
        } catch (RuntimeException unavailable) {
            return null;
        }
    }

    private static String address(String value) {
        if (value.length() == 34) return tron(value);
        if (value.length() == 42) return validEvm(value.substring(2)) ? "evm:" + value.toLowerCase(Locale.ROOT) : null;
        return ton(value);
    }

    private static String ton(String value) {
        if (!TON_ADDRESS.matcher(value).matches()) return null;
        try {
            // Pure JNI format/checksum validator. Never create a wallet.
            return WalletEngine2.isValidAddress(value) ? "ton:" + value : null;
        } catch (RuntimeException | LinkageError unavailable) {
            return null;
        }
    }

    // EIP-55 uses Keccak, not SHA3-256. Mixed-case strings need a valid checksum.
    private static boolean validEvm(String hex) {
        String lower = hex.toLowerCase(Locale.ROOT);
        if (hex.equals(lower) || hex.equals(hex.toUpperCase(Locale.ROOT))) return true;
        byte[] input = lower.getBytes(StandardCharsets.US_ASCII);
        byte[] hash;
        try {
            hash = MessageDigest.getInstance("KECCAK-256").digest(input);
        } catch (NoSuchAlgorithmException unavailable) {
            hash = addressChecksum(input);
        }
        for (int i = 0; i < hex.length(); i++) {
            char c = hex.charAt(i);
            int mask = (i & 1) == 0 ? 0x80 : 0x08;
            if (Character.isLetter(c) && Character.isUpperCase(c) != ((hash[i / 2] & mask) != 0)) return false;
        }
        return true;
    }

    private static final long[] ROUND = {
        1L, 0x8082L, 0x800000000000808aL, 0x8000000080008000L, 0x808bL, 0x80000001L,
        0x8000000080008081L, 0x8000000000008009L, 0x8aL, 0x88L, 0x80008009L, 0x8000000aL,
        0x8000808bL, 0x800000000000008bL, 0x8000000000008089L, 0x8000000000008003L,
        0x8000000000008002L, 0x8000000000000080L, 0x800aL, 0x800000008000000aL,
        0x8000000080008081L, 0x8000000000008080L, 0x80000001L, 0x8000000080008008L
    };
    private static final int[] ROTATE = {
        0,1,62,28,27, 36,44,6,55,20, 3,10,43,25,39, 41,45,15,21,8, 18,2,61,56,14
    };

    // Android need not expose Keccak-256. EIP-55 always hashes exactly 40 lowercase
    // ASCII bytes in one 136-byte rate block. Only its first 40 nibbles are used.
    private static byte[] addressChecksum(byte[] input) {
        long[] a = new long[25], b = new long[25], parity = new long[5];
        for (int i = 0; i < 40; i++) a[i / 8] |= (long) input[i] << (8 * (i % 8));
        a[5] = 1;
        a[16] = Long.MIN_VALUE;
        for (long rc : ROUND) {
            for (int x = 0; x < 5; x++) parity[x] = a[x] ^ a[x+5] ^ a[x+10] ^ a[x+15] ^ a[x+20];
            for (int x = 0; x < 5; x++) {
                long delta = parity[(x+4)%5] ^ Long.rotateLeft(parity[(x+1)%5], 1);
                for (int y = 0; y < 5; y++) {
                    int i = x + 5*y;
                    b[y + 5*((2*x + 3*y)%5)] = Long.rotateLeft(a[i] ^ delta, ROTATE[i]);
                }
            }
            for (int row = 0; row < 25; row += 5) {
                for (int x = 0; x < 5; x++) {
                    a[row+x] = b[row+x] ^ (~b[row+(x+1)%5] & b[row+(x+2)%5]);
                }
            }
            a[0] ^= rc;
        }
        byte[] out = new byte[20];
        for (int i = 0; i < out.length; i++) out[i] = (byte)(a[i / 8] >>> (8 * (i % 8)));
        return out;
    }

    private static String tron(String value) {
        // A 34-character mainnet address encodes the 0x41 version, 20 bytes and 4 checksum bytes.
        final String alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
        BigInteger result = BigInteger.ZERO;
        for (int i = 0; i < value.length(); i++) {
            int digit = alphabet.indexOf(value.charAt(i));
            if (digit < 0) return null;
            result = result.multiply(BigInteger.valueOf(58)).add(BigInteger.valueOf(digit));
        }
        byte[] data = result.toByteArray();
        if (data.length != 25 || data[0] != 0x41) return null;
        try {
            MessageDigest sha = MessageDigest.getInstance("SHA-256");
            sha.update(data, 0, 21);
            byte[] checksum = sha.digest(sha.digest());
            for (int i = 0; i < 4; i++) if (data[21 + i] != checksum[i]) return null;
            return "tron:" + value;
        } catch (NoSuchAlgorithmException unavailable) {
            return null;
        }
    }
}
