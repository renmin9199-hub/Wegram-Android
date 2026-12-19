#!/usr/bin/env python3
"""Run the production mass-spam key builder with stub Android phone and native TON validators."""

import argparse
from pathlib import Path
import subprocess
import tempfile


TL = """
package org.telegram.tgnet;
import java.util.ArrayList;
public class TLRPC {
    public static class Peer { public long user_id; }
    public static class TL_username {
        public String username;
        public TL_username(String name) { username = name; }
    }
    public static class User {
        public long id;
        public String username;
        public ArrayList<TL_username> usernames = new ArrayList<>();
    }
    public static class Message {
        public Peer from_id, peer_id;
        public String message;
        public ArrayList<MessageEntity> entities = new ArrayList<>();
    }
    public static class MessageEntity { public String url; public int offset, length; }
    public static class TL_messageEntityUrl extends MessageEntity {}
    public static class TL_messageEntityTextUrl extends MessageEntity {}
    public static class TL_messageEntityMention extends MessageEntity {}
    public static class TL_messageEntityMentionName extends MessageEntity { public long user_id; }
    public static class TL_messageEntityEmail extends MessageEntity {}
    public static class TL_messageEntityTonAddress extends MessageEntity {}
    public static class TL_messageEntityPhone extends MessageEntity {}
    public static class TL_messageEntityBold extends MessageEntity {}
}
"""

PHONE = r"""
package android.telephony;
public class PhoneNumberUtils {
    public static String formatNumberToE164(String digits, String region) {
        if (!region.equals("ZZ")) throw new AssertionError("Unexpected region");
        return digits.matches("\\+(?:14155550123|8613800138000|442079460000)") ? digits : null;
    }
}
"""

TON = """
package org.telegram.ui.Wallet;
public class WalletEngine2 {
    public static boolean missing;
    public static boolean isValidAddress(String address) {
        if (missing) throw new UnsatisfiedLinkError();
        return address.equals("EQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAM9c")
                || address.equals("0:" + "0".repeat(64));
    }
}
"""

