from pathlib import Path

import pytest

from isa import (
    Opcode,
    decode,
    encode_i,
    encode_j,
    encode_r,
    from_bytes,
    read_code,
    to_bytes,
    write_code,
    write_data_listing,
    write_listing,
)


def test_instruction_formats() -> None:
    word = encode_r(Opcode.ADD, 1, 2, 3)
    fields = decode(word)
    assert fields["opcode"] == Opcode.ADD
    assert fields["rd"] == 1
    assert fields["rs1"] == 2
    assert fields["rs2"] == 3

    for immediate in (-131072, -1, 0, 1, 131071):
        assert decode(encode_i(Opcode.ADDI, 1, 0, immediate))["imm"] == immediate

    assert decode(encode_j(Opcode.JMP, 100))["address"] == 100


def test_invalid_fields() -> None:
    with pytest.raises(AssertionError):
        encode_i(Opcode.ADDI, 1, 0, 131072)
    with pytest.raises(AssertionError):
        encode_i(Opcode.BEQ, 1, 0, 2)
    with pytest.raises(AssertionError):
        encode_j(Opcode.JMP, 2)


def test_little_endian_and_code_file(tmp_path: Path) -> None:
    words = [0x12345678, 0xFFFFFFFF]
    assert to_bytes(words) == b"\x78\x56\x34\x12\xff\xff\xff\xff"
    assert from_bytes(to_bytes(words)) == words

    path = tmp_path / "program.bin"
    write_code(str(path), words, 1)
    assert read_code(str(path)) == (words, 1)


def test_listing_contains_label_hints(tmp_path: Path) -> None:
    path = tmp_path / "program.hex"
    code = [encode_j(Opcode.JMP, 4), encode_j(Opcode.HALT)]
    write_listing(str(path), code, {0: "vector_start", 4: "start"})
    assert path.read_text(encoding="utf-8") == (
        "vector_start:\n0 - 80000004 - JMP start\nstart:\n4 - 90000000 - HALT\n"
    )


def test_data_listing(tmp_path: Path) -> None:
    path = tmp_path / "data.hex"
    write_data_listing(str(path), [ord("A"), 0, 0x80000000])
    assert path.read_text(encoding="utf-8") == ("0000 - 00000041 - 'A'\n0004 - 00000000 - '\\0'\n0008 - 80000000\n")
