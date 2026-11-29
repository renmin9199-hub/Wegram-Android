package org.telegram.ui;

import android.content.SharedPreferences;
import android.widget.*;
import android.view.View;
import org.json.*;
import org.telegram.messenger.*;
import org.telegram.messenger.MessagesStorage.TopicKey;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.*;
import java.util.*;

final class ForwardGroups {
    final DialogsActivity picker;
    final int account;
    final long owner;
    final String session;
    private final SharedPreferences saved;
    ForwardGroups(DialogsActivity f) {
        picker=f; account=f.getCurrentAccount(); owner=WegramLocal.owner(account);
        session=UserConfig.getInstance(account).getNotificationSessionId();
        saved=WegramLocal.settings("targets",owner);
    }
    boolean active(){return owner!=0 && owner==WegramLocal.owner(account) && session.equals(UserConfig.getInstance(account).getNotificationSessionId()) && !picker.isFinished && account==UserConfig.selectedAccount;}
    private String str(int res){return WegramUi.text(picker.getContext(),res);}
    private String s(int res){return LocaleController.getString(res);}
    private JSONObject group(String id){
        try{return new JSONObject(saved.getString(id,"{}"));}catch(JSONException e){throw new IllegalStateException(e);}
    }
    private ArrayList<TopicKey> targets(JSONObject group){
        ArrayList<TopicKey> result=new ArrayList<>();
        JSONArray rows=group.optJSONArray("targets");
        if(rows!=null) for(int i=0;i<rows.length();i++){
            JSONArray pair=rows.optJSONArray(i);
            if(pair!=null && pair.length()==2) result.add(TopicKey.of(pair.optLong(0),pair.optLong(1)));
        }
        return result;
    }
    private boolean save(String id,String name,ArrayList<TopicKey> selection){
        if(!active())return true;
        for(String other:saved.getAll().keySet()) if(!other.equals(id) && group(other).optString("name").equalsIgnoreCase(name)) return false;
        JSONArray rows=new JSONArray();
        try{
            for(TopicKey t:new LinkedHashSet<>(selection)) rows.put(new JSONArray().put(t.dialogId).put(t.topicId));
            saved.edit().putString(id,new JSONObject().put("name",name).put("targets",rows).toString()).apply();
        }catch(JSONException e){throw new IllegalStateException(e);}
        refreshChips();
        return true;
    }
    private LinearLayout chips;
    View strip(TextView menu) {
        HorizontalScrollView scroll = new HorizontalScrollView(picker.getContext());
        scroll.setHorizontalScrollBarEnabled(false);
        chips = new LinearLayout(picker.getContext());
        chips.addView(menu, AndroidUtilities.dp(92), -1);
        scroll.addView(chips);
        refreshChips();
        return scroll;
    }
    private void refreshChips() {
        if (chips == null) return;
        while (chips.getChildCount() > 1) chips.removeViewAt(1);
        ArrayList<String> ids = new ArrayList<>(saved.getAll().keySet());
        ids.sort((a,b) -> group(a).optString("name").compareToIgnoreCase(group(b).optString("name")));
        for (String id : ids) {
            TextView chip = WegramUi.button(picker, R.string.WgGroups);
            chip.setSingleLine(true);
            chip.setText(group(id).optString("name"));
            int pad = AndroidUtilities.dp(8);
            chip.setPadding(pad, 0, pad, 0);
            chips.addView(chip, -2, -1);
            chip.setOnClickListener(v -> apply(targets(group(id))));
            chip.setOnLongClickListener(v -> { manage(id); return true; });
        }
    }
    void show(){
        if(!active()) return;
        ScrollView scroll=new ScrollView(picker.getContext());
        LinearLayout rows=new LinearLayout(picker.getContext()); rows.setOrientation(LinearLayout.VERTICAL);scroll.addView(rows);
        AlertDialog dialog=new AlertDialog.Builder(picker.getContext(),picker.getResourceProvider()).setTitle(str(R.string.WgGroups)).setView(scroll).create();
        ArrayList<String> ids=new ArrayList<>(saved.getAll().keySet());
        ids.sort((a,b)->group(a).optString("name").compareToIgnoreCase(group(b).optString("name")));
        for(String id:ids){
            JSONObject entry=group(id); TextView row=WegramUi.button(picker,R.string.WgGroups);
            row.setText(entry.optString("name")+"  ·  "+targets(entry).size()); rows.addView(row,-1,AndroidUtilities.dp(48));
            row.setOnClickListener(v->{dialog.dismiss();apply(targets(entry));});
            row.setOnLongClickListener(v->{dialog.dismiss();manage(id);return true;});
        }
        ArrayList<TopicKey> selection=picker.groupSelection();
        if(!selection.isEmpty()){
            TextView create=WegramUi.button(picker,R.string.WgSaveGroup);
            rows.addView(create,-1,AndroidUtilities.dp(48));
            create.setOnClickListener(v->{
                dialog.dismiss();if(!active())return;
                String id=UUID.randomUUID().toString();
                WegramUi.input(picker,R.string.WgGroupName,0,"",false,name->save(id,name,selection));
            });
        }else if(ids.isEmpty()){
            TextView hint=WegramUi.button(picker,R.string.WgNoGroups);rows.addView(hint,-1,AndroidUtilities.dp(48));
        }
        ForwardReceipt receipt = ForwardReceipt.latest(account);
        if (receipt != null) {
            TextView detail = WegramUi.button(picker, R.string.WgReceipt);
            rows.addView(detail, -1, AndroidUtilities.dp(48));
            detail.setOnClickListener(v -> {
                dialog.dismiss();
                receipt.sync(() -> { if (active()) showReceipt(receipt); });
            });
        }
        picker.showDialog(dialog);
    }