HARNESS = r"""
package org.telegram.messenger;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.Wallet.WalletEngine2;
import java.util.*;

class UserConfig {
    static UserConfig[] slots = new UserConfig[30];
    static int[] getActivatedAccounts() { return new int[] {0, 29}; }
    static UserConfig getAccountForDisplay(int slot) { return slots[slot]; }
    static UserConfig getInstance(int slot) { return slots[slot]; }
    long getClientUserId() { return user.id; }
    TLRPC.User user = new TLRPC.User();
    TLRPC.User getCurrentUser() { return user; }
    static {
        slots[0] = new UserConfig();
        slots[0].user.id = 9012345678L;
        slots[0].user.username = "LocalName";
        slots[29] = new UserConfig();
        slots[29].user.id = 9012345679L;
        slots[29].user.usernames.add(new TLRPC.TL_username("SleepingAlias"));
        slots[29].user.usernames.add(new TLRPC.TL_username("OtherAlias"));
    }
}

public class CheckMassSpamKeys {
    static int assertions;
    static void check(boolean ok, String reason) {
        assertions++;
        if (!ok) throw new AssertionError(reason);
    }
    static TLRPC.Message m(String text) {
        TLRPC.Message msg = new TLRPC.Message();
        msg.message = text;
        return msg;
    }
    static TLRPC.Message entity(TLRPC.Message msg, TLRPC.MessageEntity e, String label) {
        e.offset = msg.message.indexOf(label);
        check(e.offset >= 0, "fixture");
        e.length = label.length();
        msg.entities.add(e);
        return msg;
    }
    static TLRPC.Message hidden(String text, String label, String href) {
        TLRPC.MessageEntity e = new TLRPC.TL_messageEntityTextUrl();
        e.url = href;
        return entity(m(text), e, label);
    }
    static List<String> keys(TLRPC.Message msg) {
        List<String> out = WegramMassSpamKeys.keys(msg);
        check(out.size() == new HashSet<>(out).size(), "duplicate keys");
        check(out.stream().allMatch(k -> k.startsWith("text:") || k.startsWith("target:")), "key type");
        return out;
    }
    static List<String> targets(TLRPC.Message msg) {
        List<String> t = new ArrayList<>();
        for (String v : keys(msg)) if (v.startsWith("target:")) t.add(v.substring(7));
        return t;
    }
    static List<String> targets(String value) { return targets(m(value)); }
    static String text(TLRPC.Message msg) {
        List<String> all = keys(msg);
        return !all.isEmpty() && all.get(0).startsWith("text:") ? all.get(0).substring(5) : null;
    }
    static String text(String value) { return text(m(value)); }
    static void expect(TLRPC.Message msg, String... expected) {
        List<String> got = targets(msg);
        check(got.equals(Arrays.asList(expected)), "fixture " + msg.message + ": " + got + " != " + Arrays.toString(expected));
    }
    static void expect(String msg, String... expected) { expect(m(msg), expected); }
    static void unequal(String a, String b) { check(Collections.disjoint(keys(m(a)), keys(m(b))), "IDs collapsed"); }

    public static void main(String... args) {
        check(WegramMassSpamKeys.keys(null).isEmpty(), "null");
        for (String s : new String[] {null, "", "    ", "🚀🚀🚀🚀🚀🚀🚀🚀", "1️⃣".repeat(9), "hello!", "Hello THERE",
                "HOW ARE YOU?", "Hi, how are you?", "Good morning!", "Good afternoon", "Nice to meet you!",
                "你好，请问你在吗？", "你好很高兴认识你", "12345678901", "abc1234", "12345678", "2026-12-17",
                "验证码：12345678", "订单号 1234567890123", "Order ID: 123456789012345", "OTP 12345678",
                "订单号 +8613800138000", "订单号 AB123456789", "Your verification code is: 12345678",
                "验证码为12345678", "1️⃣".repeat(8) + "x", "零".repeat(7), "a".repeat(16385), "x\0y1234567890"}) {
            check(keys(m(s)).isEmpty(), "not skipped: " + s);
        }
        check(text(" ☀️  ＢＵＹ　 N\u200BOW\t １２３４ ✨ ").equals("buy now 1234"), "width/space");
        check(text("每日在线推广测试").equals("每日在线推广测试"), "8 CJK letters");
        check(text("1234.ABCD").equals("1234.abcd"), "internal dot");
        check(text("🌈 促销信息看过来１ 🎈").equals("促销信息看过来1"), "edge emoji");
        check(text("A1B2\u200dC3D4").equals("a1b2c3d4"), "joiners");
        unequal("message number 123", "message number 124");
        unequal("hello,world!", "hello.world!");
        unequal("编号保持差异的有效文字 1️⃣", "编号保持差异的有效文字 2️⃣");
        check(text("Hello，World。").equals("hello,world"), "punctuation width");
        unequal("Buy something here!", "Buy something there!");
        check(text("abc12345") != null && text("abc1234") == null, "short threshold");

        String account = "tg:user:example";
        for (String link : new String[] {"@Example", "＠Ｅｘａｍｐｌｅ", "t.me/EXAMPLE", "hTtPs://t.me/Example/",
                "https://TELEGRAM.ME/example", "tg://resolve?domain=example", "联络@ex\u200bample！"}) {
            expect(link, account);
        }
        expect("@EXAMPLE @example t.me/Example tg://resolve?domain=EXAMPLE", account);
        expect("@Example @Another", account, "tg:user:another");
        expect("联系t.me/Example，咨询t.me/another。", account, "tg:user:another");
        expect("t.me/Example、t.me/another！", account, "tg:user:another");
        expect("t.me/example/321", account + "/321");
        expect("t.me/s/example/321", account + "/321");
        expect("tg://resolve?post=321&domain=Example", account + "/321");
        expect("tg://resolve?domain=Example&post=321", account + "/321");
        unequal("t.me/example/321", "t.me/example/123");
        expect("@example.com jane.smith@example.org");
        expect("hello+mail@Example");
        expect("https://t.me/share/url?url=https://example.org/@example");
        expect("https://example.org/t.me/Example", "web:https://example.org/t.me/Example");
        expect("https://t.me@other.org/Example");
        expect("https://t.me.evil.org/Example", "web:https://t.me.evil.org/Example");
        expect("t.me.evil.org/Example", "web:https://t.me.evil.org/Example");
        expect("https://t.me:1234/Example");
        expect("t.me:/example");
        expect("tg://resolve?domain=example&domain=example");
        expect("t.me/addstickers/Example");
        expect("t.me/iv?url=https://example.org");
        expect("t.me/" + "x".repeat(33));
        expect("@abcd @example_");
        expect("@example" + "x".repeat(33));
        String code = "AbC_DE-f99";
        for (String link : new String[]{"t.me/+" + code, "https://t.me/joinchat/" + code, "tg://join?invite=" + code}) {
            expect(link, "tg:invite:" + code);
        }
        unequal("广告链接 t.me/+" + code, "广告链接 t.me/+" + code.toLowerCase(Locale.ROOT));
        expect("t.me/+14155550123", "tel:+14155550123");
        expect("t.me/+123456");
        expect("t.me/+" + code + "/trailing");

        String url = "web:https://shop.example.org/Product?id=17&b=2";
        expect("https://SHOP.example.org:443/Product?UTM_source=sp&id=17&utm_medium=x&b=2", url);
        expect("shop.example.org/Product?id=17&b=2", url);
        expect("http://Example.org:80/x?UTM_SOURCE=a", "web:http://example.org/x");
        expect("https://Example.org:8080/x#V2", "web:https://example.org:8080/x#V2");
        expect("https://Example.org/u?q=Foo&gclid=ABC", "web:https://example.org/u?q=Foo&gclid=ABC");
        unequal("https://shop.example.org/Product", "https://shop.example.org/product");
        unequal("https://example.org/?a=Foo", "https://example.org/?a=foo");
        unequal("https://example.org/a", "https://example.org/b");
        unequal("https://example.org/a?x=1", "https://example.org/a?x=2");
        expect("https://foo.example.com:70000/x");
        expect("123.com/a", "web:https://123.com/a");
        expect("site.org/Offer?ref=https://shop.org/Hello", "web:https://site.org/Offer?ref=https://shop.org/Hello");
        expect("https://site.org/item,cat;v=3", "web:https://site.org/item,cat;v=3");
        expect("t.me/share/url?url=https://example.org/Offer");
        expect("mailto:user@example.org");
        expect("ad t.me/Example https://shop.example.org/Product?id=17&b=2", account, url);

        TLRPC.Message a = hidden("🚀Get this offer today", "this offer", "https://example.org/a");
        TLRPC.Message b = hidden("🚀Get this offer today", "this offer", "https://example.org/b");
        expect(a, "web:https://example.org/a");
        check(!text(a).equals(text(b)), "hidden href");
        expect(hidden("Visit @another", "@another", "https://t.me/Example"), account);
        expect(hidden("ok", "ok", "javascript:example"));
        expect(hidden("了解详情", "了解详情", "https://t.me/+" + code), "tg:invite:" + code);
        expect(hidden("Visit @example", "Visit", "tg://resolve?domain=Example"), account);
        expect(hidden("点击这里查看活动详情", "点击这里", "https://t.me.evil.org/Example"), "web:https://t.me.evil.org/Example");
        check(text(hidden("ok", "ok", "https://example.org")) == null, "hidden destination not text");
        expect(entity(m("优惠 https://T.ME/EXAMPLE"), new TLRPC.TL_messageEntityUrl(), "https://T.ME/EXAMPLE"), account);
        expect(entity(m("Hi @example"), new TLRPC.TL_messageEntityMention(), "@example"), account);
        expect(entity(m("x@example.com"), new TLRPC.TL_messageEntityEmail(), "x@example.com"));
        TLRPC.TL_messageEntityMentionName named = new TLRPC.TL_messageEntityMentionName();
        named.user_id = 9876543210L;
        expect(entity(m("联系客服"), named, "客服"), "tg:id:9876543210");
        TLRPC.TL_messageEntityMentionName self = new TLRPC.TL_messageEntityMentionName();
        self.user_id = UserConfig.slots[29].user.id;
        check(keys(entity(m("请问可以咨询一下客服吗"), self, "客服")).isEmpty(), "local ID via entity");
        for (String name : List.of("@localname", "t.me/SleepingAlias", "tg://resolve?domain=OtherAlias",
                "https://telegram.me/LOCALNAME?start=Hello", "9012345679", "tg://user?id=9012345678")) {
            check(keys(m("请问可以咨询一下客服吗 " + name)).isEmpty(), "local reference " + name);
        }
        check(keys(hidden("请问可以咨询一下客服吗", "客服", "https://t.me/OtherAlias")).isEmpty(), "hidden own link");
        check(keys(m("请问可以咨询一下客服吗 @SleepingAlias https://example.org/pay"))
                .equals(List.of("target:web:https://example.org/pay")), "retain unrelated external target only");
        expect("@localnameX", "tg:user:localnamex");
        check(text("请问可以咨询一下客服吗 90123456790") != null, "local ID must match whole number");
        TLRPC.Message ownSender = m("customer support @example");
        ownSender.from_id = new TLRPC.Peer();
        ownSender.from_id.user_id = UserConfig.slots[29].user.id;
        check(keys(ownSender).isEmpty(), "own sender from sleeping account");
        UserConfig.slots[29].user.usernames.clear();
        expect("@SleepingAlias", "tg:user:sleepingalias");
        TLRPC.Message dead = hidden("Click here for details", "here", "https://example.org");
        dead.entities.get(0).offset = Integer.MAX_VALUE;
        check(keys(dead).isEmpty(), "bounds fail closed");

        expect("+1 (415) 555-0123", "tel:+14155550123");
        expect("咨询 ＋８６ １３８ ００１３ ８０００", "tel:+8613800138000");
        expect(hidden("☎", "☎", "tel:+442079460000"), "tel:+442079460000");
        expect(entity(m("拨打+14155550123"), new TLRPC.TL_messageEntityPhone(), "+14155550123"), "tel:+14155550123");
        expect("+1-2026-12-17");
        expect("Contact 13800138000");
        expect("Order +14155550123");
        expect("Verification code is +14155550123");
        expect("验证码为+14155550123");
        expect("+01234567890123");

        String tron = "T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb";
        expect(tron, "tron:" + tron);
        expect(tron.substring(0, 33) + "z");
        expect("x" + tron);
        expect(tron + "x");
        String evm = "0xde709f2102306220921060314715629080e2fb77";
        expect(evm, "evm:" + evm);
        expect("0x" + evm.substring(2).toUpperCase(Locale.ROOT), "evm:" + evm);
        for (String mixed : List.of("0x5AEDA56215b167893e80B4fE645BA6d5Bab767DE",
                "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359",
                "0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB",
                "0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb")) {
            expect(mixed, "evm:" + mixed.toLowerCase(Locale.ROOT));
            for (int i=2; i<mixed.length(); i++) {
                char c = mixed.charAt(i);
                if (Character.isLetter(c)) {
                    expect(mixed.substring(0, i) + (char)(c ^ 32) + mixed.substring(i+1));
                }
            }
        }
        expect(evm + "0");
        expect(evm.substring(0, 41));
        expect(evm.replace("de", "De"));
        String ton = "EQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAM9c";
        expect(ton, "ton:" + ton);
        expect("ton://transfer/" + ton + "?amount=123", "ton:" + ton);
        expect("ton://transfer/" + ton + "/extra");
        expect("ton://transfer/" + ton + "?amount=123 " + ton, "ton:" + ton);
        expect(entity(m(ton), new TLRPC.TL_messageEntityTonAddress(), ton), "ton:" + ton);
        expect("0:" + "0".repeat(64), "ton:0:" + "0".repeat(64));
        expect(ton.substring(0, 47) + "X");
        WalletEngine2.missing = true;
        expect(ton);

        StringBuilder many = new StringBuilder();
        for (int i = 0; i < 32; i++) many.append("@public").append(i).append(" ");
        check(targets(many.toString()).size() == 32, "32 unique");
        check(keys(m(many + "@excess")).isEmpty(), "many targets fail closed");
        check(keys(m("x".repeat(4096) + " https://a.example.org/" + "x".repeat(2048))).isEmpty(), "large URLs");
        TLRPC.Message tooMany = m("Contact @example");
        for (int i = 0; i <= 256; i++) tooMany.entities.add(new TLRPC.TL_messageEntityBold());
        check(keys(tooMany).isEmpty(), "too many entities");
        for (String sample : new String[]{".-x", "a.", "😀", "\u200b", "_", " +1 ", " @", "x://", "向a."}) {
            keys(m(sample.repeat(4096)));
        }
        System.out.println("PASS " + assertions + " mass spam keys checks (Android E.164 and native TON APIs stubbed)");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    source = root / "TMessagesProj/src/main/java/org/telegram/messenger/WegramMassSpamKeys.java"
    with tempfile.TemporaryDirectory(prefix="spam-keys-", dir=root / 'Tools/tests') as temp:
        work = Path(temp)
        files = []
        for name, code in (("TLRPC", TL), ("PhoneNumberUtils", PHONE), ("WalletEngine2", TON), ("CheckMassSpamKeys", HARNESS)):
            f = work / (name + ".java")
            f.write_text(code, encoding="utf-8")
            files.append(f)
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", work, source, *files], check=True, timeout=90)
        subprocess.run([args.java, "-cp", work, "org.telegram.messenger.CheckMassSpamKeys"], check=True, timeout=30)


if __name__ == "__main__":
    main()
