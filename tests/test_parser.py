import pytest

from lexer import LexerError, TokenKind, tokenize
from parser import NodeKind, format_ast, parse


def test_precedence_and_associativity() -> None:
    tree = parse("var x = 0; x = 10 - 3 - 2 * 4;")
    value = tree.children[1].children[1]
    assert value.kind == NodeKind.BINARY
    assert value.value == "-"
    assert value.children[0].value == "-"
    assert value.children[1].value == "*"


def test_readable_ast() -> None:
    tree = parse("fun twice(n) { return n * 2; }")
    assert (
        format_ast(tree)
        == """program
 function 'twice'
  parameters
   parameter 'n'
  block
   return
    binary '*'
     name 'n'
     integer '2'"""
    )


def test_literal_processing() -> None:
    tokens = tokenize(r"""var text = "A\n\t\0\\\"\'"; var char = '\n';""")
    string_token = next(token for token in tokens if token.kind == TokenKind.STRING)
    char_token = next(token for token in tokens if token.kind == TokenKind.CHAR)
    assert string_token.text == "A\n\t\0\\\"'"
    assert char_token.text == "\n"

    tree = parse("var minimum = -2147483648;")
    initializer = tree.children[0].children[0]
    assert initializer.kind == NodeKind.UNARY
    assert initializer.value == "-"


@pytest.mark.parametrize("source", [r"var x = '\q';", 'var x = "Привет";', "var x = 'ab';"])
def test_invalid_literals(source: str) -> None:
    with pytest.raises(LexerError):
        parse(source)
