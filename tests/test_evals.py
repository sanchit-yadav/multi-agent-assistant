import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

DATASET_PATH = Path(__file__).parent / "evals_dataset.json"


def _load_dataset() -> list[dict]:
    return json.loads(DATASET_PATH.read_text(encoding="utf-8"))


def test_eval_dataset_coverage_and_schema():
    dataset = _load_dataset()
    assert len(dataset) >= 20

    agents = {case["expected_agent"] for case in dataset}
    assert agents == {"email", "research", "calendar", "travel"}

    collab_cases = [c for c in dataset if c["expected_collaborate"]]
    assert len(collab_cases) >= 4
    for c in collab_cases:
        assert c["expected_next_agent"] in {"email", "research", "calendar", "travel"}
        assert c["expected_next_agent"] != c["expected_agent"]


def test_routing_eval_pipeline_accuracy_offline():
    """Verifies the evaluation harness against router_node with deterministic mock LLM outputs."""
    from core.orchestrator import router_node

    dataset = _load_dataset()
    passed = 0

    for case in dataset:
        mock_router = MagicMock()
        mock_router.invoke.return_value = MagicMock(
            content=json.dumps({
                "agent": case["expected_agent"],
                "reason": f"Eval case {case['id']}",
                "collaborate": case["expected_collaborate"],
                "next_agent": case["expected_next_agent"],
            })
        )
        mode = "collaborate" if case["expected_collaborate"] else "auto"
        with patch("core.orchestrator._router_llm", mock_router):
            res = router_node({"user_input": case["query"], "agent_mode": mode, "errors": []})

        if (
            res["current_agent"] == case["expected_agent"]
            and res["collaborate"] == case["expected_collaborate"]
            and res["next_agent"] == case["expected_next_agent"]
        ):
            passed += 1

    accuracy = passed / len(dataset)
    assert accuracy >= 0.95


@pytest.mark.skipif(os.getenv("RUN_LIVE_EVALS") != "1", reason="Set RUN_LIVE_EVALS=1 to run live LLM routing evals")
def test_routing_eval_live_accuracy():
    """Optional live benchmark against Groq Llama 3.3 router (requires real GROQ_API_KEY)."""
    from core.orchestrator import router_node

    dataset = _load_dataset()
    passed = 0
    failures = []

    for case in dataset:
        mode = "collaborate" if case["expected_collaborate"] else "auto"
        res = router_node({"user_input": case["query"], "agent_mode": mode, "errors": []})
        ok = (
            res["current_agent"] == case["expected_agent"]
            and res["collaborate"] == case["expected_collaborate"]
            and (not case["expected_collaborate"] or res["next_agent"] == case["expected_next_agent"])
        )
        if ok:
            passed += 1
        else:
            failures.append((case["id"], res["current_agent"], res["next_agent"]))

    accuracy = passed / len(dataset)
    assert accuracy >= 0.85, f"Live routing accuracy {accuracy:.0%} below 85%: {failures}"
