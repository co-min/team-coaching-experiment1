"""
Whole-session flow test: main.main() for one group A and one group B subject.

    python -m unittest tests.test_experiment_flow -v

Every block runs as in the experiment:
    phase instruction → trials 1–7 → middle estimate → confidence → trials 8–15 → end estimate
    → confidence → performance ranking → confidence → probe 1 → reset to the baseline → probe 2
    → next block
The estimate, confidence and ranking screens are the real ones, driven by scripted key presses
(ScriptedSource). The learning trials are fake (no response, so no feedback screen):
tests/test_trial_flow.py runs real trials. Instruction screens show one frame and
do not wait for a key; ITIs are skipped.

Opens a window on screen 0 for ~1 min. Nothing is sent to hardware: send_trigger is
replaced by a recorder (which also notes whether it ran inside a flip) and Neon is a
fake client. Output goes to a temporary folder.
"""

import csv
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from psychopy import visual

import hardware.events as hw_events
import main as main_mod
import recording.writers as writers
import task.block as block_mod
import task.estimate.run as estimate_run
import task.ranking.assessments as assessments
from config import confidence as C
from config import estimate as E
from config import ranking as R
from config import settings as S
from config.ranking import PERFORMANCE_RANKING_DOMAINS, PROBE_CONDITIONS
from hardware import labjack
from recording.stimuli_loader import load_stimuli
from task.estimate.items import estimate_type_for_phase
from task.estimate.run import EstimateEnv
from task.ranking.assessments import RankingEnv
from task.ranking.inputs import ScriptedSource
from task.ranking.items import Change, load_attributes, pair_items, true_values
from task.ranking.schedule import probe_order, saved_ranking_problems
from task.schedule import block_order, counterbalance_group

STIM = load_stimuli()
ATTRS = load_attributes(STIM.synergy)
SUBJECTS = {'A': '901', 'B': '902'}          # odd ID → group A, even → group B


def _script(*keys, t0=0.1, dt=0.05):
    """[(rt, key), ...] at t0, t0+dt, ..."""
    return [(round(t0 + i * dt, 3), key) for i, key in enumerate(keys)]


ESTIMATE_ANSWER = _script('down', 'space')
CONTINUE = _script('space')
CONFIDENCE_ANSWER = _script('left', 'right', 'space')    # changes its mind: 2 → 3
# baseline: place top-to-bottom, submit / probe 1: move the 2nd team to the top / probe 2: submit unchanged
RANKING_SCRIPTS = [_script(*(['space'] * 6), 'return'), CONTINUE,
                   _script('down', 'space', 'up', 'space', 'return'),
                   CONTINUE, CONTINUE, _script('return')]


def _read_csv(path):
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(f))


def _ttl_kind(code):
    """'block' / 'estimate' / 'ranking' / None for a LabJack code."""
    if code in (labjack.TRIG_P1_BLOCK_START, labjack.TRIG_P2_BLOCK_START):
        return 'block'
    if 151 <= code <= 182:
        return 'estimate'                                    # incl. the estimate confidence (153–156)
    if 11 <= code <= 32:
        return 'ranking'                                     # incl. the baseline confidence (25–28)
    return None


def _runs(values):
    """Consecutive duplicates collapsed: [a, a, b, a] → [a, b, a]."""
    out = []
    for value in values:
        if not out or out[-1] != value:
            out.append(value)
    return out


class FakeNeon:
    session_id = recording_id = None

    def __init__(self):
        self.names = []
        self.event_log = []
        self.closed = False

    def call_on_flip(self, win, names, **meta):
        win.callOnFlip(self.enqueue_events, names, metadata=meta)

    def enqueue_events(self, names, metadata=None):
        self.names += [names] if isinstance(names, str) else list(names)

    def close(self, flush_timeout_s=5.0):
        self.closed = True
        return True


