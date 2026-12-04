"""
plot_whole_block.py
-------------------
OFFLINE: raw feedback scores across all six blocks, in the order the participant saw
them, drawn as one learning curve with each block coloured by phase (not imported by
the task).

    python -m analysis.learning_curve.plot_whole_block sub-1203
    python -m analysis.learning_curve.plot_whole_block 1203 --no-show
    python -m analysis.learning_curve.plot_whole_block sub-1203 --out some/dir

Reads data/<subject>/trials.csv and writes
data/analysis/learning_curve/<subject>/whole_blocks_curve_<subject>.png.

Blocks are ordered by presentation_pos (the order the participant saw them): the
`block` column holds the ORIGINAL block ID, which differs from the presentation order
in counterbalance group B (settings.BLOCK_ORDERS). Each block is drawn as its own
segment, so the line does not join the last trial of one block to the first of the
next (the animal group changes between blocks).
"""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

from analysis.learning_curve.plot_competence_block import COMPETENCE_PHASE
from analysis.learning_curve.plot_synergy_block import (
    DEFAULT_OUT_ROOT, SYNERGY_PHASE, load_trials, subject_dir_name,
)

# Same colours as the per-phase plots (plot_competence_block / plot_synergy_block)
PHASE_STYLE = {
    COMPETENCE_PHASE: ("competence-visible", "darkorange"),
    SYNERGY_PHASE:    ("synergy-visible", "steelblue"),
}


# --------------------------------------------------
# 1. Data preparation
# --------------------------------------------------

def order_all_blocks(df: pd.DataFrame) -> pd.DataFrame:
    """All blocks in presentation order, trial order preserved within each block,
    indexed with one continuous trial counter."""
    df = df.sort_values(["presentation_pos", "block_trial_id"]).reset_index(drop=True)
    df["trial_in_block"] = df.groupby("block").cumcount() + 1
    df["trial_index"] = range(1, len(df) + 1)
    return df


# --------------------------------------------------
# 2. Plot
# --------------------------------------------------

def plot_whole_curve(df: pd.DataFrame, subject: str, out_dir: Path, show: bool) -> Path:
    fig, ax = plt.subplots(figsize=(18, 5))

    blocks = df.groupby("block", sort=False).agg(
        start=("trial_index", "min"),
        end=("trial_index", "max"),
        pos=("presentation_pos", "first"),
        phase=("phase", "first"),
    )

    labelled = set()
    for block, row in blocks.iterrows():
        label, color = PHASE_STYLE[row.phase]
        block_df = df[df["block"] == block]

        # one segment per block; the legend gets one entry per phase
        ax.plot(
            block_df["trial_index"],
            block_df["feedback_score"],
            marker="o",
            linewidth=1.5,
            markersize=4,
            color=color,
            label=None if row.phase in labelled else label,
        )
        labelled.add(row.phase)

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
    # outside the axes so it never covers the last block's trace
    ax.legend(loc="upper left", bbox_to_anchor=(1.005, 1), fontsize=11)

    group = df["counterbalance_group"].iloc[0]
    fig.suptitle(
        f"{subject} · whole-task learning curve (group {group})",
        fontsize=16
    )
    plt.tight_layout()

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"whole_blocks_curve_{subject}.png"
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
        description="Plot raw feedback scores across all blocks, in presentation order, "
                    "as one learning curve coloured by phase."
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
    if df.empty:
        raise SystemExit(f"No trials for {subject}")

    df = order_all_blocks(df)
    print(f"Blocks (presentation order): {', '.join(df['block'].unique())}")

    plot_whole_curve(df, subject, out_dir, show=not args.no_show)


if __name__ == "__main__":
    main()
