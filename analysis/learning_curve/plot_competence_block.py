"""
plot_competence_block.py
------------------------
OFFLINE: raw feedback scores across the competence-visible (phase_1) blocks, drawn as
one continuous learning curve (not imported by the task).

    python -m analysis.learning_curve.plot_competence_block sub-1203
    python -m analysis.learning_curve.plot_competence_block 1203 --no-show
    python -m analysis.learning_curve.plot_competence_block sub-1203 --out some/dir

Reads data/<subject>/trials.csv and writes
data/analysis/learning_curve/<subject>/competence_blocks_curve_<subject>.png.

Blocks are taken by phase, not by a fixed block list, and ordered by presentation_pos
(the order the participant saw them): the `block` column holds the ORIGINAL block ID,
which differs from the presentation order in counterbalance group B
(settings.BLOCK_ORDERS). Group A: block_0 → block_2 → block_4;
group B: block_0 → block_4 → block_2.
"""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

from analysis.learning_curve.plot_synergy_block import (
    DEFAULT_OUT_ROOT, load_trials, subject_dir_name,
)

COMPETENCE_PHASE = "phase_1"   # competence-visible blocks (config/estimate.py, config/ranking.py)


# --------------------------------------------------
# 1. Data preparation
# --------------------------------------------------

def select_competence_blocks(df: pd.DataFrame) -> pd.DataFrame:
    """Keep the competence-visible blocks in presentation order, trial order preserved
    within each block, and index them with one continuous trial counter."""
    df = df[df["phase"] == COMPETENCE_PHASE]
    df = df.sort_values(["presentation_pos", "block_trial_id"]).reset_index(drop=True)
    df["trial_in_block"] = df.groupby("block").cumcount() + 1
    df["trial_index"] = range(1, len(df) + 1)
    return df


# --------------------------------------------------
# 2. Plot
# --------------------------------------------------

def plot_competence_curve(df: pd.DataFrame, subject: str, out_dir: Path, show: bool) -> Path:
    fig, ax = plt.subplots(figsize=(14, 5))

    ax.plot(
        df["trial_index"],
        df["feedback_score"],
        marker="o",
        linewidth=1.5,
        markersize=4,
        color="darkorange",
    )

    # Block boundaries, in the order blocks appear in the concatenated data
    blocks = df.groupby("block", sort=False).agg(
        start=("trial_index", "min"),
        end=("trial_index", "max"),
        pos=("presentation_pos", "first"),
    )

    for block, row in blocks.iterrows():
        # vertical dashed line marking the start of a new block
        if row.start > 1:
            ax.axvline(
                row.start - 0.5,
                color="gray", linestyle="--", linewidth=1, alpha=0.7
            )

        # block label above the trace: number shown to the participant, original ID below
        ax.text(
            (row.start + row.end) / 2, 1.02,
            f"Block {row.pos + 1}\n({block})",
            transform=ax.get_xaxis_transform(),
            ha="center", va="bottom", fontsize=12
        )

    ax.set_xlabel("Trial", fontsize=14)
    ax.set_ylabel("Feedback score", fontsize=14)
    ax.set_xlim(0.5, len(df) + 0.5)
    ax.grid(True, alpha=0.3)

    order = " → ".join(str(p + 1) for p in blocks["pos"])
    fig.suptitle(
        f"{subject} · competence-visible learning curve (Block {order})",
        fontsize=16
    )
    plt.tight_layout()

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"competence_blocks_curve_{subject}.png"
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"Saved {out_path}")

    if show:
        plt.show()
    plt.close(fig)
    return out_path


# --------------------------------------------------
# 3. Run
# --------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Plot raw feedback scores across the competence-visible (phase_1) blocks "
                    "as one continuous learning curve."
    )
    parser.add_argument("subject", help="Subject ID, e.g. sub-1203 or 1203")
    parser.add_argument("--out", type=Path, default=None,
                        help="Output directory (default: data/analysis/learning_curve/<subject>)")
    parser.add_argument("--no-show", action="store_true", help="Save only, do not open a window")
    args = parser.parse_args()

    subject = subject_dir_name(args.subject)
    out_dir = args.out or DEFAULT_OUT_ROOT / subject

    df = load_trials(subject)
    print(f"Subject: {subject}")
    print(f"Number of trials: {len(df)}")

    df = select_competence_blocks(df)
    if df.empty:
        raise SystemExit(f"No {COMPETENCE_PHASE} trials for {subject}")
    print(f"Competence-visible trials: {len(df)} ({', '.join(df['block'].unique())})")

    plot_competence_curve(df, subject, out_dir, show=not args.no_show)


if __name__ == "__main__":
    main()
