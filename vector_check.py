from pathlib import Path
import re
from tempfile import TemporaryDirectory

from scalar_check import ROOT, include_options, run_process, valid_int, write_sources


ALIASES = {
    "create": ("init", "create", "new"),
    "push": ("push", "add", "append"),
    "pop": ("pop", "remove", "erase"),
    "size": ("size", "len", "length", "count"),
    "get": ("get", "at"),
    "destroy": ("destroy", "free", "dispose"),
}
IDENTIFIER = r"[A-Za-z_][A-Za-z_0-9]*"
VECTOR_TYPE = rf"(?:struct )?{IDENTIFIER}"
PROTOTYPE = re.compile(rf"extern (.+?)\s*\b({IDENTIFIER})\s*\(([^()]*)\)")
MAX_CAPACITY = 1024
GROWTH_COUNT = 128


def near_match(left, right):
    if len(left) == len(right):
        differences = [index for index, pair in enumerate(zip(left, right)) if pair[0] != pair[1]]
        if len(differences) == 1:
            return True
        if len(differences) == 2:
            first, second = differences
            return second == first + 1 and left[first] == right[second] and left[second] == right[first]
        return False
    if len(left) > len(right):
        left, right = right, left
    return len(right) == len(left) + 1 and any(
        right[:index] + right[index + 1:] == left for index in range(len(right))
    )


def name_score(name, operation):
    name = re.sub(r"([A-Z])([A-Z][a-z])", r"\1_\2", name)
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    words = re.findall(r"[a-z0-9]+", name.lower())
    scores = [0]
    for keyword in ALIASES[operation]:
        for word in words:
            if word == keyword:
                scores.append(3)
            elif len(word) >= len(keyword) + 2 and (word.startswith(keyword) or word.endswith(keyword)):
                scores.append(2)
            elif keyword in word or (len(keyword) >= 3 and near_match(word, keyword)):
                scores.append(1)
    return max(scores)


def signatures(profile, type_name):
    pointer = type_name + " *"
    return {
        "create": (pointer, ()) if profile == "dynamic" else ("void", (pointer,)),
        "push": ("int", (pointer, "int")),
        "pop": ("int", (pointer, "int *")),
        "size": ("size_t", ("const " + pointer,)),
        "get": ("int", ("const " + pointer, "size_t", "int *")),
        "destroy": ("void", (pointer,)),
    }


def prototypes(signature):
    match = PROTOTYPE.fullmatch(signature)
    if not match:
        return None
    return match[1].strip(), match[2], [] if match[3] == "void" else [
        argument.strip() for argument in match[3].split(",")
    ]


def matches(parts, result, params):
    if parts is None or parts[0] != result or len(parts[2]) != len(params):
        return False
    return all(
        re.fullmatch(re.escape(expected) + rf"(?:\s*{IDENTIFIER})?" if expected.endswith("*")
                     else re.escape(expected) + rf"(?:\s+{IDENTIFIER})?", argument)
        for argument, expected in zip(parts[2], params)
    )


def vector_profiles(analysis):
    headers = {}
    for index, function in enumerate(analysis["functions"]):
        if not function["callable"]:
            continue
        definition = prototypes(function["signature"])
        for location in function["locations"]:
            if not location["definition"] and location["path"].lower().endswith(".h"):
                declaration = prototypes(location["signature"])
                if declaration and definition:
                    headers.setdefault(location["path"], {})[index] = (definition, declaration)

    profiles = []
    for header, functions in sorted(headers.items()):
        types = set()
        for _, declaration in functions.values():
            result, _, arguments = declaration
            if not arguments:
                match = re.fullmatch(rf"({VECTOR_TYPE}) \*", result)
                if match:
                    types.add(("dynamic", match[1]))
            elif result == "void" and len(arguments) == 1:
                match = re.fullmatch(rf"({VECTOR_TYPE}) \*(?:\s*{IDENTIFIER})?", arguments[0])
                if match:
                    types.add(("static", match[1]))

        for profile, type_name in sorted(types):
            operations = {}
            for operation, (result, params) in signatures(profile, type_name).items():
                choices = [
                    {"function": index, "score": name_score(definition[1], operation)}
                    for index, (definition, declaration) in functions.items()
                    if matches(definition, result, params) and matches(declaration, result, params)
                ]
                choices.sort(key=lambda choice: (-choice["score"], choice["function"]))
                operations[operation] = choices
            lifecycle = {option["function"] for operation in ("create", "destroy") for option in operations[operation]}
            if all(operations.values()) and len(lifecycle) >= 2:
                profiles.append({"header": header, "profile": profile, "type": type_name, "operations": operations})
    return profiles


