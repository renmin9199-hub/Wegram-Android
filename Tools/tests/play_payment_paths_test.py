#!/usr/bin/env python3
"""Check Play checkout rules and known downstream payment paths without buying anything."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET


def method(source, signature):
    start = source.index(signature)
    opening = source.index('{', start)
    depth = 0
    for end in range(opening, len(source)):
        depth += (source[end] == '{') - (source[end] == '}')
        if depth == 0:
            return source[start:end + 1]
    raise AssertionError(signature)


def verify_paths(root):
    def read(path):
        return (root / path).read_text(encoding='utf8')

    def guarded(path, signature, guard, action):
        body = method(read(path), signature)
        assert body.index(guard) < body.index(action), (path, signature)

    stars = 'ui/Stars/StarsController.java'
    for signature in ('public void buy(', 'public void buyGift(Activity', 'public void buyGiveaway('):
        guarded(stars, signature, 'rejectUnavailablePlayPurchase(', 'TL_payments_getPaymentForm')
        guarded(stars, signature, 'BuildVars.allowExternalDigitalPayments()', 'TL_payments_getPaymentForm')
    assert 'TL_payments_canPurchaseStore' in method(read(stars), 'public void buy(')
    guarded(stars, 'public void buyResellingGift(TLRPC.TL_payments_paymentFormStarGift form, TL_stars.StarGift gift, long dialogId, TLRPC.TL_textWithEntities message',
            'ton && !BuildVars.allowExternalDigitalPayments()', 'TL_payments_sendStarsForm')
    boosts = 'ui/Components/Premium/boosts/BoostRepository.java'
    for signature in ('public static void payGiftCodeByInvoice', 'public static void payGiveAwayByInvoice'):
        guarded(boosts, signature, '!BuildVars.allowExternalDigitalPayments()', 'TL_payments_getPaymentForm')
    for signature in ('public static void payGiftCodeByGoogle', 'public static void payGiveAwayByGoogle'):
        guarded(boosts, signature, '!(response instanceof TLRPC.TL_boolTrue)', 'launchBillingFlow(')

    payment = 'ui/PaymentFormActivity.java'
    guarded(payment, 'public boolean onFragmentCreate()', 'isExternalCheckoutBlocked()', 'addWeakObserver')
    guarded(payment, 'private void sendData()', 'isExternalCheckoutBlocked()', 'TL_payments_sendPaymentForm')
    for path in ('ui/LaunchActivity.java', 'ui/LinkManager.java', 'ui/bots/BotWebViewSheet.java'):
        source = read(path)
        assert 'TL_payments_paymentFormStars' in source and 'openPaymentForm(' in source and 'new PaymentFormActivity((TLRPC.PaymentReceipt)' in source, path

    guarded('ui/Wallet/GramWalletStaking.java', 'private void prepare(', 'BuildConfig.WEGRAM_PLAY_RELEASE', 'sendRequestTyped')
    guarded('ui/TON/GramEarningsWithdraw.java', 'private static void withdraw(', 'BuildConfig.WEGRAM_PLAY_RELEASE', 'doWithdraw(')
    guarded('ui/TON/GramEarningsWithdraw.java', 'public static void showUseForPurchase(', 'BuildConfig.WEGRAM_PLAY_RELEASE', '.setPositiveButton')
    for path in ('ui/Stars/BotStarsActivity.java', 'ui/ChannelMonetizationLayout.java'):
        guarded(path, 'private void initWithdraw(boolean stars', '!BuildVars.allowExternalRevenuePayouts()',
                'TL_payments_getStarsRevenueWithdrawalUrl')
    guarded('ui/Wallet/WalletActivity.java', 'public boolean onFragmentCreate()', '!BuildVars.allowNativeWallet()',
            'WalletCard2DMaterial.prewarm')
    guarded('ui/Wallet/GramWalletTonConnect.java', 'private static BottomSheet showConnectSheet(',
            '!BuildVars.allowNativeWallet()', 'GramWallet.getInstance')
    guarded('ui/Wallet/GramWalletTonConnect.java',
            'public static void openTransactionRequest(Context context, int currentAccount, long sessionId, int messageId,\n'
            '            Theme.ResourcesProvider resourcesProvider, Runnable onDismiss)',
            '!BuildVars.allowNativeWallet()', 'wallet.tonConnect.load')
    guarded('ui/Wallet/GramWalletWidget.java', 'public static void open(Context context',
            'once.badRequest()', 'GramWallet.getInstance')
    guarded('messenger/BillingController.java', 'BillingFlowParams.SubscriptionUpdateParams subscriptionUpdateParams, boolean checkedConsume)',
            '!BuildVars.canPurchaseInApp()', 'billingClient.launchBillingFlow')
    stars_needed = read('ui/Stars/StarsIntroActivity.java').split('class StarsNeededSheet', 1)[1]
    stars_show = method(stars_needed, 'public void show()')
    try_purchase = stars_show.index('whenPurchased.run()')
    assert stars_show.index('balance >= starsNeeded') < try_purchase < stars_show.index('!BuildVars.canPurchaseInApp()', try_purchase)
    assert stars_show.count('finishUnavailablePurchase()') == 2
    prepaid = method(read('ui/Components/Premium/boosts/BoostPagerBottomSheet.java'),
                     'long dialogId, TL_stories.PrepaidGiveaway prepaidGiveaway)')
    assert 'prepaidGiveaway == null && !' in prepaid and 'BuildVars.canPurchaseInApp()' in prepaid
    assert 'r.request_wallet && !BuildVars.allowNativeWallet()' in read('ui/OAuthSheet.java')
    assert 'if (!BuildVars.allowNativeWallet()) return;\n                    if (gramLayout' in read('ui/Components/ChatAttachAlert.java')
    for signature, rpc in (('public static void buy(', 'buyStarGiftOnchain'), ('public static void buyStarsLot(', 'quoteStarsLot(')):
        guarded('ui/Gifts/OnchainGiftSale.java', signature, 'BuildConfig.WEGRAM_PLAY_RELEASE', rpc)
    guarded('ui/Gifts/OnchainGiftOffers.java', 'public static void send(', 'BuildConfig.WEGRAM_PLAY_RELEASE', 'sendStarGiftOnchainOffer')
    guarded('ui/Stars/GiftOfferSheet.java', 'private void openConfirmAlert()', 'BuildConfig.WEGRAM_PLAY_RELEASE',
            'TL_sendStarGiftOffer')
    print('PASS guarded Play purchase, wallet and payout paths, with existing receipts, Stars spending and prepaid giveaway paths retained')


def verify_flags(root, javac, java):
    build_vars = (root / 'messenger/BuildVars.java').read_text(encoding='utf8')
    payment = (root / 'ui/PaymentFormActivity.java').read_text(encoding='utf8')
    app_config = (root / 'messenger/AppGlobalConfig.java').read_text(encoding='utf8')
    stars_needed = (root / 'ui/Stars/StarsIntroActivity.java').read_text(encoding='utf8').split('class StarsNeededSheet', 1)[1]
    source = """
