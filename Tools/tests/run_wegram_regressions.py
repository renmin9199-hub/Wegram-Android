#!/usr/bin/env python3
"""Select and run existing Wegram host regressions, without building the app."""

import argparse
from dataclasses import dataclass
import fnmatch
import json
import locale
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[1]
MESSENGER = "TMessagesProj/src/main/java/org/telegram/messenger"
JARS = {
    "gson": ("com.google.code.gson", "gson", "2.11.0"),
    "re2j": ("com.google.re2j", "re2j", "1.8"),
}


@dataclass(frozen=True)
class Check:
    file: str
    tools: str = "jdk"
    evidence: str = "host_simulation"
    options: tuple[str, ...] = ()


@dataclass(frozen=True)
class Suite:
    paths: tuple[str, ...]
    checks: tuple[Check, ...]
    feature_file: str | None = None


def static(file):
    return Check(file, "none", "source_static")


SUITES = {
    "idle-lifecycle": Suite(
        ("ConnectionsManager.cpp", "ConnectionsManager.h", "Tools/tests/WegramLoginQueueFixture.cpp.in",
         "WidgetSandboxSession.java", "AppGlobalConfig.java", "BubbleActivity.java",
         "FileLoader.java", "FilePathDatabase.java", "ApplicationLoader.java", "NewsTranslator.java"),
        (Check("wegram_idle_lifecycle_test.py", "bin"),),
        "Tools/tests/wegram_idle_lifecycle_test.py"),
    "service-lifecycle": Suite(
        ("VoIPService.java", "VoIPPreNotificationService.java", "MusicPlayerService.java", "FileLoader.java",
         "FileStreamLoadOperation.java", "AnimatedFileDrawableStream.java", "FragmentContextView.java"),
        (Check("foreground_service_stream_test.py", "bin"),),
        "Tools/tests/foreground_service_stream_test.py"),
    "accounts": Suite(
        ("UserConfig.java", "BackgroundConnectionPolicy.java", "ApplicationLoader.java", "ConnectionsManager.java",
         "Notifications*.java", "PushListenerController.java", "FirebasePushState.java", "WegramPushObservation.java", "SleepingAccountsActivity.java",
         "AccountNotificationScope.java", "NotificationAccountIdentity.java", "LaunchActivity.java", "ScreenReceiver.java",
         "GiftAuctionController.java", "MemberRequestsController.java", "GramEarningsWithdraw.java", "LocalAccountSession.java",
         "MusicBrowserService.java", "PackageValidator.java", "TelegramMediaSession.java", "ShareActivity.java", "WearAuthSheet.java",
         "AndroidUtilities.java", "utilities.cpp", "FileUploadOperation.java", "MediaController.java", "Browser.java", "BotWebViewContainer.java",
         "MessagesController.java", "MessagesStorage.java", "SendMessagesHelper.java", "SecretChatHelper.java",
         "SimBindDiagnostics.java", "CacheFetcher.java", "LoginActivity.java", "AndroidManifest.xml",
         "Tools/tests/push_registration_integration_test.py", "Tools/tests/wegram_push_observation_test.py"),
        (Check("background_connection_policy_test.py", "bin"), Check("notification_identity_test.py", "bin"),
         Check("notification_scope_projection_test.py", "bin"), Check("native_account_isolation_test.py", "bin"),
         Check("native_slot_retirement_test.py", "bin"),
         Check("wegram_request_session_test.py"), Check("wegram_send_session_test.py"),
         Check("wegram_difference_session_test.py"), Check("wegram_cache_fetcher_session_test.py"),
         Check("media_passcode_entry_test.py"), Check("wegram_share_boundary_test.py", "bin"),
         Check("web_fallback_test.py"),
         Check("dormant_account_entry_points_test.py", "bin"), Check("push_registration_integration_test.py", "bin"),
         Check("firebase_push_state_test.py", "bin"), Check("wegram_push_observation_test.py", "bin"))),
    "account-data": Suite(
        ("WegramSync*.java", "WegramSnapshotFile.java", "WegramSavedSnapshots.java", "WegramSettingsActivity.java",
         "TwoStepVerificationActivity.java", "wegram_sync.xml", "WegramLocal.java", "LocalAccountSession.java",
         "WegramContactFolders.java", "ForwardGroupStore.java", "QuickReplyStore.java", "WegramNewsFollowing.java",
         "WegramPrivateChatProtectionStore.java", "UserConfig.java", "BrowserHistory.java", "WebActionBar.java",
         "Bot*.java", "News*.java", "Browser.java", "PhotoPickerActivity.java", "AddressBarList.java", "WegramSyncRulesFixture.java.in",
         "NativeAccountCache.java", "WegramDiagnosticRetention.java", "FileLog.java", "FileLoader.java",
         "FilePathDatabase.java", "AccountWebView*.java", "WebviewActivity.java", "ShareActivity.java",
         "FileLoadOperation.java", "AutoDeleteMediaTask.java", "GramWallet*.java", "WalletImportFragment.java",
         "PasswordRequest.java", "StoriesController.java", "DraftsController.java", "StoryEntry.java",
         "TranslateController.java", "StoriesStorage.java", "MessagesStorage.java"),
        (Check("wegram_bot_storage_async_test.py"), Check("wegram_snapshot_test.py", "bin"), Check("wegram_saved_transfer_test.py", "bin"),
         Check("wegram_sync_data_test.py", "gson"), Check("wegram_bot_news_isolation_test.py"),
         Check("browser_history_isolation_test.py", "bin"), Check("wegram_lifetime_limits_test.py", "bin"),
         Check("native_media_session_test.py", "bin"), Check("media_retention_test.py", "bin"),
         Check("wegram_translation_session_test.py", "bin"), Check("wallet_story_session_test.py", "bin"))),
    "protection": Suite(
        ("WegramPrivateChat*.java", "WegramMassSpam*.java", "WegramKeywordPersistence.java", "MessagesController.java", "MessagesStorage.java", "NotificationsController.java",
         "ConnectionsManager.java", "UserConfig.java", "LaunchActivity.java", "ScreenReceiver.java", "DialogsActivity.java",
         "WegramLocal.java", "wegram_private_chat_protection.xml", "Tools/tests/WegramMassSpamAcceptance.java.in"),
        (Check("private_chat_protection_scan_test.py"), Check("private_chat_protection_store_test.py", "rules"),
         Check("wegram_mass_spam_keys_test.py", "bin"), Check("wegram_mass_spam_storage_test.py"),
         Check("wegram_mass_spam_ledger_test.py"), Check("wegram_mass_spam_acceptance_test.py", "jdk", "host_sqlite_and_simulation"),
         static("wegram_protection_history_test.py")),
        f"{MESSENGER}/WegramPrivateChatProtection.java"),
    "deleted-chats": Suite(
        ("WegramDeleted*.java", "MessagesController.java", "MessagesStorage.java", "UserObject.java",
         "DialogsActivity.java", "UserConfig.java", "wegram_deleted_accounts_cleanup.xml"),
        (Check("deleted_private_dialog_cleanup_test.py"),),
        f"{MESSENGER}/WegramDeletedDialogsCleanup.java"),
    "unreplied": Suite(
        ("WegramUnreplied*.java", "WegramPrivateChatSenderHistory.java", "WegramPrivateChatProtection.java",
         "UserConfig.java", "MessagesController.java", "MessagesStorage.java", "SendMessagesHelper.java",
         "ConnectionsManager.java", "LaunchActivity.java", "DialogsActivity.java", "DialogsAdapter.java",
         "WegramSettingsActivity.java", "wegram_unreplied.xml", "Tools/tests/WegramUnrepliedLiveFixture.java.in"),
        (Check("wegram_unreplied_outgoing_retry_test.py", "bin"),
         Check("wegram_unreplied_live_test.py", "bin", "host_sqlite_and_simulation"),
         Check("wegram_unreplied_store_test.py", "none", "host_sqlite")),
        f"{MESSENGER}/WegramUnreplied.java"),
    "unread-first": Suite(
        ("UnreadFirst*.java", "DialogsActivity.java", "DialogsAdapter.java", "FilterTabsView.java",
         "WegramChatPreferences.java", "WegramSettingsActivity.java", "wegram_tools.xml"),
        (Check("unread_first_projection_test.py"), Check("unread_first_dialogs_wiring_test.py"))),
    "group-freeze": Suite(
        ("WegramGroup*.java", "DialogsActivity.java", "DialogsAdapter.java",
         "MessagesController.java", "FilterTabsView.java", "wegram_group*.xml"),
        (Check("group_position_freeze_test.py"),),
        f"{MESSENGER}/WegramGroupPositionFreeze.java"),
    "news": Suite(
        ("WegramNewsFollowing*.java", "WegramKeywordPersistence.java", "NewsActivity.java", "NewsSettings.java",
         "ManagedChatsActivity.java", "NewsSettingsActivity.java", "MainTabsActivity.java",
         "MessagesController.java", "MessagesStorage.java", "NotificationsController.java", "DialogsActivity.java",
         "LaunchActivity.java", "ChatActivity.java", "CallLogActivity.java", "wegram_news_following*.xml",
         "Tools/tests/WegramNewsFollowingAlbumFixture.java.in"),
        (Check("wegram_news_following_test.py", "bin", "host_sqlite_and_simulation"), Check("wegram_news_recovery_test.py")),
        f"{MESSENGER}/WegramNewsFollowing.java"),
    "keywords": Suite(
        ("WegramKeyword*.java", "WegramPrivateChatProtectionStore.java", "WegramPrivateChatProtectionActivity.java",
         "WegramNewsFollowing.java", "NewsSettingsActivity.java", "wegram_keywords.xml",
         "Tools/tests/wegram_keyword_feedback_test.py"),
        (Check("private_chat_protection_store_test.py", "rules"), Check("wegram_keyword_feedback_test.py", "bin")),
        f"{MESSENGER}/WegramKeywordInput.java"),
    "pack-clone": Suite(
        ("WegramPackClone.java", "StickersAlert.java", "EmojiPacksAlert.java", "wegram_pack_clone.xml",
         "Tools/tests/wegram_pack_clone_test.py"),
        (Check("wegram_pack_clone_test.py", "bin"),),
        "TMessagesProj/src/main/java/org/telegram/ui/Components/WegramPackClone.java"),
    "themes": Suite(
        ("Theme.java", "ThemeColors.java", "BotButton.java", "BotInlineKeyboard.java", "ChatMessageBotButtons.java",
         "TLKeyboardHelper.java", "TL_keyboard.java", "ThemeActivity.java", "ThemePreviewActivity.java",
         "ThemeCell.java", "ThemesHorizontalListCell.java", "DefaultThemesPreviewCell.java", "PeerColorActivity.java",
         "IntroActivity.java", "FilterTabsView.java", "ScrollSlidingTextTabStrip.java", "FragmentSearchField.java",
         "RecordedAudioPlayerView.java", "CallLogActivity.java",
         "BlurredBackgroundProviderImpl.java", "wegram_theme.xml", "book_pavilion.attheme",
         "obsidian_gold.attheme", "pistachio_cherry.attheme", "amber_sky.attheme", "apricot_rose.attheme",
         "misty_celadon.attheme", "WegramDialogsHeader.java", "WegramUnreadBadgeColors.java",
         "WegramListBackgrounds.java", "WegramListPhoto.java", "WegramListBackgroundPicker.java",
         "wegram_list_background.xml", "Tools/tests/wegram_list_background_test.py",
         "WegramEdgeWallpaperDrawable.java", "SizeNotifierFrameLayout.java", "wegram_root_bg_*.jpg",
         "DialogsActivity.java", "ContactsActivity.java", "SettingsActivity.java", "ProfileActivity.java", "NewsActivity.java",
         "FeedItemCell.java", "WegramBubblePalette.java", "MessageDrawable.java",
         "Tools/tests/wegram_bubble_fill_test.py", "Tools/tests/wegram_bubble_contrast_test.py",
         "Tools/tests/wegram_theme_palette_test.py", "Tools/tests/wegram_theme_migration_test.py",
         "Tools/tests/chat_tab_visibility_test.py", "Tools/tests/wegram_page_background_test.py",
          "Tools/themes/*", "TMessagesProj/src/main/assets/*.attheme", "Tools/tests/wegram_theme_builder_test.py",
          "Tools/tests/WegramInlineButtonsFixture.java.in"),
        (static("wegram_theme_palette_test.py"), static("wegram_theme_builder_test.py"), Check("wegram_theme_migration_test.py", "bin"),
         Check("wegram_inline_buttons_test.py", "bin"), Check("chat_tab_visibility_test.py"),
         Check("wegram_page_background_test.py", "bin"), Check("wegram_list_background_test.py", "bin"),
         Check("wegram_bubble_fill_test.py", "bin"), Check("wegram_bubble_contrast_test.py", "bin")),
        "TMessagesProj/src/main/assets/book_pavilion.attheme"),
    "animation-cache": Suite(
        ("AnimatedFileDrawable.java", "BitmapsCache.java", "Tools/tests/wegram_animation_cache_lifetime_test.py",
         "Tools/tests/wegram_animated_decoder_lifetime_test.py", "Tools/tests/wegram_animated_precache_test.py"),
        (Check("wegram_animation_cache_lifetime_test.py", "bin"), Check("wegram_animated_decoder_lifetime_test.py", "bin"),
         Check("wegram_animated_precache_test.py", "bin"))),
    "download-lifetime": Suite(
        ("DownloadController.java", "Tools/tests/wegram_download_message_lifetime_test.py"),
        (Check("wegram_download_message_lifetime_test.py", "bin"),)),
    "lottie-cache": Suite(
        ("RLottieDrawable.java", "SlotsDrawable.java", "RLottieDiceDrawable.java", "BitmapsCache.java",
         "Tools/tests/wegram_rlottie_cache_lifetime_test.py"),
        (Check("wegram_rlottie_cache_lifetime_test.py", "bin"),)),
    "viewer-release": Suite(
        ("PhotoViewer.java", "ClippingImageView.java", "Tools/tests/wegram_photo_viewer_release_test.py",
         "Tools/tests/wegram_viewer_rendernode_test.py"),
        (Check("wegram_photo_viewer_release_test.py", "bin"), Check("wegram_viewer_rendernode_test.py", "bin"))),
    "profile-posts": Suite(
        ("SharedMediaLayout.java", "StoriesController.java", "ProfileActivity.java", "LocalAccountSession.java"),
        (Check("wegram_profile_posts_test.py"),)),
    "forwarding": Suite(
        ("Forward*.java", "LegacyForwardErrors.java", "AlertsCreator.java", "SendMessagesHelper.java", "ChatActivity.java",
         "ShareAlert.java", "DialogsActivity.java", "SharedMediaLayout.java", "SearchViewPager.java",
         "ContactsActivity.java", "ProfileActivity.java", "PhotoViewer.java", "NewsActivity.java",
         "FeedItemCell.java", "ProfileSearchCell.java", "DialogsSearchAdapter.java", "WegramLocal.java",
         "wegram_forwarding.xml"),
        (static("verify_forwarding_entry_wiring.py"), Check("forwarding_options_test.py"), Check("wegram_contact_share_test.py"),
         Check("forward_group_selection_test.py"), Check("forward_group_store_test.py"), Check("forward_receipt_test.py"),
         Check("forward_submission_test.py"), Check("forward_error_cleanup_test.py"), Check("wegram_paid_forward_quote_test.py"))),
    "public-updates": Suite(
        ("WegramPublicUpdateCheck.java", "WegramTestUpdatePackage.java", "WegramTestingUpdatesActivity.java",
         "wegram_public_updates.xml", "Tools/tests/wegram_public_update_check_test.py"),
        (Check("wegram_public_update_check_test.py", "bin"),),
        f"{MESSENGER}/WegramPublicUpdateCheck.java"),
    "local-settings": Suite(
        ("WegramLocal.java", "WegramSettings*.java", "WegramChatPreferences.java", "WegramDisplayPreferences.java",
         "ManagedFolderPrefs.java", "InputMenuPreferences.java", "QuickReply*.java", "WegramContactFolders*.java",
         "DialogsActivity.java", "DialogsAdapter.java", "FilterTabsView.java", "WegramMenu.java", "MentionsAdapter.java",
         "TextCheckCell.java", "WegramInputEditMenuActivity.java", "WegramMessageMenuActivity.java",
         "wegram_input_edit_menu.xml", "wegram_quick_replies.xml", "wegram_display_reminders.xml", "wegram_tools.xml"),
        (Check("wegram_chat_preferences_test.py"), Check("wegram_birthday_preferences_test.py"),
         Check("managed_folder_test.py"), Check("wegram_input_menu_test.py"), Check("wegram_quick_reply_test.py", "gson"),
         Check("wegram_local_folder_actions_test.py"), Check("wegram_settings_test.py"),
         Check("wegram_quick_reply_composer_test.py"),
         Check("wegram_contact_folder_membership_test.py"), Check("account_deletion_test.py", "repo"))),
    "appearance-upgrade": Suite(
        ("Theme.java", "LauncherIconController.java", "AppStartReceiver.java", "AndroidManifest.xml",
         "wegram_launcher*.xml"),
        (Check("wegram_upgrade_test.py"),)),
    "feature-guide": Suite(
        ("WegramFeatureGuide*.java", "WegramSettingsActivity.java", "wegram_feature_guide.xml",
         "wegram_guide_*.xml", "Tools/tests/wegram_feature_guide_test.py", "docs/WEGRAM_FEATURE_GUIDE.md"),
        (Check("wegram_feature_guide_test.py", "bin"),),
        "TMessagesProj/src/main/java/org/telegram/ui/WegramFeatureGuideActivity.java"),
    "test-selection": Suite(
        ("Tools/tests/run_wegram_regressions.py", "Tools/tests/wegram_host_fixtures.py",
         ".github/workflows/android-emulator-smoke.yml", "docs/WEGRAM_DEV_WORKFLOW.md"),
        (Check("test_run_wegram_regressions.py", "none", "host_tool_simulation"),)),
    "emulator-tooling": Suite(
        ("Tools/tests/android_emulator_smoke.py", "Tools/tests/run_github_android_emulator.sh",
         ".github/workflows/android-emulator-smoke.yml"),
        (Check("android_emulator_smoke_test.py", "none", "host_tool_simulation"),)),
    "private-ui": Suite(
        ("Tools/tests/acceptance_cases.json", "Tools/tests/wegram_ui_preflight.py",
         "Tools/tests/wegram_ui_acceptance.py", "Tools/tests/wegram_qa_clients.py",
         "Tools/tests/wegram_qa_capture.py", "Tools/tests/wegram_qa_pending.py", "Tools/tests/android_emulator_smoke.py"),
        # Never connect to devices, install an APK or read credentials via --all.
        tuple(Check(name, "none", "host_tool_simulation") for name in (
            "test_wegram_ui_preflight.py", "test_wegram_qa_clients.py",
            "test_wegram_qa_capture.py", "test_wegram_ui_acceptance.py"))),
    "test-dc-isolation": Suite(
        ("TMessagesProj/build.gradle", "TMessagesProj_App/build.gradle", "gradle/wegram.gradle",
         "BuildVars.java", "LoginActivity.java", "ProfileActivity.java", "AndroidManifest.xml",
         "Tools/tests/build_telegram_test_dc.py", "Tools/tests/telegram_test_dc_isolation_test.py"),
        (Check("telegram_test_dc_isolation_test.py", "none", "source_static", ("--source-only",)),
         Check("wegram_test_dc_builder_test.py", "none", "host_tool_simulation"))),
    "account-backend-isolation": Suite(
        ("ConnectionsManager.java", "TMessagesProj/jni/TgNetWrapper.cpp",
         "TMessagesProj/jni/tgnet/ConnectionsManager.*", "TMessagesProj/jni/tgnet/Config.*",
         "Tools/tests/WegramAccountBackendNativeFixture.*"),
        (Check("wegram_account_backend_isolation_test.py"),)),
}


