var text = "Hello, world!\n";

fun print_string(value) {
    var index = 0;
    while (value[index] != 0) {
        out(1, value[index]);
        index = index + 1;
    }
}

print_string(text);
