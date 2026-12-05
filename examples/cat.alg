var done = 0;

handler 1 {
    var char = in(1);
    if (char == 0) {
        done = 1;
    } else {
        out(1, char);
    }
}

while (!done) {
}
