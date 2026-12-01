"""Measure representative supplied images against the deployed AWS pipeline."""

import hashlib
import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

from smoke_test import upload_and_wait


def main():
    root = Path(__file__).resolve().parents[2]
    results = []
    for filename in ("test004.jpg", "test012.jpg", "Pi7_Tool_test004.jpg"):
        data = (root / "image-test" / filename).read_bytes()
        for run in range(1, 4):
            result = upload_and_wait(data, filename, "image/jpeg")
            result.update({
                "run": run, "file_bytes": len(data),
                "file_mib": round(len(data) / 1024 / 1024, 3),
                "sha256": hashlib.sha256(data).hexdigest(),
            })
            results.append(result)
            print(json.dumps(result, ensure_ascii=False), flush=True)
    summaries = []
    for filename in dict.fromkeys(item["filename"] for item in results):
        rows = [item for item in results if item["filename"] == filename]
        summaries.append({
            "filename": filename, "samples": len(rows), "file_mib": rows[0]["file_mib"],
            "mean_function_ms": round(statistics.mean(item["function_duration_ms"] for item in rows), 2),
            "mean_end_to_end_seconds": round(statistics.mean(item["end_to_end_seconds"] for item in rows), 3),
            "min_end_to_end_seconds": min(item["end_to_end_seconds"] for item in rows),
            "max_end_to_end_seconds": max(item["end_to_end_seconds"] for item in rows),
        })
    report = {
        "tested_at": datetime.now(timezone.utc).isoformat(),
        "method": "Sequential runs. End-to-end includes URL issuance, upload, polling and downloading all three JPEG outputs for verification.",
        "results": results, "summaries": summaries,
    }
    Path(__file__).with_name("benchmark-results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    print(json.dumps(summaries, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
