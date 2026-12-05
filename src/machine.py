"""Потактовая модель процессора."""

import argparse
import json
import logging
from enum import IntEnum, StrEnum
from pathlib import Path

from isa import DATA_MEMORY_SIZE, R_OPCODES, Opcode, decode, read_code, read_data, to_mnemonic

WORD_BYTES = 4
WORD_BITS = 32
WORD_MASK = (1 << WORD_BITS) - 1
WORD_SIGN = 1 << (WORD_BITS - 1)


class Register(IntEnum):
    ZERO = 0
    SP = 13
    FP = 14
    RA = 15


class Stage(StrEnum):
    FETCH = "FETCH"
    DECODE = "DECODE"
    EXECUTE = "EXECUTE"
    MEMORY = "MEMORY"
    WRITEBACK = "WRITEBACK"
    INTERRUPT = "INTERRUPT"


class InputPort:
    def __init__(self) -> None:
        self.data = 0
        self.ready = False


def signed(value: int) -> int:
    value &= WORD_MASK
    return value - (1 << WORD_BITS) if value & WORD_SIGN else value


def divide(left: int, right: int) -> int:
    if right == 0:
        raise ValueError("division by zero")
    value = abs(left) // abs(right)
    return -value if (left < 0) != (right < 0) else value


class DataPath:
    """Регистровый файл, АЛУ, память данных и портовый ввод-вывод."""

    def __init__(self, data: list[int], input_ports: set[int]) -> None:
        self.registers = [0] * 16
        self.registers[Register.SP] = DATA_MEMORY_SIZE
        self.memory = bytearray(DATA_MEMORY_SIZE)
        for index, value in enumerate(data):
            start = index * WORD_BYTES
            self.memory[start : start + WORD_BYTES] = (value & WORD_MASK).to_bytes(WORD_BYTES, "little")
        self.static_end = len(data) * WORD_BYTES
        self.ports = {number: InputPort() for number in input_ports}
        self.input_data = 0
        self.output: list[str] = []
        self.events: list[str] = []
        self.pc = 0
        self.ir = 0
        self.epc = 0

    def read_register(self, number: int) -> int:
        return 0 if number == Register.ZERO else self.registers[number]

    def write_register(self, number: int, value: int) -> None:
        if number == Register.ZERO:
            return
        value &= WORD_MASK
        if number == Register.SP:
            if value % WORD_BYTES:
                raise ValueError("unaligned stack pointer")
            if value < self.static_end:
                raise ValueError("stack overflow")
            if value > DATA_MEMORY_SIZE:
                raise ValueError("stack pointer out of bounds")
        self.registers[number] = value

    def alu(self, opcode: Opcode, left: int, right: int) -> int:
        a, b = signed(left), signed(right)
        if opcode in {Opcode.ADD, Opcode.ADDI}:
            result = a + b
        elif opcode == Opcode.SUB:
            result = a - b
        elif opcode == Opcode.MUL:
            result = a * b
        elif opcode == Opcode.DIV:
            result = divide(a, b)
        elif opcode == Opcode.MOD:
            result = a - divide(a, b) * b
        elif opcode == Opcode.AND:
            result = left & right
        elif opcode == Opcode.OR:
            result = left | right
        elif opcode == Opcode.XOR:
            result = left ^ right
        elif opcode == Opcode.SLT:
            result = int(a < b)
        else:
            raise ValueError(f"unsupported ALU operation: {opcode.name}")
        return result & WORD_MASK

    def branch_taken(self, opcode: Opcode, left: int, right: int) -> bool:
        a, b = signed(left), signed(right)
        if opcode == Opcode.BEQ:
            return left == right
        if opcode == Opcode.BNE:
            return left != right
        if opcode == Opcode.BLT:
            return a < b
        if opcode == Opcode.BGE:
            return a >= b
        raise ValueError(f"unsupported branch: {opcode.name}")

    def check_address(self, address: int) -> None:
        if address % WORD_BYTES:
            raise ValueError(f"unaligned data address: {address}")
        if not 0 <= address <= DATA_MEMORY_SIZE - WORD_BYTES:
            raise ValueError(f"data address out of bounds: {address}")

    def read_memory(self, address: int) -> int:
        self.check_address(address)
        return int.from_bytes(self.memory[address : address + WORD_BYTES], "little")

    def write_memory(self, address: int, value: int) -> None:
        self.check_address(address)
        self.memory[address : address + WORD_BYTES] = (value & WORD_MASK).to_bytes(WORD_BYTES, "little")

    def receive(self, port_number: int, char: str, tick: int) -> None:
        if len(char) != 1 or not char.isascii():
            raise ValueError("input event must contain one ASCII character")
        port = self.ports[port_number]
        if port.ready:
            event = f"TICK: {tick} INPUT_OVERRUN PORT: {port_number} DROPPED: {ord(char)}"
            self.events.append(event)
            logging.debug("%s", event)
            return
        port.data = ord(char)
        port.ready = True
        event = f"TICK: {tick} INPUT PORT: {port_number} VALUE: {port.data}"
        self.events.append(event)
        logging.debug("%s", event)

    def read_port(self, number: int) -> None:
        if number not in self.ports:
            raise ValueError(f"unknown input port: {number}")
        port = self.ports[number]
        if not port.ready:
            raise ValueError(f"reading empty input port: {number}")
        self.input_data = port.data
        port.ready = False
        event = f"IN PORT: {number} VALUE: {self.input_data}"
        self.events.append(event)
        logging.debug("%s", event)

    def write_port(self, number: int, value: int) -> None:
        if number != 1:
            raise ValueError(f"unknown output port: {number}")
        byte = value & 0xFF
        if byte >= 128:
            raise ValueError(f"non-ASCII output byte: {byte}")
        self.output.append(chr(byte))
        event = f"OUT PORT: {number} VALUE: {byte}"
        self.events.append(event)
        logging.debug("%s", event)

    def active_irq(self) -> int | None:
        return min((number for number, port in self.ports.items() if port.ready), default=None)

    def drain_events(self) -> list[str]:
        """Возвращает события I/O с последнего такта и очищает буфер журнала."""
        events, self.events = self.events, []
        return events


