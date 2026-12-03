"""Проверки языка и запуска транслятора в отдельном процессе."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as et

from src.translator import ConfigError, translate


SCRIPT = Path(__file__).resolve().parents[1] / "src" / "translator.py"


def parsed(source):
    return et.fromstring(translate(source))


class LanguageTests(unittest.TestCase):
    def test_documented_examples(self):
        examples = SCRIPT.parents[1] / "examples"
        for name in ("library", "weather", "theater"):
            with self.subTest(example=name):
                source = (examples / f"{name}.cfg").read_text(encoding="utf-8")
                expected = et.parse(examples / f"{name}.xml").getroot()
                self.assertEqual(et.tostring(parsed(source)),
                                 et.tostring(expected))

    def test_octal_numbers(self):
        root = parsed("0o0 0O17 0o007")
        self.assertEqual([e.text for e in root], ["0", "15", "7"])
        self.assertEqual([e.tag for e in root], ["number"] * 3)

    def test_strings_and_comments(self):
        root = parsed('#| array(\n0o7) |# "#| <чай> & кофе |#" ""')
        self.assertEqual(root[0].text, "#| <чай> & кофе |#")
        self.assertEqual(root[1].tag, "string")
        self.assertIsNone(root[1].text)

    def test_arrays_and_constants(self):
        root = parsed('_A2 <- array(0o10, "x"); b <- !{_A2}; '
                      'array(!{b}, array(), array(!{_A2}))')
        self.assertEqual(root[0].attrib, {"name": "_A2"})
        self.assertEqual(root[1][0][0].text, "8")
        outer = root[2]
        self.assertEqual([item.tag for item in outer], ["array"] * 3)
        self.assertEqual(len(outer[1]), 0)
        self.assertEqual(outer[2][0][1].text, "x")

    def test_array_as_identifier(self):
        root = parsed('array <- "ok"; array2 <- !{array}; !{array2}')
        self.assertEqual(root[-1].text, "ok")

    def test_empty_document(self):
        self.assertEqual(len(parsed("#| только комментарий |#")), 0)

    def test_invalid_syntax(self):
        cases = ["0o8", "0o", "12", "-0o7", "array(,)", "array(0o1,)",
                 'array("x" 0o1)', 'array(array(0o1)', 'x <- 0o1',
                 "9x <- 0o1;", "a-b <- 0o1;", "!{x", "#| без конца",
                 '"без конца', 'x <- 0o1; ?', "имя <- 0o1;"]
        for source in cases:
            with self.subTest(source=source), self.assertRaises(ConfigError):
                translate(source)

    def test_unknown_and_duplicate_names(self):
        for source in ("!{x}", "x <- !{x};", "x <- !{y}; y <- 0o1;",
                       "x <- 0o1;\nx <- 0o2;"):
            with self.subTest(source=source), self.assertRaises(ConfigError):
                translate(source)

    def test_line_and_column(self):
        with self.assertRaisesRegex(ConfigError, "Строка 2, столбец 3"):
            translate('0o1\n  ?')

    def test_xml_control_character(self):
        with self.assertRaises(ConfigError):
            translate('"bad\x00"')


class CommandTests(unittest.TestCase):
    def invoke(self, data, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args],
                              input=data, capture_output=True)

    def test_utf8_and_output_path(self):
        with TemporaryDirectory() as folder:
            output = Path(folder) / "новый файл.xml"
            result = self.invoke('"чай"'.encode("utf-8-sig"), "-o", output)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, b"")
            self.assertEqual(et.parse(output).getroot()[0].text, "чай")

    def test_failed_input_preserves_output(self):
        with TemporaryDirectory() as folder:
            output = Path(folder) / "out.xml"
            output.write_bytes(b"previous")
            for data in (b"0o8", b"\xff"):
                result = self.invoke(data, "--output", output)
                self.assertNotEqual(result.returncode, 0)
                self.assertTrue(result.stderr)
                self.assertEqual(output.read_bytes(), b"previous")

    def test_required_key(self):
        self.assertEqual(self.invoke(b"").returncode, 2)

    def test_missing_parent(self):
        with TemporaryDirectory() as folder:
            output = Path(folder) / "missing" / "out.xml"
            self.assertNotEqual(self.invoke(b"0o1", "-o", output).returncode, 0)