def vector_contract(analysis, payload):
    profiles = analysis["vectors"]
    index = payload.get("vector")
    mapping = payload.get("mapping")
    if payload.get("confirmed") is not True:
        raise ValueError("Подтвердите соответствие функций операциям вектора.")
    if type(index) is not int or not 0 <= index < len(profiles) or not isinstance(mapping, dict):
        raise ValueError("Выберите поддерживаемый профиль вектора.")
    profile = profiles[index]
    functions = {}
    for operation, choices in profile["operations"].items():
        selected = mapping.get(operation)
        if type(selected) is not int or not any(choice["function"] == selected for choice in choices):
            raise ValueError("Выберите совместимую функцию для каждой операции.")
        functions[operation] = analysis["functions"][selected]["name"]
    if len(set(functions.values())) != len(ALIASES):
        raise ValueError("Выберите разные функции для всех операций.")

    codes = [payload.get(key) for key in ("push_success", "get_success", "pop_success")]
    if not all(valid_int(code) for code in codes):
        raise ValueError("Введите целочисленные коды успеха для добавления, чтения и удаления.")
    capacity = GROWTH_COUNT
    full = None
    if profile["profile"] == "static":
        capacity = payload.get("capacity")
        full = payload.get("full")
        if type(capacity) is not int or not 1 <= capacity <= MAX_CAPACITY:
            raise ValueError(f"Введите вместимость от 1 до {MAX_CAPACITY}.")
        if not valid_int(full) or full == codes[0]:
            raise ValueError("Код заполнения должен быть целым числом и отличаться от кода успеха добавления.")
    return profile, functions, codes, capacity, full


def c_int(value):
    return "(-2147483647 - 1)" if value == -2147483648 else str(value)


