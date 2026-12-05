import json
import os
import subprocess
import sys
from pathlib import Path

from isa import read_code, read_data


def environment() -> dict[str, str]:
    value = os.environ.copy()
    value["PYTHONPATH"] = "src"
    return value


def test_full_cli_pipeline(tmp_path: Path) -> None:
    source = tmp_path / "source.alg"
    program = tmp_path / "program.bin"
    data = tmp_path / "data.bin"
    schedule = tmp_path / "input.json"
    source.write_text("out(1, 'A');\n", encoding="utf-8")
    schedule.write_text("[]\n", encoding="utf-8")

    translator = subprocess.run(
        [sys.executable, "src/translator.py", str(source), str(program), str(data)],
        check=False,
        capture_output=True,
        text=True,
        env=environment(),
    )
    assert translator.returncode == 0
    assert translator.stdout == ""
    assert translator.stderr == ""
    code, vectors = read_code(str(program))
    words = read_data(str(data))
    assert vectors == 1
    assert code
    assert words == []

    for path in (
        Path(f"{program}.hex"),
        Path(f"{program}.ast.txt"),
        Path(f"{program}.debug.json"),
        Path(f"{data}.hex"),
    ):
        assert path.exists()
    assert "start:" in Path(f"{program}.hex").read_text(encoding="utf-8")
    assert "out '1'" in Path(f"{program}.ast.txt").read_text(encoding="utf-8")
    assert json.loads(Path(f"{program}.debug.json").read_text(encoding="utf-8"))

    machine = subprocess.run(
        [sys.executable, "src/machine.py", str(program), str(data), str(schedule)],
        check=False,
        capture_output=True,
        text=True,
        env=environment(),
    )
    assert machine.returncode == 0
    assert machine.stdout == "A"
    assert "STAGE: FETCH" in machine.stderr
    assert "HALT TICKS:" in machine.stderr
