package org.telegram.ui.Components;

import android.os.SystemClock;
import android.text.*;
import android.text.style.*;
import android.view.*;
import android.view.inputmethod.*;
import android.widget.*;
import org.telegram.messenger.*;
import org.telegram.ui.ActionBar.Theme;
import java.util.ArrayDeque;

final class ComposerHistory implements TextWatcher {
    private final EditTextCaption field;
    private final ArrayDeque<State> past=new ArrayDeque<>(), future=new ArrayDeque<>();
    private final PopupWindow bar;
    private final ImageButton undo,redo;
    private boolean applying, composing;
    int batch;
    private long time;
    private int lastEnd=-1, direction;
    private static final class State {
        final SpannableStringBuilder text;
        final int start,end;
        State(EditTextCaption f){
            Editable e=f.getText();
            text=new SpannableStringBuilder(e.toString());
            for(Object s:e.getSpans(0,e.length(),Object.class)){
                int flags=e.getSpanFlags(s);
                if(s instanceof NoCopySpan || (flags & Spanned.SPAN_COMPOSING)!=0 || !(s instanceof CharacterStyle || s instanceof ParagraphStyle || s instanceof android.text.Annotation)) continue;
                Object copy=s;
                if(s instanceof AnimatedEmojiSpan) copy=AnimatedEmojiSpan.cloneSpan((AnimatedEmojiSpan)s,f.getPaint().getFontMetricsInt());
                else if(s.getClass()==TextStyleSpan.class){
                    TextStyleSpan.TextStyleRun source=((TextStyleSpan)s).getTextStyleRun();
                    TextStyleSpan.TextStyleRun r=new TextStyleSpan.TextStyleRun(source);r.lng=source.lng;
                    copy=new TextStyleSpan(r);
                }
                else if(s.getClass()==URLSpanReplacement.class){
                    URLSpanReplacement link=(URLSpanReplacement)s;
                    TextStyleSpan.TextStyleRun old=link.getTextStyleRun();
                    TextStyleSpan.TextStyleRun run=old==null?null:new TextStyleSpan.TextStyleRun(old);
                    if(run!=null)run.lng=old.lng;
                    copy=new URLSpanReplacement(link.getURL(),run);
                }
                text.setSpan(copy,e.getSpanStart(s),e.getSpanEnd(s),flags);
            }
            start=boundary(text,f.getSelectionStart());end=boundary(text,f.getSelectionEnd());
        }
        static int boundary(CharSequence s,int p){
            p=Math.max(0,Math.min(s.length(),p));
            return p>0 && p<s.length() && Character.isHighSurrogate(s.charAt(p-1)) && Character.isLowSurrogate(s.charAt(p)) ? p-1:p;
        }
    }
    ComposerHistory(EditTextCaption f, Theme.ResourcesProvider theme){
        field=f;
        LinearLayout strip=new LinearLayout(f.getContext());
        strip.setBackground(Theme.createRoundRectDrawable(AndroidUtilities.dp(16),Theme.getColor(Theme.key_actionBarDefaultSubmenuBackground,theme)));
        undo=button(strip,R.drawable.iv_undo,R.string.Undo,theme);
        redo=button(strip,R.drawable.iv_redo,R.string.Redo,theme);
        bar=new PopupWindow(strip,AndroidUtilities.dp(80),AndroidUtilities.dp(36),false);
        bar.setInputMethodMode(PopupWindow.INPUT_METHOD_NOT_NEEDED);
        bar.setElevation(AndroidUtilities.dp(4));
        undo.setOnClickListener(v->step(false)); redo.setOnClickListener(v->step(true));
        f.addTextChangedListener(this);
        f.addOnAttachStateChangeListener(new View.OnAttachStateChangeListener(){
            public void onViewAttachedToWindow(View v){refresh();}
            public void onViewDetachedFromWindow(View v){bar.dismiss();}
        });
    }
    private ImageButton button(LinearLayout strip,int icon,int label,Theme.ResourcesProvider theme){
        ImageButton b=new ImageButton(field.getContext());
        b.setImageResource(icon);b.setScaleType(ImageView.ScaleType.CENTER);
        b.setColorFilter(Theme.getColor(Theme.key_actionBarDefaultSubmenuItem,theme));
        b.setBackground(Theme.createSelectorDrawable(Theme.getColor(Theme.key_listSelector,theme),1));
        b.setContentDescription(LocaleController.getString(label));strip.addView(b,AndroidUtilities.dp(40),-1);
        return b;
    }
    void reset(){past.clear();future.clear();if(composing)batch--;composing=false;lastEnd=-1;bar.dismiss();}
    private void push(ArrayDeque<State> q){
        if(q.size()>=40)q.removeFirst();
        q.addLast(new State(field));
    }
    void boundary(){ lastEnd=-1; }
    void begin(){
        if(batch++==0 && !applying){push(past);future.clear();boundary();}
    }
    void end(){batch--;refresh();}
    InputConnection wrap(InputConnection delegate){
        if(delegate==null)return null;
        return new InputConnectionWrapper(delegate,false){
            public boolean setComposingText(CharSequence text,int pos){
                if(!composing){begin();composing=true;}
                return notifyComposition(super.setComposingText(text,pos));
            }
            @android.annotation.TargetApi(33)
            public boolean setComposingText(CharSequence text,int pos,TextAttribute attributes){
                if(!composing){begin();composing=true;}
                return notifyComposition(super.setComposingText(text,pos,attributes));
            }
            @Override
            public boolean setComposingRegion(int start, int end) {
                return notifyComposition(super.setComposingRegion(start, end));
            }
            @android.annotation.TargetApi(33)
            @Override
            public boolean setComposingRegion(int start, int end, TextAttribute attributes) {
                return notifyComposition(super.setComposingRegion(start, end, attributes));
            }
            @android.annotation.TargetApi(33)
            public boolean commitText(CharSequence text,int pos,TextAttribute attributes){
                boolean r=super.commitText(text,pos,attributes);finishComposition();return r;
            }
            public boolean finishComposingText(){boolean r=super.finishComposingText();finishComposition();return r;}
            public boolean commitText(CharSequence text,int pos){boolean r=super.commitText(text,pos);finishComposition();return r;}
        };
    }
    private boolean notifyComposition(boolean result) {
        field.onComposerCompositionChanged();
        return result;
    }
    private void finishComposition() {
        if (composing) {
            composing = false;
            end();
        }
        field.onComposerCompositionChanged();
    }
    public void beforeTextChanged(CharSequence s,int start,int count,int after){
        if(applying || batch!=0)return;
        int dir=count==0 && after<=2?1:after==0 && count<=2?-1:0;
        boolean merge=dir!=0 && dir==direction && SystemClock.uptimeMillis()-time<750
            && field.getSelectionStart()==field.getSelectionEnd() && (dir==1?start:start+count)==lastEnd;
        if(!merge) push(past);
        future.clear();direction=dir;lastEnd=start+after;time=SystemClock.uptimeMillis();
    }
    public void onTextChanged(CharSequence s,int start,int before,int count){}
    public void afterTextChanged(Editable e){if(!applying && batch==0)refresh();}
    boolean inComposition(){return composing;}
    boolean applying(){return applying;}
    void refresh(){
        field.removeCallbacks(updateBar);field.post(updateBar);
    }
    private final Runnable updateBar=this::display;
    private void display(){
        if(!field.hasFocus() || !field.isShown() || !field.isAttachedToWindow() || past.isEmpty() && future.isEmpty()){bar.dismiss();return;}
        undo.setEnabled(!past.isEmpty());undo.setAlpha(past.isEmpty()?.35f:1f);
        redo.setEnabled(!future.isEmpty());redo.setAlpha(future.isEmpty()?.35f:1f);
        if(!bar.isShowing() && field.getWindowToken()!=null)bar.showAsDropDown(field,0,-field.getHeight()-AndroidUtilities.dp(36),Gravity.START);
    }
    void step(boolean forward){
        if(composing) {
            InputMethodManager imm=(InputMethodManager)field.getContext().getSystemService(android.content.Context.INPUT_METHOD_SERVICE);
            finishComposition();imm.restartInput(field);
        }
        ArrayDeque<State> from=forward?future:past, to=forward?past:future;
        if(from.isEmpty())return;
        push(to); State state=from.removeLast();
        applying=true;
        try{
            field.setText(state.text);
            field.setSelection(State.boundary(field.getText(),state.start),State.boundary(field.getText(),state.end));
            field.invalidateQuotes(true);field.invalidateSpoilers();field.notifySpansChanged();
        }finally{applying=false;boundary();refresh();}
    }
}
