var prompt = "What is your name?\n";
var greeting = "Hello, ";
var name = arr(32);
var length = 0;
var done = 0;

fun print_string(value) {
    var index = 0;
    while (value[index] != 0) {
        out(1, value[index]);
        index = index + 1;
    }
}

handler 1 {
    var char = in(1);
    if (char == '\n') {
        name[length] = 0;
        done = 1;
    } else {
        if (length < 31) {
            name[length] = char;
            length = length + 1;
        }
    }
}

print_string(prompt);
while (!done) {
}
print_string(greeting);
print_string(name);
out(1, '!');
out(1, '\n');
