"""Лексический разбор исходного кода."""

from enum import StrEnum
from typing import NamedTuple


class TokenKind(StrEnum):
    INTEGER = "integer"
    IDENTIFIER = "identifier"
    STRING = "string"
    CHAR = "char"
    EOF = "eof"
    VAR = "var"
    FUN = "fun"
    HANDLER = "handler"
    IF = "if"
    ELSE = "else"
    WHILE = "while"
    RETURN = "return"
    ARR = "arr"
    IN = "in"
    OUT = "out"
    PLUS = "+"
    MINUS = "-"
    STAR = "*"
    SLASH = "/"
    PERCENT = "%"
    NOT = "!"
    ASSIGN = "="
    LT = "<"
    GT = ">"
    LPAREN = "("
    RPAREN = ")"
    LBRACE = "{"
    RBRACE = "}"
    LBRACKET = "["
    RBRACKET = "]"
    COMMA = ","
    SEMICOLON = ";"
    EQ = "=="
    NE = "!="
    LE = "<="
    GE = ">="
    AND = "&&"
    OR = "||"


class Token(NamedTuple):
    kind: TokenKind
    text: str
    line: int


class LexerError(ValueError):
    """Некорректный символ или литерал исходной программы."""


KEYWORDS = {"var", "fun", "handler", "if", "else", "while", "return", "arr", "in", "out"}

DOUBLE_OPERATORS = {"==", "!=", "<=", ">=", "&&", "||"}

SINGLE_OPERATORS = set("+-*/%!=<>(){}[],;")

ESCAPES = {"n": "\n", "t": "\t", "0": "\0", "\\": "\\", '"': '"', "'": "'"}


def is_letter(char: str) -> bool:
    """Проверяет, является ли символ латинской буквой."""
    return "a" <= char <= "z" or "A" <= char <= "Z"


def is_digit(char: str) -> bool:
    """Проверяет, является ли символ десятичной цифрой."""
    return "0" <= char <= "9"


def read_literal(source: str, start: int) -> tuple[str, int]:
    """Читает литерал и возвращает его значение и следующую позицию."""
    quote = source[start]
    position = start + 1
    value: list[str] = []

    while position < len(source):
        char = source[position]

        if char == quote:
            text = "".join(value)
            if quote == "'" and len(text) != 1:
                raise LexerError("character literal must contain one character")
            return text, position + 1

        if char in "\r\n":
            raise LexerError("newline inside literal")
        if not char.isascii():
            raise LexerError("non-ASCII character inside literal")

        if char == "\\":
            position += 1
            if position >= len(source):
                raise LexerError("unfinished escape sequence")
            char = source[position]
            if char not in ESCAPES:
                raise LexerError("unknown escape sequence")
            value.append(ESCAPES[char])
        else:
            value.append(char)

        position += 1

    raise LexerError("unterminated literal")


def tokenize(source: str) -> list[Token]:
    """Разбивает исходный код на токены."""
    tokens: list[Token] = []
    position = 0
    line = 1

    while position < len(source):
        char = source[position]

        if char in " \t\r\n":
            if char == "\n":
                line += 1
            position += 1
            continue

        if source.startswith("//", position):
            while position < len(source) and source[position] != "\n":
                position += 1
            continue

        if is_digit(char):
            start = position
            while position < len(source) and is_digit(source[position]):
                position += 1
            tokens.append(Token(TokenKind.INTEGER, source[start:position], line))
            continue

        if is_letter(char) or char == "_":
            start = position
            while position < len(source):
                char = source[position]
                if not (is_letter(char) or is_digit(char) or char == "_"):
                    break
                position += 1

            text = source[start:position]
            kind = TokenKind(text) if text in KEYWORDS else TokenKind.IDENTIFIER
            tokens.append(Token(kind, text, line))
            continue

        if char in "\"'":
            kind = TokenKind.STRING if char == '"' else TokenKind.CHAR
            text, position = read_literal(source, position)
            tokens.append(Token(kind, text, line))
            continue

        operator = source[position : position + 2]
        if operator in DOUBLE_OPERATORS:
            tokens.append(Token(TokenKind(operator), operator, line))
            position += 2
            continue

        if char in SINGLE_OPERATORS:
            tokens.append(Token(TokenKind(char), char, line))
            position += 1
            continue

        raise LexerError(f"unexpected character at line {line}: {char!r}")

    tokens.append(Token(TokenKind.EOF, "", line))
    return tokens
