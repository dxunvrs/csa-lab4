// Input: pattern, newline, text, newline. Each line fits a 0x20-word C-string buffer.
var pattern = arr(32);
var text = arr(32);
var pattern_length = 0;
var text_length = 0;
var reading_text = 0;
var invalid = 0;
var done = 0;

handler 1 {
    var char = in(1);
    if (char == '\n') {
        if (!reading_text) {
            pattern[pattern_length] = 0;
            reading_text = 1;
        } else {
            text[text_length] = 0;
            done = 1;
        }
    } else {
        if (!reading_text) {
            if (pattern_length < 31) {
                pattern[pattern_length] = char;
                pattern_length = pattern_length + 1;
            } else {
                invalid = 1;
            }
        } else {
            if (text_length < 31) {
                text[text_length] = char;
                text_length = text_length + 1;
            } else {
                invalid = 1;
            }
        }
    }
}

fun match(pattern_index, text_index) {
    if (pattern[pattern_index] == 0) {
        return text[text_index] == 0;
    }
    if (pattern[pattern_index] == '*') {
        if (match(pattern_index + 1, text_index)) {
            return 1;
        }
        if (text[text_index] != 0) {
            return match(pattern_index, text_index + 1);
        }
        return 0;
    }
    if (text[text_index] == 0) {
        return 0;
    }
    if (pattern[pattern_index] == '?' || pattern[pattern_index] == text[text_index]) {
        return match(pattern_index + 1, text_index + 1);
    }
    return 0;
}

while (!done) {
}

if (invalid) {
    out(1, '-');
    out(1, '1');
} else {
    if (match(0, 0)) {
        out(1, '1');
    } else {
        out(1, '0');
    }
}
out(1, '\n');
