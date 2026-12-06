import logging
from pathlib import Path

import pytest

from isa import Opcode, encode_i, encode_j, encode_r, read_code, read_data
from machine import DataPath, read_schedule, simulation
from translator import Translator


def test_division_and_modulo_by_zero() -> None:
    for opcode in (Opcode.DIV, Opcode.MOD):
        code = [
            encode_i(Opcode.ADDI, 1, 0, 1),
            encode_r(opcode, 1, 1, 0),
            encode_j(Opcode.HALT),
        ]
        with pytest.raises(ValueError, match="division by zero"):
            simulation(code, [], 1, [], {}, 100)


@pytest.mark.parametrize("address", [2, 4096])
def test_invalid_memory_address(address: int) -> None:
    data_path = DataPath([], set())
    data_path.alu_out = address
    with pytest.raises(ValueError):
        data_path.signal_mem_read()


def test_empty_and_unknown_input_port() -> None:
    data_path = DataPath([], {1})
    with pytest.raises(ValueError, match="empty input port"):
        data_path.signal_in_read(1)
    with pytest.raises(ValueError, match="unknown input port"):
        data_path.signal_in_read(2)


def test_non_ascii_output() -> None:
    data_path = DataPath([], set())
    data_path.registers[1] = 255
    fields = {"rd": 1, "rs1": 0, "rs2": 0}
    with pytest.raises(ValueError, match="non-ASCII"):
        data_path.signal_out_write(1, fields)


def test_tick_limit() -> None:
    code, data, vectors, debug = Translator("while (1) {}").translate()
    with pytest.raises(ValueError, match="tick limit"):
        simulation(code, data, vectors, [], {str(key): value for key, value in debug.items()}, 20)


def test_schedule_validation(tmp_path: Path) -> None:
    path = tmp_path / "input.json"
    path.write_text('[[10, 1, "A"], [5, 1, "B"]]', encoding="utf-8")
    with pytest.raises(ValueError, match="ordered"):
        read_schedule(str(path), {1})


def test_truncated_binary_files(tmp_path: Path) -> None:
    program = tmp_path / "program.bin"
    program.write_bytes(b"\x01\x00")
    with pytest.raises(ValueError, match="divisible by 4"):
        read_code(str(program))

    data = tmp_path / "data.bin"
    data.write_bytes(b"\x00" * 4097)
    with pytest.raises(ValueError, match="exceeds"):
        read_data(str(data))


def test_input_overrun_keeps_old_byte(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    data_path = DataPath([], {1})
    data_path.receive(1, "A", 1)
    data_path.receive(1, "B", 2)
    data_path.signal_in_read(1)
    assert data_path.input_data == ord("A")
    assert "INPUT_OVERRUN" in caplog.text
