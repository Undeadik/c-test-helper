import re
import subprocess
from itertools import zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile

from archive_import import MAX_TEST_TEXT
from scalar_check import ENCODING, OUTPUT_LIMIT, ROOT, include_options, run_process, text_bytes, write_sources


MAX_PROGRAM_TESTS = 10
MAX_PROGRAM_JSON = 1024 * 1024
COMPARISON_MODES = ("strict", "lines", "tokens")


def normalize(data):
    return data.replace(b"\r\n", b"\n")


def strict_span(text, index):
    for match in re.finditer(r"\r\n", text):
        if match.start() >= index:
            break
        index += 1
    size = 2 if text.startswith("\r\n", index) else int(index < len(text))
    return [index, index + size]


def comparison_parts(text, mode):
    if mode == "tokens":
        for match in re.finditer(r"\S+", text):
            yield match.group(), list(match.span())
        return
    if text.endswith("\r\n"):
        text = text[:-2]
    elif text.endswith("\n"):
        text = text[:-1]
    start = 0
    for boundary in re.finditer(r"\r?\n|\Z", text):
        end = boundary.start()
        yield text[start:end].rstrip(" \t"), [start, end]
        start = boundary.end()


def first_difference(expected, actual, mode):
    if mode == "strict":
        left = expected.replace("\r\n", "\n")
        right = actual.replace("\r\n", "\n")
        for index, (a, b) in enumerate(zip_longest(left, right)):
            if a != b:
                return {"expected": strict_span(expected, index), "actual": strict_span(actual, index)}
        return None

    end_expected = (None, [len(expected), len(expected)])
    end_actual = (None, [len(actual), len(actual)])
    for left, right in zip_longest(comparison_parts(expected, mode), comparison_parts(actual, mode)):
        value_expected, span_expected = left if left is not None else end_expected
        value_actual, span_actual = right if right is not None else end_actual
        if value_expected != value_actual:
            return {"expected": span_expected, "actual": span_actual}
    return None


def test_data(test, field, texts):
    file_key = field + "_file"
    name_key = field + "_name"
    if (field in test) == (file_key in test) or (file_key in test and name_key in test):
        raise ValueError(f"Укажите один источник для {field}.")
    if file_key in test:
        path = test[file_key]
        if not isinstance(path, str) or path not in texts:
            raise ValueError(f"Для {field} выберите существующий TXT по точному относительному пути в проекте.")
        data = texts[path]
        if data is None or len(data) > MAX_TEST_TEXT:
            raise ValueError(f"TXT для {field} превышает {MAX_TEST_TEXT} байт.")
        try:
            value = data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ValueError(f"TXT для {field} должен быть в UTF-8.") from error
        return value, {"kind": "project", "path": path}
    value = text_bytes(test[field], MAX_TEST_TEXT).decode("utf-8")
    if name_key in test:
        name = test[name_key]
        text_bytes(name, 1024)
        if not name.strip() or any(char in name for char in "/\\") or not name.lower().endswith(".txt"):
            raise ValueError(f"Для {field} укажите имя отдельного TXT-файла.")
        return value, {"kind": "upload", "path": name}
    return value, {"kind": "inline"}


def prepare_tests(tests, texts):
    if not isinstance(tests, list) or not 1 <= len(tests) <= MAX_PROGRAM_TESTS:
        raise ValueError(f"Добавьте от 1 до {MAX_PROGRAM_TESTS} проверок программы.")
    fields = {"name", "stdin", "stdin_file", "stdin_name",
              "expected_stdout", "expected_stdout_file", "expected_stdout_name", "data_files", "comparison"}
    prepared = []
    for index, test in enumerate(tests, 1):
        try:
            if not isinstance(test, dict) or test.keys() - fields:
                raise ValueError("Некорректные поля проверки.")
            name = test.get("name")
            text_bytes(name, 480)
            if not name.strip() or len(name) > 120:
                raise ValueError("Введите название длиной от 1 до 120 символов.")
            stdin, stdin_source = test_data(test, "stdin", texts)
            expected, expected_source = test_data(test, "expected_stdout", texts)
            comparison = test.get("comparison", "strict")
            if comparison not in COMPARISON_MODES:
                raise ValueError("Режим сравнения должен быть strict, lines или tokens.")
            data_files = test.get("data_files", [])
            if not isinstance(data_files, list) or len(data_files) > len(texts):
                raise ValueError("Укажите список TXT-файлов данных из проекта.")
            seen = set()
            for path in data_files:
                if not isinstance(path, str) or path not in texts:
                    raise ValueError("Файл данных должен быть существующим TXT с точным относительным путём в проекте.")
                if path in seen:
                    raise ValueError(f"Файл данных указан повторно: {path}.")
                if texts[path] is None or len(texts[path]) > MAX_TEST_TEXT:
                    raise ValueError(f"Файл данных превышает {MAX_TEST_TEXT} байт: {path}.")
                seen.add(path)
        except ValueError as error:
            raise ValueError(f"Тест {index}. {error}") from error
        prepared.append(dict(name=name, stdin=stdin, stdin_source=stdin_source,
                             expected=expected, expected_source=expected_source, data_files=data_files,
                             comparison=comparison))
    return prepared


