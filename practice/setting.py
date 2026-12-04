"""
setting.py
----------
Practice-session constants: file locations and what each practice block runs.
No file I/O at import time. Everything the participant sees (timing, keys,
language, window, first-choice mode) comes from the experiment's config/ modules.

Each practice block runs as one "original block" of the shared task code:
    practice block 0 → block index 0 (phase_1: competence visible, synergy hidden)
    practice block 1 → block index 1 (phase_2: synergy visible, competence hidden)
The index picks the block's phase (config.settings.BLOCK_PHASES) and its animals
(row group 0 / 1 of stimuli/competence.csv). Ranking domain, probe and competence
estimate domains are given here, not looked up in the experiment's schedules.

Both animal sets share one role-level table (roles A–D, as in the experiment):
    role   block 0   block 1    cooking  repairing  tennis
    A      bear      siba       2.0 L    8.0 H      5.0 M
    B      fox       panda      5.0 M    2.0 L      8.0 H
    C      rabbit    penguin    8.0 H    5.0 M      2.0 L
    D      cat       dog        2.5 L    5.5 M      7.5 H
    synergy  A+B 0.8 L, A+C 1.4 H, A+D 1.0 M, B+C 1.0 M, B+D 1.4 H, C+D 0.8 L
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Tuple

PRACTICE_DIR = Path(__file__).resolve().parent
IMG_DIR      = PRACTICE_DIR / "img"
STIMULI_DIR  = PRACTICE_DIR / "stimuli"
DATA_DIR     = PRACTICE_DIR / "data"   # every practice output goes under here

COMPETENCE_CSV     = STIMULI_DIR / "competence.csv"
SYNERGY_CSV        = STIMULI_DIR / "synergy.csv"
TRIAL_SCHEDULE_CSV = STIMULI_DIR / "trial_schedule.csv"

N_TRIALS   = 3        # team-selection trials per practice block
CHECKPOINT = 'end'    # one estimate, after the last trial (no middle estimate)

# Completion screen: shown this long, then the block ends on its own (no key needed)
DONE_DURATION_S = 3.0


@dataclass(frozen=True)
class PracticeBlock:
    number:         int                          # 0 / 1: --block and folder name (screen shows number + 1)
    block_index:    int                          # shared-code block index (phase, animal group)
    phase:          str                          # must equal config.settings.BLOCK_PHASES[block_index]
    ranking_domain: str
    probe:          Tuple[str, Tuple[str, ...], float]   # (kind, role codes, new value), one probe


PRACTICE_BLOCKS: Dict[int, PracticeBlock] = {
    # cooking baseline: bear+rabbit 14.0 > fox+rabbit 13.0 > fox+cat 10.5 > rabbit+cat 8.4 > bear+fox 5.6 > bear+cat 4.5
    # probe rabbit+cat synergy Low → High: rabbit+cat 14.7 moves 4th → 1st
    0: PracticeBlock(0, 0, 'phase_1', 'cooking',   ('synergy',    ('C', 'D'), 1.4)),
    # repairing baseline: siba+penguin 18.2 > siba+dog 13.5 > panda+dog 10.5 > penguin+dog 8.4 > siba+panda 8.0
    #                     > panda+penguin 7.0
    # probe siba repairing High → Low: panda+dog 10.5 becomes 1st, every siba team drops
    1: PracticeBlock(1, 1, 'phase_2', 'repairing', ('competence', ('A',),     2.0)),
}

# Competence estimate (practice block 1): one domain per role, keyed by block index
# like config.estimate.COMPETENCE_ESTIMATE_MAP.
#   siba cooking L, panda tennis H, penguin repairing M, dog repairing M
COMPETENCE_ESTIMATE_MAP = {
    1: {'A': 'cooking', 'B': 'tennis', 'C': 'repairing', 'D': 'repairing'},
}
