import locale
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time


ROOT = Path(__file__).resolve().parent
OUTPUT_LIMIT = 256 * 1024
ENCODING = locale.getpreferredencoding(False)
RECORD = re.compile(r"^/\* (.*):(\d+):([INO])([CF]) \*/ (.*?);(?: |$)")
NAME = re.compile(r"\b([A-Za-z_]\w*)\s*\(", re.ASCII)
POINTER_RETURN = re.compile(r"^[^(]+\(\s*\*+\s*([A-Za-z_]\w*)\s*\(", re.ASCII)
SCALAR = re.compile(r"extern int [A-Za-z_]\w*\s*\((.*)\)", re.ASCII)
INT_PARAM = re.compile(r"(?:(?:const|volatile) )*int(?: [A-Za-z_]\w*)?", re.ASCII)
STRING_PARAM = re.compile(r"(?:const char|char const)\s*\*\s*(?:[A-Za-z_]\w*)?", re.ASCII)


def run_process(args, work, timeout):
    with (work / "process.log").open("w+b") as output:
        try:
            result = subprocess.run(
                args, cwd=work, stdin=subprocess.DEVNULL, stdout=output,
                stderr=subprocess.STDOUT, timeout=timeout, check=False,
            )
            code = result.returncode
        except subprocess.TimeoutExpired:
            code = None
        output.seek(0)
        data = output.read(OUTPUT_LIMIT + 1)
    text = data[:OUTPUT_LIMIT].decode(ENCODING, errors="replace")
    return code, text + ("\n[Вывод усечён]" if len(data) > OUTPUT_LIMIT else "")


def write_sources(work, sources):
    for name, content in sources.items():
        path = work / "sources" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as source:
            source.write(content)


def include_options(sources):
    directories = sorted({
        directory.as_posix()
        for name in sources if Path(name).suffix.lower() == ".h"
        for directory in (Path("sources") / name).parents if directory != Path(".")
    })
    return ["-I" + directory for directory in directories]


def scalar_parameters(signature, style):
    match = SCALAR.fullmatch(signature)
    if style != "N" or not match:
        return None
    params = match[1]
    if params == "void":
        return []
    parts = [part.strip() for part in params.split(",")]
    types = []
    for part in parts:
        if INT_PARAM.fullmatch(part):
            types.append("int")
        elif STRING_PARAM.fullmatch(part):
            types.append("const char *")
        else:
            return None
    return types


def read_records(aux, work, paths):
    with aux.open(encoding=ENCODING, errors="replace") as stream:
        for line in stream:
            match = RECORD.match(line)
            if not match:
                continue
            path, number, style, kind, signature = match.groups()
            name = POINTER_RETURN.match(signature) or NAME.search(signature)
            if name:
                key = os.path.normcase(os.path.abspath(work / path))
                yield paths.get(key), int(number), style, kind, signature, name[1]


def analyze(sources):
    groups = {}
    units = []
    excluded = []
    diagnostics = []
    failed = False
    deadline = time.monotonic() + 30
    with TemporaryDirectory(prefix=".ctest-", dir=ROOT) as directory:
        work = Path(directory)
        write_sources(work, sources)
        paths = {
            os.path.normcase(str(work / "sources" / name)): name for name in sources
        }
        includes = include_options(sources)
        aux = work / "functions.aux"
        for unit in sources:
            if Path(unit).suffix.lower() != ".c":
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                failed = True
                diagnostics.append({"unit": unit, "code": None, "output": "Превышен лимит времени анализа."})
                break
            code, output = run_process([
                "gcc", "-std=c11", *includes, "-x", "c", "-fsyntax-only",
                "-aux-info", aux.name, "sources/" + unit,
            ], work, remaining)
            if code != 0 or output:
                if code is None:
                    output += "\nПревышен лимит времени анализа."
                diagnostics.append({"unit": unit, "code": code, "output": output})
            if code != 0:
                failed = True
                continue

            records = list(read_records(aux, work, paths))
            has_main = any(kind == "F" and name == "main" for _, _, _, kind, _, name in records)
            (excluded if has_main else units).append(unit)
            for path, line, style, kind, signature, name in records:
                if path is None or style == "I":
                    continue
                internal = signature.startswith("static ")
                key = (name, path if internal else None)
                group = groups.setdefault(key, {})
                record = group.setdefault((path, line, kind, signature), {
                    "path": path, "line": line, "definition": kind == "F",
                    "signature": signature, "parameter_types": scalar_parameters(signature, style),
                    "prototype": style == "N", "units": set(),
                })
                if not has_main:
                    record["units"].add(unit)

    functions = []
    for (name, internal_path), group in sorted(groups.items(), key=lambda entry: (entry[0][0], entry[0][1] or "")):
        locations = sorted(group.values(), key=lambda item: (item["path"], item["line"]))
        definitions = [item for item in locations if item["definition"]]
        available = [item for item in definitions if item["units"]]
        selected = (available or definitions or locations)[0]
        parameter_types = selected["parameter_types"]
        if internal_path is not None:
            reason = "Внутреннее связывание (static)."
        elif not definitions:
            reason = "Определение в исходниках проекта не найдено."
        elif not available:
            reason = "Определение находится в единице компиляции с main."
        elif len(available) != 1:
            reason = "В проекте несколько доступных определений."
        elif parameter_types is None:
            reason = "Требуется прототип с результатом int и параметрами int, const char * или (void)."
        elif failed:
            reason = "Исправьте ошибки анализа проекта."
        else:
            reason = ""
        if parameter_types is None and "*" in selected["signature"]:
            reason += " Неподдерживаемый указатель для скалярного теста."
        functions.append({
            "name": name, "signature": selected["signature"],
            "arity": len(parameter_types) if parameter_types is not None else None,
            "parameter_types": parameter_types,
            "reason": reason,
            "callable": internal_path is None and len(available) == 1 and selected["prototype"] and not failed,
            "locations": [
                {key: item[key] for key in ("path", "line", "definition", "signature")}
                for item in locations
            ],
        })
    return {"functions": functions, "units": units, "excluded": excluded, "diagnostics": diagnostics,
            "program_available": not failed and len(excluded) == 1}


