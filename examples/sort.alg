// Input: non-negative decimal integers separated by spaces, terminated by newline.
var values = arr(16);
var count = 0;
var current = 0;
var has_digit = 0;
var done = 0;

handler 1 {
    var char = in(1);
    if (char >= '0' && char <= '9') {
        current = current * 10 + char - '0';
        has_digit = 1;
    } else {
        if (has_digit) {
            if (count < 16) {
                values[count] = current;
                count = count + 1;
            }
            current = 0;
            has_digit = 0;
        }
        if (char == '\n') {
            done = 1;
        }
    }
}

fun print_number(value) {
    if (value >= 10) {
        print_number(value / 10);
    }
    out(1, value % 10 + '0');
}

while (!done) {
}

var i = 0;
while (i < count) {
    var j = 0;
    while (j + 1 < count - i) {
        if (values[j] > values[j + 1]) {
            var temporary = values[j];
            values[j] = values[j + 1];
            values[j + 1] = temporary;
        }
        j = j + 1;
    }
    i = i + 1;
}

i = 0;
while (i < count) {
    print_number(values[i]);
    if (i + 1 < count) {
        out(1, ' ');
    }
    i = i + 1;
}
out(1, '\n');
