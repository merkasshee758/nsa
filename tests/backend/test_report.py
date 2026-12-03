import json
import subprocess
from pathlib import Path

from app import report

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
USVI_SHAPE = FIXTURES / "usvi-shape-sample.json"
ROOT = Path(__file__).resolve().parents[2]


def test_report_counts_on_the_usvi_shaped_sample() -> None:
    result = report.analyse(json.loads(USVI_SHAPE.read_text(encoding="utf-8")))
    assert result["listings"] == 3
    assert result["stats"]["no price on this listing"] == 2
    assert result["obvious"]["no price on this listing"] == 1          # the cottage has exactly one price rule
    assert result["stats"]["no villa, car or boat added"] == 1  # the Cottage now links to its building
    assert result["obvious"]["no villa, car or boat added"] == 0            # the cottage now links to its building
    assert result["stats"]["no cancellation policy on this listing"] == 2
    assert result["obvious"]["no cancellation policy on this listing"] == 0
    assert result["stats"]["rule_ids naming a rule that is not in the workspace"] == 1
    assert result["stats"]["composition naming a resource that is not in the workspace"] == 1


def test_report_prints_a_plain_table() -> None:
    result = report.analyse(json.loads(USVI_SHAPE.read_text(encoding="utf-8")))
    text = report.format_table(result)
    assert "Listings in file: 3" in text
    assert "no price on this listing" in text and "no villa, car or boat added" in text
    assert "Missing link" in text.splitlines()[2]


def test_make_report_runs_from_the_project_root() -> None:
    completed = subprocess.run(["make", "report", f"FILE={USVI_SHAPE}"], cwd=ROOT,
                               capture_output=True, text=True, check=True)
    assert "Listings in file: 3" in completed.stdout


def test_score_section_counts_ready_and_buckets() -> None:
    summary = report.score_report(FIXTURES / "scoring-cases.json", photo_sources=("example.com",))
    assert summary["listings"] == 4 and summary["ready"] == 1
    buckets = dict(summary["buckets"])
    assert buckets["75 to 99%"] == 1   # the complete stay scores 85
    assert buckets["0 to 24%"] == 2
    top = dict(summary["top_missing"])
    assert top["No price yet"] == 3
    assert len(summary["top_missing"]) <= 10