def valid_int(value):
    return type(value) is int and -(2 ** 31) <= value < 2 ** 31


def text_bytes(value, limit):
    if not isinstance(value, str):
        raise ValueError("Ожидалось текстовое значение.")
    try:
        data = value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError("Текст содержит некорректные символы Unicode.") from error
    if len(data) > limit:
        raise ValueError(f"Размер текста превышает {limit} байт UTF-8.")
    return data


MAX_SCALAR_CASES = 10


def scalar_function(analysis, contract):
    index = contract.get("function")
    if type(index) is not int or not 0 <= index < len(analysis["functions"]):
        raise ValueError("Выберите доступную функцию.")
    function = analysis["functions"][index]
    if function["reason"]:
        raise ValueError(function["reason"])
    return function


def scalar_values(function, case):
    if not isinstance(case, dict):
        raise ValueError("Каждая проверка должна содержать аргументы и ожидаемый результат.")
    arguments = case.get("arguments")
    expected = case.get("expected")
    if (
        not isinstance(arguments, list) or len(arguments) != function["arity"]
        or not valid_int(expected)
    ):
        raise ValueError("Проверьте число аргументов и ожидаемый результат типа int.")
    for value, parameter in zip(arguments, function["parameter_types"]):
        if parameter == "int":
            if not valid_int(value):
                raise ValueError("Аргумент int должен быть целым числом от −2147483648 до 2147483647.")
        else:
            if b"\0" in text_bytes(value, 4096):
                raise ValueError("Строковый аргумент не может содержать нулевой байт.")
    return arguments, expected


def test_scalar(sources, analysis, contract):
    function = scalar_function(analysis, contract)
    if "cases" not in contract:
        return run_scalar(sources, analysis, function, *scalar_values(function, contract))

    cases = contract["cases"]
    if not isinstance(cases, list) or not 1 <= len(cases) <= MAX_SCALAR_CASES:
        raise ValueError(f"Добавьте от 1 до {MAX_SCALAR_CASES} проверок.")
    values = []
    for number, case in enumerate(cases, 1):
        try:
            values.append(scalar_values(function, case))
        except ValueError as error:
            raise ValueError(f"Проверка {number}. {error}") from error
    runs = [
        dict(run_scalar(sources, analysis, function, arguments, expected), arguments=arguments)
        for arguments, expected in values
    ]
    return {"status": "pass" if all(run["status"] == "pass" for run in runs) else "batch_failed",
            "runs": runs}


def c_argument(value):
    if isinstance(value, str):
        return '"' + "".join(f"\\{byte:03o}" for byte in value.encode("utf-8")) + '"'
    return "(-2147483647 - 1)" if value == -2147483648 else str(value)


def run_scalar(sources, analysis, function, arguments, expected):
    name = function["name"]
    params = ", ".join(function["parameter_types"]) or "void"
    values = ", ".join(map(c_argument, arguments))
    harness = f"""#include <stdio.h>
extern int {name}({params});
int main(void)
{{
    int actual = {name}({values});
    FILE *result = fopen("scalar-result.txt", "w");
    if (!result) return 1;
    int written = fprintf(result, "%d\\n", actual);
    int closed = fclose(result);
    return written < 0 || closed != 0;
}}
"""
    report = {"expected": expected, "actual": None, "run": None}
    with TemporaryDirectory(prefix=".ctest-", dir=ROOT) as directory:
        work = Path(directory)
        write_sources(work, sources)
        (work / "harness.c").write_text(harness, encoding="ascii")
        code, output = run_process([
            "gcc", "-std=c11", "-flto", "-Werror=lto-type-mismatch",
            *include_options(sources), "-x", "c", "harness.c",
            *("sources/" + unit for unit in analysis["units"]), "-o", "scalar.exe",
        ], work, 30)
        report["build"] = {"code": code, "output": output}
        if code != 0:
            return dict(report, status="build_timeout" if code is None else "build_error")

        code, output = run_process([str(work / "scalar.exe")], work, 5)
        report["run"] = {"code": code, "output": output}
        if code != 0:
            return dict(report, status="timeout" if code is None else "runtime_error")
        try:
            with (work / "scalar-result.txt").open("rb") as result:
                raw = result.read(32)
            if not re.fullmatch(rb"-?[0-9]{1,10}\r?\n", raw):
                return dict(report, status="runtime_error")
            actual = int(raw)
        except FileNotFoundError:
            return dict(report, status="runtime_error")
        return dict(report, actual=actual, status="pass" if actual == expected else "mismatch")
