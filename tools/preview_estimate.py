"""
Standalone preview of the attribute estimate (no learning trials, no hardware).

The estimate type comes from the block's phase (config/settings.py BLOCK_PHASES):
    phase_1 (competence visible) → Synergy estimate:    6 pairs
    phase_2 (synergy visible)    → Competence estimate: 4 animals, one domain each (COMPETENCE_ESTIMATE_MAP)
so the default --blocks 0,1 shows one of each.

For each requested block, each requested checkpoint runs in order (middle, then end),
each followed by its overall confidence rating (config/confidence.py CONFIDENCE_ENABLED).
With --with-ranking, the block's performance + counterfactual ranking follows the end
estimate, as in the planned block flow (placeholder probe conditions, see tools/preview_ranking.py).

Usage (from the project root)
-----------------------------
    python -m tools.preview_estimate                           # block 0 (synergy) + block 1 (competence), middle
    python -m tools.preview_estimate --blocks 1 --checkpoints middle,end
    python -m tools.preview_estimate --blocks 0 --checkpoints end --with-ranking
    python -m tools.preview_estimate --eng --fullscr

Keys: ← LOW, ↓ MEDIUM, → HIGH, Space confirm, Esc abort (config/estimate.py ESTIMATE_KEYS);
confidence: ← / → moves the highlight, Space confirm (config/confidence.py CONFIDENCE_KEYS).
Output: data/preview/sub-{id}/{session}/estimates.csv, confidence.csv (+ rankings.csv with --with-ranking).
After the run, the saved rows are printed with their true values (never shown on screen).
"""

import argparse
import csv
from datetime import datetime

from psychopy import core, monitors, visual

from config import settings as S
from config.estimate import ESTIMATE_CHECKPOINTS
from config.paths import DATA_DIR
from recording.stimuli_loader import load_stimuli


def _make_window(fullscr: bool) -> visual.Window:
    mon = monitors.Monitor("testMonitor")
    mon.setSizePix(S.WINDOW_SIZE)
    return visual.Window(size=S.WINDOW_SIZE, fullscr=fullscr, color=S.BACKGROUND_COLOR, colorSpace="hex",
                         units="pix", monitor=mon, allowGUI=True, winType="pyglet")


def _trial_after(checkpoint: str) -> int:
    """The learning-trial number a checkpoint follows in the real task (7 for 'middle', 15 for 'end')."""
    for trial_number, name in ESTIMATE_CHECKPOINTS.items():
        if name == checkpoint:
            return trial_number
    raise SystemExit(f"unknown checkpoint {checkpoint!r}; expected one of {sorted(ESTIMATE_CHECKPOINTS.values())}")


def _run_ranking(win, stim, subject_id, subject_dir, session_id, block_index) -> bool:
    """The block's performance + counterfactual ranking (intro included, Inference-matched Balanced conditions).
    Returns True if aborted with Esc."""
    from task.ranking.assessments import RankingEnv, run_block_rankings
    from task.ranking.inputs import KeySource
    from task.ranking.items import load_attributes

    env = RankingEnv(win=win, global_clock=core.Clock(), source=KeySource(), stim=stim,
                     attrs=load_attributes(stim.synergy), subject_id=subject_id, subject_dir=subject_dir,
                     session_id=session_id)
    return run_block_rankings(env, block_index, block_index).aborted


def _print_summary(subject_dir) -> None:
    """Print every saved estimate row, including the ground truth the participant never saw."""
    path = subject_dir / "estimates.csv"
    if not path.exists():
        print("No estimate rows saved.")
        return
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    print(f"\nSaved {len(rows)} estimate rows to {path}")
    print(f"{'estimate':12s} {'#':>2s} {'type':10s} {'domain':10s} {'item':6s} {'animals':16s} "
          f"{'status':9s} {'resp':5s} {'rt':>7s} {'true':>5s} {'level':5s} correct")
    for row in rows:
        if row['estimate_type'] == 'synergy':
            item = row['pair_id']
            animals = row['pair_animals']
        else:
            item = row['animal_id']
            animals = row['animal_name']
        print(f"{row['estimate_id']:12s} {row['presentation_order']:>2s} {row['estimate_type']:10s} "
              f"{row['domain'] or '-':10s} {item:6s} {animals:16s} {row['status']:9s} {row['response']:5s} "
              f"{row['response_rt']:>7.7s} {row['true_attribute_value']:>5s} {row['true_attribute_level']:5s} "
              f"{row['correct']}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("subject_id", nargs="?", default="preview")
    ap.add_argument("--blocks", default="0,1", help="comma-separated original block IDs (default 0,1)")
    ap.add_argument("--checkpoints", default="middle", help="comma-separated: middle, end (default middle)")
    ap.add_argument("--with-ranking", action="store_true",
                    help="after the 'end' estimate, run the block's ranking (placeholder probes)")
    ap.add_argument("--eng", action="store_true", help="English text")
    ap.add_argument("--fullscr", action="store_true")
    args = ap.parse_args()
    if args.eng:
        S.MODE_ENG = True

    block_indices = [int(b) for b in args.blocks.split(",")]
    checkpoints = [c.strip() for c in args.checkpoints.split(",")]
    for block_index in block_indices:
        if block_index < 0 or block_index >= len(S.BLOCK_PHASES):
            raise SystemExit(f"--blocks {block_index} outside 0–{len(S.BLOCK_PHASES) - 1}")
    for checkpoint in checkpoints:
        _trial_after(checkpoint)                 # stops here on an unknown name

    from task.estimate.items import estimate_type_for_phase
    from config.confidence import CONFIDENCE_ENABLED
    from task.estimate.run import make_estimate_env, run_estimate, run_estimate_confidence
    from task.screens.instructions import show_instructions

    stim = load_stimuli()
    session_id = datetime.now().strftime("%Y%m%dT%H%M%S")
    subject_dir = DATA_DIR / "preview" / f"sub-{args.subject_id}" / session_id

    win = _make_window(args.fullscr)
    env = make_estimate_env(win, core.Clock(), stim, args.subject_id, subject_dir, session_id)
    print(f"Key backend: {env.source.backend}")

    try:
        for block_index in block_indices:
            phase = S.BLOCK_PHASES[block_index]
            estimate_type = estimate_type_for_phase(phase)
            for checkpoint in checkpoints:
                trial_after = _trial_after(checkpoint)
                show_instructions(win, f"[Preview] block {block_index} — {phase} — {estimate_type} estimate\n"
                                       f"{checkpoint} (after trial {trial_after})\n"
                                       f"{', '.join(stim.animal_groups[block_index])}\n\n"
                                       f"(learning trials skipped)\n\n[Space]", advance_key='space')
                result = run_estimate(env, block_index, phase, checkpoint, trial_after)
                if result.aborted:
                    return
                if CONFIDENCE_ENABLED and run_estimate_confidence(env, result, block_index, phase,
                                                                  trial_after).aborted:
                    return
                if checkpoint == 'end' and args.with_ranking:
                    if _run_ranking(win, stim, args.subject_id, subject_dir, session_id, block_index):
                        return
    finally:
        win.close()
        _print_summary(subject_dir)
        core.quit()


if __name__ == "__main__":
    main()
