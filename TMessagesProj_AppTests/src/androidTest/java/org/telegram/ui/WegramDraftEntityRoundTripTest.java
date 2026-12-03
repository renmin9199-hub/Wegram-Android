package org.telegram.ui;

import android.graphics.Paint;
import android.text.Spanned;

import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.telegram.messenger.MediaDataController;
import org.telegram.tgnet.SerializedData;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.Components.AnimatedEmojiSpan;
import org.telegram.ui.Components.FormattedDateSpan;
import org.telegram.utils.code.highlight.CodeHighlighting;

import java.util.ArrayList;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

@RunWith(AndroidJUnit4.class)
public class WegramDraftEntityRoundTripTest {
    @Test
    public void restoresEditableSpansAndExtractsTheSameEntities() {
        InstrumentationRegistry.getInstrumentation().runOnMainSync(() -> {
            final String code = "let a = 1;\nreturn a;";
            final String original = "中文 👩‍💻\n" + code + "\n时间 链接 😀 😀\n引用";
            final TLRPC.TL_messageEntityPre pre = new TLRPC.TL_messageEntityPre();
            pre.offset = original.indexOf(code);
            pre.length = code.length();
            pre.language = "javascript";
            final TLRPC.TL_messageEntityFormattedDate date = new TLRPC.TL_messageEntityFormattedDate();
            date.offset = original.indexOf("时间");
            date.length = "时间".length();
            date.date = 1781111010;
            date.relative = true;
            date.short_date = true;
            date.day_of_week = true;
            date.flags = 1 << 9;
            final TLRPC.TL_messageEntityTextUrl url = new TLRPC.TL_messageEntityTextUrl();
            url.offset = original.indexOf("链接");
            url.length = "链接".length();
            url.url = "https://example.com/draft";
            final TLRPC.TL_messageEntityCustomEmoji firstEmoji = emojiAt(original.indexOf("😀"), 8449917278962384401L);
            final TLRPC.TL_messageEntityCustomEmoji secondEmoji = emojiAt(original.lastIndexOf("😀"), 8449917278962384402L);
            final TLRPC.TL_messageEntityBlockquote quote = new TLRPC.TL_messageEntityBlockquote();
            quote.offset = original.indexOf("引用");
            quote.length = "引用".length();
            quote.collapsed = true;

            final TLRPC.TL_textWithEntities payload = new TLRPC.TL_textWithEntities();
            payload.text = original;
            payload.entities.add(pre);
            payload.entities.add(date);
            payload.entities.add(url);
            payload.entities.add(firstEmoji);
            payload.entities.add(secondEmoji);
            payload.entities.add(quote);
            final TLRPC.TL_textWithEntities loaded = readPayload(payload);

            final CharSequence restored = ChatActivity.restoreDraftEntities(loaded.text, loaded.entities, new Paint().getFontMetricsInt());
            assertEquals(original, restored.toString());
            assertTrue(restored instanceof Spanned);
            final Spanned spans = (Spanned) restored;
            final CodeHighlighting.Span[] codeSpans = spans.getSpans(0, spans.length(), CodeHighlighting.Span.class);
            assertEquals(1, codeSpans.length);
            assertEquals(pre.language, codeSpans[0].lng);
            assertEquals(pre.offset, spans.getSpanStart(codeSpans[0]));
            assertEquals(pre.offset + pre.length, spans.getSpanEnd(codeSpans[0]));
            final FormattedDateSpan[] dateSpans = spans.getSpans(0, spans.length(), FormattedDateSpan.class);
            assertEquals(1, dateSpans.length);
            assertEquals(date.date, dateSpans[0].entity.date);
            assertEquals(2, spans.getSpans(0, spans.length(), AnimatedEmojiSpan.class).length);

            final CharSequence[] toExtract = { restored };
            final ArrayList<TLRPC.MessageEntity> extracted = MediaDataController.getInstance(0).getEntities(toExtract, true, false);
            assertNotNull(extracted);
            assertEquals(original, toExtract[0].toString());
            assertEquals(6, extracted.size());
            final TLRPC.TL_messageEntityPre newPre = find(extracted, TLRPC.TL_messageEntityPre.class, pre.offset);
            assertEquals(pre.language, newPre.language);
            assertEquals(pre.length, newPre.length);
            final TLRPC.TL_messageEntityFormattedDate newDate = find(extracted, TLRPC.TL_messageEntityFormattedDate.class, date.offset);
            assertEquals(date.length, newDate.length);
            assertEquals(date.date, newDate.date);
            assertEquals(date.flags, newDate.flags);
            assertTrue(newDate.relative && newDate.short_date && newDate.day_of_week);
            assertEquals(url.url, find(extracted, TLRPC.TL_messageEntityTextUrl.class, url.offset).url);
            assertEquals(firstEmoji.document_id, find(extracted, TLRPC.TL_messageEntityCustomEmoji.class, firstEmoji.offset).document_id);
            assertEquals(secondEmoji.document_id, find(extracted, TLRPC.TL_messageEntityCustomEmoji.class, secondEmoji.offset).document_id);
            final TLRPC.TL_messageEntityBlockquote newQuote = find(extracted, TLRPC.TL_messageEntityBlockquote.class, quote.offset);
            assertEquals(quote.length, newQuote.length);
            assertTrue(newQuote.collapsed);
        });
    }

    private static TLRPC.TL_messageEntityCustomEmoji emojiAt(int offset, long id) {
        final TLRPC.TL_messageEntityCustomEmoji emoji = new TLRPC.TL_messageEntityCustomEmoji();
        emoji.offset = offset;
        emoji.length = "😀".length();
        emoji.document_id = id;
        return emoji;
    }

    private static TLRPC.TL_textWithEntities readPayload(TLRPC.TL_textWithEntities payload) {
        final SerializedData data = new SerializedData();
        payload.serializeToStream(data);
        final SerializedData input = new SerializedData(data.toByteArray());
        try {
            return TLRPC.TL_textWithEntities.TLdeserialize(input, input.readInt32(true), true);
        } finally {
            input.cleanup();
            data.cleanup();
        }
    }

    private static <T extends TLRPC.MessageEntity> T find(ArrayList<TLRPC.MessageEntity> entities, Class<T> type, int offset) {
        for (TLRPC.MessageEntity entity : entities) {
            if (type.isInstance(entity) && entity.offset == offset) {
                return type.cast(entity);
            }
        }
        throw new AssertionError("Missing " + type.getSimpleName() + " at UTF-16 offset " + offset);
    }
}
