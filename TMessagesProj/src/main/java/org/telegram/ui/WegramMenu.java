package org.telegram.ui;

import android.content.Context;
import android.content.SharedPreferences;
import android.text.TextUtils;

import org.telegram.messenger.LocaleController;
import org.telegram.messenger.R;
import org.telegram.messenger.WegramLocal;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.LinkedHashSet;

import static org.telegram.ui.ChatActivity.*;

public final class WegramMenu {
    static final int DEFAULT = 0;
    static final int PRESET = 1;
    static final int CUSTOM = 2;
    static final int SELECT = 8101;
    private static final Integer[] preset = {OPTION_EDIT, OPTION_COPY_LINK, OPTION_FORWARD, OPTION_FORWARD_NO_SOURCE,
            SELECT, OPTION_PIN, OPTION_SAVE_TO_GALLERY, OPTION_SAVE_TO_DOWNLOADS_OR_MUSIC,
            OPTION_ADD_STICKER_TO_FAVORITES, OPTION_ADD_TO_GIFS};

    // Store one preference for each label, while retaining the actual action ID for dispatch.
    static int preferenceId(int id) {
        return switch (id) {
            case OPTION_SAVE_TO_GALLERY2 -> OPTION_SAVE_TO_GALLERY;
            case OPTION_COPY_PHONE_NUMBER -> OPTION_COPY;
            case OPTION_SUGGESTION_EDIT_PRICE -> OPTION_EDIT_PRICE;
            default -> id;
        };
    }

    private static SharedPreferences prefs() {
        return WegramLocal.settings("message_menu", 0);
    }

    /** Older builds persisted menu text, including names. The catalog needs only action IDs. */
    public static void scrubLegacyLabels() {
        SharedPreferences.Editor editor = null;
        SharedPreferences settings = prefs();
        for (java.util.Map.Entry<String, ?> item : settings.getAll().entrySet()) {
            if (item.getKey().startsWith("label_") && !"".equals(item.getValue())) {
                if (editor == null) editor = settings.edit();
                editor.putString(item.getKey(), "");
            }
        }
        if (editor != null) editor.apply();
    }

    static int mode() {
        int mode = prefs().getInt("mode", DEFAULT);
        return mode >= DEFAULT && mode <= CUSTOM ? mode : DEFAULT;
    }

    static int modeLabel() {
        return modeLabel(mode());
    }

    static int modeLabel(int mode) {
        if (mode == PRESET) return R.string.WgPreset;
        if (mode == CUSTOM) return R.string.WgCustom;
        return R.string.WgDefault;
    }

    static void setMode(int mode) {
        prefs().edit().putInt("mode", mode).apply();
    }

    static void saveOrder(ArrayList<Integer> favorites) {
        LinkedHashSet<Integer> unique = new LinkedHashSet<>();
        for (int id : favorites) unique.add(preferenceId(id));
        prefs().edit().putInt("mode", CUSTOM).putString("order", TextUtils.join(",", unique)).apply();
    }

    static void restoreDefaults() {
        prefs().edit().putInt("mode", DEFAULT).remove("order").apply();
    }

    static ArrayList<Integer> order() {
        if (mode() != CUSTOM || !prefs().contains("order")) return new ArrayList<>(Arrays.asList(preset));
        LinkedHashSet<Integer> result = new LinkedHashSet<>();
        for (String id : prefs().getString("order", "").split(",")) {
            try {
                result.add(preferenceId(Integer.parseInt(id)));
            } catch (NumberFormatException ignored) {
            }
        }
        return new ArrayList<>(result);
    }

    static LinkedHashSet<Integer> catalog() {
        LinkedHashSet<Integer> actions = new LinkedHashSet<>(Arrays.asList(preset));
        Collections.addAll(actions, OPTION_REPLY, OPTION_COPY, OPTION_DELETE, OPTION_UNPIN, OPTION_SHARE, OPTION_TRANSLATE);
        ArrayList<Integer> observed = new ArrayList<>();
        for (String key : prefs().getAll().keySet()) {
            if (!key.startsWith("label_")) continue;
            try {
                observed.add(preferenceId(Integer.parseInt(key.substring(6))));
            } catch (NumberFormatException ignored) {
            }
        }
        Collections.sort(observed);
        actions.addAll(observed);
        return actions;
    }

    static String actionLabel(Context context, int id) {
        if (id == OPTION_FORWARD_NO_SOURCE) return WegramUi.text(context, R.string.WgForwardNoSource);
        int label = name(id);
        return label != 0 ? LocaleController.getString(label) :
                String.format(WegramUi.text(context, R.string.WgMenuUnknownAction), id);
    }

