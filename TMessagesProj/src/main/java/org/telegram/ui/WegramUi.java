package org.telegram.ui;

import android.content.Context;
import android.view.Gravity;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.text.InputFilter;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.R;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Components.EditTextBoldCursor;
import org.telegram.utils.localization.WegramStrings;

public final class WegramUi {
    public interface Save { boolean save(String value); }
    public static String text(Context c, int id) { return WegramStrings.getString(c, id); }
    public static TextView button(BaseFragment f, int label) {
        TextView v = new TextView(f.getContext());
        v.setText(text(f.getContext(), label));
        v.setGravity(Gravity.CENTER);
        v.setTextSize(14);
        v.setTextColor(Theme.getColor(Theme.key_windowBackgroundWhiteBlueText, f.getResourceProvider()));
        v.setBackground(Theme.createSelectorDrawable(Theme.getColor(Theme.key_listSelector, f.getResourceProvider()), 2));
        return v;
    }
    public static void input(BaseFragment f, int title, int hint, String initial, boolean allowEmpty, Save save) {
        Context c = f.getParentActivity();
        if (c == null) return;
        LinearLayout box = new LinearLayout(c);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(AndroidUtilities.dp(24), 0, AndroidUtilities.dp(24), 0);
        EditTextBoldCursor field = new EditTextBoldCursor(c);
        field.setSingleLine(true);
        field.setTextSize(18);
        field.setTextColor(Theme.getColor(Theme.key_dialogTextBlack, f.getResourceProvider()));
        field.setFilters(new InputFilter[]{new InputFilter.LengthFilter(64)});
        field.setText(initial);
        field.setSelection(field.length());
        box.addView(field);
        if (hint != 0) {
            TextView message = new TextView(c);
            message.setText(text(c, hint));
            message.setTextColor(Theme.getColor(Theme.key_dialogTextGray, f.getResourceProvider()));
            box.addView(message);
        }
        AlertDialog dialog = new AlertDialog.Builder(c, f.getResourceProvider()).setTitle(text(c, title)).setView(box)
            .setNegativeButton(LocaleController.getString(R.string.Cancel), null)
            .setPositiveButton(LocaleController.getString(R.string.Save), null).create();
        f.showDialog(dialog);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String value = field.getText().toString().trim();
            if (!allowEmpty && value.isEmpty()) { field.setError(text(c, title)); return; }
            if (!save.save(value)) { field.setError(text(c, R.string.WgDuplicate)); return; }
            dialog.dismiss();
        });
        field.requestFocus();
        AndroidUtilities.runOnUIThread(() -> AndroidUtilities.showKeyboard(field), 100);
    }
}
