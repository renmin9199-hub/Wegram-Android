package org.telegram.messenger;

import androidx.test.ext.junit.runners.AndroidJUnit4;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.telegram.tgnet.SerializedData;
import org.telegram.tgnet.TLRPC;

import java.util.Arrays;
import java.util.Collections;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(AndroidJUnit4.class)
public class WegramQuickReplyEntityTest {
    @Test
    public void storeRejectsTheOriginalTlPayloadWhenAnEntityIsInvalid() {
        final TLRPC.TL_textWithEntities payload = new TLRPC.TL_textWithEntities();
        payload.text = "中文😀";
        final TLRPC.TL_messageEntityCustomEmoji entity = range(new TLRPC.TL_messageEntityCustomEmoji(), 2, 2);
        entity.document_id = 8449917278962384401L;
        payload.entities.add(entity);

        final TLRPC.TL_textWithEntities decoded = QuickReplyStore.decode(serialize(payload));
        assertNotNull(decoded);
        assertEquals(payload.text, decoded.text);
        assertEquals(1, decoded.entities.size());
        assertEquals(entity.document_id, ((TLRPC.TL_messageEntityCustomEmoji) decoded.entities.get(0)).document_id);

        // This calls the store's production decoder, which checks the original ranges
        // before any native sanitizer could quietly turn the payload into plain text.
        entity.length = 3;
        assertNull(QuickReplyStore.decode(serialize(payload)));
        entity.length = 2;
        entity.offset = -1;
        assertNull(QuickReplyStore.decode(serialize(payload)));
    }

    @Test
    public void draftEqualityDetectsChangesWithIdenticalText() {
        final TLRPC.TL_messageEntityBold bold = range(new TLRPC.TL_messageEntityBold(), 2, 2);
        assertFalse(MediaDataController.draftEntitiesEqual(null, Collections.singletonList(bold)));
        assertFalse(MediaDataController.draftEntitiesEqual(Collections.singletonList(bold), Collections.emptyList()));
        assertTrue(MediaDataController.draftEntitiesEqual(null, Collections.emptyList()));

        final TLRPC.TL_messageEntityTextUrl oldLink = range(new TLRPC.TL_messageEntityTextUrl(), 2, 2);
        final TLRPC.TL_messageEntityTextUrl newLink = range(new TLRPC.TL_messageEntityTextUrl(), 2, 2);
        oldLink.url = "https://example.com/old";
        newLink.url = "https://example.com/new";
        assertChanged(oldLink, newLink);

        final TLRPC.TL_messageEntityCustomEmoji oldEmoji = range(new TLRPC.TL_messageEntityCustomEmoji(), 2, 2);
        final TLRPC.TL_messageEntityCustomEmoji newEmoji = range(new TLRPC.TL_messageEntityCustomEmoji(), 2, 2);
        oldEmoji.document_id = 8449917278962384401L;
        newEmoji.document_id = 8449917278962384402L;
        assertChanged(oldEmoji, newEmoji);

        final TLRPC.TL_messageEntityPre oldPre = range(new TLRPC.TL_messageEntityPre(), 2, 2);
        final TLRPC.TL_messageEntityPre newPre = range(new TLRPC.TL_messageEntityPre(), 2, 2);
        oldPre.language = "javascript";
        newPre.language = "python";
        assertChanged(oldPre, newPre);

        final TLRPC.TL_messageEntityBlockquote oldQuote = range(new TLRPC.TL_messageEntityBlockquote(), 2, 2);
        final TLRPC.TL_messageEntityBlockquote newQuote = range(new TLRPC.TL_messageEntityBlockquote(), 2, 2);
        newQuote.collapsed = true;
        assertChanged(oldQuote, newQuote);

        final TLRPC.TL_messageEntityFormattedDate oldDate = range(new TLRPC.TL_messageEntityFormattedDate(), 2, 2);
        final TLRPC.TL_messageEntityFormattedDate newDate = range(new TLRPC.TL_messageEntityFormattedDate(), 2, 2);
        oldDate.date = newDate.date = 1781111010;
        newDate.short_date = true;
        assertChanged(oldDate, newDate);
        oldDate.short_date = true;
        newDate.date++;
        assertChanged(oldDate, newDate);
    }

    @Test
    public void draftEqualityIgnoresTheOrderAndSegmentationOfOverlappingStyles() {
        final TLRPC.TL_messageEntityBold fullBold = range(new TLRPC.TL_messageEntityBold(), 0, 6);
        final TLRPC.TL_messageEntityBold leftBold = range(new TLRPC.TL_messageEntityBold(), 0, 3);
        final TLRPC.TL_messageEntityBold rightBold = range(new TLRPC.TL_messageEntityBold(), 3, 3);
        final TLRPC.TL_messageEntityItalic italic = range(new TLRPC.TL_messageEntityItalic(), 2, 2);
        assertTrue(MediaDataController.draftEntitiesEqual(Arrays.asList(fullBold, italic), Arrays.asList(rightBold, italic, leftBold)));
        rightBold.offset++;
        assertFalse(MediaDataController.draftEntitiesEqual(Arrays.asList(fullBold, italic), Arrays.asList(rightBold, italic, leftBold)));
    }

    private static <T extends TLRPC.MessageEntity> T range(T entity, int start, int length) {
        entity.offset = start;
        entity.length = length;
        return entity;
    }

    private static void assertChanged(TLRPC.MessageEntity previous, TLRPC.MessageEntity current) {
        assertFalse(MediaDataController.draftEntitiesEqual(Collections.singletonList(previous), Collections.singletonList(current)));
    }

    private static byte[] serialize(TLRPC.TL_textWithEntities payload) {
        final SerializedData data = new SerializedData();
        try {
            payload.serializeToStream(data);
            return data.toByteArray();
        } finally {
            data.cleanup();
        }
    }
}
