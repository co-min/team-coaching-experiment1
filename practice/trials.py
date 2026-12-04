"""
trials.py
---------
Fixed practice trial schedule (stimuli/trial_schedule.csv) and its startup checks.
No PsychoPy here, so the tests can import it without opening a window.

Each trial becomes the dict the shared trial loop expects (task.block.run_block_trials):
    {'domain': str, 'char_order': [up, down, right, left], 'forced_first': str}
"""

import csv
from pathlib import Path
from typing import Dict, List, Mapping, Sequence

from config.settings import BLOCK_PHASES, DOMAINS
from practice.setting import N_TRIALS, PracticeBlock

Trial = Dict[str, object]


def load_schedule(path: Path) -> Dict[int, List[Trial]]:
    """{practice block number: trials in order}."""
    with open(path, newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    schedules: Dict[int, List[Trial]] = {}
    for row in sorted(rows, key=lambda r: (int(r['practice_block']), int(r['trial']))):
        schedules.setdefault(int(row['practice_block']), []).append({
            'domain':       row['domain'].strip(),
            'char_order':   [animal.strip() for animal in row['char_order'].split('|')],
            'forced_first': row['forced_first'].strip(),
        })
    return schedules


def schedule_problems(schedules: Mapping[int, Sequence[Trial]], blocks: Mapping[int, PracticeBlock],
                      animal_groups: Sequence[Sequence[str]]) -> List[str]:
    """Every problem with the schedule or block config (empty list = valid)."""
    problems = []
    for number, block in sorted(blocks.items()):
        label = f"practice block {number}"
        if BLOCK_PHASES[block.block_index] != block.phase:
            problems.append(f"{label}: phase {block.phase}, but block index {block.block_index} "
                            f"is {BLOCK_PHASES[block.block_index]} in config.settings.BLOCK_PHASES")
        if block.block_index >= len(animal_groups):
            problems.append(f"{label}: no animal group {block.block_index} in the competence table")
            continue
        group = set(animal_groups[block.block_index])
        trials = schedules.get(number, [])
        if len(trials) != N_TRIALS:
            problems.append(f"{label}: {len(trials)} trials, expected {N_TRIALS}")
        for trial_number, trial in enumerate(trials, start=1):
            where = f"{label} trial {trial_number}"
            if trial['domain'] not in DOMAINS:
                problems.append(f"{where}: unknown domain {trial['domain']!r}")
            if sorted(trial['char_order']) != sorted(group):
                problems.append(f"{where}: char_order {trial['char_order']} is not the block's animals {sorted(group)}")
            if trial['forced_first'] not in group:
                problems.append(f"{where}: forced first {trial['forced_first']!r} is not one of the block's animals")
    for number in sorted(set(schedules) - set(blocks)):
        problems.append(f"schedule has trials for unknown practice block {number}")
    return problems
