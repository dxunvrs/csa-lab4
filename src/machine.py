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


class PcSource(StrEnum):
    NEXT = "next"
    BRANCH = "branch"
    JUMP = "jump"
    RA = "ra"
    EPC = "epc"
    IRQ = "irq"


class Read2Source(StrEnum):
    RS2 = "rs2"
    RD = "rd"


class AluRightSource(StrEnum):
    REGISTER = "register"
    IMMEDIATE = "immediate"


class WriteRegisterSource(StrEnum):
    ALU = "alu"
    NEXT_PC = "next_pc"
    MEMORY = "memory"
    INPUT = "input"


class InputPort:
    def __init__(self) -> None:
        self.data = 0
        self.ready = False


def signed(value: int) -> int:
    """Интерпретирует 32-битное слово как знаковое число."""
    value &= WORD_MASK
    return value - (1 << WORD_BITS) if value & WORD_SIGN else value


def divide(left: int, right: int) -> int:
    """Делит с округлением частного к нулю."""
    if right == 0:
        raise ValueError("division by zero")
    value = abs(left) // abs(right)
    return -value if (left < 0) != (right < 0) else value


class DataPath:
    """Тракт данных и методы обработки управляющих сигналов."""

    def __init__(self, data: list[int], input_ports: set[int]) -> None:
        self.instruction_memory: list[int] = []
        self.registers = [0] * 16
        self.registers[Register.SP] = DATA_MEMORY_SIZE
        self.data_memory = bytearray(DATA_MEMORY_SIZE)
        for index, value in enumerate(data):
            start = index * WORD_BYTES
            self.data_memory[start : start + WORD_BYTES] = (value & WORD_MASK).to_bytes(WORD_BYTES, "little")

        self.static_end = len(data) * WORD_BYTES
        self.ports = {number: InputPort() for number in input_ports}
        self.output: list[str] = []
        self.events: list[str] = []

        self.pc = 0
        self.ir = 0
        self.epc = 0
        self.input_data = 0

        self.alu_out = 0
        self.branch_taken = False

    def load_instruction_memory(self, code: list[int]) -> None:
        """Загружает память команд."""
        self.instruction_memory = code

    def read_register(self, number: int) -> int:
        """"Читает регистр первого или второго порта RF."""
        return 0 if number == Register.ZERO else self.registers[number]

    def _write_register(self, number: int, value: int) -> None:
        """Записывает RF."""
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

    def select_read_registers(
        self,
        fields: dict[str, int],
        *,
        sel_read_ra: bool,
        sel_read2: Read2Source,
    ) -> tuple[int, int]:
        """MUX адресов двух портов чтения RF."""
        read_reg1 = Register.RA if sel_read_ra else fields["rs1"]
        read_reg2 = fields["rs2"] if sel_read2 == Read2Source.RS2 else fields["rd"]
        return self.read_register(read_reg1), self.read_register(read_reg2)

    def signal_instr_read(self) -> int:
        """Выдаёт слово памяти команд по PC."""
        if self.pc % WORD_BYTES:
            raise ValueError(f"unaligned instruction address: {self.pc}")
        if not 0 <= self.pc < len(self.instruction_memory) * WORD_BYTES:
            raise ValueError(f"instruction address out of bounds: {self.pc}")
        return self.instruction_memory[self.pc // WORD_BYTES]

    def signal_latch_ir(self) -> None:
        """Фиксирует выход памяти команд в IR."""
        self.ir = self.signal_instr_read()

    def signal_latch_pc(
        self,
        source: PcSource,
        *,
        fields: dict[str, int] | None = None,
        irq_number: int | None = None,
    ) -> None:
        """MUX перед PC и сигнал latch_pc."""
        if source == PcSource.NEXT:
            value = self.pc + WORD_BYTES
        elif source == PcSource.BRANCH:
            assert fields is not None
            value = self.pc + fields["imm"]
        elif source == PcSource.JUMP:
            assert fields is not None
            value = fields["address"]
        elif source == PcSource.RA:
            value = self.read_register(Register.RA)
        elif source == PcSource.EPC:
            value = self.epc
        else:
            assert irq_number is not None
            value = irq_number << 2
        self.pc = value & WORD_MASK

    def signal_latch_epc(self) -> None:
        """Сохраняет текущий PC в EPC."""
        self.epc = self.pc

    def signal_alu(
        self,
        opcode: Opcode,
        fields: dict[str, int],
        *,
        sel_read2: Read2Source,
        right_source: AluRightSource,
    ) -> None:
        """Выбирает входы АЛУ и формирует alu_out."""
        left, register_right = self.select_read_registers(
            fields,
            sel_read_ra=False,
            sel_read2=sel_read2,
        )
        right = register_right if right_source == AluRightSource.REGISTER else fields["imm"]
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
        self.alu_out = result & WORD_MASK

    def signal_branch(self, opcode: Opcode, fields: dict[str, int]) -> None:
        """Формирует branch_taken."""
        left, right = self.select_read_registers(
            fields,
            sel_read_ra=False,
            sel_read2=Read2Source.RD,
        )
        a, b = signed(left), signed(right)
        if opcode == Opcode.BEQ:
            self.branch_taken = left == right
        elif opcode == Opcode.BNE:
            self.branch_taken = left != right
        elif opcode == Opcode.BLT:
            self.branch_taken = a < b
        elif opcode == Opcode.BGE:
            self.branch_taken = a >= b
        else:
            raise ValueError(f"unsupported branch: {opcode.name}")

    def _check_address(self, address: int) -> None:
        if address % WORD_BYTES:
            raise ValueError(f"unaligned data address: {address}")
        if not 0 <= address <= DATA_MEMORY_SIZE - WORD_BYTES:
            raise ValueError(f"data address out of bounds: {address}")

    def signal_mem_read(self) -> int:
        """Читает слово по текущему alu_out."""
        self._check_address(self.alu_out)
        return int.from_bytes(self.data_memory[self.alu_out : self.alu_out + WORD_BYTES], "little")

    def signal_mem_write(self, fields: dict[str, int]) -> None:
        """Записывает read_data2 по адресу alu_out."""
        self._check_address(self.alu_out)
        _, value = self.select_read_registers(
            fields,
            sel_read_ra=False,
            sel_read2=Read2Source.RD,
        )
        self.data_memory[self.alu_out : self.alu_out + WORD_BYTES] = (value & WORD_MASK).to_bytes(
            WORD_BYTES,
            "little",
        )

    def signal_reg_write(
        self,
        source: WriteRegisterSource,
        fields: dict[str, int],
        *,
        sel_write_ra: bool,
    ) -> None:
        """MUX write_data/write_reg и reg_write."""
        write_reg = Register.RA if sel_write_ra else fields["rd"]
        if source == WriteRegisterSource.ALU:
            value = self.alu_out
        elif source == WriteRegisterSource.NEXT_PC:
            value = self.pc + WORD_BYTES
        elif source == WriteRegisterSource.MEMORY:
            value = self.signal_mem_read()
        else:
            value = self.input_data
        self._write_register(write_reg, value)

    def receive(self, port_number: int, char: str, tick: int) -> None:
        """Принимает внешнее событие или фиксирует overrun."""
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

    def signal_in_read(self, number: int) -> None:
        """Читает порт, сбрасывает ready и фиксирует input_data_reg."""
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

    def signal_out_write(self, number: int, fields: dict[str, int]) -> None:
        """Записывает read_data2[7:0] в выходной порт."""
        if number != 1:
            raise ValueError(f"unknown output port: {number}")
        _, value = self.select_read_registers(
            fields,
            sel_read_ra=False,
            sel_read2=Read2Source.RD,
        )
        byte = value & 0xFF
        if byte >= 128:
            raise ValueError(f"non-ASCII output byte: {byte}")
        self.output.append(chr(byte))
        event = f"OUT PORT: {number} VALUE: {byte}"
        self.events.append(event)
        logging.debug("%s", event)

    def active_irq(self) -> int | None:
        """Возвращает минимальный номер порта с ready=1."""
        return min((number for number, port in self.ports.items() if port.ready), default=None)

    def drain_events(self) -> list[str]:
        """Возвращает события I/O с последнего такта и очищает буфер."""
        events, self.events = self.events, []
        return events


class ControlUnit:
    """Hardwired-управление: один вызов step выполняет одну стадию."""

    def __init__(self, code: list[int], data_path: DataPath, debug: dict[str, dict[str, int | str]]) -> None:
        self.dp = data_path
        self.dp.load_instruction_memory(code)
        self.debug = debug
        self.ie = False
        self.stage = Stage.FETCH
        self.halted = False
        self.fields: dict[str, int] = {}
        self.opcode = Opcode.HALT
        self.current_irq: int | None = None
        self.instruction_pc = 0
        self.events: list[str] = []

    def signal_latch_ie(self, value: bool) -> None:
        """Моделирует sel_ie и latch_ie."""
        self.ie = value

    def signal_latch_fsm(self, stage: Stage) -> None:
        """Записывает next_state в fsm_state."""
        self.stage = stage

    def finish_instruction(self) -> None:
        """Выбирает FETCH либо INTERRUPT."""
        next_stage = Stage.INTERRUPT if self.ie and self.dp.active_irq() is not None else Stage.FETCH
        self.signal_latch_fsm(next_stage)

    def decode_instruction(self) -> None:
        """Декодирует IR; HALT, EI и DI завершаются в DECODE."""
        self.fields = decode(self.dp.ir)
        self.opcode = Opcode(self.fields["opcode"])
        if self.opcode == Opcode.HALT:
            self.halted = True
        elif self.opcode in {Opcode.EI, Opcode.DI}:
            self.signal_latch_ie(self.opcode == Opcode.EI)
            self.dp.signal_latch_pc(PcSource.NEXT)
            self.finish_instruction()
        else:
            self.signal_latch_fsm(Stage.EXECUTE)

    def execute(self) -> None:
        """Выдаёт сигналы стадии EXECUTE по opcode."""
        if self.opcode in R_OPCODES:
            self.dp.signal_alu(
                self.opcode,
                self.fields,
                sel_read2=Read2Source.RS2,
                right_source=AluRightSource.REGISTER,
            )
            self.signal_latch_fsm(Stage.WRITEBACK)
        elif self.opcode == Opcode.ADDI:
            self.dp.signal_alu(
                Opcode.ADD,
                self.fields,
                sel_read2=Read2Source.RD,
                right_source=AluRightSource.IMMEDIATE,
            )
            self.signal_latch_fsm(Stage.WRITEBACK)
        elif self.opcode in {Opcode.LW, Opcode.SW}:
            self.dp.signal_alu(
                Opcode.ADD,
                self.fields,
                sel_read2=Read2Source.RD,
                right_source=AluRightSource.IMMEDIATE,
            )
            self.signal_latch_fsm(Stage.MEMORY)
        elif self.opcode in {Opcode.BEQ, Opcode.BNE, Opcode.BLT, Opcode.BGE}:
            self.dp.signal_branch(self.opcode, self.fields)
            source = PcSource.BRANCH if self.dp.branch_taken else PcSource.NEXT
            self.dp.signal_latch_pc(source, fields=self.fields)
            self.finish_instruction()
        elif self.opcode == Opcode.JMP:
            self.dp.signal_latch_pc(PcSource.JUMP, fields=self.fields)
            self.finish_instruction()
        elif self.opcode == Opcode.CALL:
            self.signal_latch_fsm(Stage.WRITEBACK)
        elif self.opcode == Opcode.RET:
            self.dp.signal_latch_pc(PcSource.RA)
            self.finish_instruction()
        elif self.opcode == Opcode.IRET:
            self.events.append(f"IRQ EXIT: {self.current_irq} EPC: {self.dp.epc}")
            self.dp.signal_latch_pc(PcSource.EPC)
            self.signal_latch_ie(True)
            self.current_irq = None
            self.finish_instruction()
        elif self.opcode in {Opcode.IN, Opcode.OUT}:
            self.signal_latch_fsm(Stage.MEMORY)
        else:
            raise ValueError(f"unsupported opcode: {self.opcode.name}")

    def access_memory(self) -> None:
        """Выдаёт mem/port-сигналы стадии MEMORY."""
        if self.opcode == Opcode.LW:
            self.dp.signal_mem_read()
            self.signal_latch_fsm(Stage.WRITEBACK)
        elif self.opcode == Opcode.SW:
            self.dp.signal_mem_write(self.fields)
            self.dp.signal_latch_pc(PcSource.NEXT)
            self.finish_instruction()
        elif self.opcode == Opcode.IN:
            self.dp.signal_in_read(self.fields["imm"])
            self.signal_latch_fsm(Stage.WRITEBACK)
        elif self.opcode == Opcode.OUT:
            self.dp.signal_out_write(self.fields["imm"], self.fields)
            self.dp.signal_latch_pc(PcSource.NEXT)
            self.finish_instruction()

    def writeback(self) -> None:
        """Выдаёт reg_write и завершает инструкцию."""
        if self.opcode == Opcode.CALL:
            self.dp.signal_reg_write(WriteRegisterSource.NEXT_PC, self.fields, sel_write_ra=True)
            self.dp.signal_latch_pc(PcSource.JUMP, fields=self.fields)
        elif self.opcode == Opcode.LW:
            self.dp.signal_reg_write(WriteRegisterSource.MEMORY, self.fields, sel_write_ra=False)
            self.dp.signal_latch_pc(PcSource.NEXT)
        elif self.opcode == Opcode.IN:
            self.dp.signal_reg_write(WriteRegisterSource.INPUT, self.fields, sel_write_ra=False)
            self.dp.signal_latch_pc(PcSource.NEXT)
        else:
            self.dp.signal_reg_write(WriteRegisterSource.ALU, self.fields, sel_write_ra=False)
            self.dp.signal_latch_pc(PcSource.NEXT)
        self.finish_instruction()

    def interrupt(self) -> None:
        """Выполняет аппаратный такт входа в IRQ."""
        number = self.dp.active_irq()
        assert number is not None
        self.dp.signal_latch_epc()
        self.signal_latch_ie(False)
        self.dp.signal_latch_pc(PcSource.IRQ, irq_number=number)
        self.current_irq = number
        self.events.append(f"IRQ ENTER: {number} EPC: {self.dp.epc}")
        self.signal_latch_fsm(Stage.FETCH)

    def drain_events(self) -> list[str]:
        """Возвращает события CU с последнего такта и очищает буфер."""
        events, self.events = self.events, []
        return events

    def process_next_tick(self) -> Stage:
        """Выполняет ровно один такт текущего состояния."""
        stage = self.stage
        if stage == Stage.FETCH:
            self.instruction_pc = self.dp.pc
            self.dp.signal_latch_ir()
            self.signal_latch_fsm(Stage.DECODE)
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
        """Формирует строку потактового журнала."""
        registers = " ".join(f"r{i}={signed(self.dp.read_register(i))}" for i in range(1, 16))
        source = self.debug.get(str(self.instruction_pc), {"line": 0, "text": "<unknown>"})
        irq = "-" if self.current_irq is None else str(self.current_irq)
        instruction = to_mnemonic(self.dp.ir) if self.dp.ir else "<none>"
        return (
            f"TICK: {tick} STAGE: {stage} PC: {self.dp.pc} INSTR_PC: {self.instruction_pc} IR: {self.dp.ir:08X} "
            f"EPC: {self.dp.epc} IE: {int(self.ie)} IRQ: {irq} {registers} "
            f"ALU: {self.dp.alu_out:08X} BRANCH: {int(self.dp.branch_taken)} "
            f"INSTR: {instruction} SOURCE: {source['line']} {source['text']!r}"
        )


def input_ports(code: list[int], vector_count: int) -> set[int]:
    """Находит существующие входные порты по таблице векторов."""
    return {number for number in range(1, vector_count) if decode(code[number])["opcode"] == Opcode.JMP}


def read_schedule(path: str, ports: set[int]) -> list[tuple[int, int, str]]:
    """Читает и проверяет упорядоченное расписание ввода."""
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
    """Выполняет программу до HALT или ограничения тактов."""
    if limit < 1:
        raise ValueError("tick limit must be positive")
    data_path = DataPath(data, input_ports(code, vector_count))
    control_unit = ControlUnit(code, data_path, debug)
    event_index = 0
    log: list[str] = []

    for tick in range(1, limit + 1):
        while event_index < len(schedule) and schedule[event_index][0] == tick:
            _, port, char = schedule[event_index]
            data_path.receive(port, char, tick)
            event_index += 1
        log.extend(data_path.drain_events())

        stage = control_unit.process_next_tick()
        state = control_unit.state(tick, stage)
        log.append(state)
        log.extend(control_unit.drain_events())
        log.extend(data_path.drain_events())
        logging.debug("%s", state)

        if control_unit.halted:
            return "".join(data_path.output), tick, log

    raise ValueError(f"tick limit exceeded: {limit}")


def main() -> None:
    """CLI загрузки бинарных файлов и запуска модели."""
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
