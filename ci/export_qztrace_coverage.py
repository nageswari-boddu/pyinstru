"""Export pytest-cov reports in the format consumed by QZTrace's Jenkins client."""

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree

from coverage import Coverage


def junit_key(node_id):
    address, bracket, parameters = node_id.partition("[")
    source_path, *parts = address.split("::")
    module = source_path.removesuffix(".py").replace("/", ".")
    *classes, test_name = parts
    return ".".join([module, *classes]), test_name + bracket + parameters


def test_outcomes(junit_path):
    outcomes = {}
    for case in ElementTree.parse(junit_path).iter("testcase"):
        key = (case.attrib["classname"], case.attrib["name"])
        if case.find("failure") is not None or case.find("error") is not None:
            outcomes[key] = "failed"
        elif key not in outcomes:
            outcomes[key] = "skipped" if case.find("skipped") is not None else "passed"
    return outcomes


def read_native_coverage(report_root):
    database = Path(".coverage")
    if not database.is_file():
        raise RuntimeError("pytest-cov did not produce a combined .coverage database.")
    coverage = Coverage(data_file=str(database))
    coverage.load()
    report_root.mkdir(exist_ok=True)
    json_path = report_root / "coverage.json"
    coverage.json_report(outfile=str(json_path))
    coverage.xml_report(outfile=str(report_root / "coverage.xml"))
    return json.loads(json_path.read_text(encoding="utf-8")), coverage.get_data()


def istanbul_by_test(report, coverage_data):
    by_test = defaultdict(dict)
    for path, data in report["files"].items():
        if not path.startswith("httpx/") or not path.endswith(".py"):
            raise ValueError(f"Expected a repository-relative HTTPX source path, got {path!r}")
        executable = sorted(set(data["executed_lines"]) | set(data["missing_lines"]))
        statements = {
            str(line): {
                "start": {"line": line, "column": 0},
                "end": {"line": line, "column": 1},
            }
            for line in executable
        }
        test_lines = defaultdict(set)
        for line, contexts in coverage_data.contexts_by_lineno(path).items():
            for context in contexts:
                if context.endswith("|run"):
                    test_lines[context.removesuffix("|run")].add(line)
        for test_id, hits in test_lines.items():
            covered = hits.intersection(executable)
            if covered:
                by_test[test_id][path] = {
                    "path": path,
                    "statementMap": statements,
                    # Binary evidence. The native report does not contain hit frequencies.
                    "s": {str(line): int(line in covered) for line in executable},
                    "fnMap": {},
                    "f": {},
                    "branchMap": {},
                    "b": {},
                }
    return by_test


def main():
    outcomes = test_outcomes(Path("artifacts/junit.xml"))
    report, coverage_data = read_native_coverage(Path("qtraceai-reports"))
    coverage_by_test = istanbul_by_test(report, coverage_data)
    export_index = {}
    for node_id, coverage in sorted(coverage_by_test.items()):
        status = outcomes.get(junit_key(node_id))
        if status is None:
            raise ValueError(f"No JUnit outcome for {node_id}")
        if status == "skipped":
            continue
        slug = re.sub(r"[^a-zA-Z0-9_.-]+", "_", node_id).strip("_.-")[:85]
        digest = hashlib.sha256(node_id.encode("utf-8")).hexdigest()[:16]
        path = Path("coverage-per-test", "pytest", f"{slug}_{digest}_{status}", "backend.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(coverage, separators=(",", ":")), encoding="utf-8")
        export_index[path.as_posix()] = node_id
    if not export_index:
        raise RuntimeError("No pytest tests produced importable HTTPX line coverage.")
    Path("artifacts/qztrace-test-index.json").write_text(
        json.dumps(export_index, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Exported {len(export_index)} per-test coverage artifacts for QZTrace.")


if __name__ == "__main__":
    main()
