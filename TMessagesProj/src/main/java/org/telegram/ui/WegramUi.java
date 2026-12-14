package org.telegram.ui;

import android.content.Context;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.text.InputFilter;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.R;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Components.EditTextBoldCursor;
import org.telegram.utils.localization.WegramStrings;

public final class WegramUi {
    public interface Save { boolean save(String value); }
    public static String text(Context c, int id) { return WegramStrings.getString(c, id); }
    public static TextView button(BaseFragment f, int label) {
        Theme.ResourcesProvider resources = f.getResourceProvider();
        TextView v = new TextView(f.getContext());
        v.setText(text(f.getContext(), label));
        v.setGravity(Gravity.CENTER);
        v.setTextSize(14);
        ThemeBind.textColor(v, Theme.key_windowBackgroundWhiteBlueText, resources);
        ThemeBind.selectorBackground(v, Theme.createSelectorDrawable(Theme.getColor(Theme.key_listSelector, resources), 2),
                null, ThemeBind.of(Theme.key_listSelector), resources);
        return v;
    }
    public static void input(BaseFragment f, int title, int hint, String initial, boolean allowEmpty, Save save) {
        Context c = f.getParentActivity();
        if (c == null) return;
        Theme.ResourcesProvider resources = f.getResourceProvider();
        LinearLayout box = new LinearLayout(c);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(AndroidUtilities.dp(24), 0, AndroidUtilities.dp(24), 0);
        EditTextBoldCursor field = new EditTextBoldCursor(c);
        field.setSingleLine(true);
        field.setTextSize(18);
        field.setBackground(Theme.createEditTextDrawable(c,
                Theme.getColor(Theme.key_dialogInputField, resources),
                Theme.getColor(Theme.key_dialogInputFieldActivated, resources)));
        ThemeBind.textColor(field, Theme.key_dialogTextBlack, resources);
        ThemeBind.hintTextColor(field, Theme.key_dialogTextHint, resources);
        ThemeBind.cursorColor(field, Theme.key_dialogTextBlack, resources);
        field.setFilters(new InputFilter[]{new InputFilter.LengthFilter(64)});
        field.setText(initial);
        field.setSelection(field.length());
        box.addView(field);
        if (hint != 0) {
            TextView message = new TextView(c);
            message.setText(text(c, hint));
            ThemeBind.textColor(message, Theme.key_dialogTextGray, resources);
            box.addView(message);
        }
        AlertDialog dialog = new AlertDialog.Builder(c, f.getResourceProvider()).setTitle(text(c, title)).setView(box)
            .setNegativeButton(LocaleController.getString(R.string.Cancel), null)
            .setPositiveButton(LocaleController.getString(R.string.Save), null).create();
        if (f.showDialog(dialog) == null) return;
        View positive = dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        if (positive == null) return;
        positive.setOnClickListener(v -> {
            String value = field.getText().toString().trim();
            if (!allowEmpty && value.isEmpty()) { field.setError(text(c, title)); return; }
            if (!save.save(value)) { field.setError(text(c, R.string.WgDuplicate)); return; }
            dialog.dismiss();
        });
        field.requestFocus();
        AndroidUtilities.runOnUIThread(() -> {
            if (dialog.isShowing()) AndroidUtilities.showKeyboard(field);
        }, 100);
    }
}