def git(*arguments):
    return subprocess.run(["git", *arguments], cwd=REPO, check=True, stdout=subprocess.PIPE).stdout


def changed_paths(base):
    tree = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}").decode("ascii").strip()
    paths = git("diff", "--name-only", "-z", "--no-renames", tree, "--")
    untracked = git("ls-files", "--others", "--exclude-standard", "-z")
    return sorted({os.fsdecode(item) for item in (paths + untracked).split(b"\0") if item})


def suites_for(path):
    name = path.rsplit("/", 1)[-1]
    matched = set()
    if path.startswith(("TMessagesProj/", "TMessagesProj_App/")) and name in {
        "build.gradle", "AndroidManifest.xml",
    }:
        matched.add("accounts")
    for group, suite in SUITES.items():
        if path.startswith("Tools/tests/") and any(check.file == name for check in suite.checks):
            matched.add(group)
        for pattern in suite.paths:
            if "/" in pattern and fnmatch.fnmatchcase(path, pattern):
                matched.add(group)
            elif "/" not in pattern and path.startswith(("TMessagesProj/", "TMessagesProj_App/")):
                if fnmatch.fnmatchcase(name, pattern):
                    matched.add(group)
    return matched


def source_needing_review(path):
    return path.startswith(("TMessagesProj", "Tools/tests/", ".github/workflows/")) or path in {
        "build.gradle", "settings.gradle", "gradle.properties", "WEGRAM_SOURCE_MANIFEST.json",
    }


