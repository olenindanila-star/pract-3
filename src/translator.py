"""Транслятор учебного конфигурационного языка в XML (вариант 22)."""

import argparse
import re
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET

from lark import Lark, UnexpectedInput


PARSER = Lark.open(
    str(Path(__file__).with_name("grammar.lark")),
    parser="lalr",
    maybe_placeholders=False,
)
INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


class ConfigError(ValueError):
    """Ошибка в исходной конфигурации."""


def error_at(token, message):
    """Добавить координаты токена к сообщению."""
    position = f"Строка {token.line}, столбец {token.column}"
    return ConfigError(f"{position}. {message}")


def value_xml(node, constants):
    """Построить элемент XML и подставить значения известных констант."""
    first, *rest = node.children
    if node.data == "reference":
        if first not in constants:
            raise error_at(first, f"Неизвестная константа {first}.")
        return deepcopy(constants[first])

    element = ET.Element(str(node.data))
    if node.data == "array":
        element.extend(value_xml(item, constants) for item in rest)
    elif node.data == "number":
        element.text = str(int(first, 8))
    else:
        element.text = first[1:-1]
        if INVALID_XML.search(element.text):
            raise error_at(first, "Строка содержит недопустимый символ XML.")
    return element


def translate(source):
    """Преобразовать текст конфигурации в UTF-8 XML."""
    try:
        program = PARSER.parse(source)
    except UnexpectedInput as exc:
        detail = exc.get_context(source).rstrip()
        raise ConfigError(
            f"Строка {exc.line}, столбец {exc.column}. "
            f"Синтаксическая ошибка.\n{detail}"
        ) from exc

    constants = {}
    root = ET.Element("config")
    for node in program.children:
        if node.data == "declaration":
            name, value = node.children
            if name in constants:
                raise error_at(name, f"Повторное объявление {name}.")
            constants[name] = value_xml(value, constants)
            entry = ET.SubElement(root, "constant", name=str(name))
            entry.append(constants[name])
        else:
            root.append(value_xml(node, constants))
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def write_result(path, data):
    """Заменить целевой файл после полной записи результата."""
    with NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
    try:
        temporary.write_bytes(data)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    """Прочитать stdin, записать XML и вернуть код завершения."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-o", "--output", type=Path, required=True,
                        help="путь к выходному XML-файлу")
    args = parser.parse_args()
    try:
        source = sys.stdin.buffer.read().decode("utf-8-sig")
        write_result(args.output, translate(source))
    except (ValueError, OSError, RecursionError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
