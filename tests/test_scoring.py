"""
Scoring-pipeline tests: optimal score, achievement rate, and which sessions the
ending leaderboard ranks (no window needed).

    python -m unittest tests.test_scoring -v

Sessions are written with the real trial writers into a temporary data folder:
a "new" file has the optimal_feedback_score column, a "pilot" file is the same
session without it (the format of data recorded before the column existed).
"""

import copy
import csv
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import recording.writers as writers
import task.screens.ending as ending
from config import settings as S
from recording.scoring import (
    achievement_rate, load_leaderboard, optimal_score, read_trials, row_optimal_score,
    session_problems, trial_score,
)
from recording.stimuli_loader import load_stimuli, pair_key
from task.forced_first import attach_forced_first
from task.schedule import generate_block_schedules

N_TRIALS = S.N_TRIALS_PER_BLOCK * len(S.BLOCK_PHASES)


def _best_partner(stim, domain, codes, first):
    return max((c for c in codes if c != first), key=lambda c: trial_score(stim, first, c, domain))


def _worst_partner(stim, domain, codes, first):
    return min((c for c in codes if c != first), key=lambda c: trial_score(stim, first, c, domain))


class ScoringBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stim = load_stimuli()
        cls.schedules = generate_block_schedules(cls.stim.animal_groups)
        attach_forced_first(cls.schedules, cls.stim.animal_groups, cls.stim.char_code)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        patcher = mock.patch.object(writers, 'DATA_DIR', self.data_dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._tmp.cleanup)

    def write_session(self, subject_id, pick=_best_partner, stim=None, legacy=False, n_trials=None):
        """One forced-mode session through build_trial_record / append_trial_row.

        pick(stim, domain, codes, first) → second code. legacy=True drops the
        optimal_feedback_score column, as in files recorded before it existed.
        """
        stim = stim or self.stim
        written = 0
        for block_id, schedule in enumerate(self.schedules):
            phase = S.BLOCK_PHASES[block_id]
            for trial_index, info in enumerate(schedule):
                if n_trials is not None and written == n_trials:
                    return self.trials_csv(subject_id)
                domain, order = info['domain'], info['char_order']
                codes = [stim.char_code[a] for a in order]
                first = stim.char_code[info['forced_first']]
                second = pick(stim, domain, codes, first)
                record = writers.build_trial_record(
                    subject_id=subject_id, block_i=block_id, phase=phase, domain=domain,
                    trial_id=trial_index, stim_pair_id=f"block{block_id}_{phase}_t{trial_index:02d}",
                    char_order=order, char_code=stim.char_code,
                    result={'choice1': first, 'choice2': second, 'rt1': None, 'rt2': 1.0},
                    feedback_score=trial_score(stim, first, second, domain),
                    optimal_feedback_score=optimal_score(stim, domain, codes, first),
                    first_choice_mode='forced', forced_first_animal=info['forced_first'],
                )
                writers.append_trial_row(subject_id, record)
                written += 1
        if legacy:
            self._drop_column(self.trials_csv(subject_id), 'optimal_feedback_score')
        return self.trials_csv(subject_id)

    def trials_csv(self, subject_id):
        return self.data_dir / f'sub-{subject_id}' / 'trials.csv'

    @staticmethod
    def _drop_column(path, column):
        rows = read_trials(path)
        fields = [f for f in rows[0] if f != column]
        with open(path, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
            w.writeheader()
            w.writerows(rows)

    @staticmethod
    def _rewrite(path, edit):
        rows = read_trials(path)
        edit(rows)
        with open(path, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


class TestOptimalScore(ScoringBase):
    def test_free_mode_is_best_pair_of_the_table(self):
        codes = sorted({c for pair in self.stim.scores for c in pair})
        for domain in S.DOMAINS:
            self.assertEqual(optimal_score(self.stim, domain, codes),
                             max(s[domain] for s in self.stim.scores.values()))

    def test_forced_mode_is_best_pair_with_the_forced_animal(self):
        n_below_max = 0
        for schedule in self.schedules:
            for info in schedule:
                domain = info['domain']
                codes = [self.stim.char_code[a] for a in info['char_order']]
                first = self.stim.char_code[info['forced_first']]
                expected = max(self.stim.scores[pair_key(first, c)][domain] for c in codes if c != first)
                got = optimal_score(self.stim, domain, codes, first)
                self.assertEqual(got, expected)
                self.assertLessEqual(got, optimal_score(self.stim, domain, codes))
                n_below_max += got < optimal_score(self.stim, domain, codes)
        # the reason for a per-trial optimum: a fixed "perfect = table max" rule is unreachable here
        self.assertGreater(n_below_max, 0)

    def test_row_optimal_matches_the_logged_column(self):
        for row in read_trials(self.write_session('001')):
            self.assertEqual(row_optimal_score(self.stim, row), float(row['optimal_feedback_score']))

    def test_row_without_forced_code_is_free_mode(self):
        row = read_trials(self.write_session('001', n_trials=1))[0]
        codes = [self.stim.char_code[row[f'layout_{s}']] for s in ('up', 'down', 'right', 'left')]
        for free in ({**row, 'forced_first_code': ''}, {k: v for k, v in row.items() if k != 'forced_first_code'}):
            self.assertEqual(row_optimal_score(self.stim, free), optimal_score(self.stim, row['domain'], codes))


class TestAchievementRate(ScoringBase):
    def test_best_choices_score_one_even_below_table_max(self):
        rows = read_trials(self.write_session('001'))
        self.assertEqual(achievement_rate(self.stim, rows), 1.0)
        table_max = max(s[d] for s in self.stim.scores.values() for d in S.DOMAINS)
        self.assertTrue(any(float(r['feedback_score']) < table_max for r in rows))

    def test_worst_choices(self):
        rows = read_trials(self.write_session('001', pick=_worst_partner))
        # worst == best only when the forced animal's three pairs tie, which the rank table never does
        self.assertEqual(achievement_rate(self.stim, rows), 0.0)

    def test_responded_trials_only(self):
        path = self.write_session('001')

        def time_out_first_half(rows):
            for r in rows[:N_TRIALS // 2]:
                r.update(response_made='False', choice1_code='', choice2_code='', feedback_score='')
        self._rewrite(path, time_out_first_half)
        self.assertEqual(achievement_rate(self.stim, read_trials(path)), 1.0)
        self.assertEqual(achievement_rate(self.stim, []), 0.0)

    def test_pilot_and_new_files_score_the_same(self):
        new = read_trials(self.write_session('001', pick=_worst_partner))
        legacy = read_trials(self.write_session('002', pick=_worst_partner, legacy=True))
        self.assertNotIn('optimal_feedback_score', legacy[0])
        self.assertEqual(achievement_rate(self.stim, new), achievement_rate(self.stim, legacy))

    def test_no_hardcoded_maximum(self):
        """Doubling every score changes nothing: the optimum comes from the table, not a constant."""
        doubled = copy.copy(self.stim)
        doubled.scores = {p: {d: v * 2 for d, v in s.items()} for p, s in self.stim.scores.items()}
        rows = read_trials(self.write_session('001', stim=doubled))
        self.assertEqual(achievement_rate(doubled, rows), 1.0)
        self.assertEqual(session_problems(doubled, rows, N_TRIALS), [])
        # the same file against the original table is rejected, not mis-scored
        self.assertTrue(session_problems(self.stim, rows, N_TRIALS))


class TestSessionProblems(ScoringBase):
    def test_complete_sessions_pass(self):
        for subject, legacy in (('001', False), ('002', True)):
            self.assertEqual(session_problems(self.stim, read_trials(self.write_session(subject, legacy=legacy)),
                                              N_TRIALS), [])

    def test_incomplete(self):
        rows = read_trials(self.write_session('001', n_trials=17))
        self.assertIn(f"17 trials, expected {N_TRIALS}", session_problems(self.stim, rows, N_TRIALS))
        self.assertEqual(session_problems(self.stim, [], N_TRIALS), ['no trials'])

    def test_duplicate_rows(self):
        rows = read_trials(self.write_session('001'))
        rows[-1] = dict(rows[0])
        self.assertIn("duplicate (block, trial_id) rows", session_problems(self.stim, rows, N_TRIALS))

    def test_score_from_another_table(self):
        rows = read_trials(self.write_session('001'))
        rows[3]['feedback_score'] = str(float(rows[3]['feedback_score']) + 5)
        self.assertTrue(any('score table' in p for p in session_problems(self.stim, rows, N_TRIALS)))

    def test_stored_optimal_disagrees(self):
        rows = read_trials(self.write_session('001'))
        rows[0]['optimal_feedback_score'] = '999'
        self.assertTrue(any('optimal_feedback_score' in p for p in session_problems(self.stim, rows, N_TRIALS)))

    def test_unknown_animal(self):
        rows = read_trials(self.write_session('001'))
        rows[0]['layout_up'] = 'unicorn'
        self.assertTrue(any('cannot recompute' in p for p in session_problems(self.stim, rows, N_TRIALS)))

    def test_choice1_not_forced(self):
        rows = read_trials(self.write_session('001'))
        rows[0]['choice1_code'] = next(c for c in 'ABCD' if c not in (rows[0]['forced_first_code'],
                                                                         rows[0]['choice2_code']))
        rows[0]['feedback_score'] = str(trial_score(self.stim, rows[0]['choice1_code'],
                                                    rows[0]['choice2_code'], rows[0]['domain']))
        self.assertTrue(any('not the forced' in p for p in session_problems(self.stim, rows, N_TRIALS)))

    def test_missing_column(self):
        rows = [{k: v for k, v in r.items() if k != 'layout_left'} for r in read_trials(self.write_session('001'))]
        self.assertEqual(session_problems(self.stim, rows, N_TRIALS), ['missing columns: layout_left'])


class TestLeaderboard(ScoringBase):
    def test_includes_complete_compatible_sessions_only(self):
        self.write_session('new', pick=_worst_partner)
        self.write_session('pilot', legacy=True)
        self.write_session('partial', n_trials=17)
        bad = self.write_session('other_table')
        self._rewrite(bad, lambda rows: rows[0].update(feedback_score='15'))
        (self.data_dir / 'sub-archive.zip').write_bytes(b'')     # a zipped copy next to the folder
        (self.data_dir / 'sub-empty').mkdir()

        board = {e['subject_id']: e['accuracy'] for e in load_leaderboard(self.stim, self.data_dir, N_TRIALS)}
        self.assertEqual(board, {'new': 0.0, 'pilot': 1.0})

    def test_ending_uses_the_same_pipeline(self):
        self.write_session('pilot', legacy=True)
        self.write_session('me', pick=_worst_partner)
        others = ending._load_all_accuracies(self.data_dir, self.stim, 'me')
        self.assertEqual(others, [{'subject_id': 'pilot', 'accuracy': 1.0}])
        self.assertEqual(ending._accuracy_of(self.trials_csv('me'), self.stim),
                         achievement_rate(self.stim, read_trials(self.trials_csv('me'))))
        self.assertEqual(ending._accuracy_of(self.trials_csv('nobody'), self.stim), 0.0)


if __name__ == '__main__':
    unittest.main()
