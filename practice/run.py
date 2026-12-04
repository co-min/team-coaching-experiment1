"""
run.py
------
The practice session (started by practice_main.py → practice/main.py) and one practice block, built from
the experiment's own block functions (task/block.py):

    practice intro → trials 1–3 with feedback (run_block_trials)
    → end estimate → confidence (run_block_estimate)
    → ranking intro → performance ranking → confidence → one counterfactual probe (run_block_ranking)
    → completion screen (DONE_DURATION_S, then the block ends on its own)

No accuracy criterion: every response is accepted and the block always runs to the end.
Esc ends the session on any screen, as in the experiment (the answers given so far are saved).

Each block run writes into its own new session folder (new_session_dir): every writer
that goes through recording.writers.get_subject_dir is pointed there.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from psychopy import core

from config import paths
from config import settings as S
from hardware.frame_marker import init_marker
from hardware.neon import NullNeonClient
from practice import setting as P
from practice.instructions import practice_done, practice_intro
from practice.trials import load_schedule, schedule_problems
from recording import writers
from recording.stimuli_loader import load_stimuli
from recording.writers import get_subject_dir, save_session_metadata
from task.block import BlockEnv, run_block_estimate, run_block_ranking, run_block_trials
from task.forced_first import BLOCK_TYPE, schedule_version
from task.ranking.assessments import ProbeCondition
from task.ranking.items import role_map
from task.screens.instructions import get_subject_info, show_instructions, show_message
from task.session import create_window
from task.visuals import VisualObjectFactory


# ── one block ─────────────────────────────────────────────────────────────────

def probe_conditions(block: P.PracticeBlock) -> list:
    """The block's single counterfactual probe as the ranking code's condition list."""
    kind, roles, value = block.probe
    return [ProbeCondition(kind, tuple(roles), value)]


def run_practice_block(env: BlockEnv, block: P.PracticeBlock, schedule: list) -> None:
    show_instructions(env.win, practice_intro(block.phase, block.number))

    cumulative = {'total': 0, 'phase': 0, **{d: 0 for d in S.DOMAINS}}
    # 3 trials: the experiment's estimate checkpoints (after 7 and 15) never fire here.
    run_block_trials(env, block.block_index, block.phase, schedule, cumulative,
                     presentation_pos=block.block_index)

    run_block_estimate(env, block.block_index, block.phase, P.CHECKPOINT, len(schedule),
                       presentation_pos=block.block_index, domain_map=P.COMPETENCE_ESTIMATE_MAP)

    run_block_ranking(env, block.block_index, block.block_index,
                      conditions=probe_conditions(block), domain=block.ranking_domain)

    show_message(env.win, practice_done(block.number), duration=P.DONE_DURATION_S)


# ── output ────────────────────────────────────────────────────────────────────

def new_session_dir(subject_id: str, number: int, root: Optional[Path] = None) -> Path:
    """Create and return the next free practice/data/sub-{id}/block-{NN}/ses-{NNN}/ (never an existing one)."""
    if root is None:
        root = P.DATA_DIR
    block_dir = root / f"sub-{subject_id}" / f"block-{number:02d}"
    block_dir.mkdir(parents=True, exist_ok=True)
    existing = [int(p.name[4:]) for p in block_dir.glob("ses-*") if p.name[4:].isdigit()]
    session = max(existing, default=0) + 1
    while True:
        session_dir = block_dir / f"ses-{session:03d}"
        try:
            session_dir.mkdir()        # fails if it exists, so nothing is ever overwritten
            return session_dir
        except FileExistsError:
            session += 1


def _save_practice_note(subject_dir: Path, block: P.PracticeBlock, stim, session_id: str, run_mode: str) -> None:
    """practice_run.json: what this practice block was, so the data is never mistaken for the experiment."""
    roles = role_map(stim.animal_groups[block.block_index], stim.char_code)
    kind, probe_roles, value = block.probe
    record = {
        "practice": True,
        "practice_block": block.number,
        "block_index": block.block_index,
        "phase": block.phase,
        "condition": BLOCK_TYPE[block.phase],
        "run_mode": run_mode,
        "session_id": session_id,
        "first_choice_mode": S.FIRST_CHOICE_MODE,
        "animals_by_role": roles,
        "n_trials": P.N_TRIALS,
        "estimate_checkpoint": P.CHECKPOINT,
        "ranking_domain": block.ranking_domain,
        "probe": {"kind": kind, "roles": list(probe_roles), "animals": [roles[r] for r in probe_roles],
                  "value": value, "domain": block.ranking_domain if kind == 'competence' else None},
        "competence_estimate_domains": P.COMPETENCE_ESTIMATE_MAP.get(block.block_index),
        "tables": {path.name: schedule_version(path)
                   for path in (P.COMPETENCE_CSV, P.SYNERGY_CSV, P.TRIAL_SCHEDULE_CSV)},
        "labjack": False,
        "neon": False,
    }
    subject_dir.mkdir(parents=True, exist_ok=True)
    with open(subject_dir / "practice_run.json", "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2, ensure_ascii=False)


# ── session ───────────────────────────────────────────────────────────────────

def _run_block(win, global_clock, factory, stim, schedules, subject_id: str, number: int, run_mode: str) -> Path:
    """Run one practice block into its own new session folder. Returns the subject folder."""
    block = P.PRACTICE_BLOCKS[number]
    writers.DATA_DIR = new_session_dir(subject_id, number)
    subject_dir = get_subject_dir(subject_id)
    session_id = datetime.now().strftime("%Y%m%dT%H%M%S")
    version = schedule_version(P.TRIAL_SCHEDULE_CSV)

    _save_practice_note(subject_dir, block, stim, session_id, run_mode)
    save_session_metadata(
        subject_id=subject_id, session_id=session_id,
        win_size=(int(win.size[0]), int(win.size[1])),
        mission_mode=4, win_fullscr=S.WINDOW_FULLSCR, monitor_name=S.MONITOR_NAME, frame_rate=S.FRAME_RATE,
        slot_info=factory.get_slot_info(), neon_recording_id=None,
        first_choice_mode=S.FIRST_CHOICE_MODE, schedule_version=version,
        counterbalance_group=None, block_order=[block.block_index],
    )
    env = BlockEnv(win=win, global_clock=global_clock, factory=factory, stim=stim,
                   subject_id=subject_id, handle=None, neon_client=NullNeonClient(),
                   schedule_version=version, session_id=session_id)
    run_practice_block(env, block, schedules[number])
    print(f"Practice block {number} saved: {subject_dir}")
    return subject_dir


def run_session(numbers: List[int], subject_id: Optional[str], run_mode: str) -> None:
    """Run the given practice blocks in order in one window, then close it and quit."""
    paths.ANIMAL_IMAGE_DIR = P.IMG_DIR          # before any animal stimulus is built
    stim = load_stimuli(P.COMPETENCE_CSV, P.SYNERGY_CSV)
    schedules = load_schedule(P.TRIAL_SCHEDULE_CSV)
    # Before the window opens: an invalid schedule or block config aborts here.
    problems = schedule_problems(schedules, P.PRACTICE_BLOCKS, stim.animal_groups)
    if problems:
        raise SystemExit("Practice schedule check failed:\n  " + "\n  ".join(problems))

    if not subject_id:
        subject_id = get_subject_info()["subject_id"]

    win = create_window()
    init_marker(win)
    global_clock = core.Clock()
    factory = VisualObjectFactory(win, stim.animal_groups, S.DOMAINS)

    for number in numbers:
        _run_block(win, global_clock, factory, stim, schedules, subject_id, number, run_mode)

    win.close()
    core.quit()