class TestWholeSession(unittest.TestCase):

    def _run_main(self, tmp, group):
        subject_id = SUBJECTS[group]
        self.assertEqual(counterbalance_group(subject_id), group)
        win = visual.Window(size=(1000, 700), fullscr=False, units='pix', color=S.BACKGROUND_COLOR,
                            colorSpace='hex', screen=0, winType='pyglet', allowGUI=True)
        flips = {'n': 0, 'in_flip': False}
        real_flip = win.flip

        def counting_flip(*args, **kwargs):
            flips['n'] += 1
            flips['in_flip'] = True
            try:
                return real_flip(*args, **kwargs)
            finally:
                flips['in_flip'] = False

        win.flip = counting_flip
        neon = FakeNeon()
        ttl = []
        log = {'instructions': 0, 'ending': None}

        def record_ttl(handle, code, *args, **kwargs):
            ttl.append({'code': code, 'in_flip': flips['in_flip']})

        def fake_trial(win, clock, frame_log, factory, stim, domain, char_order, handle,
                       neon_client=None, forced_first=None):
            return None                                      # no response → no feedback screen

        def one_frame_instructions(win, text, advance_key='space'):
            log['instructions'] += 1
            win.flip()

        def scripted_estimate_env(win, global_clock, stim, subject_id, subject_dir, session_id=None,
                                  lj_handle=None, neon=None, counterbalance_group=None):
            return EstimateEnv(win=win, global_clock=global_clock,
                               source=ScriptedSource([ESTIMATE_ANSWER] * 12, key_map=E.ESTIMATE_KEYS),
                               stim=stim, attrs=ATTRS, subject_id=subject_id, subject_dir=subject_dir,
                               session_id=session_id, lj_handle=lj_handle, neon=neon,
                               counterbalance_group=counterbalance_group,
                               confidence_source=ScriptedSource([CONFIDENCE_ANSWER], key_map=C.CONFIDENCE_KEYS))

        def scripted_ranking_env(win, global_clock, stim, subject_id, subject_dir, session_id=None,
                                 lj_handle=None, neon=None, counterbalance_group=None):
            return RankingEnv(win=win, global_clock=global_clock, source=ScriptedSource(RANKING_SCRIPTS),
                              stim=stim, attrs=ATTRS, subject_id=subject_id, subject_dir=subject_dir,
                              session_id=session_id, counterbalance_group=counterbalance_group,
                              lj_handle=lj_handle, neon=neon,
                              confidence_source=ScriptedSource([CONFIDENCE_ANSWER], key_map=C.CONFIDENCE_KEYS))

        def fake_ending(win, subject_id, total, stim, **kwargs):
            log['ending'] = (subject_id, total)

        ctx = SimpleNamespace(subject_id=subject_id, session_id='S', win=win, handle=None, neon_client=neon,
                              neon_recording_id=None, counterbalance_group=group)
        with mock.patch.object(writers, 'DATA_DIR', Path(tmp)), \
             mock.patch.object(hw_events, 'send_trigger', record_ttl), \
             mock.patch.object(main_mod, 'start_session', return_value=ctx), \
             mock.patch.object(main_mod, 'show_instructions', one_frame_instructions), \
             mock.patch.object(estimate_run, 'show_instructions', one_frame_instructions), \
             mock.patch.object(assessments, 'show_instructions', one_frame_instructions), \
             mock.patch.dict(block_mod.TRIAL_RUNNERS, {'phase_1': fake_trial, 'phase_2': fake_trial}), \
             mock.patch.object(block_mod, 'run_gaussian_iti', lambda *a, **k: None), \
             mock.patch.object(block_mod, 'make_estimate_env', scripted_estimate_env), \
             mock.patch.object(block_mod, 'make_ranking_env', scripted_ranking_env), \
             mock.patch.object(E, 'CONFIRM_FEEDBACK_S', 0.0), \
             mock.patch.object(R, 'CONFIRM_FEEDBACK_S', 0.0), \
             mock.patch.object(C, 'CONFIRM_FEEDBACK_S', 0.0), \
             mock.patch.object(C, 'CONFIDENCE_ENABLED', True), \
             mock.patch.object(main_mod, 'run_ending', fake_ending), \
             mock.patch.object(main_mod.core, 'quit') as quit_mock:
            main_mod.main()
        quit_mock.assert_called_once()                       # reached the normal end, not an Esc quit
        self.assertTrue(neon.closed)
        return Path(tmp) / f'sub-{subject_id}', ttl, neon.names, log

    def test_both_groups(self):
        for group in ('A', 'B'):
            with self.subTest(group=group), tempfile.TemporaryDirectory() as tmp:
                subject_dir, ttl, names, log = self._run_main(tmp, group)
                order = block_order(group)
                self.assertEqual(log['ending'], (SUBJECTS[group], 0))
                self._check_ttl(ttl, order)
                self._check_neon(names, order)
                self._check_rankings(subject_dir, order, group)
                self._check_estimates_and_trials(subject_dir, order, group)
                self._check_confidence(subject_dir, order, group)

    # ── checks ────────────────────────────────────────────────────────────────

    def _check_ttl(self, ttl, order):
        codes = [e['code'] for e in ttl]
        self.assertEqual(codes[0], labjack.TRIG_TASK_START)
        # each block: block start → estimate codes (middle + end) → ranking codes
        kinds = _runs([_ttl_kind(code) for code in codes[1:]])
        self.assertEqual(kinds, ['block', 'estimate', 'ranking'] * len(order))

        ranking_codes = [code for code in codes if _ttl_kind(code) == 'ranking']
        expected = []
        for block_id in order:
            p = 1 if S.BLOCK_PHASES[block_id] == 'phase_1' else 2
            start, baseline, change, reset, revised, confirm, end = (10 + p, 12 + p, 14 + p, 16 + p, 20 + p,
                                                                     22 + p, 30 + p)
            confidence_onset, confidence_confirm = 24 + p, 26 + p
            expected += [start, baseline, confirm, confidence_onset, confidence_confirm,
                         change, revised, confirm, reset, change, revised, confirm, end]
        self.assertEqual(ranking_codes, expected)

        # every estimate: … END → confidence onset → confidence confirm
        estimate_codes = [code for code in codes if _ttl_kind(code) == 'estimate']
        ends = [i for i, code in enumerate(estimate_codes) if code in (181, 182)]
        self.assertEqual(len(ends), 2 * len(order))
        for i in ends:
            p = estimate_codes[i] - 180
            self.assertEqual(estimate_codes[i:i + 3], [180 + p, 152 + p, 154 + p])
        self.assertEqual(sum(code in (153, 154) for code in codes), 2 * len(order))

        # screen onsets go out on a flip; confirms and ends right after the key press, between flips
        for e in ttl:
            if _ttl_kind(e['code']) == 'ranking':
                self.assertEqual(e['in_flip'], e['code'] not in (23, 24, 27, 28, 31, 32), e)
            elif e['code'] in (153, 154, 155, 156):
                self.assertEqual(e['in_flip'], e['code'] in (153, 154), e)

    def _check_neon(self, names, order):
        for position, block_id in enumerate(order):
            p = 1 if S.BLOCK_PHASES[block_id] == 'phase_1' else 2
            prefix = f'P{p}_BLOCK_{block_id:02d}_RANKING'
            # both probes change the block's inferred attribute; the probe number keeps the labels apart
            first, second = (kind.upper() for kind, *_ in PROBE_CONDITIONS[block_id])
            self.assertEqual(first, R.PROBE_KIND_BY_PHASE[S.BLOCK_PHASES[block_id]].upper())
            self.assertEqual(first, second)
            expected = [f'{prefix}_START', f'{prefix}_BASELINE_ONSET', f'{prefix}_BASELINE_CONFIRM',
                        f'{prefix}_BASELINE_CONFIDENCE_ONSET', f'{prefix}_BASELINE_CONFIDENCE_3_CONFIRM',
                        f'{prefix}_PROBE1_{first}_CHANGE_ONSET', f'{prefix}_PROBE1_{first}_ONSET',
                        f'{prefix}_PROBE1_{first}_CONFIRM',
                        f'{prefix}_RESET_ONSET',
                        f'{prefix}_PROBE2_{second}_CHANGE_ONSET', f'{prefix}_PROBE2_{second}_ONSET',
                        f'{prefix}_PROBE2_{second}_CONFIRM',
                        f'{prefix}_END_COMPLETE']
            self.assertEqual([n for n in names if n.startswith(prefix)], expected)

            # each estimate: END → its confidence (a separate segment)
            for checkpoint in ('MIDDLE', 'END'):
                estimate = f'P{p}_BLOCK_{block_id:02d}_ESTIMATE_{checkpoint}'
                end = names.index(f'{estimate}_END_COMPLETE')
                self.assertEqual(names[end + 1:end + 3], [f'{estimate}_CONFIDENCE_ONSET',
                                                          f'{estimate}_CONFIDENCE_3_CONFIRM'])

            # the ranking sits between this block's end estimate (+ confidence) and the next block's start
            end_confidence = names.index(f'P{p}_BLOCK_{block_id:02d}_ESTIMATE_END_CONFIDENCE_3_CONFIRM')
            self.assertLess(end_confidence, names.index(f'{prefix}_START'))
            if position + 1 < len(order):
                next_id = order[position + 1]
                next_p = 1 if S.BLOCK_PHASES[next_id] == 'phase_1' else 2
                self.assertLess(names.index(f'{prefix}_END_COMPLETE'),
                                names.index(f'P{next_p}_BLOCK_{next_id:02d}_START'))

    def _check_rankings(self, subject_dir, order, group):
        rows = _read_csv(subject_dir / 'rankings.csv')
        self.assertEqual(len(rows), 3 * len(order))
        self.assertEqual(saved_ranking_problems(rows, PERFORMANCE_RANKING_DOMAINS, S.BLOCK_PHASES, PROBE_CONDITIONS),
                         [])
        by_id = {row['ranking_id']: row for row in rows}
        self.assertEqual(len(by_id), len(rows))                     # no probe overwrote another
        self.assertEqual([row['ranking_id'] for row in rows][::3], [f'b{b}_baseline' for b in order])

        for position, block_id in enumerate(order):
            baseline = by_id[f'b{block_id}_baseline']
            self.assertEqual(baseline['probe_order'], '>'.join(probe_order(block_id)))
            probes = [by_id[f'b{block_id}_probe{pos}_{kind}']
                      for pos, (kind, *_) in enumerate(PROBE_CONDITIONS[block_id], 1)]
            for row in [baseline] + probes:
                self.assertEqual((row['status'], row['counterbalance_group'], row['presentation_pos'],
                                  row['domain'], row['phase']),
                                 ('complete', group, str(position), PERFORMANCE_RANKING_DOMAINS[block_id],
                                  S.BLOCK_PHASES[block_id]))
                for field in ('onset_global', 'confirm_rt', 'confirm_global', 'spearman_true'):
                    self.assertNotEqual(row[field], '', (row['ranking_id'], field))
            domain = PERFORMANCE_RANKING_DOMAINS[block_id]
            items = pair_items(STIM.animal_groups[block_id], STIM.char_code)
            for row, (kind, roles, value) in zip(probes, PROBE_CONDITIONS[block_id]):
                self.assertEqual((row['change_kind'], row['change_roles'], float(row['change_value'])),
                                 (kind, '+'.join(roles), value))
                # shared baseline: both probes start from the participant's own baseline
                self.assertEqual(row['initial_ranking'], baseline['final_ranking'])
                # and from the original attributes: the truth is this change alone
                change = Change(kind, roles, value, domain if kind == 'competence' else None)
                truth = true_values(ATTRS.with_change(change), items, domain)
                self.assertEqual(row['true_values'], ';'.join(f'{k}:{v}' for k, v in truth.items()))
                self.assertTrue((subject_dir / 'rankings' / f"{row['ranking_id']}.json").exists())
            self.assertEqual(probes[0]['changed'], 'True')
            self.assertEqual((probes[1]['changed'], probes[1]['final_ranking']), ('False', baseline['final_ranking']))
            self.assertEqual((probes[0]['reset_rt'] == '', probes[1]['reset_rt'] == ''), (True, False))
            self.assertTrue((subject_dir / 'rankings' / f'b{block_id}_baseline.json').exists())

        events = _read_csv(subject_dir / 'ranking_events.csv')
        self.assertEqual({e['ranking_id'] for e in events}, set(by_id))

    def _check_estimates_and_trials(self, subject_dir, order, group):
        estimates = _read_csv(subject_dir / 'estimates.csv')
        seen = []
        for row in estimates:
            key = (row['block_idx'], row['checkpoint'])
            if not seen or seen[-1] != key:
                seen.append(key)
        self.assertEqual(seen, [(str(b), c) for b in order for c in ('middle', 'end')])
        for row in estimates:
            block_id = int(row['block_idx'])
            self.assertEqual((row['presentation_pos'], row['counterbalance_group'], row['estimate_type'],
                              row['status']),
                             (str(order.index(block_id)), group, estimate_type_for_phase(S.BLOCK_PHASES[block_id]),
                              'complete'))

        trials = _read_csv(subject_dir / 'trials.csv')
        self.assertEqual(len(trials), len(order) * S.N_TRIALS_PER_BLOCK)
        self.assertEqual(_runs([row['block'] for row in trials]), [f'block_{b}' for b in order])


    def _check_confidence(self, subject_dir, order, group):
        rows = _read_csv(subject_dir / 'confidence.csv')
        self.assertEqual(len(rows), 3 * len(order))                       # 18: three per block
        self.assertEqual([(row['block_idx'], row['checkpoint'], row['seq_in_block']) for row in rows],
                         [(str(b), c, str(n)) for b in order for n, c in enumerate(('middle', 'end', 'baseline'), 1)])
        rankings = {row['ranking_id']: row for row in _read_csv(subject_dir / 'rankings.csv')}
        for row in rows:
            block_id = int(row['block_idx'])
            self.assertEqual((row['status'], row['response'], row['response_label'], row['n_presses'],
                              row['presentation_pos'], row['counterbalance_group'], row['phase']),
                             ('complete', '3', 'moderately', '2', str(order.index(block_id)), group,
                              S.BLOCK_PHASES[block_id]))
            self.assertEqual(row['selection_history'], '2@0.1000;3@0.1500')
            self.assertAlmostEqual(float(row['confirm_global']),
                                   float(row['onset_global']) + float(row['response_rt']), places=4)
            if row['checkpoint'] == 'baseline':
                self.assertEqual((row['assessment_kind'], row['assessment_id'], row['trial_after']),
                                 ('ranking', f'b{block_id}_baseline', ''))
                self.assertEqual(row['ranking_shown'], rankings[f'b{block_id}_baseline']['final_ranking'])
            else:
                self.assertEqual((row['assessment_kind'], row['assessment_id'], row['trial_after']),
                                 ('estimate', f"b{block_id}_{row['checkpoint']}",
                                  '7' if row['checkpoint'] == 'middle' else str(S.N_TRIALS_PER_BLOCK)))
                self.assertEqual(row['n_items'], row['n_items_complete'])
                self.assertEqual(row['ranking_shown'], '')


if __name__ == '__main__':
    unittest.main()