def available_suites(repo):
    return {
        group for group, suite in SUITES.items()
        if suite.feature_file is None or (repo / suite.feature_file).is_file()
    }


def selection(paths, explicit=(), all_suites=False, available=None):
    available = SUITES.keys() if available is None else available
    groups, review = set(explicit), []
    if all_suites:
        groups.update(available)
    for path in paths:
        matching = suites_for(path) & available
        groups.update(matching)
        if not matching and source_needing_review(path):
            review.append(path)
    return [group for group in SUITES if group in groups], review


def executable(jdk, name):
    return jdk / "bin" / (name + (".exe" if os.name == "nt" else ""))


def dependency_jars(args):
    cache = args.gradle_home or Path(os.environ.get("GRADLE_USER_HOME", Path.home() / ".gradle"))
    jars = {}
    for key, (group, artifact, version) in JARS.items():
        jar = getattr(args, key)
        if jar is None:
            root = cache / "caches/modules-2/files-2.1" / group / artifact / version
            jar = next((x for x in sorted(root.glob(f"*/{artifact}-{version}.jar")) if x.is_file()), None)
        jars[key] = jar.resolve() if jar and jar.is_file() else None
    return jars


def command(check, jdk, jars):
    script = TESTS / check.file
    if not script.is_file():
        return None, "test file missing"
    tool = check.tools
    if tool != "none" and (jdk is None or not all(executable(jdk, name).is_file() for name in ("java", "javac"))):
        return None, "JDK 21 required; use --jdk or JAVA_HOME"
    arguments = []
    if tool == "bin":
        arguments.extend(("--javac", str(executable(jdk, "javac")), "--java", str(executable(jdk, "java"))))
    elif tool != "none":
        arguments.extend(("--jdk", str(jdk)))
    if tool == "repo":
        arguments.extend(("--repo", str(REPO)))
    for key in (("gson", "re2j") if tool == "rules" else ("gson",) if tool == "gson" else ()):
        if jars[key] is None:
            return None, f"{key} {JARS[key][2]} required; use --{key} or --gradle-home"
        arguments.extend((f"--{key}", str(jars[key])))
    return [sys.executable, "-B", str(script), *arguments, *check.options], None


