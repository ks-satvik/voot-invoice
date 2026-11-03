import argparse
import json
import time
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from app.providers.extraction import get_extraction_provider


@dataclass
class Counts:
    true_positive: int = 0
    false_positive: int = 0
    false_negative: int = 0


def _classification_metrics(expected: list[str], predicted: list[str]) -> dict:
    labels = sorted(set(expected) | set(predicted))
    per_label = {}
    for label in labels:
        counts = Counts(
            true_positive=sum(
                e == label and p == label for e, p in zip(expected, predicted, strict=True)
            ),
            false_positive=sum(
                e != label and p == label for e, p in zip(expected, predicted, strict=True)
            ),
            false_negative=sum(
                e == label and p != label for e, p in zip(expected, predicted, strict=True)
            ),
        )
        precision = counts.true_positive / max(1, counts.true_positive + counts.false_positive)
        recall = counts.true_positive / max(1, counts.true_positive + counts.false_negative)
        f1 = 2 * precision * recall / max(1e-12, precision + recall)
        per_label[label] = {"precision": precision, "recall": recall, "f1": f1}
    matrix = {
        actual: {
            predicted_label: sum(
                e == actual and p == predicted_label
                for e, p in zip(expected, predicted, strict=True)
            )
            for predicted_label in labels
        }
        for actual in labels
    }
    return {
        "accuracy": sum(e == p for e, p in zip(expected, predicted, strict=True))
        / max(1, len(expected)),
        "macro_f1": sum(item["f1"] for item in per_label.values()) / max(1, len(per_label)),
        "per_label": per_label,
        "confusion_matrix": matrix,
    }


def run(dataset_path: Path, output_path: Path) -> dict:
    provider = get_extraction_provider()
    records = [json.loads(line) for line in dataset_path.read_text().splitlines() if line.strip()]
    expected_types, predicted_types, predictions = [], [], []
    exact = defaultdict(lambda: [0, 0])
    numeric = defaultdict(lambda: [0, 0])
    for record in records:
        path = (dataset_path.parent / record["file"]).resolve()
        started = time.perf_counter()
        result = provider.extract(
            filename=path.name,
            content=path.read_bytes(),
            content_type=record["content_type"],
        )
        latency_ms = (time.perf_counter() - started) * 1000
        expected_types.append(record["expected"]["document_type"])
        predicted_types.append(result.document_type.value)
        for field in ("vendor_name", "invoice_number", "currency"):
            if field in record["expected"]:
                exact[field][1] += 1
                exact[field][0] += getattr(result, field) == record["expected"][field]
        for field in ("subtotal", "total_tax", "total_amount"):
            if field in record["expected"]:
                numeric[field][1] += 1
                actual = getattr(result, field)
                numeric[field][0] += actual is not None and abs(
                    actual - Decimal(record["expected"][field])
                ) <= Decimal("0.01")
        predictions.append(
            {
                "id": record["id"],
                "provider": result.provider,
                "model_id": result.provider_model_id,
                "latency_ms": latency_ms,
                "prediction": result.model_dump(mode="json"),
                "expected": record["expected"],
            }
        )
    report = {
        "dataset": str(dataset_path),
        "document_count": len(records),
        "provider": predictions[0]["provider"] if predictions else None,
        "classification": _classification_metrics(expected_types, predicted_types),
        "extraction_exact_match": {
            field: passed / total for field, (passed, total) in exact.items()
        },
        "numeric_accuracy_within_0_01": {
            field: passed / total for field, (passed, total) in numeric.items()
        },
        "mean_latency_ms": sum(item["latency_ms"] for item in predictions)
        / max(1, len(predictions)),
        "predictions": predictions,
        "limitations": ["Fixture-mode results do not measure Azure model quality."]
        if predictions and predictions[0]["provider"] == "demo_fixture"
        else [],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run reproducible VOOT document extraction evaluation"
    )
    parser.add_argument("--dataset", type=Path, default=Path("evaluation/dataset.jsonl"))
    parser.add_argument("--output", type=Path, default=Path("evaluation/results/latest.json"))
    args = parser.parse_args()
    report = run(args.dataset, args.output)
    print(
        json.dumps({key: value for key, value in report.items() if key != "predictions"}, indent=2)
    )


if __name__ == "__main__":
    main()
