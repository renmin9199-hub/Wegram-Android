package org.telegram.messenger;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Converts shared keyword editor text to the lists understood by the existing matchers. */
public final class WegramKeywordInput {
    private static final Pattern LINE_BREAK = Pattern.compile("[\\r\\n]");
    private static final Pattern RULE_LINE_BREAK = Pattern.compile("[\\r\\n\\u2028\\u2029]");

    private WegramKeywordInput() {}

    public static int maxInputLength(int maxWords, int maxWordLength) {
        // Escaping a stored comma and its preceding backslashes can double a word's length.
        return maxWords * (maxWordLength * 2 + 1) - 1;
    }

    /** Returns null for oversized text and otherwise stops at the first unique word over the limit. */
    public static List<String> parse(CharSequence input, boolean regex, List<String> existing, boolean append,
                                     int maxWords, int maxInputLength) {
        if (input.length() > maxInputLength) return null;
        String text = input.toString();
        List<String> words = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        Map<String, String> existingLines = new HashMap<>();
        for (String word : existing) {
            if (append) {
                words.add(word);
                seen.add(key(word, regex));
                if (words.size() > maxWords) return words;
            } else {
                existingLines.put(editorLine(word, regex), word);
            }
        }
        Matcher lineBreak = (regex ? RULE_LINE_BREAK : LINE_BREAK).matcher(text);
        for (int start = 0; start < text.length();) {
            int endOfLine = lineBreak.find() ? lineBreak.start() : text.length();
            String line = text.substring(start, endOfLine);
            start = endOfLine + 1;
            // Preserve unchanged legacy entries, including Unicode spaces in news
            // words and older regexes with unescaped slash-comma in their bodies.
            String existingWord = existingLines.get(line);
            if (existingWord != null) {
                add(words, seen, existingWord, regex);
                if (words.size() > maxWords) return words;
                continue;
            }
            String row = trim(line);
            StringBuilder keyword = new StringBuilder();
            for (int i = 0; i < row.length(); i++) {
                char c = row.charAt(i);
                if (regex && c == '/' && keyword.length() == 0) {
                    int end = regexEnd(row, i + 1);
                    keyword.append(row, i, end);
                    i = end - 1;
                } else if (isComma(c)) {
                    add(words, seen, trim(keyword.toString()), regex);
                    if (words.size() > maxWords) return words;
                    keyword.setLength(0);
                } else if (c == '\\') {
                    int next = i + 1;
                    while (next < row.length() && row.charAt(next) == '\\') next++;
                    if (next < row.length() && isComma(row.charAt(next))) {
                        int slashes = next - i;
                        keyword.append(row, i, i + slashes / 2);
                        if (slashes % 2 != 0) {
                            keyword.append(row.charAt(next++));
                        }
                    } else {
                        keyword.append(row, i, next);
                    }
                    i = next - 1;
                } else if (keyword.length() > 0 || !isSpace(c)) {
                    keyword.append(c);
                }
            }
            add(words, seen, trim(keyword.toString()), regex);
            if (words.size() > maxWords) return words;
        }
        return words;
    }

    public static String formatForEditing(List<String> words, boolean regex) {
        List<String> rows = new ArrayList<>(words.size());
        for (String word : words) {
            rows.add(editorLine(word, regex));
        }
        return String.join("\n", rows);
    }

    private static String editorLine(String word, boolean regex) {
        return regex && word.startsWith("/") ? word : escapeCommas(word);
    }

    private static String escapeCommas(String word) {
        StringBuilder escaped = new StringBuilder(word.length());
        int backslashes = 0;
        for (int i = 0; i < word.length(); i++) {
            char c = word.charAt(i);
            if (isComma(c)) {
                for (int n = 0; n <= backslashes; n++) escaped.append('\\');
            }
            escaped.append(c);
            backslashes = c == '\\' ? backslashes + 1 : 0;
        }
        return escaped.toString();
    }

    private static void add(List<String> words, Set<String> seen, String word, boolean regex) {
        if (!word.isEmpty() && seen.add(key(word, regex))) {
            words.add(word);
        }
    }

    private static String key(String word, boolean regex) {
        if (regex) {
            return word.startsWith("/") ? "regex:" + word : "literal:" + WegramPrivateChatProtectionStore.normalizeLiteral(word);
        }
        return word.toLowerCase(Locale.ROOT);
    }

    private static int regexEnd(String row, int start) {
        boolean inClass = false;
        boolean quoted = false;
        for (int i = start; i < row.length(); i++) {
            char c = row.charAt(i);
            if (c == '\\' && i + 1 < row.length()) {
                char escaped = row.charAt(++i);
                if (escaped == 'Q' && !inClass) quoted = true;
                if (escaped == 'E') quoted = false;
            } else if (!quoted && c == '[') {
                inClass = true;
            } else if (!quoted && c == ']') {
                inClass = false;
            } else if (!quoted && !inClass && c == '/') {
                int next = i + 1;
                while (next < row.length() && isSpace(row.charAt(next))) {
                    next++;
                }
                if (next == row.length() || isComma(row.charAt(next))) {
                    return i + 1;
                }
            }
        }
        // Leave an unterminated rule intact so the store reports its syntax error.
        return row.length();
    }

    private static boolean isComma(char c) {
        return c == ',' || c == '，';
    }

    private static boolean isSpace(char c) {
        return Character.isWhitespace(c) || Character.isSpaceChar(c);
    }

    private static String trim(String value) {
        int start = 0;
        int end = value.length();
        while (start < end && isSpace(value.charAt(start))) start++;
        while (end > start && isSpace(value.charAt(end - 1))) end--;
        return value.substring(start, end);
    }
}
