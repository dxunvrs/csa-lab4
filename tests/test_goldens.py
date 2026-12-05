import base64
from pathlib import Path

import pytest
import yaml

from isa import to_bytes, to_mnemonic
from machine import simulation
from parser import format_ast, parse
from tests.golden_utils import representative_log
from translator import Translator


@pytest.mark.parametrize("path", sorted(Path("golden").glob("*.yaml")), ids=lambda path: path.stem)
def test_golden(path: Path) -> None:
    expected = yaml.safe_load(path.read_text(encoding="utf-8"))
    source = expected["source"]
    translator = Translator(source)
    code, data, vectors, debug = translator.translate()
    output, ticks, log = simulation(
        code,
        data,
        vectors,
        [tuple(event) for event in expected["input"]],
        {str(key): value for key, value in debug.items()},
        500_000,
    )
    listing_lines: list[str] = []
    for index, word in enumerate(code):
        address = index * 4
        if address in translator.labels:
            listing_lines.append(f"{translator.labels[address]}:")
        listing_lines.append(f"{address} - {word:08X} - {to_mnemonic(word, translator.labels)}")
    listing = "\n".join(listing_lines)

    assert format_ast(parse(source)) == expected["ast"]
    assert vectors == expected["vector_count"]
    assert data == expected["data_words"]
    assert base64.b64encode(to_bytes(code)).decode() == expected["instruction_memory_base64"]
    assert base64.b64encode(to_bytes([vectors, *code])).decode() == expected["program_file_base64"]
    assert base64.b64encode(to_bytes([value & 0xFFFFFFFF for value in data])).decode() == expected["data_file_base64"]
    assert {int(key): value for key, value in expected["debug_map"].items()} == debug
    assert listing == expected["listing"]
    assert output == expected["output"]
    assert ticks == expected["ticks"]
    assert representative_log(log) == expected["log"]