def test_program(sources, analysis, payload, texts=None):
    if payload.get("confirmed") is not True:
        raise ValueError("Подтвердите запуск программы с указанными данными.")
    if not analysis["program_available"]:
        raise ValueError("Для запуска нужен проект с одной единицей компиляции с main и без ошибок анализа.")
    legacy = "tests" not in payload
    tests = ([dict(name="Тест 1", stdin=payload.get("stdin"), expected_stdout=payload.get("expected"),
                   comparison=payload.get("comparison", "strict"))]
             if legacy else payload["tests"])
    texts = texts or {}
    prepared = prepare_tests(tests, texts)
    with TemporaryDirectory(prefix=".ctest-program-", dir=ROOT) as directory:
        work = Path(directory)
        write_sources(work, sources)
        code, output = run_process([
            "gcc", "-std=c11", *include_options(sources), "-x", "c",
            *("sources/" + unit for unit in analysis["excluded"] + analysis["units"]),
            "-o", "program.exe",
        ], work, 30)
        build = {"code": code, "output": output}
        if code != 0:
            status = "build_timeout" if code is None else "build_error"
            runs = [dict(test, status=status, actual=None, run=None) for test in prepared]
        else:
            runs = []
            for index, test in enumerate(prepared, 1):
                case_work = work if legacy else work / f"test-{index}"
                if not legacy:
                    case_work.mkdir()
                for path in test["data_files"]:
                    target = case_work / path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("xb") as data_file:
                        data_file.write(texts[path])
                runs.append(run_program(work / "program.exe", case_work, test))
            status = "pass" if all(run["status"] == "pass" for run in runs) else "batch_failed"
    if legacy:
        return dict(runs[0], build=build)
    return {"status": status, "build": build, "runs": runs}


def run_program(executable, work, test):
    with (TemporaryFile(dir=executable.parent) as source,
          TemporaryFile(dir=executable.parent) as stdout,
          TemporaryFile(dir=executable.parent) as stderr):
        source.write(normalize(test["stdin"].encode("utf-8")))
        source.seek(0)
        try:
            code = subprocess.run([str(executable)], cwd=work, stdin=source,
                                  stdout=stdout, stderr=stderr, timeout=5, check=False).returncode
        except subprocess.TimeoutExpired:
            code = None
        stdout.seek(0)
        data = stdout.read(OUTPUT_LIMIT + 1)
        stderr.seek(0)
        errors = stderr.read(OUTPUT_LIMIT + 1)

    decoded = data[:OUTPUT_LIMIT].decode("utf-8", errors="surrogateescape")
    actual = re.sub(r"[\udc80-\udcff]", "\ufffd", decoded)
    truncated = len(data) > OUTPUT_LIMIT
    diagnostic = errors[:OUTPUT_LIMIT].decode(ENCODING, errors="replace")
    if len(errors) > OUTPUT_LIMIT:
        diagnostic += "\n[Вывод усечён]"
    difference = None
    if code is None:
        status = "timeout"
    elif code != 0:
        status = "runtime_error"
    else:
        difference = first_difference(test["expected"], decoded, test["comparison"])
        status = "pass" if not truncated and difference is None else "mismatch"
    return dict(test, status=status, actual=actual, output_truncated=truncated,
                difference=difference, run={"code": code, "output": diagnostic})
