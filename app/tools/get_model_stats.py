import pickle
import statistics
import sys
import textwrap
from math import ceil
from pathlib import Path

from app.utils import gcs


def write_model_stats_report():
    """Write a report for all stored models."""
    blobs = sorted(
        gcs.gcs_client.list_blobs(gcs.DATA_BUCKET, prefix=gcs.MODEL_PREFIX, match_glob="**.pkl"),
        key=lambda blob: blob.name,
    )
    if not blobs:
        raise ValueError(f"No models found in gs://{gcs.DATA_BUCKET}/{gcs.MODEL_PREFIX}")
    report = "\n\n--------------------\n\n".join(
        _format_model_stats(blob.name, blob.download_as_bytes())
        for blob in blobs
    )
    report_path = Path("model-stats.txt")
    with report_path.open("w", encoding="utf-8") as report_file:
        report_file.write(report + "\n")
    print(f"Model statistics report written to {report_path}")


def _format_model_stats(filename, model_data):
    model = pickle.loads(model_data)

    if not model:
        raise ValueError(f"Cannot compute statistics for empty model: {filename}")
    degrees = sorted(len(successors) for successors in model.values())
    transitions = sum(degrees)
    if not transitions:
        raise ValueError(f"Cannot compute statistics for model without transitions: {filename}")
    missing_transitions = sum(
        (*key[1:], successor) not in model
        for key, successors in model.items()
        for successor in successors
    )
    median = statistics.median(degrees)
    p90 = degrees[ceil(0.9 * len(degrees)) - 1]
    units = degrees.count(1) / len(degrees)
    mb_size = sys.getsizeof(model_data) / 10**6

    return textwrap.dedent(f"""\
            {filename.rsplit("/", 1)[-1].removesuffix(".pkl").replace("_", " ").capitalize()} model statistics
            Location: gs://{gcs.DATA_BUCKET}/{filename}
            Serialized size: {mb_size:,.2f} MB

            Structure
              Keys:                        {len(model):,}
              Distinct transitions:        {transitions:,}

            Branching (successors per key)
              Median:                      {median:g}
              90th percentile:             {p90:,} (nearest rank)
              Single-successor keys:       {units:.2%}

            Connectivity
              Transitions to missing keys: {missing_transitions:,} ({missing_transitions / transitions:.2%})""")