public class PlayPaymentFlagsTest {
    static class BuildConfig { static boolean WEGRAM_PLAY_RELEASE; }
    static class BillingController { static boolean billingClientEmpty; }
    static class ApplicationLoader { static boolean isStandaloneBuild() { return standalone; } }
    static boolean standalone, direct, huawei;
    static class BuildVars {
        static boolean DEBUG_VERSION;
        static boolean isBetaApp() { return false; }
        static boolean isHuaweiStoreApp() { return huawei; }
        static boolean hasDirectCurrency() { return direct; }
%s
%s
%s
%s
%s
    }
    static class WalletConfig {
        static class ConfigBoolean {
            boolean available;
            boolean get() { return available; }
        }
        ConfigBoolean walletAvailable = new ConfigBoolean();
%s
    }
    static class Checkout {
        static final int STEP_RECEIPT = 5;
        int currentStep;
%s
    }
    static class DialogInterface {
        interface OnDismissListener { void onDismiss(NeededSheet sheet); }
    }
    static class NeededSheet {
        Runnable whenPurchased;
        DialogInterface.OnDismissListener unavailableDismissListener;
%s
    }
    static void check(boolean ok, String name) {
        if (!ok) throw new AssertionError(name);
    }
    public static void main(String[] args) {
        Checkout checkout = new Checkout();
        WalletConfig config = new WalletConfig();
        NeededSheet sheet = new NeededSheet();
        for (boolean play : new boolean[] {false, true}) {
            BuildConfig.WEGRAM_PLAY_RELEASE = play;
            check(BuildVars.canPurchaseInApp() == !play, "new purchase");
            check(BuildVars.allowNativeWallet() == !play, "native wallet");
            check(BuildVars.allowExternalRevenuePayouts() == !play, "external payout");
            for (boolean serverAllowsWallet : new boolean[] {false, true}) {
                config.walletAvailable.available = serverAllowsWallet;
                check(config.isWalletAvailable() == (!play && serverAllowsWallet), "wallet server flag");
            }
            for (int flags = 0; flags < 16; flags++) {
                BillingController.billingClientEmpty = (flags & 1) != 0;
                standalone = (flags & 2) != 0;
                huawei = (flags & 4) != 0;
                direct = (flags & 8) != 0;
                check(BuildVars.useInvoiceBilling() == (!play && flags != 0), "invoice gate: " + play + "/" + flags);
            }
            checkout.currentStep = 0;
            check(checkout.isExternalCheckoutBlocked() == play, "external checkout");
            checkout.currentStep = Checkout.STEP_RECEIPT;
            check(!checkout.isExternalCheckoutBlocked(), "existing receipt");
        }
        int[] dismissals = {0};
        sheet.unavailableDismissListener = dialog -> dismissals[0]++;
        sheet.whenPurchased = () -> { throw new AssertionError("purchase completed on unavailable checkout"); };
        sheet.finishUnavailablePurchase();
        sheet.finishUnavailablePurchase();
        check(dismissals[0] == 1 && sheet.whenPurchased == null, "unavailable checkout clears loading once");
        System.out.println("PASS purchase, wallet and payout flags, legacy invoice flags, existing receipts and checkout completion");
    }
}
""" % (method(build_vars, 'public static boolean allowExternalDigitalPayments()'),
       method(build_vars, 'public static boolean useInvoiceBilling()'),
       method(build_vars, 'public static boolean canPurchaseInApp()'),
       method(build_vars, 'public static boolean allowNativeWallet()'),
       method(build_vars, 'public static boolean allowExternalRevenuePayouts()'),
       method(app_config, 'public boolean isWalletAvailable()'),
       method(payment, 'private boolean isExternalCheckoutBlocked()'),
       method(stars_needed, 'private void finishUnavailablePurchase()'))
    with tempfile.TemporaryDirectory(prefix='wegram-play-purchase-') as temp:
        path = Path(temp) / 'PlayPaymentFlagsTest.java'
        path.write_text(source, encoding='utf8')
        subprocess.run([javac, '-encoding', 'UTF-8', '-d', temp, str(path)], check=True)
        subprocess.run([java, '-cp', temp, 'PlayPaymentFlagsTest'], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--java-home', type=Path)
    args = parser.parse_args()
    javac = str(args.java_home / 'bin/javac') if args.java_home else shutil.which('javac')
    java = str(args.java_home / 'bin/java') if args.java_home else shutil.which('java')
    if not javac or not java:
        parser.error('Provide --java-home or add the JDK to PATH')
    main_src = Path(__file__).resolve().parents[2] / 'TMessagesProj/src/main'
    root = main_src / 'java/org/telegram'
    verify_flags(root, javac, java)
    verify_paths(root)
    locales = sorted((main_src / 'res').glob('values*/wegram_play_purchase.xml'))
    assert len(locales) == 4
    for path in locales:
        message = ET.parse(path).getroot().find("./string[@name='WgPlayPurchaseUnavailable']")
        assert message is not None and message.text, path


if __name__ == '__main__':
    main()
