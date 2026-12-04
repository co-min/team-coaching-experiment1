"""
Assessment-level confidence rating tests (task/confidence).

    python -m unittest tests.test_confidence -v

The first classes need no window: keys and wording, LabJack codes / Neon labels,
and where the rating sits in run_block_estimate.
The Screen classes open a small PsychoPy window and answer with scripted keys:
    estimate  … last answer → estimate END → confidence onset (next flip) → confirm
    ranking   baseline confirm → confidence (ranking still drawn) → probe 1
and check that the onset TTL, the Neon onset, onset_global and the rt clock all
belong to the rating's first flip.
The whole session (18 ratings, both groups) is in tests/test_experiment_flow.py.
"""

import csv
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from psychopy import core, visual

import hardware.events as hw_events
import task.block as block_mod
from config import confidence as C
from config import estimate as E
from config import ranking as R
from config import settings as S
from config.strings import t
from recording.confidence_writers import CONFIDENCE_FIELDS
from recording.estimate_writers import ESTIMATE_FIELDS
from recording.stimuli_loader import load_stimuli
from task.estimate.run import EstimateEnv, run_estimate, run_estimate_confidence
from task.ranking.assessments import RankingEnv, run_block_rankings
from task.ranking.inputs import KeySource, ScriptedSource, action_map
from task.ranking.items import load_attributes
from task.ranking.view import RankingView

STIM = load_stimuli()
ATTRS = load_attributes(STIM.synergy)
SYNERGY_BLOCK = S.BLOCK_PHASES.index('phase_1')       # 6 synergy questions


def _script(*keys, t0=0.1, dt=0.05):
    """[(rt, key), ...] at t0, t0+dt, ..."""
    return [(round(t0 + i * dt, 3), key) for i, key in enumerate(keys)]


def _read_csv(path):
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(f))


CONTINUE = _script('space')
BASELINE_KEYS = _script(*(['space'] * 6), 'return')
PROBES = [CONTINUE, _script('return'), CONTINUE, CONTINUE, _script('return')]   # change, revised, reset, change, revised


# ── no window ─────────────────────────────────────────────────────────────────

class TestConfig(unittest.TestCase):
    def test_keys(self):
        actions = action_map(C.CONFIDENCE_KEYS)
        self.assertEqual(actions, {'left': 'left', 'right': 'right', 'space': 'confirm', 'escape': 'quit'})
        self.assertEqual(C.CONFIDENCE_START, {'left': '2', 'right': '3'})
        self.assertEqual(C.CONFIDENCE_LEVELS, ('1', '2', '3', '4'))
        self.assertEqual(set(C.CONFIDENCE_LABELS), set(C.CONFIDENCE_LEVELS))

    def test_defaults(self):
        self.assertTrue(C.CONFIDENCE_ENABLED)
        self.assertIsNone(C.CONFIDENCE_MAX_TIME)

    def test_wording(self):
        expected = {
            'en': ['How confident are you in your estimates overall?', 'How confident are you in your ranking?',
                   'Not at all confident', 'Slightly confident', 'Moderately confident', 'Very confident'],
            'ko': ['방금 추정한 답변 전반에 대해 얼마나 확신하나요?', '방금 정한 순위에 대해 얼마나 확신하나요?',
                   '전혀 확신이 없다', '약간 확신이 있다', '어느 정도 확신이 있다', '매우 확신이 있다'],
        }
        keys = ['confidence_question_estimate', 'confidence_question_ranking'] + [
            f'confidence_level_{level}' for level in C.CONFIDENCE_LEVELS]
        for lang, texts in expected.items():
            with mock.patch.object(S, 'MODE_ENG', lang == 'en'):
                self.assertEqual([t(key) for key in keys], texts)


class FakeWin:
    """Just enough of a window for callOnFlip: callbacks run (in order) on the next flip()."""

    def __init__(self):
        self._callbacks = []

    def callOnFlip(self, function, *args, **kwargs):
        self._callbacks.append((function, args, kwargs))

    def flip(self):
        callbacks, self._callbacks = self._callbacks, []
        for function, args, kwargs in callbacks:
            function(*args, **kwargs)


class RecordingNeon:
    """Records Neon events with where_now() at the moment they are queued."""

    def __init__(self, where_now=lambda: (0, False)):
        self.where_now = where_now
        self.events = []

    def call_on_flip(self, win, names, **meta):
        win.callOnFlip(self.enqueue_events, names, metadata=meta)

    def enqueue_events(self, names, metadata=None):
        flip_number, in_flip = self.where_now()
        for name in [names] if isinstance(names, str) else names:
            self.events.append({'name': name, 'flip': flip_number, 'in_flip': in_flip, 'meta': metadata or {}})

    def names(self):
        return [e['name'] for e in self.events]