    private void showReceipt(ForwardReceipt receipt) {
        if (!active() || ForwardReceipt.latest(account) != receipt) return;
        ScrollView scroll = new ScrollView(picker.getContext());
        LinearLayout rows = new LinearLayout(picker.getContext());
        rows.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(rows);
        AlertDialog dialog = new AlertDialog.Builder(picker.getContext(), picker.getResourceProvider())
            .setTitle(str(R.string.WgReceipt)).setView(scroll).setPositiveButton(s(R.string.OK), null)
            .setNeutralButton(str(R.string.WgSync), (d,i) -> receipt.sync(() -> showReceipt(receipt))).create();
        for (Map.Entry<TopicKey,List<ForwardReceipt.Entry>> result : receipt.targets.entrySet()) {
            int sent = 0, failed = 0;
            for (ForwardReceipt.Entry e : result.getValue()) {
                if (e.sent()) sent++;
                else if (e.canRetry()) failed++;
            }
            TextView label = WegramUi.button(picker, R.string.WgReceipt);
            int pending = Math.max(receipt.expected, result.getValue().size()) - sent - failed;
            label.setText(title(result.getKey()) + "\n" + str(R.string.WgSentCount) + " " + sent + "   " +
                str(R.string.WgRejected) + " " + failed + "   " + str(R.string.WgPending) + " " + pending);
            rows.addView(label,-1,AndroidUtilities.dp(64));
            int index = 0;
            for (ForwardReceipt.Entry e : result.getValue()) {
                index++;
                if (!e.canRetry()) continue;
                TextView retry = WegramUi.button(picker, R.string.WgRetry);
                retry.setText(str(R.string.WgRetry) + " #" + index + " · " + e.rejection);
                rows.addView(retry,-1,AndroidUtilities.dp(48));
                retry.setOnClickListener(v -> {
                    retry.setEnabled(false);
                    receipt.sync(() -> {
                        if (!active() || !dialog.isShowing()) return;
                        receipt.retry(e);
                        dialog.dismiss();
                        showReceipt(receipt);
                    });
                });
            }
        }
        picker.showDialog(dialog);
    }
    void editorTargets() {
        if (!active()) return;
        ScrollView scroll = new ScrollView(picker.getContext());
        LinearLayout rows = new LinearLayout(picker.getContext());
        rows.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(rows);
        for (TopicKey t : picker.groupSelection()) {
            TextView row = WegramUi.button(picker,R.string.WgSavedTargets);
            row.setText("☑  " + title(t));
            rows.addView(row,-1,AndroidUtilities.dp(48));
            row.setOnClickListener(v -> {
                if (!active()) return;
                if (picker.groupSelection().contains(t)) { picker.removeGroupTarget(t); row.setText("☐  " + title(t)); }
                else { picker.addGroupTarget(t); picker.refreshGroupSelection(); row.setText("☑  " + title(t)); }
            });
        }
        picker.showDialog(new AlertDialog.Builder(picker.getContext(),picker.getResourceProvider())
            .setTitle(str(R.string.WgSavedTargets)).setView(scroll).setPositiveButton(s(R.string.OK),null).create());
    }
    private String title(TopicKey t){
        MessagesController mc=MessagesController.getInstance(account);
        TLRPC.Chat c=DialogObject.isChatDialog(t.dialogId)?mc.getChat(-t.dialogId):null;
        TLRPC.EncryptedChat enc=DialogObject.isEncryptedDialog(t.dialogId)?mc.getEncryptedChat(DialogObject.getEncryptedChatId(t.dialogId)):null;
        TLRPC.User u=c==null?mc.getUser(enc!=null?enc.user_id:t.dialogId):null;
        String name=c!=null?WegramLocal.title(account,c):u!=null?UserObject.getUserName(u):Long.toString(t.dialogId);
        TLRPC.TL_forumTopic topic=t.topicId!=0?mc.getTopicsController().findTopic(-t.dialogId,t.topicId):null;
        return t.topicId==0?name:name+" / "+(topic==null?Long.toString(t.topicId):topic.title);
    }
    private void manage(String id){
        if(!active()) return;
        JSONObject entry=group(id);ArrayList<TopicKey> targets=targets(entry);
        String[] actions={s(R.string.Rename),str(R.string.WgEditGroup),s(R.string.Delete)};
        ArrayList<String> names=new ArrayList<>();for(TopicKey t:targets) names.add(title(t));
        picker.showDialog(new AlertDialog.Builder(picker.getContext(),picker.getResourceProvider()).setTitle(entry.optString("name"))
            .setMessage(android.text.TextUtils.join("\n",names)).setItems(actions,(dialog,i)->{
                if(!active()) return;
                if(i==0) WegramUi.input(picker,R.string.WgGroupName,0,entry.optString("name"),false,name->save(id,name,targets));
                else if(i==1){ picker.editGroupTargets(targets, chosen -> { if(active()) save(id,entry.optString("name"),chosen); }); }
                else { saved.edit().remove(id).apply(); refreshChips(); }
            }).create());
    }
    private boolean used;
    ForwardingOptions.Snapshot checkTargets(ForwardingOptions.Snapshot input) {
        if (!used || input == null || !active() || !input.isSessionValid()) return input;
        ArrayList<TopicKey> chosen = input.copyTargets(), allowed = new ArrayList<>();
        ArrayList<String> errors = new ArrayList<>();
        for (TopicKey t : chosen) {
            int reason = picker.groupTargetError(t);
            if (reason == 0) allowed.add(t);
            else errors.add(title(t) + " · " + (reason == R.string.Slowmode ? s(reason) : str(reason)));
        }
        if (errors.isEmpty()) return input;
        if (allowed.isEmpty()) report(errors);
        else org.telegram.ui.Components.BulletinFactory.of(picker)
            .createErrorBulletin(android.text.TextUtils.join("\n",errors)).show();
        return input.withTargets(allowed, input.comment);
    }
    private final Map<Long,Integer> manualChanges = new HashMap<>();
    void manualChange(long did) {
        Integer revision = manualChanges.get(did);
        manualChanges.put(did, revision == null ? 1 : revision + 1);
    }
    private TopicKey migrated(TopicKey t) {
        TLRPC.Chat chat = DialogObject.isChatDialog(t.dialogId) ? MessagesController.getInstance(account).getChat(-t.dialogId) : null;
        return chat != null && chat.migrated_to != null && t.topicId == 0 ? TopicKey.of(-chat.migrated_to.channel_id, 0) : t;
    }
    private void apply(ArrayList<TopicKey> targets) {
        if (!active()) return;
        used = true;
        Map<Long,Integer> before = new HashMap<>(manualChanges);
        LinkedHashSet<TopicKey> waiting = new LinkedHashSet<>();
        ArrayList<String> errors = new ArrayList<>();
        for (TopicKey savedTarget : targets) {
            TopicKey t = migrated(savedTarget);
            int reason = picker.groupTargetError(t);
            if (reason == 0) picker.addGroupTarget(t);
            else if (reason == R.string.WgCheck) waiting.add(t);
            else errors.add(title(t) + " · " + (reason == R.string.Slowmode ? s(reason) : str(reason)));
        }
        picker.refreshGroupSelection();
        if (waiting.isEmpty()) { report(errors); return; }
        final HashSet<TopicKey> unavailableTopics = new HashSet<>();
        final boolean[] finished = {false};
        Runnable complete = () -> {
            if (finished[0] || !active()) return;
            finished[0] = true;
            for (TopicKey old : waiting) {
                TopicKey t = migrated(old);
                if (!Objects.equals(before.get(t.dialogId),manualChanges.get(t.dialogId))) continue;
                int reason = picker.groupTargetError(t);
                if (reason == R.string.WgCheck && unavailableTopics.contains(old)) reason = R.string.WgTopicGone;
                if (reason == 0) picker.addGroupTarget(t);
                else errors.add(title(t) + " · " + (reason == R.string.Slowmode ? s(reason) : str(reason)));
            }
            picker.refreshGroupSelection();
            report(errors);
        };
        int[] left = {waiting.size()};
        Runnable done = () -> { if (--left[0] == 0) complete.run(); };
        AndroidUtilities.runOnUIThread(complete, 4500);
        MessagesStorage storage = MessagesStorage.getInstance(account);
        MessagesController mc = MessagesController.getInstance(account);
        for (TopicKey t : waiting) {
            storage.getStorageQueue().postRunnable(() -> {
                TLRPC.Chat c = DialogObject.isChatDialog(t.dialogId) ? storage.getChat(-t.dialogId) : null;
                TLRPC.User u = DialogObject.isUserDialog(t.dialogId) ? storage.getUser(t.dialogId) : null;
                AndroidUtilities.runOnUIThread(() -> {
                    if (finished[0] || !active()) return;
                    if (c != null) mc.putChat(c,true);
                    if (u != null) mc.putUser(u,true);
                    if (t.topicId != 0 && mc.getTopicsController().findTopic(-t.dialogId,t.topicId) == null)
                        mc.getTopicsController().loadTopic(-t.dialogId,t.topicId,() -> {
                            if (finished[0] || !active()) return;
                            if (mc.getTopicsController().findTopic(-t.dialogId,t.topicId) == null) unavailableTopics.add(t);
                            done.run();
                        });
                    else done.run();
                });
            });
        }
    }
    private void report(ArrayList<String> errors) {
        if (!errors.isEmpty() && active()) picker.showDialog(new AlertDialog.Builder(picker.getContext(),picker.getResourceProvider())
            .setTitle(str(R.string.WgGroups)).setMessage(android.text.TextUtils.join("\n",errors))
            .setPositiveButton(s(R.string.OK),null).create());
    }
}
