"""Check the filter history UI wiring and localized row labels."""

from pathlib import Path
import re
import xml.etree.ElementTree as ET


PROJECT = Path(__file__).resolve().parents[2]
MAIN = PROJECT / "TMessagesProj/src/main"
ACTIVITY = MAIN / "java/org/telegram/ui/WegramPrivateChatProtectionActivity.java"


def test_history_wiring():
    source = ACTIVITY.read_text(encoding="utf-8")
    history = source.split("private void fillHistory(", 1)[1].split("protected void onClick(", 1)[0]
    assert "snapshot.todaySuccessCount()" in history
    assert (
        history.index("WgProtectionHistoryToday")
        < history.index("WgProtectionHistoryClear")
        < history.index("for (HistoryEntry row : snapshot.history)")
    )
    assert "WgProtectionUserId, row.userId" in history and '"@" + row.username' in history
    assert "new HistoryIdentity(row.userId, row.messageId)" in history
    assert "HistoryNameMatch" in history and "HistoryMessageMatch" in history
    for result in ("Pending", "Success", "Failed", "Partial"):
        assert f"R.string.WgProtection{result}" in history

    long_press = source.split("protected boolean onLongClick(", 1)[1].split("private void clickSettings(", 1)[0]
    assert "page != Page.HISTORY" in long_press and "isCurrentSession()" in long_press
    assert "Integer.valueOf(item.id).equals(view.getTag())" in long_press
    assert "addToClipboard(Long.toString(userId))" in long_press
    assert "updateAllowlist(snapshot, List.of(userId), true)" in long_press
    assert long_press.count("isPaused()") == 2
    assert "sendRequest(" not in long_press
    assert "WgProtectionHistoryClearConfirm" in source
    assert "clearHistory(currentAccount, owner, session" in source
    assert "wegramPrivateChatProtectionHistoryChanged" in source


def test_history_translations():
    english = None
    source = ACTIVITY.read_text(encoding="utf-8")
    expected = set(re.findall(r"R.string.(WgProtectionHistory\w*|WgProtectionPartial)\b", source))
    for locale in ("values", "values-zh", "values-zh-rCN", "values-zh-rTW"):
        resource = ET.parse(MAIN / "res" / locale / "wegram_private_chat_protection.xml")
        strings = {item.attrib["name"]: item.text for item in resource.findall("string")}
        assert expected <= strings.keys(), locale
        assert all(strings[key] for key in expected), locale
        placeholders = {
            key: re.findall(r"%\d+\$[ds]", strings[key])
            for key in expected
        }
        if english is None:
            english = placeholders
        else:
            assert placeholders == english, locale


def test_history_refresh_and_navigation():
    source = ACTIVITY.read_text(encoding="utf-8")
    fill = source.split("protected void fillItems(", 1)[1].split("protected void onClick(", 1)[0]
    assert fill.count("WegramStrings.contextForLanguage(getContext())") == 1
    assert fill.count("canEdit()") == 1
    assert "localized.getResources().getConfiguration()" in fill
    before_history_rows, history_rows = fill.split("for (HistoryEntry row : snapshot.history)", 1)
    assert "new Date(0L)" in before_history_rows and "new Date(" not in history_rows
    assert "date.setTime(row.date * 1000L)" in history_rows

    notification = source.split("public void didReceivedNotification(", 1)[1].split("protected CharSequence getTitle(", 1)[0]
    assert "historyRefreshPending = true;" in notification and "scheduleHistoryRefresh();" in notification
    assert "cancelHistoryRefresh()" not in notification and "load()" not in notification
    scheduler = source.split("private void scheduleHistoryRefresh(", 1)[1].split("private void cancelHistoryRefresh(", 1)[0]
    assert "historyRefreshScheduled || loading || writing" in scheduler
    assert "isPaused()" in scheduler and "isCurrentSession()" in scheduler
    assert "HISTORY_REFRESH_WINDOW_MS = 400;" in source
    assert "runOnUIThread(historyRefresh, HISTORY_REFRESH_WINDOW_MS)" in scheduler
    for method in ("onPause", "onFragmentDestroy"):
        body = source.split(f"public void {method}() {{", 1)[1].split("super.", 1)[0]
        assert "cancelHistoryRefresh();" in body

    click = source.split("protected void onClick(", 1)[1].split("private boolean usesBoundRow(", 1)[0]
    assert "|| openingPage) return;" in click
    presentation = source.split("private void presentPage(", 1)[1].split("private String text(", 1)[0]
    assert presentation.index("openingPage = true;") < presentation.index("presentFragment(fragment)")
    assert "if (!presentFragment(fragment)) openingPage = false;" in presentation
    resume = source.split("public void onResume() {", 1)[1].split("public void onPause()", 1)[0]
    assert "openingPage = false;" in resume


if __name__ == "__main__":
    test_history_wiring()
    test_history_translations()
    test_history_refresh_and_navigation()
    print("Filter history UI, refresh scheduling, and four locale resources passed")