class TestEventCodes(unittest.TestCase):
    def test_codes(self):
        self.assertEqual(hw_events._CONFIDENCE_ONSET_TRIG, {'estimate': {1: 153, 2: 154}, 'ranking': {1: 25, 2: 26}})
        self.assertEqual(hw_events._CONFIDENCE_CONFIRM_TRIG,
                         {'estimate': {1: 155, 2: 156}, 'ranking': {1: 27, 2: 28}})
        # uniqueness against every other code: tests/test_ranking.py test_every_ttl_code_is_unique

    def test_labels(self):
        ttl, neon, win = [], RecordingNeon(), FakeWin()
        with mock.patch.object(hw_events, 'send_trigger', lambda handle, code, *a, **k: ttl.append(code)):
            hw_events.callonflip_confidence_onset(win, neon, None, 'estimate', 2, 3, 'end')
            self.assertEqual((ttl, neon.names()), ([], []))  # nothing before the flip
            win.flip()
            hw_events.on_confidence_confirm(neon, None, 'estimate', 2, 3, 'end', '4')
            hw_events.callonflip_confidence_onset(win, neon, None, 'ranking', 1, 0, 'baseline')
            win.flip()
            hw_events.on_confidence_no_response(neon, 'ranking', 1, 0, 'baseline', 'timeout')
            hw_events.on_confidence_no_response(neon, 'ranking', 1, 0, 'baseline', 'aborted')
        self.assertEqual(ttl, [154, 156, 25])                  # no TTL without a confirm
        self.assertEqual(neon.names(), [
            'P2_BLOCK_03_ESTIMATE_END_CONFIDENCE_ONSET',
            'P2_BLOCK_03_ESTIMATE_END_CONFIDENCE_4_CONFIRM',
            'P1_BLOCK_00_RANKING_BASELINE_CONFIDENCE_ONSET',
            'P1_BLOCK_00_RANKING_BASELINE_CONFIDENCE_TIMEOUT',
            'P1_BLOCK_00_RANKING_BASELINE_CONFIDENCE_ABORTED',
        ])
        self.assertEqual({e['meta'].get('task_type') for e in neon.events}, {'confidence'})


class TestBlockEstimateFlow(unittest.TestCase):
    """run_block_estimate: estimate (incl. its END) → rating; separate statuses."""

    def run_block_estimate(self, estimate_aborted=False, confidence_status='complete', enabled=True):
        log = []
        env = SimpleNamespace(win=mock.Mock(), global_clock=None, stim=STIM, subject_id='x', session_id='S',
                              handle='LJ', neon_client='NEON', counterbalance_group='A')

        def fake_view(win):
            log.append('view')
            return 'VIEW'

        def fake_estimate(estimate_env, block_index, phase, checkpoint, trial_after, presentation_pos=None):
            log.append('estimate')
            return SimpleNamespace(aborted=estimate_aborted)

        def fake_confidence(estimate_env, result, block_index, phase, trial_after, presentation_pos=None,
                            view=None):
            log.append(('confidence', block_index, phase, trial_after, presentation_pos, view))
            return SimpleNamespace(aborted=confidence_status == 'aborted')

        with mock.patch.object(C, 'CONFIDENCE_ENABLED', enabled), \
             mock.patch.object(block_mod, 'make_estimate_env', lambda *a, **k: 'ENV'), \
             mock.patch.object(block_mod, 'make_estimate_confidence_view', fake_view), \
             mock.patch.object(block_mod, 'run_estimate', fake_estimate), \
             mock.patch.object(block_mod, 'run_estimate_confidence', fake_confidence), \
             mock.patch.object(block_mod.core, 'quit') as quit_mock:
            block_mod.run_block_estimate(env, 4, 'phase_1', 'middle', 7, presentation_pos=2)
        return log, quit_mock.called

    def test_view_built_first_then_estimate_then_rating(self):
        log, quit_called = self.run_block_estimate()
        self.assertEqual(log, ['view', 'estimate', ('confidence', 4, 'phase_1', 7, 2, 'VIEW')])
        self.assertFalse(quit_called)

    def test_esc_in_the_estimate_skips_the_rating(self):
        log, quit_called = self.run_block_estimate(estimate_aborted=True)
        self.assertEqual(log, ['view', 'estimate'])
        self.assertTrue(quit_called)

    def test_esc_in_the_rating_ends_the_session(self):
        log, quit_called = self.run_block_estimate(confidence_status='aborted')
        self.assertEqual(len(log), 3)
        self.assertTrue(quit_called)

    def test_disabled(self):
        log, quit_called = self.run_block_estimate(enabled=False)
        self.assertEqual(log, ['estimate'])
        self.assertFalse(quit_called)