class ControlUnit:
    """Hardwired-управление: один вызов step выполняет одну стадию."""

    def __init__(self, code: list[int], data_path: DataPath, debug: dict[str, dict[str, int | str]]) -> None:
        self.code = code
        self.dp = data_path
        self.debug = debug
        self.ie = False
        self.stage = Stage.FETCH
        self.halted = False
        self.fields: dict[str, int] = {}
        self.opcode = Opcode.HALT
        self.alu_out = 0
        self.branch_result = False
        self.current_irq: int | None = None
        self.instruction_pc = 0
        self.events: list[str] = []

    def finish(self) -> None:
        self.stage = Stage.INTERRUPT if self.ie and self.dp.active_irq() is not None else Stage.FETCH

    def increment_pc(self) -> None:
        self.dp.pc = (self.dp.pc + WORD_BYTES) & WORD_MASK

    def operands(self) -> tuple[int, int]:
        first = Register.RA if self.opcode == Opcode.RET else self.fields["rs1"]
        second = self.fields["rs2"] if self.opcode in R_OPCODES else self.fields["rd"]
        return self.dp.read_register(first), self.dp.read_register(second)

    def fetch(self) -> None:
        if self.dp.pc % WORD_BYTES:
            raise ValueError(f"unaligned instruction address: {self.dp.pc}")
        if not 0 <= self.dp.pc < len(self.code) * WORD_BYTES:
            raise ValueError(f"instruction address out of bounds: {self.dp.pc}")
        self.instruction_pc = self.dp.pc
        self.dp.ir = self.code[self.dp.pc // WORD_BYTES]
        self.stage = Stage.DECODE

    def decode_instruction(self) -> None:
        self.fields = decode(self.dp.ir)
        self.opcode = Opcode(self.fields["opcode"])
        if self.opcode == Opcode.HALT:
            self.halted = True
        elif self.opcode in {Opcode.EI, Opcode.DI}:
            self.ie = self.opcode == Opcode.EI
            self.increment_pc()
            self.finish()
        else:
            self.stage = Stage.EXECUTE

    def execute(self) -> None:
        left, right = self.operands()
        if self.opcode in R_OPCODES:
            self.alu_out = self.dp.alu(self.opcode, left, right)
            self.stage = Stage.WRITEBACK
        elif self.opcode == Opcode.ADDI:
            self.alu_out = self.dp.alu(Opcode.ADD, left, self.fields["imm"])
            self.stage = Stage.WRITEBACK
        elif self.opcode in {Opcode.LW, Opcode.SW}:
            self.alu_out = self.dp.alu(Opcode.ADD, left, self.fields["imm"])
            self.stage = Stage.MEMORY
        elif self.opcode in {Opcode.BEQ, Opcode.BNE, Opcode.BLT, Opcode.BGE}:
            self.branch_result = self.dp.branch_taken(self.opcode, left, right)
            self.dp.pc = (
                (self.dp.pc + self.fields["imm"]) & WORD_MASK
                if self.branch_result
                else (self.dp.pc + WORD_BYTES) & WORD_MASK
            )
            self.finish()
        elif self.opcode == Opcode.JMP:
            self.dp.pc = self.fields["address"]
            self.finish()
        elif self.opcode == Opcode.CALL:
            self.stage = Stage.WRITEBACK
        elif self.opcode == Opcode.RET:
            self.dp.pc = left
            self.finish()
        elif self.opcode == Opcode.IRET:
            self.events.append(f"IRQ EXIT: {self.current_irq} EPC: {self.dp.epc}")
            self.dp.pc = self.dp.epc
            self.ie = True
            self.current_irq = None
            self.finish()
        elif self.opcode in {Opcode.IN, Opcode.OUT}:
            self.stage = Stage.MEMORY
        else:
            raise ValueError(f"unsupported opcode: {self.opcode.name}")

    def access_memory(self) -> None:
        if self.opcode == Opcode.LW:
            self.stage = Stage.WRITEBACK
        elif self.opcode == Opcode.SW:
            _, value = self.operands()
            self.dp.write_memory(self.alu_out, value)
            self.increment_pc()
            self.finish()
        elif self.opcode == Opcode.IN:
            self.dp.read_port(self.fields["imm"])
            self.stage = Stage.WRITEBACK
        elif self.opcode == Opcode.OUT:
            _, value = self.operands()
            self.dp.write_port(self.fields["imm"], value)
            self.increment_pc()
            self.finish()

    def writeback(self) -> None:
        if self.opcode == Opcode.CALL:
            self.dp.write_register(Register.RA, self.dp.pc + WORD_BYTES)
            self.dp.pc = self.fields["address"]
        elif self.opcode == Opcode.LW:
            self.dp.write_register(self.fields["rd"], self.dp.read_memory(self.alu_out))
            self.increment_pc()
        elif self.opcode == Opcode.IN:
            self.dp.write_register(self.fields["rd"], self.dp.input_data)
            self.increment_pc()
        else:
            self.dp.write_register(self.fields["rd"], self.alu_out)
            self.increment_pc()
        self.finish()

    def interrupt(self) -> None:
        number = self.dp.active_irq()
        assert number is not None
        self.dp.epc = self.dp.pc
        self.ie = False
        self.dp.pc = number << 2
        self.current_irq = number
        self.events.append(f"IRQ ENTER: {number} EPC: {self.dp.epc}")
        self.stage = Stage.FETCH

    def drain_events(self) -> list[str]:
        """Возвращает события CU с последнего такта и очищает буфер журнала."""
        events, self.events = self.events, []
        return events

    def step(self) -> Stage:
        stage = self.stage
        if stage == Stage.FETCH:
            self.fetch()
        elif stage == Stage.DECODE:
            self.decode_instruction()
        elif stage == Stage.EXECUTE:
            self.execute()
        elif stage == Stage.MEMORY:
            self.access_memory()
        elif stage == Stage.WRITEBACK:
            self.writeback()
        else:
            self.interrupt()
        return stage

    def state(self, tick: int, stage: Stage) -> str:
        registers = " ".join(f"r{i}={signed(self.dp.read_register(i))}" for i in range(1, 16))
        source = self.debug.get(str(self.instruction_pc), {"line": 0, "text": "<unknown>"})
        irq = "-" if self.current_irq is None else str(self.current_irq)
        instruction = to_mnemonic(self.dp.ir) if self.dp.ir else "<none>"
        return (
            f"TICK: {tick} STAGE: {stage} PC: {self.dp.pc} INSTR_PC: {self.instruction_pc} IR: {self.dp.ir:08X} "
            f"EPC: {self.dp.epc} IE: {int(self.ie)} IRQ: {irq} {registers} "
            f"ALU: {self.alu_out:08X} BRANCH: {int(self.branch_result)} "
            f"INSTR: {instruction} SOURCE: {source['line']} {source['text']!r}"
        )


def input_ports(code: list[int], vector_count: int) -> set[int]:
    return {number for number in range(1, vector_count) if decode(code[number])["opcode"] == Opcode.JMP}


def read_schedule(path: str, ports: set[int]) -> list[tuple[int, int, str]]:
    with open(path, encoding="utf-8") as file:
        entries = json.load(file)
    if not isinstance(entries, list):
        raise ValueError("input schedule must be a list")
    schedule: list[tuple[int, int, str]] = []
    previous_tick = 0
    for entry in entries:
        if not isinstance(entry, list) or len(entry) != 3:
            raise ValueError("input event must contain tick, port and character")
        tick, port, char = entry
        if type(tick) is not int or tick < 1:
            raise ValueError("input tick must be a positive integer")
        if type(port) is not int or port not in ports:
            raise ValueError(f"input event has no handler: {port}")
        if not isinstance(char, str) or len(char) != 1 or not char.isascii():
            raise ValueError("input value must be one ASCII character")
        if tick < previous_tick:
            raise ValueError("input schedule must be ordered by tick")
        schedule.append((tick, port, char))
        previous_tick = tick
    return schedule


def simulation(
    code: list[int],
    data: list[int],
    vector_count: int,
    schedule: list[tuple[int, int, str]],
    debug: dict[str, dict[str, int | str]],
    limit: int,
) -> tuple[str, int, list[str]]:
    if limit < 1:
        raise ValueError("tick limit must be positive")
    dp = DataPath(data, input_ports(code, vector_count))
    cu = ControlUnit(code, dp, debug)
    event_index = 0
    log: list[str] = []
    for tick in range(1, limit + 1):
        while event_index < len(schedule) and schedule[event_index][0] == tick:
            _, port, char = schedule[event_index]
            dp.receive(port, char, tick)
            event_index += 1
        log.extend(dp.drain_events())
        stage = cu.step()
        state = cu.state(tick, stage)
        log.append(state)
        log.extend(cu.drain_events())
        log.extend(dp.drain_events())
        logging.debug("%s", state)
        if cu.halted:
            return "".join(dp.output), tick, log
    raise ValueError(f"tick limit exceeded: {limit}")


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("program")
    cli.add_argument("data")
    cli.add_argument("input")
    cli.add_argument("--limit", type=int, default=100_000)
    args = cli.parse_args()
    logging.basicConfig(level=logging.DEBUG, format="%(message)s")
    code, vector_count = read_code(args.program)
    data = read_data(args.data)
    ports = input_ports(code, vector_count)
    schedule = read_schedule(args.input, ports)
    debug_path = Path(f"{args.program}.debug.json")
    debug = json.loads(debug_path.read_text(encoding="utf-8")) if debug_path.exists() else {}
    output, ticks, _ = simulation(code, data, vector_count, schedule, debug, args.limit)
    print(output, end="")
    logging.info("HALT TICKS: %d", ticks)


if __name__ == "__main__":
    main()
