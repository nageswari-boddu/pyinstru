
import hashlib
import json
import re
import sys
from pathlib import Path

import pytest
from coverage import Coverage


def generate_reports(config):
    root = Path.cwd()
    data_file = root / ".coverage"

    if not data_file.exists():
        print("QTraceAI: Coverage data file not found.")
        return

    output_dir = root / "qtraceai-reports"
    per_test_dir = output_dir / "per-test"

    per_test_dir.mkdir(parents=True, exist_ok=True)

    # Load coverage data after pytest-cov has saved it.
    cov = Coverage(data_file=str(data_file))
    cov.load()

    contexts = sorted(
        context
        for context in cov.get_data().measured_contexts()
        if context.endswith("|run")
    )

    if not contexts:
        print("QTraceAI: No per-test execution contexts found.")
        return

    # Generate the combined JSON report.
    cov.json_report(
        outfile=str(output_dir / "coverage.json"),
        pretty_print=True,
    )

    # Generate the combined XML report.
    cov.xml_report(
        outfile=str(output_dir / "coverage.xml"),
    )

    manifest = []

    for index, context in enumerate(contexts, start=1):
        test_id = context.removesuffix("|run")

        safe_name = re.sub(
            r"[^a-zA-Z0-9_.-]+", "_", test_id
        ).strip("_")[:80]

        unique_id = hashlib.sha1(
            context.encode("utf-8")
        ).hexdigest()[:8]

        filename = f"{index:04d}_{safe_name}_{unique_id}.json"
        report_path = per_test_dir / filename

        # Coverage contexts are regular-expression filters.
        context_pattern = "^" + re.escape(context) + "$"

        cov.json_report(
            outfile=str(report_path),
            contexts=[context_pattern],
            pretty_print=True,
        )

        manifest.append({
            "test_id": test_id,
            "context": context,
            "report": f"per-test/{filename}",
        })

    # Create a manifest for QTraceAI ingestion.
    manifest_path = output_dir / "manifest.json"

    with manifest_path.open("w", encoding="utf-8") as file:
        json.dump(
            {
                "total_tests": len(manifest),
                "context_phase": "run",
                "tests": manifest,
            },
            file,
            indent=2,
        )

    print("\nQTraceAI coverage reports generated.")
    print(f"Individual test reports: {len(manifest)}")
    print(f"Output directory: {output_dir}")


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_sessionfinish(session, exitstatus):
    # Let other session-finish hooks, including pytest-cov,
    # complete before reading the saved coverage database.
    yield

    if session.config.option.collectonly:
        return

    try:
        generate_reports(session.config)
    except Exception as exc:
        terminal = session.config.pluginmanager.get_plugin(
            "terminalreporter"
        )

        message = f"QTraceAI report generation failed: {exc}"

        if terminal:
            terminal.write_line(message, red=True)
        else:
            print(message, file=sys.stderr)
