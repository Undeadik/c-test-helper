from datetime import datetime, timezone
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import uuid4


HISTORY_DIR = Path(__file__).resolve().parent / "reports"
REPORT_ID = re.compile(r"[0-9a-f]{32}")
VECTORS = ("empty", "first", "sequence", "full", "pop", "reinsert")


def vector_cases(result, contract):
    count = result["count"]
    expected = {
        "empty": {"size": 0},
        "first": {"size": 1, "element": -7},
        "sequence": {"size": count, "first": -7, "last": (count - 1) * 3 - 7},
        "full": {"size": count, "return_code": contract.get("full")},
        "pop": {"size": count - 1, "removed": (count - 1) * 3 - 7},
        "reinsert": {"size": count, "last": 903},
    }
    observed = {check["stage"]: check for check in result["checks"]}
    cases = []
    for stage in VECTORS:
        if stage == "full" and contract["profile"] == "dynamic":
            continue
        check = observed.get(stage)
        if check is None:
            cases.append(dict(stage=stage, status="not_completed", expected=expected[stage], actual=None))
        elif check["passed"]:
            cases.append(dict(stage=stage, status="pass", expected=expected[stage], actual=expected[stage]))
        else:
            cases.append(dict(stage=stage, status="mismatch", expression=check["expression"],
                              expected=check["expected"], actual=check["actual"]))
    return cases


def make_report(project, kind, payload, result, started):
    functions = project["analysis"]["functions"]
    if kind == "scalar":
        selected = [functions[payload["function"]]]
        runs = result["runs"] if "runs" in result else [dict(result, arguments=payload["arguments"])]
        inputs = [{key: run[key] for key in ("arguments", "expected")} for run in runs]
        contract = {"cases": inputs} if "runs" in result else inputs[0]
        cases = [
            dict(case, stage="scalar", actual=run["actual"],
                 status=run["status"] if run["actual"] is not None else "not_completed")
            for case, run in zip(inputs, runs)
        ]
    elif kind == "program":
        selected = []
        contract = {"unit": project["analysis"]["excluded"][0]}
        if "runs" not in result:
            contract.update(stdin=payload["stdin"], expected=result["expected"])
        runs = result.get("runs", [result])
        cases = [
            dict(stage="program", name=run.get("name"), expected=run["expected"], actual=run["actual"],
                 comparison=run["comparison"], difference=run.get("difference"),
                 status=run["status"] if run["status"] in {"pass", "mismatch"} else "not_completed")
            for run in runs
        ]
    else:
        profile = project["analysis"]["vectors"][payload["vector"]]
        selected = [
            dict(functions[payload["mapping"][operation]], operation=operation)
            for operation in profile["operations"]
        ]
        contract = {
            "profile": profile["profile"], "type": profile["type"], "header": profile["header"],
            **{key: payload[key] for key in ("push_success", "get_success", "pop_success")},
        }
        if profile["profile"] == "static":
            contract.update(capacity=payload["capacity"], full=payload["full"])
        cases = vector_cases(result, contract)
    passed = sum(case["status"] == "pass" for case in cases)
    return {
        "id": uuid4().hex,
        "started_at": started,
        "project": project["identity"],
        "kind": kind,
        "functions": [
            {key: item[key] for key in ("name", "signature", "operation") if key in item}
            for item in selected
        ],
        "contract": contract,
        "counts": {"total": len(cases), "passed": passed, "not_passed": len(cases) - passed,
                   "not_completed": sum(case["status"] == "not_completed" for case in cases)},
        "cases": cases,
        "result": result,
    }


def start_time():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def save_report(directory, report):
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory, prefix=".report-") as staging:
        path = Path(staging) / "report.json"
        with path.open("w", encoding="utf-8") as temporary:
            json.dump(report, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
        path.replace(directory / f"{report['id']}.json")


def report_path(directory, identifier):
    if not REPORT_ID.fullmatch(identifier):
        raise FileNotFoundError(identifier)
    return directory / f"{identifier}.json"


def list_reports(directory):
    reports = []
    for path in directory.glob("*.json"):
        if not REPORT_ID.fullmatch(path.stem):
            continue
        try:
            report = json.loads(path.read_bytes())
            reports.append({
                "id": path.stem, "started_at": report["started_at"], "project": report["project"]["name"],
                "kind": report["kind"], "status": report["result"]["status"],
            })
        except (FileNotFoundError, ValueError, KeyError, TypeError):
            continue
    return sorted(reports, key=lambda report: (report["started_at"], report["id"]), reverse=True)
