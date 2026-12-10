#!/usr/bin/env python3
"""Exercise Play's content policy with the source under test and Android-independent stubs."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile


def method(source, signature):
    start = source.index(signature)
    opening = source.index('{', start)
    depth = 0
    for end in range(opening, len(source)):
        depth += (source[end] == '{') - (source[end] == '}')
        if depth == 0:
            return source[start:end + 1]
    raise AssertionError(signature)


def run(root, jdk):
    def read(path):
        return (root / 'TMessagesProj/src/main/java/org/telegram' / path).read_text(encoding='utf8')

    editor = read('ui/Components/AIEditorAlert.java')
    controller = read('messenger/MessagesController.java')
    methods = [method(controller, signature) for signature in (
        'public String getRestrictionReason(',
        'private static boolean isAndroidRestriction(',
        'public boolean isSensitive(',
        'public boolean showSensitiveContent()',
    )]
    methods.append(method(editor, 'public static boolean isGenerationEnabled()'))
    code = """
import java.util.*;
public class ContentPolicyHarness {
    static class BuildConfig { static boolean WEGRAM_PLAY_RELEASE; }
    static class BuildVars { static boolean DEBUG_PRIVATE_VERSION; static boolean isBetaApp() { return true; } }
    static class ApplicationLoader { static boolean isStandaloneBuild() { return true; } }
    static class TextUtils { static boolean isEmpty(String value) { return value == null || value.isEmpty(); } }
    static class R { static class string { static final int UnsupportedContent = 1; } }
    static String getString(int id) { return "Unavailable"; }
    static class ContentSettings { boolean sensitive_enabled = true; }
    static class TLRPC { static record RestrictionReason(String platform, String reason, String text) {} }
    ContentSettings contentSettings = new ContentSettings();
    long contentSettingsLoadedTime = System.currentTimeMillis();
    Set<String> ignoreRestrictionReasons = Set.of("sensitive", "copyright");
    static ArrayList<TLRPC.RestrictionReason> reasons(String platform, String reason, String text) {
        return new ArrayList<>(List.of(new TLRPC.RestrictionReason(platform, reason, text)));
    }
""" + '\n'.join(methods) + """
    public static void main(String[] args) {
        var policy = new ContentPolicyHarness();
        BuildConfig.WEGRAM_PLAY_RELEASE = true;
        assert !isGenerationEnabled() && !policy.showSensitiveContent();
        for (String platform : List.of("all", "android-all", "android", "ios-android", "android-ios")) {
            assert "Blocked".equals(policy.getRestrictionReason(reasons(platform, "copyright", "Blocked")));
            assert "Unavailable".equals(policy.getRestrictionReason(reasons(platform, "sensitive", "")));
            assert policy.isSensitive(reasons(platform, "sensitive", ""));
        }
        for (String platform : List.of("ios", "web")) {
            assert policy.getRestrictionReason(reasons(platform, "copyright", "Blocked")) == null;
            assert !policy.isSensitive(reasons(platform, "sensitive", ""));
        }
        BuildConfig.WEGRAM_PLAY_RELEASE = false;
        assert isGenerationEnabled() && policy.showSensitiveContent();
        assert policy.getRestrictionReason(reasons("all", "copyright", "Blocked")) == null;
        assert policy.getRestrictionReason(reasons("android", "other", "Blocked")) == null;
        assert "Blocked".equals(policy.getRestrictionReason(reasons("android-all", "other", "Blocked")));
        assert !policy.isSensitive(reasons("all", "sensitive", ""));
        policy.ignoreRestrictionReasons = Set.of();
        assert policy.isSensitive(reasons("all", "sensitive", ""));
    }
}
"""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'ContentPolicyHarness.java'
        path.write_text(code, encoding='utf8')
        subprocess.run([jdk / 'javac', path], check=True)
        subprocess.run([jdk / 'java', '-ea', '-cp', tmp, 'ContentPolicyHarness'], check=True)

    history = method(controller, 'public void checkSensitive(')
    assert history.index('BuildConfig.WEGRAM_PLAY_RELEASE') < history.index('getRestrictionReason(reasons)') < history.index('sensitiveAgreed.contains(did)')
    blocked = history[history.index('if (restriction != null)'):history.index('if (!isSensitive(reasons)')]
    assert 'createCantOpenAlert(' in blocked and 'canceled.run()' in blocked and 'return;' in blocked
    assert 'checkSensitive(this, dialog_id, load, this::finishFragment)' in read('ui/ChatActivity.java')

    for path, signature, guard, operation in (
        ('ui/Components/AIEditorAlert.java', 'private void request()', 'isGenerationEnabled()', 'buildRequest('),
        ('ui/Components/AIEditorAlert.java', 'private void requestRich()', 'isGenerationEnabled()', 'new TLRPC.TL_messages_composeRichMessageWithAI'),
        ('ui/Components/AIEditorAlert.java', 'private void onAnotherExample(', 'isGenerationEnabled()', 'new TL_aicompose.getToneExample'),
        ('ui/Components/AiAlways.java', 'public static int request(', 'isGenerationEnabled()', 'new TLRPC.TL_messages_composeMessageWithAI'),
        ('ui/Dictation/DictationAi.java', 'public void apply(', 'BuildConfig.WEGRAM_PLAY_RELEASE', 'new TLRPC.TL_messages_composeMessageWithAI'),
        ('ui/iv/RichAIComposeSheet.java', 'private void onButtonClick()', 'BuildConfig.WEGRAM_PLAY_RELEASE', 'new TLRPC.TL_messages_composeRichMessageWithAI'),
        ('messenger/TranslateController.java', 'private void pushToSummarize(', 'BuildConfig.WEGRAM_PLAY_RELEASE', 'new TLRPC.TL_messages_summarizeText'),
    ):
        body = method(read(path), signature)
        assert body.index(guard) < body.index(operation), path
    for name, mode in (('TranslateAlert2', 'reqSum'), ('TranslateAlert3', 'summarized')):
        source = read(f'ui/Components/{name}.java')
        assert source.index(f'if (AIEditorAlert.isGenerationEnabled() && {mode}') < source.index('new TLRPC.TL_messages_summarizeText')
        assert 'new TLRPC.TL_messages_translateText' in source

    gradle = (root / 'TMessagesProj/build.gradle').read_text(encoding='utf8')
    assert 'firebase-appindexing' not in gradle
    launch = read('ui/LaunchActivity.java')
    assert 'com.google.firebase.appindexing' not in launch
    login = read('ui/LoginActivity.java')
    assert login.index('if (r.play_integrity_nonce != null)') < login.index('SAFETYNET_RETIRED') < login.index('WegramLegacyAttestation.request(')
    assert 'else if (BuildConfig.WEGRAM_PLAY_RELEASE)' in login[:login.index('SAFETYNET_RETIRED')].rsplit('});', 1)[-1]
    assert 'page == VIEW_PAY && BuildConfig.WEGRAM_PLAY_RELEASE' in method(login, 'public void setPage(')
    assert 'SafetyNet.getClient(' not in login
    editions = root / 'TMessagesProj/src'
    legacy = ('java/org/telegram/messenger/WegramLegacyAttestation.java', 'java/org/telegram/ui/LegacyPaymentSdk.java')
    for name, provider in zip(legacy, ('com.google.android.gms.safetynet', 'com.stripe.android'), strict=True):
        assert provider in (editions / 'directDistribution' / name).read_text(encoding='utf8')
        assert provider not in (editions / 'playDistribution' / name).read_text(encoding='utf8')

    print('Play Android server restrictions, non-Play behavior, AI request guards, and login SDK wiring passed.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--jdk', type=Path, default=None, help='JDK bin directory')
    args = parser.parse_args()
    default_javac = shutil.which('javac')
    if args.jdk is None and default_javac is None:
        parser.error('javac must be on PATH or provided via --jdk')
    run(Path(__file__).resolve().parents[2], args.jdk or Path(default_javac).parent)
