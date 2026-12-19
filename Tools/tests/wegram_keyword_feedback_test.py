#!/usr/bin/env python3
"""Exercise the shared keyword settings screen with deferred save responses on the host."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET


FIXTURE = r"""
import java.util.*;
import java.util.regex.*;

public final class KeywordFeedbackFixture {
    @interface StringRes {}
    interface Click { void run(View view); }
    interface InputFilter {
        CharSequence filter(CharSequence source, int start, int end, CharSequence dest, int dstart, int dend);
    }
    static class View {
        Click listener;
        boolean enabled = true;
        void setOnClickListener(Click next) { listener = next; }
        void setEnabled(boolean next) { enabled = next; }
        void click() { listener.run(this); }
    }
    static class TextView extends View { void setTextColor(int color) {} }
    static class EditTextBoldCursor extends TextView {
        String value = "";
        CharSequence error;
        InputFilter[] filters = new InputFilter[0];
        EditTextBoldCursor(Context context) {}
        void setInputType(int flags) {}
        void setSingleLine(boolean singleLine) {}
        void setTextSize(int unit, float size) {}
        void setMinLines(int lines) {}
        void setMaxLines(int lines) {}
        void setGravity(int gravity) {}
        void setBackground(Object drawable) {}
        void setFilters(InputFilter[] filters) { this.filters = filters; }
        void setError(CharSequence error) { this.error = error; }
        void setText(CharSequence text) { replace(0, value.length(), text); }
        void replace(int from, int to, CharSequence text) {
            for (InputFilter filter : filters) {
                CharSequence replacement = filter.filter(text, 0, text.length(), value, from, to);
                if (replacement != null) text = replacement;
            }
            value = value.substring(0, from) + text + value.substring(to);
        }
        String getText() { return value; }
        int length() { return value.length(); }
        void setSelection(int position) {}
        void requestFocus() {}
    }
    static class FrameLayout extends View {
        EditTextBoldCursor editor;
        FrameLayout(Context context) {}
        void addView(EditTextBoldCursor child, Object params) { editor = child; }
    }
    static class AlertDialog {
        static final int BUTTON_POSITIVE = 1, BUTTON_NEGATIVE = 2;
        final TextView positive = new TextView(), negative = new TextView();
        boolean showing = true, cancelable = true, outside = true;
        CharSequence message;
        FrameLayout content;
        java.util.function.Consumer<AlertDialog> onDismiss;
        View getButton(int which) { return which == BUTTON_POSITIVE ? positive : negative; }
        void setMessage(CharSequence text) { message = text; }
        void setCancelable(boolean next) { cancelable = next; }
        void setCanceledOnTouchOutside(boolean next) { outside = next; }
        void makeRed(int button) {}
        boolean isShowing() { return showing; }
        void dismiss() {
            if (!showing) return;
            showing = false;
            if (onDismiss != null) onDismiss.accept(this);
        }
        static class Builder {
            final AlertDialog dialog = new AlertDialog();
            Builder(Context context, Object provider) {}
            Builder setTitle(CharSequence title) { return this; }
            Builder setNegativeButton(CharSequence label, Object listener) { return this; }
            Builder setPositiveButton(CharSequence label, Object listener) { return this; }
            Builder setMessage(CharSequence text) { dialog.setMessage(text); return this; }
            Builder setView(FrameLayout view) { dialog.content = view; return this; }
            AlertDialog create() { return dialog; }
        }
    }
    static final List<String> bulletins = new ArrayList<>();
    static class BulletinFactory {
        static BulletinFactory of(UniversalFragment fragment) { return new BulletinFactory(); }
        Bulletin createSimpleBulletin(int animation, String text, int... options) {
            return new Bulletin(text);
        }
        Bulletin createErrorBulletin(String text) { return new Bulletin(text); }
        record Bulletin(String text) { void show() { bulletins.add(text); } }
    }
    static class Context { String getString(int id, Object... args) { return text(id, args); } }
    static class WegramStrings { static Context contextForLanguage(Context context) { return context; } }
    static class TextUtils { static String join(String delimiter, List<String> parts) { return String.join(delimiter, parts); } }
    static class Theme {
        interface ResourcesProvider {}
        static final int key_windowBackgroundGray = 1, key_divider = 2, key_dialogTextBlack = 3, key_text_RedBold = 4,
                key_dialogTextHint = 5, key_dialogInputField = 6, key_dialogInputFieldActivated = 7;
        static int getColor(int key, Object provider) { return 0; }
        static Object createEditTextDrawable(Context context, int color, int active) { return null; }
    }
    static class ThemeBind {
        static void backgroundColor(View view, int color, Object provider) {}
        static void textColor(View view, int color, Object provider) {}
        static void hintTextColor(View view, int color, Object provider) {}
        static void cursorColor(View view, int color, Object provider) {}
    }
    static class Gravity { static final int START = 1, TOP = 2, LEFT = 4; }
    static class InputType {
        static final int TYPE_CLASS_TEXT = 1, TYPE_TEXT_FLAG_NO_SUGGESTIONS = 2, TYPE_TEXT_FLAG_MULTI_LINE = 4;
    }
    static class LayoutHelper {
        static final int MATCH_PARENT = 1, WRAP_CONTENT = 2;
        static Object createFrame(int width, int height, int gravity, int left, int top, int right, int bottom) { return null; }
    }
    static class AndroidUtilities {
        static void runOnUIThread(Runnable action, long delay) { action.run(); }
        static void showKeyboard(View field) {}
    }
    static class Utilities { interface Callback<T> { void run(T result); } }
    static class UserConfig {
        static int selectedAccount;
        long session = 11;
        long getClientUserId() { return 101; }
        long getLocalDataSession(long owner) { return session; }
    }
    static class UItem {
        final int id;
        final CharSequence text;
        boolean enabled = true, checked;
        UItem(int id, CharSequence text) { this.id = id; this.text = text; }
        UItem accent() { return this; }
        UItem red() { return this; }
        UItem setEnabled(boolean enabled) { this.enabled = enabled; return this; }
        UItem setChecked(boolean checked) { this.checked = checked; return this; }
        static UItem asButton(int id, CharSequence text) { return new UItem(id, text); }
        static UItem asCheck(int id, CharSequence text) { return new UItem(id, text); }
        static UItem asShadow(CharSequence text) { return new UItem(0, text); }
    }
    static class WegramSettingsRows {
        static UItem hint(CharSequence text) { return new UItem(0, text); }
        static UItem header(CharSequence text) { return new UItem(0, text); }
    }
    static class UniversalAdapter {
        final UniversalFragment fragment;
        List<CharSequence> rows = List.of();
        List<UItem> items = List.of();
        UniversalAdapter(UniversalFragment fragment) { this.fragment = fragment; }
        void setApplyBackground(boolean apply) {}
        void update(boolean animated) {
            var next = new ArrayList<UItem>();
            fragment.fillItems(next, this);
            items = next;
            rows = next.stream().map(item -> item.text).toList();
        }
    }
    static class RecyclerListView {
        final UniversalAdapter adapter;
        RecyclerListView(UniversalFragment fragment) { adapter = new UniversalAdapter(fragment); }
        void setSections() {}
        void setSections(boolean sections) {}
        void setSectionsDrawBackground(boolean draw) {}
        void setSectionOutlineColorKey(int key) {}
    }
    static class UniversalFragment {
        int currentAccount;
        boolean isFinished, paused;
        final RecyclerListView listView = new RecyclerListView(this);
        final UserConfig config = new UserConfig();
        AlertDialog dialog;
        UserConfig getUserConfig() { return config; }
        Context getContext() { return new Context(); }
        Theme.ResourcesProvider getResourceProvider() { return null; }
        int getThemedColor(int key) { return key; }
        void setCurrentAccount(int account) { currentAccount = account; }
        void setHasOwnBackground(boolean own) {}
        boolean useSimpleActionBar() { return false; }
        boolean isSupportEdgeToEdge() { return false; }
        RecyclerListView getListViewForSimpleGlass() { return null; }
        boolean isPaused() { return paused; }
        boolean onFragmentCreate() { return true; }
        View createView(Context context) { return new View(); }
        void onResume() { paused = false; }
        void onPause() {
            paused = true;
            if (getVisibleDialog() != null) dialog.dismiss();
        }
        void onFragmentDestroy() {
            isFinished = true;
            if (getVisibleDialog() != null) dialog.dismiss();
        }
        CharSequence getTitle() { return ""; }
        void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {}
        void onClick(UItem item, View view, int position, float x, float y) {}
        boolean onLongClick(UItem item, View view, int position, float x, float y) { return false; }
        AlertDialog showDialog(AlertDialog next, java.util.function.Consumer<AlertDialog> onDismiss) {
            next.onDismiss = onDismiss;
            return dialog = next;
        }
        AlertDialog getVisibleDialog() { return dialog != null && dialog.isShowing() ? dialog : null; }
    }
    static class WegramPrivateChatProtectionStore {
        static String normalizeLiteral(String word) { throw new AssertionError("regex parsing is tested separately"); }
    }
    static class WegramNewsFollowing {
        static final int MAX_WORDS = 100, MAX_WORD_LENGTH = 256;
        enum Result { SAVED, FAILED, UNKNOWN, STALE }
        static boolean alerts, requestedAlerts;
        static int alertWrites;
        static Utilities.Callback<Boolean> pending;
        static List<String> words = List.of("before");
        static boolean areAlertsEnabled(int account) { return alerts; }
        static void readWords(int account, long owner, long session, Utilities.Callback<List<String>> completion) {
            completion.run(words);
        }
        static void setAlertsEnabled(int account, long owner, long session, boolean enabled,
                                     Utilities.Callback<Boolean> completion) {
            require(account == 0 && owner == 101 && session == 11 && pending == null, "alert save pinned to login");
            alertWrites++;
            requestedAlerts = enabled;
            pending = completion;
        }
        static void finishAlerts(boolean persisted) {
            var completion = pending;
            pending = null;
            if (persisted) alerts = requestedAlerts;
            completion.run(persisted);
        }
        static void setWords(int account, long owner, long session, List<String> expected, List<String> next,
                             Utilities.Callback<Result> completion) {
            require(account == 0 && owner == 101 && session == 11 && expected.equals(words), "keyword save pinned to login");
            words = next;
            completion.run(Result.SAVED);
        }
    }