    private static int name(int id) {
        switch (id) {
            case SELECT: return R.string.Select;
            case OPTION_RETRY: return R.string.Retry;
            case OPTION_DELETE: return R.string.Delete;
            case OPTION_FORWARD: return R.string.Forward;
            case OPTION_COPY: return R.string.Copy;
            case OPTION_SAVE_TO_GALLERY:
            case OPTION_SAVE_TO_GALLERY2: return R.string.SaveToGallery;
            case OPTION_APPLY_LOCALIZATION_OR_THEME: return R.string.ApplyLocalizationFile;
            case OPTION_SHARE: return R.string.ShareFile;
            case OPTION_REPLY: return R.string.Reply;
            case OPTION_ADD_TO_STICKERS_OR_MASKS: return R.string.AddToStickers;
            case OPTION_SAVE_TO_DOWNLOADS_OR_MUSIC: return R.string.SaveToDownloads;
            case OPTION_ADD_TO_GIFS: return R.string.SaveToGIFs;
            case OPTION_EDIT: return R.string.Edit;
            case OPTION_PIN: return R.string.PinMessage;
            case OPTION_UNPIN: return R.string.UnpinMessage;
            case OPTION_ADD_CONTACT: return R.string.AddContactTitle;
            case OPTION_COPY_PHONE_NUMBER: return R.string.Copy;
            case OPTION_CALL: return R.string.Call;
            case OPTION_CALL_AGAIN: return R.string.CallAgain;
            case OPTION_RATE_CALL: return R.string.CallMessageReportProblem;
            case OPTION_ADD_STICKER_TO_FAVORITES: return R.string.AddToFavorites;
            case OPTION_DELETE_STICKER_FROM_FAVORITES: return R.string.DeleteFromFavorites;
            case OPTION_COPY_LINK: return R.string.CopyLink;
            case OPTION_REPORT_CHAT: return R.string.ReportChat;
            case OPTION_CANCEL_SENDING: return R.string.CancelSending;
            case OPTION_UNVOTE: return R.string.Unvote;
            case OPTION_STOP_POLL_OR_QUIZ: return R.string.StopPoll;
            case OPTION_VIEW_REPLIES_OR_THREAD: return R.string.ViewThread;
            case OPTION_STATISTICS: return R.string.Statistics;
            case OPTION_TRANSLATE: return R.string.TranslateMessage;
            case OPTION_HIDE_SPONSORED_MESSAGE: return R.string.HideAd;
            case OPTION_VIEW_IN_TOPIC: return R.string.ViewInTopic;
            case OPTION_ABOUT_REVENUE_SHARING_ADS: return R.string.AboutRevenueSharingAds;
            case OPTION_REPORT_AD: return R.string.ReportAd;
            case OPTION_REMOVE_ADS: return R.string.RemoveAds;
            case OPTION_SEND_NOW: return R.string.MessageScheduleSend;
            case OPTION_EDIT_SCHEDULE_TIME: return R.string.MessageScheduleEditTime;
            case OPTION_SPEED_PROMO: return R.string.PremiumSpeedPromo;
            case OPTION_OPEN_PROFILE: return R.string.OpenProfile;
            case OPTION_FACT_CHECK: return R.string.EditFactCheck;
            case OPTION_GIFT: return R.string.SendAnotherGift;
            case OPTION_EDIT_TODO: return R.string.EditToDo;
            case OPTION_ADD_TO_TODO: return R.string.AddTasks;
            case OPTION_SUGGESTION_EDIT_PRICE: return R.string.EditOfferPrice;
            case OPTION_SUGGESTION_EDIT_TIME: return R.string.EditOfferTime;
            case OPTION_SUGGESTION_EDIT_MESSAGE: return R.string.EditOfferMessage;
            case OPTION_SUGGESTION_ADD_OFFER: return R.string.EditOfferAdd;
            case OPTION_VIEW_STATISTICS: return R.string.PollV2MenuViewStats;
            case OPTION_WELCOME_REVERT: return R.string.WelcomeMessageRevert;
            case OPTION_EDIT_PRICE: return R.string.EditOfferPrice;
            case OPTION_SEND_MONEY: return R.string.WalletSendMoney;
            case OPTION_GIFT_ONCHAIN_OFFER_DECLINE: return R.string.GiftOnchainOfferDeclineTitle;
            case OPTION_STOP_LIVE_LOCATION: return R.string.StopLiveLocation;
            default: return 0;
        }
    }

    static void arrange(ArrayList<CharSequence> items, ArrayList<Integer> options, ArrayList<Integer> icons, ArrayList<Integer> preferred) {
        ArrayList<Integer> positions = new ArrayList<>();
        for (int i = 0; i < options.size(); i++) positions.add(i);
        positions.sort(Comparator.comparingInt(i -> {
            int rank = preferred.indexOf(preferenceId(options.get(i)));
            return rank < 0 ? Integer.MAX_VALUE : rank;
        }));
        ArrayList<CharSequence> names = new ArrayList<>(items);
        ArrayList<Integer> ids = new ArrayList<>(options);
        ArrayList<Integer> images = new ArrayList<>(icons);
        SharedPreferences known = prefs();
        SharedPreferences.Editor editor = null;
        for (int i = 0; i < positions.size(); i++) {
            int previous = positions.get(i);
            items.set(i, names.get(previous));
            options.set(i, ids.get(previous));
            icons.set(i, images.get(previous));
            String key = "label_" + preferenceId(ids.get(previous));
            if (!known.contains(key)) {
                if (editor == null) editor = known.edit();
                editor.putString(key, "");
            }
        }
        if (editor != null) editor.apply();
    }
}
