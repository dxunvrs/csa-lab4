"""Общие функции генерации и проверки golden-файлов."""


def representative_log(log: list[str]) -> str:
    """Оставляет полный короткий журнал или его начало и окончание."""
    if len(log) <= 80:
        return "\n".join(log)
    markers = (" INPUT ", "INPUT_OVERRUN", "IN PORT", "OUT PORT", "IRQ ENTER", "IRQ EXIT")
    events = [line for line in log[30:-30] if any(marker in line for marker in markers)]
    return "\n".join([*log[:30], "... [LOG TRUNCATED] ...", *events, *log[-30:]])
