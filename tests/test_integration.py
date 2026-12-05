from pathlib import Path

import pytest

from isa import to_mnemonic
from machine import simulation
from translator import Translator


def run(source: str, schedule: list[tuple[int, int, str]] | None = None) -> tuple[str, int, list[str]]:
    code, data, vectors, debug = Translator(source).translate()
    return simulation(code, data, vectors, schedule or [], {str(key): value for key, value in debug.items()}, 100_000)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("out(1, 'A');", "A"),
        ("fun f(a,b,c,d,e){return a+b+c+d+e;} out(1,f(10,10,10,10,25));", "A"),
        ("fun f(n){if(n<=1){return 1;}return n*f(n-1);} out(1,f(4)+41);", "A"),
        ("var a=arr(3);var i=0;while(i<3){a[i]=65+i;out(1,a[i]);i=i+1;}", "ABC"),
    ],
)
def test_programs(source: str, expected: str) -> None:
    output, _, _ = run(source)
    assert output == expected


def test_interrupt() -> None:
    source = "var done=0;handler 1{out(1,in(1));done=1;}while(!done){}"
    output, _, log = run(source, [(100, 1, "Z")])
    assert output == "Z"
    assert any("IRQ: 1" in line for line in log)


@pytest.mark.parametrize(
    ("name", "text", "spacing", "expected"),
    [
        ("hello", "", 0, "Hello, world!\n"),
        ("cat", "AB\0", 400, "AB"),
        ("hello_user_name", "Alice\n", 400, "What is your name?\nHello, Alice!\n"),
        ("sort", "30 1 12\n", 1_000, "1 12 30\n"),
        ("double_precision", "65535 65535 1 0 2 0 2 0\n", 1_000, "0 4 0 1\n"),
        ("power_many", "2 2 10 3 5\n", 1_000, "1024 243\n"),
        ("glob_match", "a*c\nabc\n", 700, "1\n"),
    ],
)
def test_required_examples(name: str, text: str, spacing: int, expected: str) -> None:
    source = Path("examples", f"{name}.alg").read_text(encoding="utf-8")
    schedule = [(200 + index * spacing, 1, char) for index, char in enumerate(text)]
    output, _, _ = run(source, schedule)
    assert output == expected


def test_nested_calls_and_recursion_preserve_abi() -> None:
    source = """
fun increment(value) { return value + 1; }
fun twice_incremented(value) { return increment(value) + increment(value); }
fun factorial(value) {
    if (value <= 1) { return 1; }
    return value * factorial(value - 1);
}
out(1, twice_incremented(31));
out(1, factorial(4) + 41);
"""
    output, _, _ = run(source)
    assert output == "@A"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2 2 10 3 5\n", "1024 243\n"),
        ("1 7 -1\n", "-1\n"),
        ("1 50000 2\n", "CCCCCCCC\n"),
        ("3 5 0 0 5 10 2\n", "1 0 100\n"),
        ("0\n", "-1\n"),
        ("2 2 3\n", "-1\n"),
    ],
)
def test_power_many_domain_and_overflow(text: str, expected: str) -> None:
    source = Path("examples/power_many.alg").read_text(encoding="utf-8")
    schedule = [(200 + index * 1_000, 1, char) for index, char in enumerate(text)]
    output, _, _ = run(source, schedule)
    assert output == expected


def test_glob_match_reference_cases() -> None:
    source = Path("examples/glob_match.alg").read_text(encoding="utf-8")
    for text, expected in (
        ("a*c\nabc\n", "1\n"),
        ("a?c\nabc\n", "1\n"),
        ("a?c\nabbc\n", "0\n"),
        ("*.txt\nfile.txt\n", "1\n"),
    ):
        schedule = [(200 + index * 700, 1, char) for index, char in enumerate(text)]
        output, _, _ = run(source, schedule)
        assert output == expected


def test_static_literal_layout_and_large_number_pool() -> None:
    source = """
var first = "A";
var second = "A";
var minimum = -2147483648;
out(1, first[0]);
out(1, second[0]);
"""
    translator = Translator(source)
    code, data, _, _ = translator.translate()
    assert data[:4] == [ord("A"), 0, 0, ord("A")]
    assert data[2] != data[5]
    assert 0x80000000 in [value & 0xFFFFFFFF for value in data]
    assert any("LW" in line for line in (to_mnemonic(word) for word in code))
