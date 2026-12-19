import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluation.benchmarks.cs28_coding_agents import build_result


def test_coding_agent_comparison_reports_agreement_and_alternative_witness():
    result = build_result()
    agent_pair, alternative_pair = result["comparisons"]
    assert agent_pair["status"] == "EQUIVALENT_WITHIN_DOMAIN"
    assert agent_pair["witness"] is None
    assert alternative_pair["status"] == "DIVERGENT"
    witness = alternative_pair["witness"]
    assert witness["inputs"] == {"amount": 52}
    assert witness["left_total"] == 47 and witness["right_total"] == 45
    assert witness["witness_valid"] is True
    assert result["ordinary_examples"] == [
        {"amount": 20, "expected": 18, "agent_chandrasekhar": 18, "agent_gibbs": 18,
         "alternative_cap_then_discount": 18},
        {"amount": 50, "expected": 45, "agent_chandrasekhar": 45, "agent_gibbs": 45,
         "alternative_cap_then_discount": 45},
    ]
    assert "def evaluate" not in json.dumps(result)
    assert "agreement" in result["conclusion"].lower()
