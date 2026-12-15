"""Run the browser fallback policy with small Android doubles."""

import argparse
from pathlib import Path
import subprocess
import tempfile
from xml.etree import ElementTree


MAIN = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"
JAVA = MAIN / "java/org/telegram"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    jdk = parser.parse_args().jdk.resolve()
    browser = (JAVA / "messenger/browser/Browser.java").read_text(encoding="utf-8")
    view = (JAVA / "ui/web/BotWebViewContainer.java").read_text(encoding="utf-8")
    assert "uri = webFallback(intent);" in browser
    branch = view.split("Uri fallback = Browser.webFallback(intent);", 1)[1].split("catch (", 1)[0]
    assert branch.index("shouldUseExternalBrowserForCleartext(fallback)") < branch.index("loadUrl(fallback")
    assert "Browser.withoutWebAuthTokens(fallback)" in branch
    assert "browser_fallback_url" not in view
    attrs = "{http://schemas.android.com/apk/res/android}"
    providers = ElementTree.parse(MAIN / "AndroidManifest.xml").findall("application/provider")
    assert [p.get(attrs + "exported") for p in providers
            if p.get(attrs + "name", "").endswith(".CallNotificationSoundProvider")] == ["false"]
    start = browser.index("public static Uri webFallback(")
    methods = browser[start:browser.index("public static boolean openInTelegramBrowser(", start)]
    source = """
class WebFallback {
    record Intent(String value) {
        String getStringExtra(String key) { return "browser_fallback_url".equals(key) ? value : null; }
    }
    record Uri(String value) {
        static Uri parse(String raw) { return new Uri(raw); }
        String getScheme() { return java.net.URI.create(value).getScheme(); }
        Uri normalizeScheme() {
            return new Uri(getScheme().toLowerCase(java.util.Locale.ROOT) + value.substring(value.indexOf(':')));
        }
    }
    static class TextUtils { static boolean isEmpty(String s) { return s == null || s.isEmpty(); } }
    static class BuildConfig { static boolean WEGRAM_PLAY_RELEASE; }
    @METHODS@
    public static void main(String[] args) {
        for (String raw : new String[]{null, "", "help", "https:", "https:/help", "tel:123", "file:///help",
                "content://example.org/help", "https://name@example.org/", "https://example.org:70000/"}) {
            if (webFallback(new Intent(raw)) != null) throw new AssertionError(raw);
        }
        Uri https = webFallback(new Intent("HTTPS://example.org/help?q=1#help"));
        Uri http = webFallback(new Intent("http://example.org:8080/help"));
        if (!"https://example.org/help?q=1#help".equals(https.value()) || http == null
                || shouldUseExternalBrowserForCleartext(http)) throw new AssertionError();
        BuildConfig.WEGRAM_PLAY_RELEASE = true;
        if (!shouldUseExternalBrowserForCleartext(http) || shouldUseExternalBrowserForCleartext(https))
            throw new AssertionError();
        System.out.println("PASS browser fallback policy, Play routing and sound provider visibility");
    }
}
"""
    with tempfile.TemporaryDirectory(prefix="wg-fallback-") as folder:
        harness = Path(folder) / "WebFallback.java"
        harness.write_text(source.replace("@METHODS@", methods), encoding="utf-8")
        subprocess.run([jdk / "bin/java", "-Dfile.encoding=UTF-8", harness], cwd=folder, check=True, timeout=40)


if __name__ == "__main__":
    main()