def harness_source(profile, functions, codes, count, full):
    type_name = profile["type"]
    declarations = []
    aliases = {operation: "ctest_vector_" + operation for operation in ALIASES}
    for operation, (result, params) in signatures(profile["profile"], type_name).items():
        parameters = ", ".join(params) or "void"
        name = functions[operation]
        declarations.append(f"extern {result} {name}({parameters});")
        declarations.append(f"static {result} (*const {aliases[operation]})({parameters}) = &{name};")
    create, push, pop, size, get, destroy = aliases.values()
    push_ok, get_ok, pop_ok = map(c_int, codes)
    static = profile["profile"] == "static"
    initialize = (f"{type_name} storage;\n    {type_name} *v = &storage;\n    {create}(v);" if static
                  else f"{type_name} *v = {create}();\n    CHECK(v != NULL, 1);\n    initialized = 1;")
    full_check = "" if not static else f"""
    stage = "full";
    CHECK({push}(v, -901), {c_int(full)});
    CHECK({size}(v), {count});
    CHECK_CONTENT({count});
    PASS();
"""
    return f"""#include <stdio.h>
#include <stddef.h>
#include "sources/{profile['header']}"
{chr(10).join(declarations)}

#define CHECK(actual_expr, expected_expr) do {{ \\
    long long actual = (long long)(actual_expr); \\
    long long expected = (long long)(expected_expr); \\
    if (actual != expected) {{ \\
        fprintf(result, "%s\\t%s\\t%lld\\t%lld\\n", stage, #actual_expr, expected, actual); \\
        goto cleanup; \\
    }} \\
}} while (0)
#define PASS() do {{ fprintf(result, "%s\\n", stage); fflush(result); }} while (0)
#define CHECK_CONTENT(length) do {{ \\
    for (size_t j = 0; j < (length); ++j) {{ \\
        CHECK({get}(v, j, &value), {get_ok}); \\
        CHECK(value, (int)j * 3 - 7); \\
    }} \\
}} while (0)

int main(void)
{{
    FILE *result = fopen("vector-result.txt", "w");
    if (!result) return 1;
    const char *stage = "empty";
    int value = 0;
    {"int initialized = 1;" if static else "int initialized = 0;"}
    {initialize}
    CHECK({size}(v), 0);
    PASS();

    stage = "first";
    CHECK({push}(v, -7), {push_ok});
    CHECK({size}(v), 1);
    CHECK_CONTENT(1);
    PASS();

    stage = "sequence";
    for (size_t i = 1; i < {count}; ++i) {{
        CHECK({push}(v, (int)i * 3 - 7), {push_ok});
        CHECK({size}(v), i + 1);
    }}
    CHECK_CONTENT({count});
    PASS();
    {full_check}
    stage = "pop";
    CHECK({pop}(v, &value), {pop_ok});
    CHECK(value, ({count} - 1) * 3 - 7);
    CHECK({size}(v), {count} - 1);
    CHECK_CONTENT({count} - 1);
    PASS();

    stage = "reinsert";
    CHECK({push}(v, 903), {push_ok});
    CHECK({size}(v), {count});
    CHECK_CONTENT({count} - 1);
    CHECK({get}(v, {count} - 1, &value), {get_ok});
    CHECK(value, 903);
    PASS();

cleanup:
    if (initialized) {destroy}(v);
    return fclose(result) != 0;
}}
"""


def read_checks(path):
    checks = []
    if path.is_file():
        with path.open(encoding="ascii", errors="replace") as result:
            for line in result.read(4096).splitlines():
                fields = line.split("\t")
                if len(fields) == 1:
                    checks.append({"stage": fields[0], "passed": True})
                elif len(fields) == 4:
                    stage, expression, expected, actual = fields
                    checks.append({"stage": stage, "passed": False, "expression": expression,
                                   "expected": expected, "actual": actual})
    return checks


def test_vector(sources, analysis, payload):
    profile, functions, codes, count, full = vector_contract(analysis, payload)
    report = {"checks": [], "run": None, "count": count}
    with TemporaryDirectory(prefix=".ctest-vector-", dir=ROOT) as directory:
        work = Path(directory)
        write_sources(work, sources)
        (work / "harness.c").write_text(harness_source(profile, functions, codes, count, full), encoding="utf-8")
        code, output = run_process([
            "gcc", "-std=c11", "-flto", "-Werror=lto-type-mismatch",
            *include_options(sources), "-x", "c", "harness.c",
            *("sources/" + unit for unit in analysis["units"]), "-o", "vector.exe",
        ], work, 30)
        report["build"] = {"code": code, "output": output}
        if code != 0:
            return dict(report, status="build_timeout" if code is None else "build_error")
        code, output = run_process([str(work / "vector.exe")], work, 5)
        report["run"] = {"code": code, "output": output}
        checks = read_checks(work / "vector-result.txt")
        report["checks"] = checks
        if code != 0:
            return dict(report, status="timeout" if code is None else "runtime_error")
        if checks and not checks[-1]["passed"]:
            return dict(report, status="mismatch")
        stages = ["empty", "first", "sequence"] + (["full"] if full is not None else []) + ["pop", "reinsert"]
        status = "pass" if [check["stage"] for check in checks] == stages else "runtime_error"
        return dict(report, status=status)
