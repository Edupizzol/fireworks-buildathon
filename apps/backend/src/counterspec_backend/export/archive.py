"""Package the existing JSON export artifacts under fixed filenames."""

import json
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from counterspec_contracts import Specification

from ..analysis.adapters import ExportBundle


def acceptance_zip(specification: Specification, bundle: ExportBundle) -> bytes:
    instructions = (
        "CounterSpec acceptance bundle\n\n"
        "Save your implementation as implementation.py alongside test_acceptance.py.\n"
        "In an environment with Python and pytest, run: python -m pytest test_acceptance.py\n"
        "The suite requires no CounterSpec internals or service.\n\n"
        f"{bundle.signature}\n\nPrecision and rounding\n{bundle.precision_notes}\n"
    )
    files = {
        "README.txt": instructions,
        "clarified-spec.txt": bundle.summary + "\n",
        "specification.json": specification.to_json(),
        "cases.json": json.dumps([case.model_dump(mode="json") for case in bundle.cases], indent=2) + "\n",
        "test_acceptance.py": bundle.pytest_source,
    }
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(ZipInfo(name), text.encode("utf-8", errors="backslashreplace"), compress_type=ZIP_DEFLATED)
    return buffer.getvalue()
