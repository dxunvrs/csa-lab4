// Input: eight unsigned 16-bit limbs separated by spaces.
// First four limbs form the first 64-bit number, next four form the second.
// Limbs are ordered from least significant to most significant.
var input = arr(8);
var input_count = 0;
var current = 0;
var has_digit = 0;
var invalid = 0;
var done = 0;
var result = arr(4);

handler 1 {
    var char = in(1);
    if (char >= '0' && char <= '9') {
        current = current * 10 + char - '0';
        has_digit = 1;
    } else {
        if (has_digit) {
            if (input_count < 8 && current < 65536) {
                input[input_count] = current;
                input_count = input_count + 1;
            } else {
                invalid = 1;
            }
            current = 0;
            has_digit = 0;
        } else {
            if (char != ' ' && char != '\n') {
                invalid = 1;
            }
        }
        if (char == '\n') {
            done = 1;
        }
    }
}

fun print_positive(value) {
    if (value >= 10) {
        print_positive(value / 10);
    }
    out(1, value % 10 + '0');
}

while (!done) {
}

if (input_count != 8) {
    invalid = 1;
}

if (invalid) {
    out(1, '-');
    out(1, '1');
    out(1, '\n');
} else {
    var index = 0;
    var carry = 0;
    while (index < 4) {
        var sum = input[index] + input[index + 4] + carry;
        carry = 0;
        if (sum >= 65536) {
            sum = sum - 65536;
            carry = 1;
        }
        result[index] = sum;
        index = index + 1;
    }

    // Output uses the same four-limb representation, most significant first.
    index = 3;
    while (index >= 0) {
        print_positive(result[index]);
        if (index > 0) {
            out(1, ' ');
        }
        index = index - 1;
    }
    out(1, '\n');
}
