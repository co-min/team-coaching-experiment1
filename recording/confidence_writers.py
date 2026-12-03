"""
confidence_writers.py
---------------------
Output file for the assessment-level confidence rating, next to the estimate and ranking outputs.

    {subject_dir}/
        confidence.csv    ← one row per rating (3 per block: middle estimate, end estimate, baseline ranking)

Each row is appended the moment its rating ends (confirmed, timed out, or aborted
with Esc). A baseline ranking that timed out gets a 'skipped' row instead (no
rating screen), so every block that reaches its ranking has exactly three rows.
estimates.csv / rankings.csv are not touched: join on assessment_id
(= estimates.csv estimate_id, or rankings.csv ranking_id).

Rows are plain dicts built by task/confidence/run.py (build_confidence_row).
Empty cells mean "not applicable": an estimate row has no ranking_* cells, a
ranking row has no trial_after / estimate_type / n_items_complete.

status
    complete  a point was confirmed: response 1–4, response_label, confirm_global filled
    timeout   CONFIDENCE_MAX_TIME ran out (off by default)
    aborted   Esc; the session stops after this row
    skipped   no rating was shown (skip_reason says why, e.g. 'baseline_timeout')
"""

from pathlib import Path
from typing import Any, Dict

from recording.ranking_writers import append_csv

CONFIDENCE_FIELDS = [
    # who / which rating
    "subject_id", "session_id", "counterbalance_group", "confidence_id", "assessment_kind", "assessment_id",
    "block_idx", "presentation_pos", "phase", "block_type", "checkpoint", "seq_in_block", "trial_after",
    # the assessment it is about
    "estimate_type", "n_items", "n_items_complete",
    "ranking_domain", "ranking_shown", "ranking_shown_animals",
    # participant's rating
    "status", "skip_reason", "response", "response_label", "response_rt", "first_press_rt", "n_presses",
    "selection_history", "onset_global", "confirm_global", "end_rt", "time_limit", "key_backend",
    "language", "timestamp",
]


def append_confidence_row(subject_dir: Path, row: Dict[str, Any]) -> None:
    """Append one rating's row to {subject_dir}/confidence.csv (header written on first use)."""
    subject_dir.mkdir(parents=True, exist_ok=True)
    append_csv(subject_dir / "confidence.csv", CONFIDENCE_FIELDS, [row])
