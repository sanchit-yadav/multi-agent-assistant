"""Blind human-labeling sample generator and inter-rater agreement scorer."""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

DEFAULT_DATASET_PATH = Path("tests/evals_dataset.json")
DEFAULT_SAMPLE_PATH = Path("tests/human_label_sample_30.json")
DEFAULT_SAMPLE_SIZE = 30
DEFAULT_SEED = 42
VALID_AGENTS = ("email", "research", "travel", "calendar")


def _extract_items(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict) and isinstance(raw.get("items"), list):
        return raw["items"]
    raise ValueError("Human labels file must be a JSON list or an object with an 'items' list.")


def generate_blind_sample(
    dataset_path: Path = DEFAULT_DATASET_PATH,
    output_path: Path = DEFAULT_SAMPLE_PATH,
    sample_size: int = DEFAULT_SAMPLE_SIZE,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Create a deterministic, ground-truth-blind sample for manual human labeling."""
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    if sample_size <= 0 or sample_size > len(dataset):
        raise ValueError(f"sample_size must be between 1 and {len(dataset)}, got {sample_size}")

    rng = random.Random(seed)
    sampled = rng.sample(dataset, sample_size)
    blind_items = [
        {
            "id": row["id"],
            "query": row["query"],
            "human_agent": "",
            "human_collaborate": None,
            "human_next_agent": None,
            "notes": "",
        }
        for row in sampled
    ]
    payload = {
        "instructions": (
            "Fill in human_agent (one of: email, research, travel, calendar), "
            "human_collaborate (true or false), and human_next_agent "
            "(null unless human_collaborate is true, then one of the valid agents) "
            "without looking at tests/evals_dataset.json. Leave notes optional."
        ),
        "valid_agents": list(VALID_AGENTS),
        "seed": seed,
        "sample_size": sample_size,
        "items": blind_items,
    }
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return payload


def cohens_kappa(labels_a: list[Any], labels_b: list[Any]) -> float:
    """Compute unweighted Cohen's kappa for two aligned label sequences."""
    if len(labels_a) != len(labels_b):
        raise ValueError("Label sequences must have identical lengths.")
    n = len(labels_a)
    if n == 0:
        raise ValueError("Cannot compute Cohen's kappa on empty label sequences.")

    observed = sum(1 for a, b in zip(labels_a, labels_b, strict=True) if a == b) / n
    counts_a = Counter(labels_a)
    counts_b = Counter(labels_b)
    categories = set(counts_a) | set(counts_b)
    expected = sum((counts_a[cat] / n) * (counts_b[cat] / n) for cat in categories)

    if 1.0 - expected == 0.0:
        return 1.0 if observed == 1.0 else 0.0
    return round((observed - expected) / (1.0 - expected), 4)


def _validate_labeled_item(item: dict[str, Any]) -> tuple[str, bool, str | None]:
    agent = item.get("human_agent")
    if not isinstance(agent, str) or agent not in VALID_AGENTS:
        raise ValueError(f"Item {item.get('id')} has invalid human_agent={agent!r}; expected one of {VALID_AGENTS}.")

    collaborate = item.get("human_collaborate")
    if not isinstance(collaborate, bool):
        raise ValueError(f"Item {item.get('id')} must set human_collaborate to true or false.")

    next_agent = item.get("human_next_agent")
    if collaborate:
        if not isinstance(next_agent, str) or next_agent not in VALID_AGENTS:
            raise ValueError(
                f"Item {item.get('id')} has human_collaborate=true so human_next_agent must be in {VALID_AGENTS}."
            )
    elif next_agent is not None:
        raise ValueError(f"Item {item.get('id')} has human_collaborate=false so human_next_agent must be null.")

    return agent, collaborate, next_agent


def score_human_labels(
    dataset_path: Path = DEFAULT_DATASET_PATH,
    labels_path: Path = DEFAULT_SAMPLE_PATH,
) -> dict[str, Any]:
    """Compare completed human labels against the self-authored dataset."""
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    by_id = {row["id"]: row for row in dataset}
    items = _extract_items(json.loads(labels_path.read_text(encoding="utf-8")))

    labeled_rows: list[tuple[dict[str, Any], dict[str, Any], tuple[str, bool, str | None]]] = []
    for item in items:
        item_id = item.get("id")
        if item_id not in by_id:
            raise ValueError(f"Unknown dataset id in human labels file: {item_id!r}")
        if not item.get("human_agent") and item.get("human_collaborate") is None:
            continue
        parsed = _validate_labeled_item(item)
        labeled_rows.append((by_id[item_id], item, parsed))

    if not labeled_rows:
        raise ValueError("No completed human labels found yet. Fill human_agent and human_collaborate first.")

    ref_agents = [ref["expected_agent"] for ref, _, _ in labeled_rows]
    hum_agents = [parsed[0] for _, _, parsed in labeled_rows]

    ref_collabs = [bool(ref.get("expected_collaborate", False)) for ref, _, _ in labeled_rows]
    hum_collabs = [parsed[1] for _, _, parsed in labeled_rows]

    ref_exact = [
        (ref["expected_agent"], bool(ref.get("expected_collaborate", False)), ref.get("expected_next_agent"))
        for ref, _, _ in labeled_rows
    ]
    hum_exact = [parsed for _, _, parsed in labeled_rows]

    disagreements = []
    for ref, item, parsed in labeled_rows:
        ref_tuple = (
            ref["expected_agent"],
            bool(ref.get("expected_collaborate", False)),
            ref.get("expected_next_agent"),
        )
        if ref_tuple != parsed:
            disagreements.append(
                {
                    "id": ref["id"],
                    "query": ref["query"],
                    "self_authored": list(ref_tuple),
                    "human": list(parsed),
                    "notes": item.get("notes", ""),
                }
            )

    n = len(labeled_rows)
    return {
        "total_sample_items": len(items),
        "labeled_items": n,
        "primary_agent_agreement": round(sum(a == b for a, b in zip(ref_agents, hum_agents, strict=True)) / n, 4),
        "primary_agent_kappa": cohens_kappa(ref_agents, hum_agents),
        "collaborate_agreement": round(sum(a == b for a, b in zip(ref_collabs, hum_collabs, strict=True)) / n, 4),
        "collaborate_kappa": cohens_kappa(ref_collabs, hum_collabs),
        "exact_route_agreement": round(sum(a == b for a, b in zip(ref_exact, hum_exact, strict=True)) / n, 4),
        "exact_route_kappa": cohens_kappa(ref_exact, hum_exact),
        "disagreements": disagreements,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate blind human-labeling sample or score agreement.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true", help="Write the blind 30-query sample file.")
    mode.add_argument("--score", action="store_true", help="Score completed human labels with Cohen's kappa.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET_PATH)
    parser.add_argument("--sample", type=Path, default=DEFAULT_SAMPLE_PATH)
    parser.add_argument("--size", type=int, default=DEFAULT_SAMPLE_SIZE)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args(argv)

    if args.generate:
        payload = generate_blind_sample(args.dataset, args.sample, sample_size=args.size, seed=args.seed)
        print(f"Wrote {len(payload['items'])} blind items to {args.sample} (seed={args.seed}).")
        return 0

    try:
        report = score_human_labels(args.dataset, args.sample)
    except ValueError as exc:
        print(f"Cannot score {args.sample}: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
