package org.telegram.ui.Components;

import android.content.Context;
import android.os.SystemClock;
import android.text.Editable;
import android.text.NoCopySpan;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.TextWatcher;
import android.text.style.CharacterStyle;
import android.text.style.ParagraphStyle;
import android.view.inputmethod.InputConnection;
import android.view.inputmethod.InputConnectionWrapper;
import android.view.inputmethod.InputMethodManager;
import android.view.inputmethod.TextAttribute;

import java.util.ArrayDeque;

final class ComposerHistory implements TextWatcher {
    private final EditTextCaption field;
    private final ArrayDeque<State> past = new ArrayDeque<>();
    private boolean applying, composing;
    private boolean undoAvailable;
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
    ComposerHistory(EditTextCaption field) {
        this.field = field;
        field.addTextChangedListener(this);
    }

    void reset() {
        past.clear();
        if (composing) batch--;
        composing = false;
        boundary();
        notifyUndoAvailability();
    }

    private void capture() {
        if (past.size() >= 40) past.removeFirst();
        past.addLast(new State(field));
    }
    void boundary(){ lastEnd=-1; }
    void begin(){
        if(batch++==0 && !applying){capture();boundary();}
    }
    void end(){batch--;notifyUndoAvailability();}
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
        if(!merge) capture();
        direction=dir;lastEnd=start+after;time=SystemClock.uptimeMillis();
    }
    public void onTextChanged(CharSequence s,int start,int before,int count){}
    public void afterTextChanged(Editable e){if(!applying && batch==0)notifyUndoAvailability();}
    boolean inComposition(){return composing;}
    boolean applying(){return applying;}
    boolean canUndo() {
        return !past.isEmpty();
    }

    private void notifyUndoAvailability() {
        boolean available = canUndo();
        if (undoAvailable != available) {
            undoAvailable = available;
            field.onComposerUndoAvailabilityChanged();
        }
    }

    void undo() {
        if (!canUndo()) return;
        if (composing) {
            InputMethodManager imm = (InputMethodManager) field.getContext().getSystemService(Context.INPUT_METHOD_SERVICE);
            finishComposition();
            if (imm != null) imm.restartInput(field);
        }
        State state = past.pollLast();
        if (state == null) return;
        applying=true;
        try{
            field.setText(state.text);
            field.setSelection(State.boundary(field.getText(),state.start),State.boundary(field.getText(),state.end));
            field.invalidateQuotes(true);field.invalidateSpoilers();field.notifySpansChanged();
        }finally{applying=false;boundary();notifyUndoAvailability();}
    }
}
