# Evaluation methodology

VOOT's evaluation command reads a versioned JSON Lines manifest, runs the configured extraction provider, and writes raw normalized predictions alongside expected labels and aggregate metrics. The command is:

```bash
EXTRACTION_PROVIDER=demo_fixture PYTHONPATH=backend backend/.venv/bin/python -m app.evaluation.cli \
  --dataset evaluation/dataset.jsonl \
  --output evaluation/results/latest.json
```

The committed dataset currently contains one generated, non-sensitive invoice used to verify the evaluation pipeline. It is project-generated and does not represent real-world document diversity. Fixture results test reproducibility and metric computation only; they must not be interpreted as Azure model quality.

Classification output includes accuracy, per-class precision and recall, macro F1, and a confusion matrix. Extraction output includes exact match for normalized text fields and numeric accuracy within an absolute `0.01` tolerance. Each prediction records provider, model identifier when available, expected labels, normalized output, and observed wall-clock inference latency.

Live Azure evaluation requires an appropriately licensed, representative invoice and receipt dataset plus configured Azure credentials. Until that run occurs, Azure quality, cost, latency distribution, and failure rates are unavailable. Future datasets must record source, license, document type distribution, language, scan quality, and known sampling bias. Sensitive customer invoices must not be committed.