def execute(check, jdk, jars):
    args, missing = command(check, jdk, jars)
    result = {"check": check.file, "evidence": check.evidence}
    if missing:
        return dict(result, status="PARTIAL", detail=missing)
    start = time.monotonic()
    try:
        process = subprocess.run(args, cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 timeout=180)
    except subprocess.TimeoutExpired as error:
        output = decode_output(error.stdout or b"")
        return dict(result, status="FAIL", detail="host process timed out", output=output)
    output = decode_output(process.stdout).strip()
    status = "PASS" if process.returncode == 0 else "FAIL"
    if status == "PASS" and any(line.startswith("PARTIAL:") for line in output.splitlines()):
        status = "PARTIAL"
    return dict(result, status=status, exit_code=process.returncode,
                seconds=round(time.monotonic() - start, 2), output=output)


def decode_output(raw):
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode(locale.getpreferredencoding(False), errors="replace")


def main():
    sys.stdout.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    path_input = parser.add_mutually_exclusive_group()
    path_input.add_argument("--base", help="Include committed, staged and unstaged changes relative to a Git ref")
    path_input.add_argument("--path", action="append", help="Select using an explicit repository-relative path; repeatable")
    parser.add_argument("--suite", action="append", choices=SUITES, default=[], help="Explicitly include a suite")
    parser.add_argument("--all", action="store_true", help="Run the whole curated host catalog")
    parser.add_argument("--list", action="store_true", help="List suite names")
    parser.add_argument("--plan", action="store_true", help="Show the selected tests without executing them")
    parser.add_argument("--report", type=Path, help="Write a JSON evidence report")
    parser.add_argument("--jdk", type=Path)
    parser.add_argument("--gradle-home", type=Path, help="Read existing Gradle caches without downloading")
    parser.add_argument("--gson", type=Path)
    parser.add_argument("--re2j", type=Path)
    args = parser.parse_args()
    if args.list:
        print("\n".join(SUITES))
        return 0
    if args.path:
        paths = [path.replace("\\", "/").removeprefix("./") for path in args.path]
    elif args.base or not (args.suite or args.all):
        paths = changed_paths(args.base or "HEAD")
    else:
        paths = []
    groups, review = selection(paths, args.suite, args.all, available_suites(REPO))
    checks = list(dict.fromkeys(check for group in groups for check in SUITES[group].checks))
    print("Selected suites: " + (", ".join(groups) or "(none)"), flush=True)
    for path in review:
        print(f"Review unmapped path: {path}")
    if args.plan:
        for check in checks:
            print(f"PLAN {check.file} [{check.evidence}]")
        return 0
    java_home = os.environ.get("JAVA_HOME")
    javac = shutil.which("javac")
    jdk = args.jdk or (Path(java_home) if java_home else Path(javac).resolve().parent.parent if javac else None)
    jars = dependency_jars(args)
    results = []
    for check in checks:
        result = execute(check, jdk, jars)
        results.append(result)
        print(f"{result['status']} {check.file} [{check.evidence}] {result.get('detail', '')}".rstrip())
        if result.get("output"):
            print(result["output"])
    statuses = {result["status"] for result in results}
    status = "FAIL" if "FAIL" in statuses else "PARTIAL" if review or "PARTIAL" in statuses else "PASS" if results else "NOT_RUN"
    report = {"layer": "host", "status": status, "git_head": git("rev-parse", "HEAD").decode("ascii").strip(),
              "base": args.base, "paths": paths, "suites": groups, "unmapped_paths": review, "checks": results}
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{status} host checks. Emulator, Telegram Test DC and production devices require separate evidence.")
    return {"FAIL": 1, "PARTIAL": 2}.get(status, 0)


if __name__ == "__main__":
    sys.exit(main())
