"""
Team-managing task — standalone practice session, started by practice_main.py (task familiarization, not inference accuracy).

    python practice_main.py --block 0      practice block 0 only (competence visible, synergy hidden)
    python practice_main.py --block 1      practice block 1 only (synergy visible, competence hidden)
    python practice_main.py --block all    block 0 → completion screen → block 1 → completion screen
    add --subject 001 to skip the subject dialog

Each block: intro → 3 team-selection trials with feedback → estimate → confidence
→ performance ranking → confidence → one counterfactual probe → completion screen
(shown for a few seconds). The program then closes the window and exits by itself; it never starts another block on its
own (except with --block all) or the main experiment.

Practice-specific animals, tables, schedule and outputs all live in practice/.
LabJack and Neon are never connected. Language, window, timing, keys and
first-choice mode are the experiment's (config/settings.py). Esc quits on any screen.

Output, one new session folder per block run (never overwritten):
    practice/data/sub-{id}/block-{NN}/ses-{NNN}/sub-{id}/
        practice_run.json, session_metadata.json, summary.json, trials.csv, frames.csv,
        estimates.csv, confidence.csv, rankings.csv, ranking_events.csv, rankings/*.json,
        block_{i}/{phase}/{domain}/{trial}/{metadata.json, frame_log.csv}
The inner sub-{id}/ is the folder the experiment's writers always create.

The session itself is practice/run.py. It is imported only after the arguments are
parsed: importing PsychoPy parses sys.argv too and would answer --help itself.
"""

import argparse
from typing import List, Optional

from practice.setting import PRACTICE_BLOCKS


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="python practice_main.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--block", required=True, choices=["0", "1", "all"], help="practice block to run")
    ap.add_argument("--subject", help="subject ID (default: ask with the experiment's subject dialog)")
    return ap.parse_args(argv)


def block_numbers(choice: str) -> List[int]:
    if choice == "all":
        return sorted(PRACTICE_BLOCKS)
    return [int(choice)]


def main(argv: Optional[List[str]] = None) -> None:
    args = parse_args(argv)
    from practice.run import run_session
    run_session(block_numbers(args.block), args.subject, run_mode=args.block)


if __name__ == "__main__":
    main()
