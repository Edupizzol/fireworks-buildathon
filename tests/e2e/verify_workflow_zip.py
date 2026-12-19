"""Run only locally produced CounterSpec artifacts, never arbitrary downloaded ZIPs."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile

CASES = {
    "checkout": ("subtotal", "free_delivery", "value > 4375", "value >= 4375"),
    "grade": ("grade", "passed", "((value + 5) // 10) * 10 >= 840", "value >= 840"),
}
FILES = {"README.txt", "clarified-spec.txt", "specification.json", "cases.json", "test_acceptance.py"}


def verify(domain, archive, confirmed):
    variable, output, correct, wrong = CASES[domain]
    source = json.loads(Path(__file__).with_name("workflow_cases.json").read_text())[domain]
    with TemporaryDirectory() as directory, ZipFile(archive) as zip_file:
        assert sorted(zip_file.namelist()) == sorted(FILES), "Unexpected acceptance ZIP files"
        spec = json.loads(zip_file.read("specification.json"))
        assert spec["source"] == source and [c["id"] for c in spec["interpretations"]] == [confirmed], "Wrong clarified spec"
        assert any(case["id"].startswith("witness-") for case in json.loads(zip_file.read("cases.json"))), "No witness cases"
        zip_file.extractall(directory)
        for expression, expected in ((correct, 0), (wrong, 1)):
            # Separate processes, with bytecode disabled to avoid reusing implementation.py.
            Path(directory, "implementation.py").write_text(
                f"def evaluate(inputs):\n    value = inputs[{variable!r}]\n    return {{{output!r}: {expression}}}\n"
            )
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-m", "pytest", "-c", os.devnull, "-q", "--junitxml=result.xml", "test_acceptance.py"],
                cwd=directory, env={"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
                capture_output=True, text=True, timeout=20, check=False,
            )
            assert result.returncode == expected, f"Exported pytest expected exit {expected}, got {result.returncode}"
            if expected:
                report = ElementTree.parse(Path(directory, "result.xml"))
                assert any("[witness-" in test.get("name", "") and test.find("failure") is not None
                           for test in report.iter("testcase")), "Wrong interpretation did not fail on a witness"
    print(f"{domain}: exported pytest correct=pass wrong=fail (witness)")


if __name__ == "__main__":
    verify(*sys.argv[1:])
