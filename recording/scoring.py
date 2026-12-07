"""
scoring.py
----------
One scoring pipeline for the trials, trials.csv and the ending leaderboard.

    trial score    the pair's score for the trial's domain (mission), from the
                   StimulusSet score table (domain rank × 10, see compute_scores)
    optimal score  the best trial score still reachable on that trial: the best
                   pair among the trial's four animals that contains the forced
                   first animal (forced mode), or any pair (free mode)
    achievement    trials whose score reached their optimal score / responded trials

The optimal score is always recomputed from a trials.csv row (domain, layout_*,
forced_first_code) and the score table, so sessions recorded before the
optimal_feedback_score column existed are scored exactly like new ones. The
stored column is only checked against the recomputed value (session_problems);
it is never used as the score itself.

No psychopy import, so tools and tests can use it without a window.
"""

import csv
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from recording.stimuli_loader import StimulusSet, pair_key

_SLOT_NAMES = ('up', 'down', 'right', 'left')   # trials.csv layout_* columns

# Columns the recomputation needs; sessions missing any of them are incompatible.
# forced_first_code is not required: a file without it predates forced mode (free trials).
REQUIRED_COLUMNS = (
    'block', 'trial_id', 'domain', 'response_made', 'choice1_code', 'choice2_code',
    'feedback_score', *(f'layout_{s}' for s in _SLOT_NAMES),
)


# ── per trial ─────────────────────────────────────────────────────────────────

def trial_score(stim: StimulusSet, code1: str, code2: str, domain: str) -> float:
    """Score of the team code1 + code2 in this domain (0 for a pair not in the table)."""
    return stim.scores.get(pair_key(code1, code2), {}).get(domain, 0)


def optimal_score(stim: StimulusSet, domain: str, codes: Sequence[str],
                  forced_first_code: Optional[str] = None) -> float:
    """Best trial score reachable from these animal codes.

    forced_first_code: the assigned first animal (forced mode) — only its pairs count;
    None → free mode, every pair of the trial's animals counts.
    """
    firsts = [forced_first_code] if forced_first_code else list(codes)
    return max(trial_score(stim, a, b, domain) for a in firsts for b in codes if b != a)


def _responded(row: Dict[str, str]) -> bool:
    return row.get('response_made') in ('True', '1')


def row_optimal_score(stim: StimulusSet, row: Dict[str, str]) -> float:
    """optimal_score for one trials.csv row. KeyError if a layout animal is not in the tables."""
    codes = [stim.char_code[row[f'layout_{s}']] for s in _SLOT_NAMES]
    return optimal_score(stim, row['domain'], codes, row.get('forced_first_code') or None)


# ── per session ───────────────────────────────────────────────────────────────

def read_trials(trials_csv: Path) -> Optional[List[Dict[str, str]]]:
    """trials.csv rows, or None if the file is missing or unreadable."""
    try:
        with open(trials_csv, newline='', encoding='utf-8') as f:
            return list(csv.DictReader(f))
    except (OSError, csv.Error, UnicodeDecodeError):
        return None


def achievement_rate(stim: StimulusSet, rows: Sequence[Dict[str, str]]) -> float:
    """Trials that reached their optimal score / responded trials (0.0 with no response)."""
    responded = [r for r in rows if _responded(r)]
    if not responded:
        return 0.0
    hits = sum(1 for r in responded if float(r['feedback_score']) >= row_optimal_score(stim, r))
    return hits / len(responded)


def session_problems(stim: StimulusSet, rows: Sequence[Dict[str, str]], n_trials: int) -> List[str]:
    """Why this session cannot be ranked (empty list = complete and compatible).

    Complete   : exactly n_trials rows, one per (block, trial_id).
    Compatible : the current tables know every animal, each recorded feedback_score
                 is what the current score table gives for the recorded choices, a
                 forced trial's first choice is the forced animal, and a stored
                 optimal_feedback_score (newer sessions) equals the recomputed one.
    """
    if not rows:
        return ['no trials']
    missing = [c for c in REQUIRED_COLUMNS if c not in rows[0]]
    if missing:
        return [f"missing columns: {', '.join(missing)}"]

    problems: List[str] = []
    if len(rows) != n_trials:
        problems.append(f"{len(rows)} trials, expected {n_trials}")
    if len({(r['block'], r['trial_id']) for r in rows}) != len(rows):
        problems.append("duplicate (block, trial_id) rows")

    for r in rows:
        trial = f"{r['block']} trial {r['trial_id']}"
        try:
            optimum = row_optimal_score(stim, r)
        except (KeyError, ValueError) as e:
            problems.append(f"{trial}: cannot recompute the optimal score ({e!r})")
            continue
        stored = r.get('optimal_feedback_score')
        if stored and float(stored) != optimum:
            problems.append(f"{trial}: optimal_feedback_score {stored} != recomputed {optimum:g}")
        if not _responded(r):
            continue
        forced_code = r.get('forced_first_code')
        if forced_code and r['choice1_code'] != forced_code:
            problems.append(f"{trial}: choice 1 {r['choice1_code']} is not the forced {forced_code}")
        try:
            recorded = float(r['feedback_score'])
        except ValueError:
            problems.append(f"{trial}: feedback_score {r['feedback_score']!r} is not a number")
            continue
        expected = trial_score(stim, r['choice1_code'], r['choice2_code'], r['domain'])
        if recorded != expected:
            problems.append(f"{trial}: feedback_score {recorded:g} != score table {expected:g}")
    return problems


def load_leaderboard(stim: StimulusSet, data_dir: Path, n_trials: int,
                     exclude: Sequence[str] = ()) -> List[Dict[str, object]]:
    """[{'subject_id', 'accuracy'}] for every complete, compatible data_dir/sub-*/trials.csv.

    exclude: subject IDs to skip (the current subject, whom the caller adds itself).
    """
    entries = []
    for sub_dir in sorted(data_dir.glob('sub-*')):
        subject_id = sub_dir.name.removeprefix('sub-')
        if not sub_dir.is_dir() or subject_id in exclude:
            continue
        rows = read_trials(sub_dir / 'trials.csv')
        if rows is None or session_problems(stim, rows, n_trials):
            continue
        entries.append({'subject_id': subject_id, 'accuracy': achievement_rate(stim, rows)})
    return entries
