// Input: count followed by signed base/exponent pairs, separated by spaces.
var input = arr(16);
var input_count = 0;
var current = 0;
var sign = 1;
var has_digit = 0;
var invalid = 0;
var done = 0;
var power_error = 0;

handler 1 {
    var char = in(1);
    if (char == '-' && !has_digit) {
        sign = -1;
    } else {
        if (char >= '0' && char <= '9') {
            current = current * 10 + char - '0';
            has_digit = 1;
        } else {
            if (has_digit) {
                if (input_count < 16) {
                    input[input_count] = current * sign;
                    input_count = input_count + 1;
                } else {
                    invalid = 1;
                }
                current = 0;
                sign = 1;
                has_digit = 0;
            } else {
                if (sign == -1) {
                    invalid = 1;
                    sign = 1;
                }
                if (char != ' ' && char != '\n') {
                    invalid = 1;
                }
            }
            if (char == '\n') {
                done = 1;
            }
        }
    }
}

fun power(base, exponent) {
    var value = 1;
    power_error = 0;
    if (exponent < 0) {
        power_error = 1;
        return 0;
    }
    while (exponent > 0) {
        if (base > 0) {
            if (value > 2147483647 / base || value < -2147483648 / base) {
                power_error = 2;
                return 0;
            }
        } else {
            if (base < -1) {
                if (value > -2147483648 / base || value < 2147483647 / base) {
                    power_error = 2;
                    return 0;
                }
            } else {
                if (base == -1 && value == -2147483648) {
                    power_error = 2;
                    return 0;
                }
            }
        }
        value = value * base;
        exponent = exponent - 1;
    }
    return value;
}

fun print_positive(value) {
    if (value >= 10) {
        print_positive(value / 10);
    }
    out(1, value % 10 + '0');
}

fun print_number(value) {
    if (value < 0) {
        out(1, '-');
        if (value == -2147483648) {
            out(1, '2'); out(1, '1'); out(1, '4'); out(1, '7'); out(1, '4');
            out(1, '8'); out(1, '3'); out(1, '6'); out(1, '4'); out(1, '8');
            return;
        }
        value = -value;
    }
    print_positive(value);
}

fun print_invalid() {
    out(1, '-');
    out(1, '1');
    out(1, '\n');
}

fun print_overflow() {
    var index = 0;
    while (index < 8) {
        out(1, 'C');
        index = index + 1;
    }
    out(1, '\n');
}

while (!done) {
}

var pairs = 0;
var index = 0;
if (input_count > 0) {
    pairs = input[0];
} else {
    invalid = 1;
}
if (pairs <= 0 || input_count != pairs * 2 + 1) {
    invalid = 1;
}

if (invalid) {
    print_invalid();
} else {
    while (index < pairs && !power_error) {
        var value = power(input[index * 2 + 1], input[index * 2 + 2]);
        if (!power_error) {
            print_number(value);
            if (index + 1 < pairs) {
                out(1, ' ');
            }
        }
        index = index + 1;
    }
    if (power_error == 1) {
        print_invalid();
    } else {
        if (power_error == 2) {
            print_overflow();
        } else {
            out(1, '\n');
        }
    }
}
