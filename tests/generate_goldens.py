"""Генерация читаемых golden-файлов обязательных программ."""

import base64
import json
from pathlib import Path

from isa import to_bytes, to_mnemonic
from machine import simulation
from parser import format_ast, parse
from tests.golden_utils import representative_log
from translator import Translator

CASES = {
    "hello": ("", 0),
    "cat": ("AB\0", 400),
    "hello_user_name": ("Alice\n", 400),
    "sort": ("30 1 12\n", 1_000),
    "double_precision": ("65535 65535 1 0 2 0 2 0\n", 1_000),
    "power_many": ("2 2 10 3 5\n", 1_000),
    "glob_match": ("a*c\nabc\n", 700),
}


def quote_block(value: str, indent: int = 2) -> str:
    prefix = " " * indent
    return "|-\n" + "\n".join(prefix + line if line else "" for line in value.splitlines())


def main() -> None:
    folder = Path("golden")
    folder.mkdir(exist_ok=True)
    for name, (input_text, spacing) in CASES.items():
        source = Path("examples", f"{name}.alg").read_text(encoding="utf-8")
        schedule = [(200 + index * spacing, 1, char) for index, char in enumerate(input_text)]
        translator = Translator(source)
        code, data, vectors, debug = translator.translate()
        output, ticks, log = simulation(
            code,
            data,
            vectors,
            schedule,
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
        program_file = to_bytes([vectors, *code])
        data_file = to_bytes([value & 0xFFFFFFFF for value in data])
        document = "\n".join(
            [
                f"name: {name}",
                f"source: {quote_block(source, 2)}",
                f"ast: {quote_block(format_ast(parse(source)), 2)}",
                f"input: {json.dumps(schedule, ensure_ascii=False)}",
                f"vector_count: {vectors}",
                f"data_words: {json.dumps(data)}",
                f"instruction_memory_base64: {base64.b64encode(to_bytes(code)).decode()}",
                f"program_file_base64: {base64.b64encode(program_file).decode()}",
                f"data_file_base64: {base64.b64encode(data_file).decode()}",
                f"debug_map: {json.dumps(debug, ensure_ascii=False)}",
                f"listing: {quote_block(listing, 2)}",
                f"output: {json.dumps(output, ensure_ascii=False)}",
                f"ticks: {ticks}",
                f"log: {quote_block(representative_log(log), 2)}",
                "",
            ]
        )
        Path(folder, f"{name}.yaml").write_text(document, encoding="utf-8")


if __name__ == "__main__":
    main()