    /* RESOURCES */
    /* INPUT */
    /* ACTIVITY */

    static final class Backend implements WegramKeywordSettingsActivity.Backend {
        WegramKeywordSettingsActivity.State saved = new WegramKeywordSettingsActivity.State(List.of("old", "kept"), 1);
        Utilities.Callback<WegramKeywordSettingsActivity.SaveResult> pending;
        List<String> requested;
        int writes, loads;
        @Override public void load(int account, long owner, long session,
                Utilities.Callback<WegramKeywordSettingsActivity.State> completion) {
            loads++;
            completion.run(saved);
        }
        @Override public void save(int account, long owner, long session, WegramKeywordSettingsActivity.State expected,
                List<String> words, Utilities.Callback<WegramKeywordSettingsActivity.SaveResult> completion) {
            require(account == 0 && owner == 101 && session == 11, "save account and login");
            require(pending == null && saved.equals(expected), "one write with current revision");
            pending = completion;
            requested = words;
            writes++;
        }
        void finish(WegramKeywordSettingsActivity.SaveStatus status) {
            finish(status, 0);
        }
        void finish(WegramKeywordSettingsActivity.SaveStatus status, int invalidEntry) {
            var callback = pending;
            pending = null;
            if (status == WegramKeywordSettingsActivity.SaveStatus.SAVED) {
                saved = new WegramKeywordSettingsActivity.State(requested, saved.revision() + 1);
            }
            callback.run(new WegramKeywordSettingsActivity.SaveResult(status, saved, invalidEntry));
        }
    }
    static void require(boolean condition, String label) {
        if (!condition) throw new AssertionError(label);
    }
    static AlertDialog open(WegramKeywordSettingsActivity screen, int operation) {
        screen.onClick(UItem.asButton(operation, ""), new View(), 0, 0, 0);
        require(screen.getVisibleDialog() != null, "keyword dialog opened");
        return screen.getVisibleDialog();
    }
    static void switchDuringSave() {
        bulletins.clear();
        var backend = new Backend();
        var screen = new WegramKeywordSettingsActivity(0, R.string.WgKeywordCurrent, false, 100, 256, backend);
        require(screen.onFragmentCreate(), "initialize account-bound keyword page");
        screen.onResume();
        var add = open(screen, WegramKeywordSettingsActivity.ADD);
        add.content.editor.setText("account zero");
        add.positive.click();
        screen.onPause();
        UserConfig.selectedAccount = 29;
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.SAVED);
        require(screen.state.words().equals(List.of("old", "kept")) && bulletins.isEmpty(),
                "a late save cannot publish the original owner's keywords in the new account");
        UserConfig.selectedAccount = 0;
        screen.onResume();
        require(screen.state.words().equals(List.of("old", "kept", "account zero")) && bulletins.isEmpty(),
                "returning to the owner reloads saved words without replaying a stale notice");
    }
    static void pauseDuringSave() {
        bulletins.clear();
        var backend = new Backend();
        var screen = new WegramKeywordSettingsActivity(0, R.string.WgKeywordCurrent, false, 100, 256, backend);
        require(screen.onFragmentCreate(), "initialize paused keyword page");
        screen.onResume();
        var add = open(screen, WegramKeywordSettingsActivity.ADD);
        add.content.editor.setText("new from draft");
        add.positive.click();
        screen.onPause();
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.FAILED);
        require(!add.isShowing() && bulletins.isEmpty() && backend.loads == 1,
                "failure while paused is deferred without opening a dialog or reading");
        screen.onResume();
        require(bulletins.equals(List.of(text(R.string.WgKeywordSaveFailed))) && backend.loads == 2
                && screen.state.words().equals(List.of("old", "kept")) && screen.getVisibleDialog() == null,
                "resume shows one failure bulletin and refreshes verified words");
        var retry = open(screen, WegramKeywordSettingsActivity.ADD);
        require(retry.content.editor.value.equals("new from draft"), "dismissed editor preserves submitted text");
        retry.dismiss();
        retry = open(screen, WegramKeywordSettingsActivity.ADD);
        require(retry.content.editor.value.isEmpty(), "explicit dismissal discards the failed draft");
        retry.dismiss();

        var edit = open(screen, WegramKeywordSettingsActivity.EDIT);
        edit.content.editor.setText("replacement");
        edit.positive.click();
        screen.onPause();
        screen.onResume();
        require(backend.loads == 2, "resume waits for the in-flight save");
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.UNKNOWN);
        require(bulletins.equals(List.of(text(R.string.WgKeywordSaveFailed), text(R.string.WgKeywordResultUnknown)))
                && backend.loads == 3 && screen.getVisibleDialog() == null,
                "result after resume reports once and refreshes without reopening the editor");
        screen.onResume();
        require(bulletins.size() == 2, "resuming again does not replay feedback");
        edit = open(screen, WegramKeywordSettingsActivity.EDIT);
        require(edit.content.editor.value.equals("replacement"), "late result preserves the edit draft");
        edit.dismiss();

        var literal = open(screen, WegramKeywordSettingsActivity.ADD);
        literal.content.editor.setText("another, ***");
        literal.positive.click();
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.INVALID_LITERAL, 4);
        require(literal.message.equals(text(R.string.WgKeywordInvalidLiteral) + "\n" + text(R.string.WgKeywordCheckEntry, 2)),
                "invalid literal identifies its position within appended input");
        literal.content.editor.setText("other, /[invalid/");
        literal.positive.click();
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.INVALID_REGEX, 4);
        require(literal.message.equals(text(R.string.WgKeywordInvalidRegex) + "\n" + text(R.string.WgKeywordCheckEntry, 2)),
                "invalid regex retains its own feedback and input position");
        literal.dismiss();

        var retired = open(screen, WegramKeywordSettingsActivity.ADD);
        retired.content.editor.setText("retired");
        retired.positive.click();
        screen.onPause();
        screen.onFragmentDestroy();
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.FAILED);
        screen.onResume();
        require(bulletins.size() == 2 && screen.failedDraft == null && screen.pendingNotice == null,
                "a destroyed page cannot replay an error or retain an old draft");
    }
    public static void main(String[] args) {
        var backend = new Backend();
        var screen = new WegramKeywordSettingsActivity(0, R.string.WgKeywordCurrent, false, 100, 256, backend);
        require(screen.onFragmentCreate(), "initialize keyword page");
        screen.onResume();
        require(screen.listView.adapter.rows.stream().filter(Objects::nonNull).toList().subList(0, 5)
                .equals(List.of(text(R.string.WgKeywordAdd), text(R.string.WgKeywordEdit),
                        text(R.string.WgKeywordCurrent, 2, 100), "old, kept", text(R.string.WgKeywordClear))),
                "page order and compact keyword summary");
        var add = open(screen, WegramKeywordSettingsActivity.ADD);
        var editor = add.content.editor;
        int maxInputLength = WegramKeywordInput.maxInputLength(100, 256);
        String boundary = "x".repeat(maxInputLength);
        editor.setText(boundary);
        require(editor.value.equals(boundary), "paste at the character limit is accepted");
        editor.replace(2, 3, "yy");
        require(editor.value.equals(boundary) && editor.error.equals(text(R.string.WgKeywordTooLong)),
                "oversized replacement preserves selected content and shows the length error");
        editor.setText("original");
        editor.setText(boundary + "extra");
        require(editor.value.equals("original") && backend.writes == 0,
                "oversized paste cannot truncate existing text or submit a partial replacement");
        editor.value = boundary + "extra";
        add.positive.click();
        require(add.message.equals(text(R.string.WgKeywordTooLong)) && backend.writes == 0,
                "confirmation rejects oversized text even if a caller bypasses the editor filter");
        add.content.editor.setText(" old，, KEPT ");
        add.positive.click();
        require(backend.writes == 0 && add.message.equals(text(R.string.WgKeywordNoNew)),
                "duplicate-only addition reports no change without saving");
        add.content.editor.setText(String.join(",", java.util.stream.IntStream.range(0, 100)
                .mapToObj(index -> "word" + index).toList()));
        add.positive.click();
        require(backend.writes == 0 && add.message.equals(text(R.string.WgKeywordLimit, 100)),
                "limit feedback prevents writing too many keywords");
        add.content.editor.setText("old， new");
        add.positive.click();
        add.positive.click();
        require(backend.writes == 1 && backend.requested.equals(List.of("old", "kept", "new")),
                "duplicate confirmation sends one appended list");
        require(!add.positive.enabled && !add.negative.enabled && !add.content.editor.enabled
                && !add.cancelable && !add.outside, "pending editor prevents duplicate submission and dismissal");
        require(screen.state.words().equals(List.of("old", "kept")) && bulletins.isEmpty(), "pending save stays unpublished");
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.FAILED);
        require(add.isShowing() && add.content.editor.value.equals("old， new") && add.content.editor.enabled
                && add.positive.enabled && add.negative.enabled, "failed add retains input and permits retry");
        require(screen.state.words().equals(List.of("old", "kept"))
                && add.message.equals(text(R.string.WgKeywordSaveFailed)) && bulletins.isEmpty(), "failed add feedback");
        add.positive.click();
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.SAVED);
        require(!add.isShowing() && screen.state.words().equals(List.of("old", "kept", "new"))
                && bulletins.equals(List.of(text(R.string.WgKeywordAdded, 1, 3))), "confirmed append updates rows once");
        require(screen.listView.adapter.rows.contains(text(R.string.WgKeywordCurrent, 3, 100)), "confirmed count rendered");

        var edit = open(screen, WegramKeywordSettingsActivity.EDIT);
        require(edit.content.editor.value.equals("old\nkept\nnew"), "editor prefilled with entire word list");
        edit.positive.click();
        require(backend.writes == 2 && edit.message.equals(text(R.string.WgKeywordUnchanged)), "unchanged edit does not save");
        edit.content.editor.setText("replacement");
        edit.positive.click();
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.UNKNOWN);
        require(edit.isShowing() && edit.content.editor.value.equals("replacement") && edit.positive.enabled
                && edit.message.equals(text(R.string.WgKeywordResultUnknown)) && bulletins.size() == 1, "unknown edit feedback retains input");
        require(screen.state.words().equals(List.of("old", "kept", "new")), "unknown edit keeps prior state");
        edit.positive.click();
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.FAILED);
        require(edit.isShowing() && edit.content.editor.value.equals("replacement")
                && edit.message.equals(text(R.string.WgKeywordSaveFailed)) && bulletins.size() == 1, "failed edit feedback retains input");
        edit.positive.click();
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.SAVED);
        require(screen.state.words().equals(List.of("replacement"))
                && bulletins.get(1).equals(text(R.string.WgKeywordUpdated, 1)), "confirmed edit replaces all");

        var clear = open(screen, WegramKeywordSettingsActivity.CLEAR);
        require(backend.pending == null && clear.message.equals(text(R.string.WgKeywordClearConfirm)), "clear waits for confirmation");
        clear.positive.click();
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.FAILED);
        require(clear.isShowing() && clear.positive.enabled && clear.message.toString().contains(text(R.string.WgKeywordSaveFailed))
                && bulletins.size() == 2 && screen.state.words().equals(List.of("replacement")), "failed clear retains words and confirmation");
        clear.positive.click();
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.SAVED);
        require(!clear.isShowing() && screen.state.words().isEmpty()
                && bulletins.get(2).equals(text(R.string.WgKeywordCleared)), "confirmed clear updates state");

        var oldSession = open(screen, WegramKeywordSettingsActivity.ADD);
        oldSession.content.editor.setText("stale");
        oldSession.positive.click();
        screen.config.session++;
        backend.finish(WegramKeywordSettingsActivity.SaveStatus.SAVED);
        require(screen.state.words().isEmpty() && bulletins.size() == 3, "retired login cannot update the screen or report success");
        switchDuringSave();
        pauseDuringSave();
        followingSettingsInOnePage();
        System.out.println("PASS keyword editor save, pause, validation, retry, confirmation, login guards and Following settings");
    }

    static void followingSettingsInOnePage() {
        bulletins.clear();
        var following = WegramKeywordSettingsActivity.forNewsFollowing(0);
        require(following.onFragmentCreate(), "Following settings use the current login");
        following.onResume();
        require(following.getTitle().equals(text(R.string.WgNewsFollowingTitle))
                && following.listView.adapter.rows.contains(text(R.string.WgNewsFollowingWords))
                && following.listView.adapter.rows.contains(text(R.string.WgKeywordEdit)),
                "Following page contains the real keyword editor");
        var alertRow = following.listView.adapter.items.get(0);
        require(alertRow.text.equals(text(R.string.WgNewsFollowingAlerts)) && !alertRow.checked,
                "Following page also shows the notification toggle and its stored state");
        following.onClick(alertRow, new View(), 0, 0, 0);
        following.onClick(alertRow, new View(), 0, 0, 0);
        following.onClick(UItem.asButton(WegramKeywordSettingsActivity.EDIT, ""), new View(), 0, 0, 0);
        require(WegramNewsFollowing.alertWrites == 1 && following.getVisibleDialog() == null
                && !following.listView.adapter.items.get(0).enabled
                && !following.listView.adapter.items.get(0).checked, "a pending toggle blocks reentry and preserves committed state");
        WegramNewsFollowing.finishAlerts(false);
        require(bulletins.contains(text(R.string.ErrorOccurred)) && following.listView.adapter.items.get(0).enabled
                && !following.listView.adapter.items.get(0).checked, "failed toggle keeps the stored value and allows retry");
        following.onClick(alertRow, new View(), 0, 0, 0);
        WegramNewsFollowing.finishAlerts(true);
        require(following.listView.adapter.items.get(0).checked, "confirmed toggle updates on the same page");
        var edit = open(following, WegramKeywordSettingsActivity.EDIT);
        edit.content.editor.setText("after");
        edit.positive.click();
        require(WegramNewsFollowing.words.equals(List.of("after"))
                && following.listView.adapter.items.get(0).checked, "keyword save keeps matching notifications enabled");
    }
}
"""


def nested(source, name):
    source = re.sub(r"(?m)^(?:package|import) .*;\n", "", source)
    return re.sub(r"(?:public )?final class " + name + r"\b", "static final class " + name, source, count=1)


def resources(path):
    strings = {node.attrib["name"]: "".join(node.itertext()) for node in ET.parse(path).getroot()}
    following = ET.parse(path.with_name("wegram_news_following_settings.xml")).getroot()
    strings.update({node.attrib["name"]: "".join(node.itertext()) for node in following})
    # Android removes these quotes while preserving the separator's trailing space.
    if strings["WgKeywordSeparator"].startswith('"'):
        strings["WgKeywordSeparator"] = json.loads(strings["WgKeywordSeparator"])
    strings.update({name: name for name in ("Loading", "Retry", "Cancel", "Clear", "Save", "ErrorOccurred")})
    names = "\n".join(f"static final int {name} = {index};" for index, name in enumerate(strings))
    messages = ",\n".join(json.dumps(value) for value in strings.values())
    return f"""
    static class R {{
        static class raw {{ static final int done = 0; }}
        static class string {{ {names} }}
    }}
    static final String[] STRINGS = {{{messages}}};
    static String text(int id, Object... args) {{ return String.format(Locale.ROOT, STRINGS[id], args); }}
    static String getString(int id) {{ return text(id); }}
    """


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"
    java = root / "java/org/telegram"
    activity = (java / "ui/WegramKeywordSettingsActivity.java").read_text(encoding="utf-8")
    news = (java / "ui/NewsActivity.java").read_text(encoding="utf-8")
    guide = (java / "ui/WegramFeatureGuideActivity.java").read_text(encoding="utf-8")
    assert "id == STANDALONE_SETTINGS) openFollowingSettings()" in news
    assert "item.id == FOLLOWING_SETTINGS) openFollowingSettings()" in news
    assert 'case "news_settings" -> WegramKeywordSettingsActivity.forNewsFollowing(currentAccount);' in guide
    keyword_input = (java / "messenger/WegramKeywordInput.java").read_text(encoding="utf-8")
    source = (FIXTURE.replace("/* ACTIVITY */", nested(activity, "WegramKeywordSettingsActivity"))
              .replace("/* INPUT */", nested(keyword_input, "WegramKeywordInput"))
              .replace("/* RESOURCES */", resources(root / "res/values/wegram_keywords.xml")))
    with tempfile.TemporaryDirectory(prefix="wegram-keyword-feedback-") as folder:
        fixture = Path(folder) / "KeywordFeedbackFixture.java"
        fixture.write_text(source, encoding="utf-8")
        typed_value = Path(folder) / "TypedValue.java"
        typed_value.write_text("package android.util; public class TypedValue { public static final int COMPLEX_UNIT_DIP = 1; }", encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", folder, typed_value, fixture], check=True, timeout=35)
        subprocess.run([args.java, "-cp", folder, "KeywordFeedbackFixture"], check=True, timeout=35)


if __name__ == "__main__":
    main()