class FakeKeyboard:
    """PsychoPy Keyboard stand-in: press() puts a key in the buffer at the current clock time."""

    def __init__(self):
        self.clock = core.Clock()
        self.buffer = []

    def press(self, name):
        self.buffer.append(SimpleNamespace(name=name, rt=self.clock.getTime()))

    def clearEvents(self):
        self.buffer = []

    def getKeys(self, waitRelease=False):
        keys, self.buffer = self.buffer, []
        return keys

    def getBackend(self):
        return 'fake'


class TestNoCarryOver(unittest.TestCase):
    def test_keys_before_the_first_flip_are_dropped(self):
        keyboard, win = FakeKeyboard(), FakeWin()
        source = KeySource(C.CONFIDENCE_KEYS, keyboard=keyboard)
        keyboard.press('space')                  # e.g. still pressing during the estimate / ranking
        source.start(win)
        keyboard.press('right')                  # after start, before the rating is on screen
        win.flip()                               # the rating's first flip
        self.assertEqual(source.poll(), [])
        keyboard.press('left')
        self.assertEqual([(p.key, p.action) for p in source.poll()], [('left', 'left')])


# ── with a window ─────────────────────────────────────────────────────────────

class ScreenBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.win = visual.Window(size=(1000, 700), fullscr=False, units='pix', color=S.BACKGROUND_COLOR,
                                colorSpace='hex', screen=0, winType='pyglet', allowGUI=True)

    @classmethod
    def tearDownClass(cls):
        cls.win.close()

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.clock = core.Clock()
        for module, name, value in ((E, 'CONFIRM_FEEDBACK_S', 0.0), (R, 'CONFIRM_FEEDBACK_S', 0.0),
                                    (C, 'CONFIRM_FEEDBACK_S', 0.0), (C, 'CONFIDENCE_ENABLED', True)):
            patcher = mock.patch.object(module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

        # Count flips, remember whether code runs inside one, and the global time around each flip.
        self.n_flips, self.in_flip, self.flip_times = 0, False, {}
        real_flip = self.win.flip

        def counting_flip(*args, **kwargs):
            self.n_flips += 1
            before = self.clock.getTime()
            self.in_flip = True
            try:
                return real_flip(*args, **kwargs)
            finally:
                self.in_flip = False
                self.flip_times[self.n_flips] = (before, self.clock.getTime())

        self.win.flip = counting_flip
        self.addCleanup(delattr, self.win, 'flip')

        self.ttl = []
        patcher = mock.patch.object(hw_events, 'send_trigger',
                                    lambda handle, code, *a, **k: self.ttl.append(
                                        {'code': code, 'flip': self.n_flips, 'in_flip': self.in_flip}))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.neon = RecordingNeon(lambda: (self.n_flips, self.in_flip))

    def confidence_source(self, *scripts, on_start=None):
        """ScriptedSource that also records the flip on which its rt clock starts."""
        test = self
        source = ScriptedSource(scripts, key_map=C.CONFIDENCE_KEYS)
        source.clock_flips = []
        real_start = source.start

        def start(win):
            if on_start:
                on_start()
            real_start(win)
            win.callOnFlip(lambda: source.clock_flips.append(test.n_flips))

        source.start = start
        return source

    def codes(self):
        return [e['code'] for e in self.ttl]

    def rows(self, name='confidence.csv'):
        path = self.tmp / name
        return _read_csv(path) if path.exists() else []

    def assert_onset_on_one_flip(self, onset_code, row, source):
        """Onset TTL, Neon onset, onset_global and the rt clock all belong to the rating's first flip."""
        onset = [e for e in self.ttl if e['code'] == onset_code]
        self.assertEqual(len(onset), 1)
        flip = onset[0]['flip']
        self.assertTrue(onset[0]['in_flip'])
        neon_onset = [e for e in self.neon.events if e['name'].endswith('_CONFIDENCE_ONSET')]
        self.assertEqual([(e['flip'], e['in_flip']) for e in neon_onset], [(flip, True)])
        self.assertEqual(source.clock_flips, [flip])
        before, after = self.flip_times[flip]
        self.assertTrue(before <= float(row['onset_global']) <= after + 1e-4, (before, row['onset_global'], after))
        return flip


class TestEstimateConfidenceScreen(ScreenBase):
    def estimate_env(self, answers, confidence_source):
        return EstimateEnv(win=self.win, global_clock=self.clock,
                           source=ScriptedSource(answers, key_map=E.ESTIMATE_KEYS), stim=STIM, attrs=ATTRS,
                           subject_id='T01', subject_dir=self.tmp, session_id='S', lj_handle='LJ', neon=self.neon,
                           counterbalance_group='A', confidence_source=confidence_source)

    def run_both(self, *confidence_scripts, answers=None):
        """One estimate (no intro), then its rating — the order of task.block.run_block_estimate."""
        source = self.confidence_source(*confidence_scripts)
        env = self.estimate_env(answers or [_script('down', 'space')] * 6, source)
        result = run_estimate(env, SYNERGY_BLOCK, 'phase_1', 'middle', 7, show_intro=False, presentation_pos=1)
        confidence = run_estimate_confidence(env, result, SYNERGY_BLOCK, 'phase_1', 7, presentation_pos=1)
        return result, confidence, source

    def test_end_then_rating_with_no_gap(self):
        result, confidence, source = self.run_both(_script('space', 'down', 'return', 'left', 'right', 'space'))
        self.assertFalse(result.aborted)
        self.assertEqual(confidence.status, 'complete')
        self.assertEqual(self.codes(), [151] + [161, 171] * 6 + [181, 153, 155])
        prefix = f'P1_BLOCK_{SYNERGY_BLOCK:02d}_ESTIMATE_MIDDLE'
        self.assertEqual(self.neon.names()[-3:], [f'{prefix}_END_COMPLETE', f'{prefix}_CONFIDENCE_ONSET',
                                                  f'{prefix}_CONFIDENCE_3_CONFIRM'])

        row, = self.rows()
        flip = self.assert_onset_on_one_flip(153, row, source)
        end = self.ttl[-3]
        self.assertFalse(end['in_flip'])
        self.assertEqual(flip, end['flip'] + 1)       # the rating is the very next screen after the estimate END
        confirm = self.ttl[-1]
        self.assertFalse(confirm['in_flip'])

        self.assertEqual(list(row), CONFIDENCE_FIELDS)
        self.assertEqual((row['confidence_id'], row['assessment_kind'], row['assessment_id'], row['checkpoint'],
                          row['seq_in_block'], row['trial_after'], row['presentation_pos'],
                          row['counterbalance_group']),
                         (f'b{SYNERGY_BLOCK}_middle_confidence', 'estimate', f'b{SYNERGY_BLOCK}_middle', 'middle',
                          '1', '7', '1', 'A'))
        self.assertEqual((row['estimate_type'], row['n_items'], row['n_items_complete']), ('synergy', '6', '6'))
        # space before choosing, ↓ and Enter are ignored; ← lands on 2, → moves to 3, then confirm
        self.assertEqual((row['status'], row['response'], row['response_label']), ('complete', '3', 'moderately'))
        self.assertEqual((row['n_presses'], row['selection_history'], row['first_press_rt']),
                         ('2', '2@0.2500;3@0.3000', '0.25'))
        self.assertAlmostEqual(float(row['response_rt']), 0.35, places=4)
        self.assertAlmostEqual(float(row['confirm_global']), float(row['onset_global']) + 0.35, places=4)
        self.assertEqual((row['time_limit'], row['key_backend'], row['skip_reason']), ('', 'scripted', ''))

        # estimates.csv unchanged: same columns, one row per question, all complete
        estimates = self.rows('estimates.csv')
        self.assertEqual((list(estimates[0]), len(estimates)), (ESTIMATE_FIELDS, 6))

    def test_only_question_scale_and_hints_are_drawn(self):
        texts, images = set(), []
        real_text_draw, real_image_draw = visual.TextStim.draw, visual.ImageStim.draw
        source = self.confidence_source(_script('right', 'space'))
        env = self.estimate_env([], source)
        result = SimpleNamespace(estimate_id='b0_end', checkpoint='end', estimate_type='synergy', items=[1] * 6,
                                 responses=[])

        def text_draw(stim, *a, **k):
            texts.add(stim.text)
            return real_text_draw(stim, *a, **k)

        def image_draw(stim, *a, **k):
            images.append(stim)
            return real_image_draw(stim, *a, **k)

        with mock.patch.object(visual.TextStim, 'draw', text_draw), \
             mock.patch.object(visual.ImageStim, 'draw', image_draw):
            run_estimate_confidence(env, result, 0, 'phase_1', 15)
        self.assertEqual(images, [])                                  # no animals, no domain icon
        expected = {t('confidence_question_estimate'), t('confidence_hint_choose', left='←', right='→'),
                    t('confidence_hint_confirm', confirm='Space')}
        expected |= set(C.CONFIDENCE_LEVELS)
        expected |= {t(f'confidence_level_{level}') for level in C.CONFIDENCE_LEVELS}
        self.assertEqual(texts, expected)

    def test_arrows_stop_at_the_ends(self):
        self.run_both(_script('right', 'right', 'right', 'right', 'space'))
        row = self.rows()[0]
        self.assertEqual((row['response'], row['n_presses']), ('4', '4'))
        self.assertEqual([h.split('@')[0] for h in row['selection_history'].split(';')], ['3', '4', '4', '4'])

    def test_first_left_lands_on_2_and_stops_at_1(self):
        self.run_both(_script('left', 'left', 'left', 'space'))
        row = self.rows()[0]
        self.assertEqual(row['response'], '1')
        self.assertEqual([h.split('@')[0] for h in row['selection_history'].split(';')], ['2', '1', '1'])

    def test_esc_in_the_rating_has_its_own_status(self):
        result, confidence, _ = self.run_both(_script('right', 'escape'))
        self.assertFalse(result.aborted)                              # the estimate itself completed
        self.assertTrue(confidence.aborted)
        self.assertEqual(self.codes()[-2:], [181, 153])                # END, onset, no confirm
        self.assertTrue(self.neon.names()[-3].endswith('_ESTIMATE_MIDDLE_END_COMPLETE'))
        self.assertTrue(self.neon.names()[-1].endswith('_CONFIDENCE_ABORTED'))
        row, = self.rows()
        self.assertEqual((row['status'], row['response'], row['selection_history'], row['confirm_global']),
                         ('aborted', '', '3@0.1000', ''))
        self.assertEqual({r['status'] for r in self.rows('estimates.csv')}, {'complete'})

    def test_timeout(self):
        with mock.patch.object(C, 'CONFIDENCE_MAX_TIME', 0.2):
            _, confidence, _ = self.run_both([])
        self.assertEqual(confidence.status, 'timeout')
        self.assertEqual(self.codes()[-2:], [181, 153])
        self.assertTrue(self.neon.names()[-1].endswith('_CONFIDENCE_TIMEOUT'))
        row, = self.rows()
        self.assertEqual((row['status'], row['response'], row['time_limit']), ('timeout', '', '0.2'))

    def test_timed_out_items_still_get_a_rating(self):
        with mock.patch.object(E, 'ESTIMATE_MAX_TIME', 0.2):
            self.run_both(_script('left', 'space'), answers=[[]] + [_script('down', 'space')] * 5)
        row, = self.rows()
        self.assertEqual((row['status'], row['n_items'], row['n_items_complete']), ('complete', '6', '5'))


class TestRankingConfidenceScreen(ScreenBase):
    def run_rankings(self, *ranking_scripts, confidence=(), on_start=None, block_index=0):
        self.source = ScriptedSource(ranking_scripts)
        self.conf_source = self.confidence_source(*confidence, on_start=on_start)
        env = RankingEnv(win=self.win, global_clock=self.clock, source=self.source, stim=STIM, attrs=ATTRS,
                         subject_id='T01', subject_dir=self.tmp, session_id='S', counterbalance_group='B',
                         lj_handle='LJ', neon=self.neon, confidence_source=self.conf_source)
        return run_block_rankings(env, block_index, 4, show_intro=False)

    def test_between_baseline_and_probe_1_with_the_ranking_visible(self):
        saved_at_onset = []
        drawn = []
        real_draw = RankingView.draw_confirmed_ranking

        def recording_draw(view, ranking):
            drawn.append(('|'.join(item.key for item in ranking), view.prompt.text))
            return real_draw(view, ranking)

        with mock.patch.object(RankingView, 'draw_confirmed_ranking', recording_draw):
            out = self.run_rankings(BASELINE_KEYS, *PROBES, confidence=[_script('right', 'right', 'space')],
                                    on_start=lambda: saved_at_onset.append(self.rows('rankings.csv')))
        self.assertFalse(out.aborted)
        self.assertEqual(out.confidence.status, 'complete')
        self.assertEqual(self.codes(), [11, 13, 23, 25, 27, 15, 21, 23, 17, 15, 21, 23, 31])
        self.assertEqual(self.neon.names()[2:5], ['P1_BLOCK_00_RANKING_BASELINE_CONFIRM',
                                                  'P1_BLOCK_00_RANKING_BASELINE_CONFIDENCE_ONSET',
                                                  'P1_BLOCK_00_RANKING_BASELINE_CONFIDENCE_4_CONFIRM'])
        self.assertEqual([r['ranking_id'] for r in saved_at_onset[0]], ['b0_baseline'])   # saved before the rating

        row, = self.rows()
        self.assert_onset_on_one_flip(25, row, self.conf_source)
        self.assertFalse([e for e in self.ttl if e['code'] == 27][0]['in_flip'])
        baseline = self.rows('rankings.csv')[0]
        self.assertEqual((row['assessment_kind'], row['assessment_id'], row['checkpoint'], row['seq_in_block'],
                          row['ranking_domain'], row['ranking_shown'], row['ranking_shown_animals'],
                          row['presentation_pos'], row['counterbalance_group'], row['response']),
                         ('ranking', 'b0_baseline', 'baseline', '3', 'cooking', baseline['final_ranking'],
                          baseline['final_ranking_animals'], '4', 'B', '4'))
        # the confirmed ranking is the background of every rating frame, under the ranking question
        self.assertTrue(drawn)
        self.assertEqual(set(drawn), {(baseline['final_ranking'], t('confidence_question_ranking'))})
        # rankings.csv: the same three rows as without the rating
        self.assertEqual([r['ranking_id'] for r in self.rows('rankings.csv')],
                         ['b0_baseline', 'b0_probe1_synergy', 'b0_probe2_synergy'])

    def test_esc_ends_before_probe_1(self):
        out = self.run_rankings(BASELINE_KEYS, *PROBES, confidence=[_script('escape')])
        self.assertTrue(out.aborted)
        self.assertEqual(out.baseline.status, 'complete')             # the baseline keeps its own status
        self.assertEqual(self.codes(), [11, 13, 23, 25, 31])
        self.assertEqual(self.neon.names()[-2:], ['P1_BLOCK_00_RANKING_BASELINE_CONFIDENCE_ABORTED',
                                                  'P1_BLOCK_00_RANKING_END_ABORTED'])
        self.assertEqual([r['ranking_id'] for r in self.rows('rankings.csv')], ['b0_baseline'])
        self.assertEqual(self.rows()[0]['status'], 'aborted')
        self.assertEqual(len(self.source._scripts), len(PROBES))      # no probe screen shown

    def test_timeout_goes_on_to_the_probes(self):
        with mock.patch.object(C, 'CONFIDENCE_MAX_TIME', 0.2):
            out = self.run_rankings(BASELINE_KEYS, *PROBES, confidence=[[]])
        self.assertFalse(out.aborted)
        self.assertEqual(self.codes(), [11, 13, 23, 25, 15, 21, 23, 17, 15, 21, 23, 31])
        self.assertEqual((self.rows()[0]['status'], len(self.rows('rankings.csv'))), ('timeout', 3))

    def test_baseline_timeout_leaves_a_skipped_row(self):
        with mock.patch.object(R, 'RANKING_MAX_TIME', 0.3):
            out = self.run_rankings(_script('space'), confidence=[_script('left', 'space')])
        self.assertEqual((out.baseline.status, out.confidence), ('timeout', None))
        self.assertEqual(self.codes(), [11, 13, 31])                   # no rating screen
        self.assertEqual(self.conf_source.clock_flips, [])
        row, = self.rows()
        self.assertEqual((row['status'], row['skip_reason'], row['response'], row['onset_global'],
                          row['ranking_shown']),
                         ('skipped', 'baseline_timeout', '', '', baseline_partial(self.rows('rankings.csv'))))

    def test_disabled(self):
        with mock.patch.object(C, 'CONFIDENCE_ENABLED', False):
            out = self.run_rankings(BASELINE_KEYS, *PROBES)
        self.assertIsNone(out.confidence)
        self.assertEqual(self.codes(), [11, 13, 23, 15, 21, 23, 17, 15, 21, 23, 31])
        self.assertEqual(self.rows(), [])


def baseline_partial(ranking_rows):
    """final_ranking of the (timed-out) baseline: what was placed before the time ran out."""
    return ranking_rows[0]['final_ranking']


if __name__ == '__main__':
    unittest.main()
