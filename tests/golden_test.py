"""Golden-тесты транслятора и модели процессора."""

import base64
from typing import Any

import pytest

from isa import to_bytes, to_mnemonic
from machine import simulation
from parser import format_ast, parse
from translator import Translator


def truncate_log(log: list[str]) -> str:
    """Оставляет начало, события ввода-вывода и конец длинного журнала."""
    if len(log) <= 80:
        return "\n".join(log)

    markers = (" INPUT ", "INPUT_OVERRUN", "IN PORT", "OUT PORT", "IRQ ENTER", "IRQ EXIT")
    events = [line for line in log[30:-30] if any(marker in line for marker in markers)]
    return "\n".join([*log[:30], "... [LOG TRUNCATED] ...", *events, *log[-30:]])


@pytest.mark.golden_test("../golden/*.yaml")
def test_translator_and_machine(golden: Any) -> None:
    """Транслирует программу, запускает модель и сравнивает артефакты."""
    source = golden["source"]
    translator = Translator(source)
    code, data, vector_count, debug = translator.translate()
    schedule = [(int(tick), int(port), str(char)) for tick, port, char in golden["input"]]
    output, ticks, log = simulation(
        code,
        data,
        vector_count,
        schedule,
        {str(address): value for address, value in debug.items()},
        500_000,
    )

    listing: list[str] = []
    for index, word in enumerate(code):
        address = index * 4
        if address in translator.labels:
            listing.append(f"{translator.labels[address]}:")
        listing.append(f"{address} - {word:08X} - {to_mnemonic(word, translator.labels)}")

    assert format_ast(parse(source)) == golden.out["ast"]
    assert vector_count == golden.out["vector_count"]
    assert data == golden.out["data_words"]
    assert base64.b64encode(to_bytes(code)).decode() == golden.out["instruction_memory_base64"]
    assert base64.b64encode(to_bytes([vector_count, *code])).decode() == golden.out["program_file_base64"]
    assert base64.b64encode(to_bytes([value & 0xFFFFFFFF for value in data])).decode() == golden.out["data_file_base64"]
    assert debug == {int(address): value for address, value in golden.out["debug_map"].items()}
    assert "\n".join(listing) == golden.out["listing"]
    assert output == golden.out["output"]
    assert ticks == golden.out["ticks"]
    assert truncate_log(log) == golden.out["log"]
