"""
Ranking assessment tests.

    python -m unittest tests.test_ranking -v

Logic tests need no window. The *Screen tests open a small window on
screen 0 (~20 s) and drive the real screens with scripted key presses,
then check what was written to disk.
"""

import copy
from dataclasses import replace
import csv
import json
import random
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from psychopy import core, visual

from config import confidence as C
from config import ranking as R
from config import settings as S
from config.ranking_strings import rt
from recording.ranking_writers import EVENT_FIELDS, RANKING_FIELDS
from recording.stimuli_loader import compute_scores, load_stimuli
from task.forced_first import attach_forced_first
from task.ranking import flow
from task.ranking.assessments import (
    Probe, ProbeCondition, RankingEnv, _shuffled, block_conditions, block_probes, change_display, change_level,
    run_block_rankings,
)
from task.ranking.inputs import ScriptedSource, action_map
from task.ranking.items import (
    Change, RankItem, RankingSpec, _average_ranks, kendall_distance, load_attributes, pair_items, role_map,
    spearman, true_values,
)
from task.ranking.record import build_ranking_record
from task.ranking.schedule import (
    probe_condition_problems, probe_label, probe_order, ranking_domain, ranking_domain_problems, saved_ranking_problems,
)
from task.ranking.state import RevisedRanking, SequentialRanking
from task.schedule import block_order, block_order_problems, counterbalance_group, generate_block_schedules

STIM = load_stimuli()
ATTRS = load_attributes(STIM.synergy)
GROUP0 = STIM.animal_groups[0]


def _items(n=4):
    return [RankItem((c,), (c.lower(),)) for c in 'ABCDEF'[:n]]


class TestItems(unittest.TestCase):
    def test_items_use_block_animals(self):
        for g in STIM.animal_groups:
            pairs = pair_items(g, STIM.char_code)
            self.assertEqual(len(pairs), 6)
            self.assertEqual(sorted({a for it in pairs for a in it.animals}), sorted(g))
            for it in pairs:
                self.assertEqual([STIM.char_code[a] for a in it.animals], list(it.roles))

    def test_raw_competence_not_truncated(self):
        self.assertEqual(ATTRS.competence['A']['cooking'], 8.5)

    def test_performance_matches_task_scores(self):
        """Ordering by Performance agrees with the task's rank-coded pair scores."""
        for d in S.DOMAINS:
            perf = {p: ATTRS.performance(p, d) for p in STIM.scores}
            for p in perf:
                for q in perf:
                    if perf[p] > perf[q]:
                        self.assertGreater(STIM.scores[p][d], STIM.scores[q][d], (d, p, q))

    def test_changes_do_not_accumulate(self):
        c1 = Change('competence', ('C',), 8.5, domain='cooking')
        c2 = Change('synergy', ('B', 'C'), 0.8)
        a1 = ATTRS.with_change(c1)
        a2 = ATTRS.with_change(c2)
        self.assertEqual(a1.competence['C']['cooking'], 8.5)
        self.assertEqual(ATTRS.competence['C']['cooking'], 2.2)       # original untouched
        self.assertEqual(a2.competence['C']['cooking'], 2.2)          # probe 2 does not see probe 1
        self.assertEqual(a2.synergy[('B', 'C')], 0.8)
        self.assertEqual(ATTRS.synergy[('B', 'C')], 1.4)

    def test_change_level_uses_task_colours(self):
        self.assertEqual(change_level(STIM, Change('competence', ('C',), 8.5, domain='cooking'))[0], 'high')
        self.assertEqual(change_level(STIM, Change('synergy', ('B', 'C'), 0.8))[0], 'low')
        with self.assertRaises(ValueError):
            change_level(STIM, Change('synergy', ('B', 'C'), 1.2))

    def test_agreement_metrics(self):
        truth = {'A': 3.0, 'B': 2.0, 'C': 1.0}
        self.assertEqual(spearman(['A', 'B', 'C'], truth), 1.0)
        self.assertEqual(spearman(['C', 'B', 'A'], truth), -1.0)
        self.assertIsNone(spearman(['A', 'B'], truth))
        self.assertEqual(kendall_distance(['A', 'B', 'C'], ['C', 'B', 'A']), 3)
        self.assertEqual(kendall_distance(['A', 'B', 'C'], ['A', 'B', 'C']), 0)

    def test_agreement_metrics_with_ties(self):
        self.assertEqual(_average_ranks([5.0, 3.0, 3.0, 1.0]), [1.0, 2.5, 2.5, 4.0])
        self.assertIsNone(spearman(['A', 'B'], {'A': 1.0, 'B': 1.0}))          # no variance
        self.assertEqual(spearman(['A', 'B', 'C'], {'A': 2.0, 'B': 2.0, 'C': 1.0}), 0.866)
        self.assertIsNone(kendall_distance(['A', 'B'], ['A', 'C']))


class TestRegression(unittest.TestCase):
    """Behaviour pinned during the readability refactor."""

    def _result(self, status='complete', initial=()):
        items = pair_items(GROUP0, STIM.char_code)
        spec = RankingSpec('b0_probe1_competence', 'counterfactual', 0, 'phase_1', tuple(GROUP0),
                           {STIM.char_code[a]: a for a in GROUP0}, domain='cooking', probe_pos=1,
                           change=Change('competence', ('C',), 8.5, domain='cooking'), baseline_id='b0_baseline',
                           presentation_pos=1, counterbalance_group='B', probe_order='competence:C>competence:B')
        events = [{'event_idx': 0, 'event': 'onset', 'key': None, 'rt': 0.0},
                  {'event_idx': 1, 'event': 'move', 'key': 'down', 'rt': 0.25}]
        return flow.RankingResult(spec=spec, display_order=items, initial=list(initial), final=items[::-1],
                                  status=status, onset_global=1.0, end_rt=0.5, events=events)

    def test_record_schema_matches_writer_columns(self):
        record, events = build_ranking_record(self._result(), ATTRS, 'T01', 'S', 'high')
        self.assertEqual(list(record), RANKING_FIELDS)
        self.assertEqual(list(events[0])[:9], EVENT_FIELDS[:9])          # identity columns
        self.assertEqual((record['confirm_global'], record['first_key_rt'], record['n_moves']), (1.5, 0.25, 1))
        self.assertEqual((record['counterbalance_group'], record['presentation_pos'], record['probe_pos'],
                          record['baseline_id'], record['probe_order']),
                         ('B', 1, 1, 'b0_baseline', 'competence:C>competence:B'))
        self.assertIsNone(record['changed'])                    # no initial ranking
        timed_out, _ = build_ranking_record(self._result('timeout', initial=self._result().final), ATTRS, 'T01')
        self.assertEqual((timed_out['confirm_rt'], timed_out['spearman_true'], timed_out['changed']),
                         (None, None, False))

    def test_display_order_is_reproducible(self):
        env = RankingEnv(None, None, None, STIM, ATTRS, 'T01', Path('.'))
        spec = RankingSpec('b0_baseline', 'performance', 0, 'phase_1', tuple(GROUP0), {}, domain='cooking')
        self.assertEqual(_shuffled(env, spec), _shuffled(env, spec))
        other = RankingEnv(None, None, None, STIM, ATTRS, 'T02', Path('.'))
        self.assertEqual(sorted(_shuffled(other, spec), key=lambda i: i.roles),
                         pair_items(GROUP0, STIM.char_code))

    def test_outcome_extras_go_to_detail(self):
        items = _items(2)
        fields = flow._fields({'event': 'move', 'item': items[0], 'from_pos': 2, 'to_pos': 1,
                               'displaced': items[1], 'relocated': True})
        self.assertEqual(fields, {'item': items[0], 'from_pos': 2, 'to_pos': 1,
                                  'detail': 'displaced=B;relocated=True'})
        self.assertIsNone(flow._fields({'event': 'select', 'item': items[0], 'rank_pos': 1})['detail'])


class TestSequentialState(unittest.TestCase):
    def test_place_skips_removed_and_wraps(self):
        s = SequentialRanking(_items(4))
        s.move(+1)                      # cursor 1
        s.place()                       # B → rank 1, cursor → 2
        self.assertEqual(s.cursor, 2)
        s.move(-1)                      # skips the empty slot 1
        self.assertEqual(s.cursor, 0)
        s.move(-1)                      # wraps to the bottom
        self.assertEqual(s.cursor, 3)

    def test_undo_restores_slot_and_cursor(self):
        items = _items(4)
        s = SequentialRanking(items)
        s.place(); s.place()
        out = s.undo()
        self.assertEqual(out['item'], items[1])
        self.assertEqual(s.options[1], items[1])
        self.assertEqual(s.cursor, 1)
        self.assertEqual(s.ranking, [items[0]])

    def test_complete_and_nothing_left(self):
        s = SequentialRanking(_items(3))
        for _ in range(3):
            s.place()
        self.assertTrue(s.complete)
        self.assertIsNone(s.cursor)
        self.assertIsNone(s.place())
        self.assertIsNone(s.move(1))
        self.assertIsNone(SequentialRanking(_items(2)).undo())


class TestRevisedState(unittest.TestCase):
    def test_move_held_item(self):
        items = _items(4)
        s = RevisedRanking(items)
        s.move(+1); s.toggle_hold(); s.move(+1); s.move(+1)
        self.assertIsNone(s.move(+1))   # bottom
        s.toggle_hold()
        self.assertEqual(s.order, [items[0], items[2], items[3], items[1]])
        self.assertEqual(s.n_relocations, 1)
        self.assertTrue(s.changed)

    def test_undo_reverts_and_unchanged_submission(self):
        items = _items(4)
        s = RevisedRanking(items)
        s.toggle_hold(); s.move(+1); s.toggle_hold()
        s.undo()
        self.assertEqual(s.order, items)
        self.assertFalse(s.changed)

    def test_undo_while_holding_only_current_pickup(self):
        items = _items(4)
        s = RevisedRanking(items)
        s.toggle_hold(); s.move(+1); s.toggle_hold()     # episode 1: A down
        s.move(+1); s.toggle_hold()                      # episode 2: hold C, no moves yet
        self.assertIsNone(s.undo())
        s.toggle_hold()
        self.assertIsNotNone(s.undo())

    def test_pick_up_put_down_in_place_is_not_a_relocation(self):
        s = RevisedRanking(_items(3))
        s.toggle_hold(); s.toggle_hold()
        self.assertEqual(s.n_relocations, 0)

    def test_revision_does_not_mutate_its_starting_list(self):
        items = _items(4)
        start = list(items)
        s = RevisedRanking(start)
        s.toggle_hold(); s.move(+1); s.toggle_hold()
        self.assertEqual(start, items)


class TestKeyMap(unittest.TestCase):
    def test_confirm_must_be_distinct(self):
        with self.assertRaises(ValueError):
            action_map({**R.RANKING_KEYS, 'confirm': ['space']})
        with self.assertRaises(ValueError):
            action_map({'up': ['1'], 'down': ['1']})
        self.assertEqual(action_map()['return'], 'confirm')


# ── schedules ─────────────────────────────────────────────────────────────────

SCHEDULE = R.PERFORMANCE_RANKING_DOMAINS
# Two single conditions for the binding tests (any kind can be bound to any domain / position).
COMP_CONDITION = ProbeCondition('competence', ('C',), 8.5)
SYN_CONDITION = ProbeCondition('synergy', ('B', 'C'), 0.8)
INFERRED = {'phase_1': 'synergy', 'phase_2': 'competence'}
# Typed from the agreed configuration (not read from config): probe labels in presentation order.
EXPECTED_LABELS = (
    ('synergy:A+B', 'synergy:B+D'),          # block 0  phase_1  cooking
    ('competence:B', 'competence:C'),        # block 1  phase_2  repairing
    ('synergy:C+D', 'synergy:B+C'),          # block 2  phase_1  tennis
    ('competence:B', 'competence:D'),        # block 3  phase_2  cooking
    ('synergy:B+C', 'synergy:A+D'),          # block 4  phase_1  repairing
    ('competence:A', 'competence:B'),        # block 5  phase_2  tennis
)


def _problems(schedule):
    return ranking_domain_problems(schedule, S.BLOCK_PHASES, S.DOMAINS)


def _condition_problems(conditions):
    return probe_condition_problems(conditions, S.BLOCK_PHASES)


class TestRankingSchedule(unittest.TestCase):
    def test_agreed_schedule(self):
        self.assertEqual(SCHEDULE, ('cooking', 'repairing', 'tennis', 'cooking', 'repairing', 'tennis'))
        self.assertEqual(_problems(SCHEDULE), [])
        self.assertEqual([ranking_domain(b) for b in range(6)], list(SCHEDULE))
        for domain in S.DOMAINS:
            phases_of_domain = []
            for block_index in range(len(SCHEDULE)):
                if SCHEDULE[block_index] == domain:
                    phases_of_domain.append(S.BLOCK_PHASES[block_index])
            self.assertEqual(sorted(phases_of_domain), ['phase_1', 'phase_2'], domain)

    def test_broken_schedules_fail(self):
        cases = {
            'old placeholder: one domain everywhere': ['cooking'] * 6,
            'cooking twice in phase_1':  ['cooking', 'repairing', 'cooking', 'tennis', 'tennis', 'repairing'],
            'back-to-back repeat':       ['cooking', 'cooking', 'repairing', 'repairing', 'tennis', 'tennis'],
            'wrong length':              ['cooking', 'repairing', 'tennis'],
            'unknown domain':            ['cooking', 'repairing', 'tennis', 'cooking', 'repairing', 'golf'],
        }
        for name, schedule in cases.items():
            self.assertNotEqual(_problems(schedule), [], name)
        self.assertTrue(any('phase_1' in p for p in _problems(cases['cooking twice in phase_1'])))
        self.assertEqual(_problems(cases['back-to-back repeat']),
                         ['blocks 0 and 1 both use cooking', 'blocks 2 and 3 both use repairing',
                          'blocks 4 and 5 both use tennis'])


class TestProbeConditionSchedule(unittest.TestCase):
    def test_agreed_conditions(self):
        self.assertEqual(R.PROBE_KIND_BY_PHASE, INFERRED)
        self.assertEqual(_condition_problems(R.PROBE_CONDITIONS), [])
        self.assertEqual(tuple(probe_order(b) for b in range(6)), EXPECTED_LABELS)
        for block_index in range(6):
            kinds = {kind for kind, *_ in R.PROBE_CONDITIONS[block_index]}
            self.assertEqual(kinds, {INFERRED[S.BLOCK_PHASES[block_index]]}, block_index)

    def test_broken_conditions_fail(self):
        good = [list(block) for block in R.PROBE_CONDITIONS]

        def broken(block_index, block):
            conditions = [list(b) for b in good]
            conditions[block_index] = block
            return _condition_problems(conditions)

        cases = {
            'visible attribute probed': broken(0, [('competence', ('A',), 1.9), ('synergy', ('B', 'D'), 1.4)]),
            'old design: one of each':  broken(1, [('competence', ('B',), 1.9), ('synergy', ('A', 'D'), 1.4)]),
            'one probe only':           broken(2, [('synergy', ('C', 'D'), 1.4)]),
            'same target twice':        broken(3, [('competence', ('B',), 2.2), ('competence', ('B',), 8.5)]),
            'synergy with one role':    broken(4, [('synergy', ('B',), 0.8), ('synergy', ('A', 'D'), 1.4)]),
            'unknown role':             broken(5, [('competence', ('E',), 8.2), ('competence', ('B',), 8.2)]),
        }
        for name, problems in cases.items():
            self.assertNotEqual(problems, [], name)
        self.assertTrue(any("infers 'synergy'" in p for p in cases['visible attribute probed']))
        self.assertTrue(any('same target' in p for p in cases['same target twice']))
        self.assertNotEqual(_condition_problems(good[:5]), [])

    def test_block_probes_follow_original_block(self):
        for block_index in range(6):
            probes = block_probes(block_index, block_conditions(block_index))
            self.assertEqual([p.position for p in probes], [1, 2])
            self.assertEqual({p.change.kind for p in probes}, {INFERRED[S.BLOCK_PHASES[block_index]]})
            self.assertEqual({p.domain for p in probes}, {SCHEDULE[block_index]})
            self.assertEqual(tuple(probe_label(p.change.kind, p.change.roles) for p in probes),
                             EXPECTED_LABELS[block_index])

    def test_two_probes_of_one_kind_stay_distinct(self):
        # positions come from the given order, so two same-kind probes never collapse into one
        first = ProbeCondition('synergy', ('A', 'B'), 0.8)
        second = ProbeCondition('synergy', ('B', 'D'), 1.4)
        probes = block_probes(0, [first, second])
        self.assertEqual([(p.position, p.change.roles) for p in probes], [(1, ('A', 'B')), (2, ('B', 'D'))])
        swapped = block_probes(0, [second, first])
        self.assertEqual([p.change.roles for p in swapped], [('B', 'D'), ('A', 'B')])


class TestBlockOrder(unittest.TestCase):
    def test_group_from_subject_id(self):
        for subject_id, group in (('001', 'A'), ('002', 'B'), ('P17', 'A'), ('sub-10', 'B'), (' 9 ', 'A')):
            self.assertEqual(counterbalance_group(subject_id), group, subject_id)
        for subject_id in ('preview', '12a', ''):
            with self.assertRaises(ValueError):
                counterbalance_group(subject_id)

    def test_agreed_orders(self):
        self.assertEqual(block_order('A'), (0, 1, 2, 3, 4, 5))
        self.assertEqual(block_order('B'), (1, 0, 5, 4, 3, 2))
        self.assertEqual(block_order_problems(S.BLOCK_ORDERS, len(S.BLOCK_PHASES)), [])
        with self.assertRaises(ValueError):
            block_order('C')

    def test_broken_orders_fail(self):
        self.assertNotEqual(block_order_problems({'A': (0, 1, 2, 3, 4, 4)}, 6), [])
        self.assertNotEqual(block_order_problems({'A': (0, 1, 2, 3, 4)}, 6), [])

    def test_order_changes_only_presentation(self):
        """Every original block keeps its phase, animals, learning trials, forced first choices,
        ranking domain and probe order, whichever group presents it and in what global RNG state."""
        def per_block(rng_seed):
            random.seed(rng_seed)
            schedules = generate_block_schedules(STIM.animal_groups)
            attach_forced_first(schedules, STIM.animal_groups, STIM.char_code)
            return schedules

        reference = per_block(0)
        for rng_seed, group in enumerate(sorted(S.BLOCK_ORDERS), start=1):
            schedules = per_block(rng_seed)
            for block_index in block_order(group):
                self.assertEqual(schedules[block_index], reference[block_index], (group, block_index))
                self.assertLessEqual({t['forced_first'] for t in schedules[block_index]},
                                     set(STIM.animal_groups[block_index]))
                self.assertEqual(probe_order(block_index), EXPECTED_LABELS[block_index])
                self.assertEqual(block_conditions(block_index),
                                 [ProbeCondition(*c) for c in R.PROBE_CONDITIONS[block_index]])
                self.assertEqual(ranking_domain(block_index), SCHEDULE[block_index])


# ── saved-data check ──────────────────────────────────────────────────────────

def _saved_row(block_index, ranking_id, ranking_type, baseline_id, probe_pos='', change=None,
               status='complete', initial='', final='A+B|C+D'):
    """One rankings.csv row as csv.DictReader returns it: every value a string, None as ''."""
    change_kind = ''
    change_roles = ''
    change_domain = ''
    if change is not None:
        change_kind = change.kind
        change_roles = '+'.join(change.roles)
        if change.domain is not None:
            change_domain = change.domain
    return {
        'block_index':     str(block_index),
        'phase':           S.BLOCK_PHASES[block_index],
        'domain':          SCHEDULE[block_index],
        'ranking_id':      ranking_id,
        'ranking_type':    ranking_type,
        'baseline_id':     baseline_id,
        'probe_order':     '>'.join(probe_order(block_index)),
        'probe_pos':       str(probe_pos),
        'change_kind':     change_kind,
        'change_roles':    change_roles,
        'change_domain':   change_domain,
        'status':          status,
        'initial_ranking': initial,
        'final_ranking':   final,
    }


def _saved_rows():
    """Every block: one shared baseline then its two revisions, as the preview saves them."""
    rows = []
    for block_index in range(len(SCHEDULE)):
        baseline_id = f"b{block_index}_baseline"
        rows.append(_saved_row(block_index, baseline_id, 'performance', baseline_id, final='A+B|C+D'))
        for probe in block_probes(block_index, block_conditions(block_index)):
            rows.append(_saved_row(block_index, f"b{block_index}_probe{probe.position}_{probe.change.kind}",
                                   'counterfactual', baseline_id, probe.position, probe.change,
                                   initial='A+B|C+D', final='C+D|A+B'))
    return rows


def _check(rows):
    return saved_ranking_problems(rows, SCHEDULE, S.BLOCK_PHASES, R.PROBE_CONDITIONS)


class TestSavedRankingCheck(unittest.TestCase):
    def test_complete_schedule_passes(self):
        self.assertEqual(_check(_saved_rows()), [])

    def test_partial_run_checks_rows_only(self):
        rows = [r for r in _saved_rows() if r['block_index'] in ('0', '1')]
        self.assertEqual(_check(rows), [])

    def test_violations_reported(self):
        # rows[0] = b0 baseline, rows[1] = b0 probe 1 (synergy A+B), rows[2] = b0 probe 2 (synergy B+D),
        # rows[4] = b1 probe 1 (competence B)
        def problems(mutate):
            rows = _saved_rows()
            mutate(rows)
            return _check(rows)

        def wrong_block_domain(rows):
            for r in rows:
                if r['block_index'] == '3':
                    r['domain'] = 'tennis'

        def revised_other_domain(rows):
            rows[1]['domain'] = 'tennis'

        def competence_other_domain(rows):
            rows[4]['change_domain'] = 'tennis'

        def synergy_with_domain(rows):
            rows[2]['change_domain'] = 'cooking'

        def wrong_phase(rows):
            rows[0]['phase'] = 'phase_2'

        def second_baseline(rows):
            rows.insert(1, _saved_row(0, 'b0_baseline_again', 'performance', 'b0_baseline_again'))

        def revision_not_from_shared_baseline(rows):
            rows[2]['initial_ranking'] = rows[1]['final_ranking']     # probe 2 started from probe 1's result

        def same_kind_probes_swapped(rows):
            rows[1]['probe_pos'], rows[2]['probe_pos'] = '2', '1'     # both synergy: only the target tells

        def wrong_target(rows):
            rows[1]['change_roles'] = 'A+D'

        def wrong_kind(rows):
            rows[1]['change_kind'] = 'competence'

        def wrong_probe_order(rows):
            rows[0]['probe_order'] = 'synergy:B+D>synergy:A+B'

        def revised_after_timeout(rows):
            rows[0]['status'] = 'timeout'

        def baseline_from_other_block(rows):
            rows[4]['baseline_id'] = 'b0_baseline'                     # b1 probe 1 → b0 baseline

        def duplicate_probe(rows):
            rows.insert(2, dict(rows[1]))

        def probe_overwritten(rows):
            rows[2]['ranking_id'] = rows[1]['ranking_id']             # probe 2 saved under probe 1's id

        for mutate in (wrong_block_domain, revised_other_domain, competence_other_domain, synergy_with_domain,
                       wrong_phase, second_baseline, revision_not_from_shared_baseline, same_kind_probes_swapped,
                       wrong_target, wrong_kind, wrong_probe_order, revised_after_timeout, baseline_from_other_block,
                       duplicate_probe, probe_overwritten):
            self.assertNotEqual(problems(mutate), [], mutate.__name__)
        self.assertIn("b0_probe1_synergy: ranking_id saved more than once", problems(probe_overwritten))


class TestProbeBinding(unittest.TestCase):
    def test_competence_change_uses_ranking_domain(self):
        for d in S.DOMAINS:
            probe = COMP_CONDITION.for_domain(d, 1)
            self.assertEqual((probe.domain, probe.change.domain, probe.position), (d, d, 1))
            changed = ATTRS.with_change(probe.change)
            self.assertEqual(changed.competence['C'][d], 8.5)
            for other in set(S.DOMAINS) - {d}:
                self.assertEqual(changed.competence['C'][other], ATTRS.competence['C'][other])

    def test_synergy_change_has_no_domain(self):
        probe = SYN_CONDITION.for_domain('tennis', 2)
        self.assertEqual((probe.domain, probe.change.domain), ('tennis', None))
        self.assertEqual(ATTRS.with_change(probe.change).competence, ATTRS.competence)

    def test_mismatched_competence_domain_rejected(self):
        with self.assertRaises(ValueError):
            Probe(1, 'tennis', Change('competence', ('C',), 8.5, domain='cooking'))

    def test_no_carryover_across_blocks(self):
        # every block's probes start from the original attributes
        original_competence = copy.deepcopy(ATTRS.competence)
        original_synergy = copy.deepcopy(ATTRS.synergy)
        for block_index in range(len(SCHEDULE)):
            for probe in block_probes(block_index, block_conditions(block_index)):
                ATTRS.with_change(probe.change)
        self.assertEqual(ATTRS.competence, original_competence)
        self.assertEqual(ATTRS.synergy, original_synergy)
        a = ATTRS.with_change(SYN_CONDITION.for_domain('cooking', 2).change)
        self.assertEqual(a.competence['C']['cooking'], 2.2)       # synergy probe does not see the competence one


# ── Inference-matched Balanced probe conditions ───────────────────────────────

# Typed from analysis/counterfactual/results/inference_matched_balanced/selected_probes.csv (not read from it).
# block: (baseline true order, [(kind, roles, value, original level → shown level,
#                                Kendall distance, revised true order, min adjacent revised gap), ...])
# Probes in presentation order.
INFERENCE_MATCHED = {
    0: ('A+C>A+B>A+D>B+D>B+C>C+D',
        [('synergy', ('A', 'B'), 0.8, 'mid', 'low', 1, 'A+C>A+D>A+B>B+D>B+C>C+D', 0.04),
         ('synergy', ('B', 'D'), 1.4, 'low', 'high', 3, 'B+D>A+C>A+B>A+D>B+C>C+D', 0.10)]),
    1: ('B+C>A+C>A+B>B+D>C+D>A+D',
        [('competence', ('B',), 1.9, 'high', 'low', 4, 'A+C>B+C>C+D>A+B>A+D>B+D', 0.70),
         ('competence', ('C',), 8.5, 'mid', 'high', 1, 'B+C>A+C>A+B>C+D>B+D>A+D', 2.20)]),
    2: ('B+C>A+C>C+D>B+D>A+D>A+B',
        [('synergy', ('C', 'D'), 1.4, 'mid', 'high', 2, 'C+D>B+C>A+C>B+D>A+D>A+B', 0.08),
         ('synergy', ('B', 'C'), 0.8, 'high', 'low', 2, 'A+C>C+D>B+C>B+D>A+D>A+B', 0.08)]),
    3: ('A+C>A+B>A+D>B+D>B+C>C+D',
        [('competence', ('B',), 2.2, 'mid', 'low', 3, 'A+C>A+D>A+B>C+D>B+D>B+C', 1.00),
         ('competence', ('D',), 1.9, 'high', 'low', 2, 'A+C>A+B>B+C>A+D>B+D>C+D', 1.26)]),
    4: ('B+C>A+C>A+B>B+D>C+D>A+D',
        [('synergy', ('B', 'C'), 0.8, 'high', 'low', 2, 'A+C>A+B>B+C>B+D>C+D>A+D', 0.78),
         ('synergy', ('A', 'D'), 1.4, 'low', 'high', 2, 'B+C>A+C>A+B>A+D>B+D>C+D', 0.78)]),
    5: ('B+C>A+C>C+D>B+D>A+D>A+B',
        [('competence', ('A',), 8.2, 'low', 'high', 3, 'A+C>B+C>C+D>A+D>A+B>B+D', 0.48),
         ('competence', ('B',), 8.2, 'low', 'high', 1, 'B+C>A+C>C+D>B+D>A+B>A+D', 0.34)]),
}
LEVEL_INDEX = {'low': 0, 'mid': 1, 'high': 2}


def _true_order(attrs, block_index, domain):
    """Ground-truth ranking (item keys, best first) of a block's six teams, and its adjacent gaps."""
    truth = true_values(attrs, pair_items(STIM.animal_groups[block_index], STIM.char_code), domain)
    order = sorted(truth, key=lambda key: -truth[key])
    gaps = [truth[a] - truth[b] for a, b in zip(order, order[1:])]
    return order, gaps


def _expected_probes(block_index):
    return zip(block_probes(block_index, block_conditions(block_index)), INFERENCE_MATCHED[block_index][1])


class TestInferenceMatchedConditions(unittest.TestCase):
    def test_twelve_conditions_in_order(self):
        self.assertEqual(len(R.PROBE_CONDITIONS), len(S.BLOCK_PHASES))
        for block_index, (_, expected) in INFERENCE_MATCHED.items():
            probes = block_probes(block_index, block_conditions(block_index))
            got = [(p.change.kind, p.change.roles, p.change.value) for p in probes]
            self.assertEqual(got, [e[:3] for e in expected], block_index)
            for probe in probes:
                self.assertEqual(probe.change.kind, INFERRED[S.BLOCK_PHASES[block_index]])
                if probe.change.kind == 'competence':
                    self.assertEqual(probe.change.domain, SCHEDULE[block_index])

    def test_ground_truth_kendall_and_no_ties(self):
        for block_index, (baseline, expected) in INFERENCE_MATCHED.items():
            domain = SCHEDULE[block_index]
            base_order, base_gaps = _true_order(ATTRS, block_index, domain)
            self.assertEqual('>'.join(base_order), baseline, block_index)
            self.assertGreater(min(base_gaps), 0, f"block {block_index}: tie in the baseline")
            for probe, (*_, k, revised, min_gap) in _expected_probes(block_index):
                label = f"block {block_index} probe {probe.position}"
                order, gaps = _true_order(ATTRS.with_change(probe.change), block_index, domain)
                self.assertEqual('>'.join(order), revised, label)
                self.assertEqual(kendall_distance(base_order, order), k, label)
                self.assertGreater(min(gaps), 0, f"{label}: tie in the revised ranking")
                self.assertAlmostEqual(min(gaps), min_gap, places=2, msg=label)

    def test_no_new_near_ties_or_first_last_reversals(self):
        for block_index in INFERENCE_MATCHED:
            domain = SCHEDULE[block_index]
            items = pair_items(STIM.animal_groups[block_index], STIM.char_code)
            base = true_values(ATTRS, items, domain)
            base_order = sorted(base, key=lambda key: -base[key])
            for probe, _ in _expected_probes(block_index):
                revised = true_values(ATTRS.with_change(probe.change), items, domain)
                order = sorted(revised, key=lambda key: -revised[key])
                for a, b in zip(order, order[1:]):
                    if revised[a] - revised[b] < 0.5:      # only near-ties the baseline already had
                        self.assertLess(abs(base[a] - base[b]), 0.5, (block_index, probe.position, a, b))
                for team in base:
                    self.assertNotEqual({base_order.index(team), order.index(team)}, {0, 5},
                                        (block_index, probe.position, team))

    def test_same_truth_for_every_animal_set(self):
        # roles, not animals, carry the attributes: each block's truth is the same with any group's animals
        for block_index, (baseline, _) in INFERENCE_MATCHED.items():
            for group_index in range(len(STIM.animal_groups)):
                order, _ = _true_order(ATTRS, group_index, SCHEDULE[block_index])
                self.assertEqual('>'.join(order), baseline)

    def test_only_the_levels_are_shown(self):
        env = SimpleNamespace(stim=STIM, attrs=ATTRS)
        for block_index, (_, expected) in INFERENCE_MATCHED.items():
            group = tuple(STIM.animal_groups[block_index])
            roles = role_map(group, STIM.char_code)
            spec = RankingSpec('t', 'counterfactual', block_index, S.BLOCK_PHASES[block_index], group, roles)
            for probe, (kind, target, value, before, after, *_) in _expected_probes(block_index):
                display, level_from, level = change_display(env, spec, probe.change)
                original = (ATTRS.competence[target[0]][SCHEDULE[block_index]] if kind == 'competence'
                            else ATTRS.synergy[target])
                self.assertEqual(change_level(STIM, Change(kind, target, original, probe.change.domain))[0], before)
                self.assertEqual((level_from, level), (before, after))
                self.assertIn(rt(f"level_{before}"), display.text)
                self.assertIn(rt(f"level_{after}"), display.text)
                self.assertEqual(list(display.animals), [roles[r] for r in target])
                self.assertNotIn(str(value), display.text)
                self.assertNotIn(str(original), display.text)
                self.assertFalse(hasattr(display, 'value'))

    def test_direction_and_medium_balance(self):
        steps = {'synergy': [], 'competence': []}
        for block_index, (_, expected) in INFERENCE_MATCHED.items():
            for kind, _, _, before, after, *_ in expected:
                steps[kind].append((before, LEVEL_INDEX[after] - LEVEL_INDEX[before]))
        for kind, probes in steps.items():
            self.assertEqual(sum(step > 0 for _, step in probes), 3, kind)                 # 3 up / 3 down
            self.assertEqual(sum(abs(step) == 2 for _, step in probes), 4, kind)           # 4 two-level steps
            medium_start = sorted(step > 0 for before, step in probes if before == 'mid')
            self.assertEqual(medium_start, [False, True], kind)                            # one down, one up
        for block_index, (_, expected) in INFERENCE_MATCHED.items():
            self.assertNotIn('mid', [after for _, _, _, _, after, *_ in expected])         # no Medium targets
        # Known limitation: direction within a block is mixed in 4 of 6 blocks.
        same_direction = {b: {LEVEL_INDEX[e[4]] > LEVEL_INDEX[e[3]] for e in expected}
                          for b, (_, expected) in INFERENCE_MATCHED.items()}
        self.assertEqual({b for b, d in same_direction.items() if len(d) == 1}, {3, 5})

    def test_kendall_balance(self):
        by_kind_domain = {}
        for block_index, (_, expected) in INFERENCE_MATCHED.items():
            for kind, *_, k, _, _ in expected:
                key = (kind, SCHEDULE[block_index])
                by_kind_domain[key] = by_kind_domain.get(key, 0) + k
        self.assertEqual([by_kind_domain[('synergy', d)] for d in S.DOMAINS], [4, 4, 4])
        self.assertEqual([by_kind_domain[('competence', d)] for d in S.DOMAINS], [5, 5, 4])

    def test_value_robustness(self):
        """Share of the target level over which the revised ranking holds (exact ties skipped).
        Competence: the colour rule's bands (Low 1.0–3.0, High 6.5–9.0; 0.01 steps). Synergy: the ASSUMED
        midpoint ranges (Low 0.7–0.9, High 1.2–1.6; 0.001 steps), the task defines only 0.8 / 1.0 / 1.4."""
        ranges = {('competence', 'low'): (1.0, 3.0, 0.01), ('competence', 'high'): (6.5, 9.0, 0.01),
                  ('synergy', 'low'): (0.7, 0.9, 0.001), ('synergy', 'high'): (1.2, 1.6, 0.001)}
        expected_share = {(0, 1): 0.80, (0, 2): 0.955, (1, 1): 0.80, (3, 1): 0.90, (4, 2): 0.925}  # others 1.0
        for block_index in INFERENCE_MATCHED:
            domain = SCHEDULE[block_index]
            for probe, (kind, roles, _, _, after, _, revised, _) in _expected_probes(block_index):
                low, high, step = ranges[(kind, after)]
                counts = {}
                for i in range(round((high - low) / step) + 1):
                    value = round(low + i * step, 3)
                    order, gaps = _true_order(ATTRS.with_change(replace(probe.change, value=value)), block_index,
                                              domain)
                    if min(gaps) > 1e-9:
                        counts['>'.join(order)] = counts.get('>'.join(order), 0) + 1
                share = counts.get(revised, 0) / sum(counts.values())
                want = expected_share.get((block_index, probe.position), 1.0)
                self.assertAlmostEqual(share, want, delta=0.015, msg=(block_index, probe.position))

    def test_displayed_scores_keep_near_ties_apart(self):
        """The learning trials show rank × 10 (10–60) of each team's 2-decimal score. The baseline near-ties
        (cooking B+D / B+C 0.04, tennis B+D / A+D 0.08, ...) still get different displayed scores, in the
        latent order."""
        self.assertEqual(compute_scores(ATTRS.competence, ATTRS.synergy), STIM.scores)
        for domain in S.DOMAINS:
            latent = {pair: ATTRS.performance(pair, domain) for pair in STIM.scores}
            self.assertEqual(len({round(v, 2) for v in latent.values()}), 6, domain)
            self.assertEqual(sorted(STIM.scores[p][domain] for p in STIM.scores), [10, 20, 30, 40, 50, 60])
            for p in latent:
                for q in latent:
                    if 0 < latent[p] - latent[q] < 0.5:
                        self.assertGreater(STIM.scores[p][domain], STIM.scores[q][domain], (domain, p, q))

    def test_probes_start_from_the_original_attributes(self):
        original_competence = copy.deepcopy(ATTRS.competence)
        original_synergy = copy.deepcopy(ATTRS.synergy)
        for block_index in INFERENCE_MATCHED:
            first, second = block_probes(block_index, block_conditions(block_index))
            domain = SCHEDULE[block_index]
            after_first = ATTRS.with_change(first.change)
            alone = _true_order(ATTRS.with_change(second.change), block_index, domain)[0]
            stacked = _true_order(after_first.with_change(second.change), block_index, domain)[0]
            self.assertEqual('>'.join(alone), INFERENCE_MATCHED[block_index][1][1][6])
            self.assertNotEqual(alone, stacked, block_index)     # inheriting probe 1 would change the answer
            # probe 1's change is fully reversed: probe 2's attributes differ from the original only in its own
            changed = ATTRS.with_change(second.change)
            self.assertEqual(changed.value_of(first.change), ATTRS.value_of(first.change))
        self.assertEqual(ATTRS.competence, original_competence)
        self.assertEqual(ATTRS.synergy, original_synergy)

    def test_conditions_follow_the_original_block_in_both_groups(self):
        for group in sorted(S.BLOCK_ORDERS):
            for position, block_index in enumerate(block_order(group)):
                self.assertEqual(block_conditions(block_index),
                                 [ProbeCondition(kind, tuple(roles), value)
                                  for kind, roles, value in R.PROBE_CONDITIONS[block_index]])


# ── screen tests ──────────────────────────────────────────────────────────────

def _script(*keys, t0=0.1, dt=0.05):
    """[(rt, key), ...] at t0, t0+dt, ..."""
    return [(round(t0 + i * dt, 3), k) for i, k in enumerate(keys)]


BASELINE_KEYS = _script(*(['space'] * 6), 'return')
CONTINUE = _script('space')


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
        p = mock.patch.object(R, 'CONFIRM_FEEDBACK_S', 0.0)
        p.start()
        self.addCleanup(p.stop)
        # The baseline confidence rating has its own tests (tests/test_confidence.py).
        p = mock.patch.object(C, 'CONFIDENCE_ENABLED', False)
        p.start()
        self.addCleanup(p.stop)

    def env(self, *scripts, group='A'):
        self.source = ScriptedSource(scripts)
        return RankingEnv(win=self.win, global_clock=core.Clock(), source=self.source, stim=STIM, attrs=ATTRS,
                          subject_id='T01', subject_dir=self.tmp, session_id='S', counterbalance_group=group)

    def rows(self, name):
        with open(self.tmp / name, encoding='utf-8') as f:
            return list(csv.DictReader(f))


class TestBaselineScreen(ScreenBase):
    """The sequential baseline ranking; the first change screen is escaped so only the baseline runs."""

    def run_baseline(self, *baseline_keys, extra=(_script('escape'),)):
        env = self.env(_script(*baseline_keys), *extra)
        out = run_block_rankings(env, 0, 0, show_intro=False)
        self.assertEqual(out.revised, [])
        self.assertTrue(out.aborted)
        return out.baseline

    def test_baseline_ranking_saved(self):
        # 6 pairs: place slot 0, then the next available each time; one undo + re-place; confirm.
        keys = ['space', 'space', 'backspace', 'space', 'x', 'return', 'space', 'space', 'space', 'space',
                'return']
        res = self.run_baseline(*keys)
        self.assertEqual(res.status, 'complete')

        rec = self.rows('rankings.csv')[0]
        self.assertEqual((rec['ranking_id'], rec['ranking_type'], rec['domain'], rec['baseline_id']),
                         ('b0_baseline', 'performance', 'cooking', 'b0_baseline'))
        self.assertEqual((rec['counterbalance_group'], rec['presentation_pos'], rec['probe_order'], rec['probe_pos']),
                         ('A', '0', 'synergy:A+B>synergy:B+D', ''))
        self.assertEqual(rec['animal_set'], ','.join(GROUP0))
        self.assertEqual(rec['n_items'], '6')
        # placing top-to-bottom reproduces the display order
        self.assertEqual(rec['final_ranking'], rec['display_order'])
        self.assertEqual(rec['n_keypresses'], str(len(keys)))
        self.assertEqual(rec['n_undos'], '1')
        self.assertEqual(rec['n_unmapped'], '1')
        self.assertEqual(rec['n_invalid'], '1')          # first 'return' before complete
        self.assertEqual(rec['n_selections'], '7')
        self.assertAlmostEqual(float(rec['confirm_rt']), _script(*keys)[-1][0], places=4)
        self.assertNotEqual(rec['spearman_true'], '')

        ev = self.rows('ranking_events.csv')
        self.assertEqual(ev[0]['event'], 'onset')
        self.assertEqual({(e['baseline_id'], e['counterbalance_group']) for e in ev}, {('b0_baseline', 'A')})
        presses = [e for e in ev if e['key']]
        self.assertEqual([e['key'] for e in presses], keys)
        onset = float(rec['onset_global'])
        for e, (t, _) in zip(presses, _script(*keys)):
            self.assertAlmostEqual(float(e['rt']), t, places=4)
            self.assertAlmostEqual(float(e['t_global']), onset + t, places=4)
        selects = [e for e in ev if e['event'] == 'select']
        self.assertEqual([e['rank_pos'] for e in selects], ['1', '2', '2', '3', '4', '5', '6'])
        self.assertTrue((self.tmp / 'rankings' / 'b0_baseline.json').exists())

    def test_abort_saves_partial_and_skips_revisions(self):
        res = self.run_baseline('space', 'escape', extra=(CONTINUE,))
        self.assertTrue(res.aborted)
        rec = self.rows('rankings.csv')[0]
        self.assertEqual(rec['status'], 'aborted')
        self.assertEqual(len(rec['final_ranking'].split('|')), 1)
        self.assertEqual(rec['confirm_rt'], '')
        self.assertEqual(len(self.source._scripts), 1)       # change screen never shown

    def test_timeout_saves_partial_and_skips_revisions(self):
        env = self.env(_script('space'), CONTINUE, _script('return'))
        with mock.patch.object(R, 'RANKING_MAX_TIME', 0.3):
            out = run_block_rankings(env, 0, 0, show_intro=False)
        self.assertEqual((out.baseline.status, out.revised, out.aborted), ('timeout', [], False))
        self.assertEqual(len(out.baseline.final), 1)           # not filled in from the display order
        rows = self.rows('rankings.csv')
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['status'], rows[0]['rank2']), ('timeout', ''))
        self.assertEqual(self.rows('ranking_events.csv')[-1]['event'], 'timeout')
        self.assertEqual(len(self.source._scripts), 2)       # no change screen, no revised ranking


class TestSharedBaselineScreen(ScreenBase):
    MOVE_SECOND_TO_TOP = _script('down', 'space', 'up', 'space', 'return')

    def test_both_revisions_start_from_the_shared_baseline(self):
        # block 0: two synergy probes (A+B → low, then B+D → high). Probe 1 moves the 2nd team up;
        # probe 2 submits unchanged.
        env = self.env(BASELINE_KEYS, _script('space', t0=0.2), self.MOVE_SECOND_TO_TOP,
                       _script('space', t0=0.3), CONTINUE, _script('return'))
        out = run_block_rankings(env, 0, 0, show_intro=False)
        self.assertFalse(out.aborted)
        rev1, rev2 = out.revised

        # the in-memory results
        self.assertEqual(rev1.initial, out.baseline.final)
        self.assertEqual(rev2.initial, out.baseline.final)
        self.assertNotEqual(rev2.initial, rev1.final)
        self.assertEqual(rev2.final, out.baseline.final)
        self.assertEqual([r.spec.change for r in out.revised],
                         [Change('synergy', ('A', 'B'), 0.8), Change('synergy', ('B', 'D'), 1.4)])

        # the saved rows: same kind, distinct probe IDs and files
        b, r1, r2 = self.rows('rankings.csv')
        self.assertEqual([row['ranking_id'] for row in (b, r1, r2)],
                         ['b0_baseline', 'b0_probe1_synergy', 'b0_probe2_synergy'])
        self.assertEqual(b['probe_order'], 'synergy:A+B>synergy:B+D')
        self.assertEqual({row['baseline_id'] for row in (b, r1, r2)}, {'b0_baseline'})
        self.assertEqual((r1['probe_pos'], r1['change_kind'], r1['change_roles'],
                          r2['probe_pos'], r2['change_kind'], r2['change_roles']),
                         ('1', 'synergy', 'A+B', '2', 'synergy', 'B+D'))
        self.assertEqual((r1['initial_ranking'], r2['initial_ranking']), (b['final_ranking'], b['final_ranking']))
        bf = b['final_ranking'].split('|')
        self.assertEqual(r1['final_ranking'].split('|'), [bf[1], bf[0]] + bf[2:])
        self.assertEqual((r1['changed'], r1['n_moves'], r1['n_relocations'], r1['kendall_from_initial']),
                         ('True', '1', '1', '1'))
        self.assertEqual((r2['changed'], r2['n_changed_positions']), ('False', '0'))
        self.assertEqual((r1['change_level_from'], r1['change_level'], r1['change_value']), ('mid', 'low', '0.8'))
        self.assertEqual((r2['change_level_from'], r2['change_level'], r2['change_value']), ('low', 'high', '1.4'))
        roles = role_map(GROUP0, STIM.char_code)
        self.assertEqual((r1['change_animals'], r2['change_animals']),
                         (f"{roles['A']}+{roles['B']}", f"{roles['B']}+{roles['D']}"))
        self.assertAlmostEqual(float(r1['change_rt']), 0.2, places=4)
        records = {}
        for ranking_id in ('b0_probe1_synergy', 'b0_probe2_synergy'):
            with open(self.tmp / 'rankings' / f'{ranking_id}.json', encoding='utf-8') as f:
                records[ranking_id] = json.load(f)['record']
        self.assertEqual((records['b0_probe1_synergy']['change_roles'], records['b0_probe2_synergy']['change_roles']),
                         ('A+B', 'B+D'))

        # reset screen only before probe 2, and between the two rankings in time
        self.assertEqual((r1['reset_onset'], r1['reset_rt']), ('', ''))
        self.assertAlmostEqual(float(r2['reset_rt']), 0.3, places=4)
        self.assertLess(float(r1['confirm_global']), float(r2['reset_onset']))
        self.assertLess(float(r2['reset_onset']), float(r2['change_onset']))
        self.assertLess(float(r2['change_onset']), float(r2['onset_global']))
        for row in (b, r1, r2):
            self.assertNotEqual(row['onset_global'], '')
            self.assertNotEqual(row['confirm_global'], '')

        # each change applied independently to the original attributes: probe 2's truth has A+B at its
        # original synergy (1.0), not probe 1's 0.8
        items = pair_items(GROUP0, STIM.char_code)
        base_truth = true_values(ATTRS, items, 'cooking')
        truth1 = true_values(ATTRS.with_change(Change('synergy', ('A', 'B'), 0.8)), items, 'cooking')
        truth2 = true_values(ATTRS.with_change(Change('synergy', ('B', 'D'), 1.4)), items, 'cooking')
        for row, truth in ((b, base_truth), (r1, truth1), (r2, truth2)):
            self.assertEqual(row['true_values'], ';'.join(f"{k}:{v}" for k, v in truth.items()), row['ranking_id'])
        self.assertEqual(r1['true_order'].replace('|', '>'), INFERENCE_MATCHED[0][1][0][6])
        self.assertEqual(r2['true_order'].replace('|', '>'), INFERENCE_MATCHED[0][1][1][6])
        self.assertIn(f"A+B:{base_truth['A+B']}", r2['true_values'])     # probe 1's change not carried into probe 2
        self.assertNotIn(f"A+B:{truth1['A+B']}", r2['true_values'])

        ev = [e for e in self.rows('ranking_events.csv') if e['ranking_id'] == r1['ranking_id']]
        self.assertEqual([e['event'] for e in ev], ['onset', 'cursor', 'pick_up', 'move', 'put_down', 'confirm'])
        self.assertEqual({e['probe_pos'] for e in ev}, {'1'})
        self.assertEqual({e['probe_pos'] for e in self.rows('ranking_events.csv')
                          if e['ranking_id'] == r2['ranking_id']}, {'2'})
        self.assertEqual(_check(self.rows('rankings.csv')), [])

    def test_block_presented_last_in_group_b(self):
        env = self.env(BASELINE_KEYS, CONTINUE, _script('return'), CONTINUE, CONTINUE, _script('return'),
                       group='B')
        out = run_block_rankings(env, 2, 5, show_intro=False)       # group B presents block 2 last
        self.assertEqual([(r.spec.change.kind, r.spec.change.roles) for r in out.revised],
                         [('synergy', ('C', 'D')), ('synergy', ('B', 'C'))])
        rows = self.rows('rankings.csv')
        self.assertEqual([r['ranking_id'] for r in rows],
                         ['b2_baseline', 'b2_probe1_synergy', 'b2_probe2_synergy'])
        self.assertEqual({(r['block_index'], r['presentation_pos'], r['counterbalance_group'], r['phase'],
                           r['domain'], r['probe_order']) for r in rows},
                         {('2', '5', 'B', 'phase_1', 'tennis', 'synergy:C+D>synergy:B+C')})
        self.assertEqual((rows[1]['change_domain'], rows[2]['change_domain']), ('', ''))
        self.assertEqual(_check(rows), [])

    def test_confirm_while_holding_refused(self):
        revised = _script('space', 'return', 'space', 'return')   # hold → confirm refused → drop → submit
        env = self.env(BASELINE_KEYS, CONTINUE, revised, CONTINUE, CONTINUE, _script('return'))
        out = run_block_rankings(env, 0, 0, show_intro=False)
        r1 = self.rows('rankings.csv')[1]
        self.assertEqual(out.revised[0].status, 'complete')
        self.assertEqual((r1['changed'], r1['n_changed_positions'], r1['n_invalid']), ('False', '0', '1'))

    def test_abort_on_reset_screen(self):
        env = self.env(BASELINE_KEYS, CONTINUE, _script('return'), _script('escape'))
        out = run_block_rankings(env, 0, 0, show_intro=False)
        self.assertTrue(out.aborted)
        self.assertEqual(len(out.revised), 1)
        self.assertEqual([r['ranking_id'] for r in self.rows('rankings.csv')],
                         ['b0_baseline', 'b0_probe1_synergy'])

    def test_group_b_order_saved_data(self):
        """First two blocks of group B (original 1 then 0), as the preview runs them."""
        one_block = [BASELINE_KEYS, CONTINUE, _script('return'), CONTINUE, CONTINUE, _script('return')]
        env = self.env(*(one_block * 2), group='B')
        for position, block_index in enumerate(block_order('B')[:2]):
            run_block_rankings(env, block_index, position, show_intro=False)

        rows = self.rows('rankings.csv')
        self.assertEqual(len(rows), 6)
        self.assertEqual(_check(rows), [])
        recs = {r['ranking_id']: r for r in rows}
        self.assertEqual((recs['b1_baseline']['presentation_pos'], recs['b0_baseline']['presentation_pos']),
                         ('0', '1'))
        self.assertEqual({recs['b1_baseline']['domain'], recs['b1_probe1_competence']['domain']}, {'repairing'})
        self.assertEqual(recs['b1_probe1_competence']['change_domain'], 'repairing')
        self.assertEqual(recs['b1_baseline']['phase'], 'phase_2')
        self.assertEqual((recs['b1_probe2_competence']['change_roles'], recs['b1_probe2_competence']['change_domain']),
                         ('C', 'repairing'))
        for ranking_id, roles in (('b0_probe1_synergy', 'A+B'), ('b0_probe2_synergy', 'B+D')):
            with open(self.tmp / 'rankings' / f'{ranking_id}.json', encoding='utf-8') as f:
                record = json.load(f)['record']
            self.assertEqual((record['change_kind'], record['change_roles']), ('synergy', roles))


class TestInferenceMatchedScreen(ScreenBase):
    def test_all_blocks_both_groups_with_inference_matched(self):
        """All six blocks in each group's order with the default (Inference-matched Balanced) conditions.
        Probe 1 always moves the 2nd team to the top; probe 2 must still start from the untouched baseline."""
        one_block = [BASELINE_KEYS, CONTINUE, TestSharedBaselineScreen.MOVE_SECOND_TO_TOP,
                     CONTINUE, CONTINUE, _script('return')]
        for group in sorted(S.BLOCK_ORDERS):
            with self.subTest(group=group):
                self.tmp = Path(tempfile.mkdtemp())
                self._check_group(group, one_block)

    def _check_group(self, group, one_block):
        env = self.env(*(one_block * 6), group=group)
        for position, block_index in enumerate(block_order(group)):
            out = run_block_rankings(env, block_index, position, show_intro=False)
            self.assertFalse(out.aborted)
            self.assertNotEqual(out.revised[0].final, out.baseline.final)
            self.assertEqual(out.revised[1].initial, out.baseline.final)

        rows = self.rows('rankings.csv')
        self.assertEqual(len(rows), 18)
        self.assertEqual(len({r['ranking_id'] for r in rows}), 18)
        self.assertEqual(_check(rows), [])
        self.assertEqual(sorted(p.name for p in (self.tmp / 'rankings').iterdir()),
                         sorted(f"{r['ranking_id']}.json" for r in rows))
        recs = {r['ranking_id']: r for r in rows}
        events = {}
        for event in self.rows('ranking_events.csv'):
            events.setdefault(event['ranking_id'], []).append(event)
        for position, block_index in enumerate(block_order(group)):
            baseline_row = recs[f"b{block_index}_baseline"]
            self.assertEqual(baseline_row['presentation_pos'], str(position))
            self.assertEqual(baseline_row['true_order'].replace('|', '>'), INFERENCE_MATCHED[block_index][0])
            self.assertEqual(baseline_row['probe_order'], '>'.join(EXPECTED_LABELS[block_index]))
            roles = role_map(STIM.animal_groups[block_index], STIM.char_code)
            expected = INFERENCE_MATCHED[block_index][1]
            kind = INFERRED[S.BLOCK_PHASES[block_index]]
            probe_rows = []
            for pos, (probe_kind, target, value, before, level, _, revised, _) in enumerate(expected, start=1):
                self.assertEqual(probe_kind, kind)
                row = recs[f"b{block_index}_probe{pos}_{kind}"]
                probe_rows.append(row)
                self.assertEqual((row['change_kind'], row['change_roles'], row['change_value'],
                                  row['change_level_from'], row['change_level']),
                                 (kind, '+'.join(target), str(value), before, level))
                self.assertEqual(row['change_animals'], '+'.join(roles[r] for r in target))
                self.assertEqual(row['initial_ranking'], baseline_row['final_ranking'])
                self.assertEqual(row['true_order'].replace('|', '>'), revised)
                # ground truth = this change alone on the original attributes
                change = Change(kind, target, value, SCHEDULE[block_index] if kind == 'competence' else None)
                truth = true_values(ATTRS.with_change(change), pair_items(STIM.animal_groups[block_index],
                                                                          STIM.char_code), SCHEDULE[block_index])
                self.assertEqual(row['true_values'], ';'.join(f"{k}:{v}" for k, v in truth.items()))

            # what behavioural scoring needs later: own baseline, revised rankings, RTs, condition labels
            block_rows = [baseline_row] + probe_rows
            for row in block_rows:
                self.assertEqual((row['status'], row['counterbalance_group'], row['baseline_id']),
                                 ('complete', group, f"b{block_index}_baseline"))
                self.assertEqual(row['probe_order'], '>'.join(EXPECTED_LABELS[block_index]))
                self.assertEqual(len(row['final_ranking'].split('|')), 6)
                self.assertEqual([row[f"rank{i}"] for i in range(1, 7)], row['final_ranking'].split('|'))
                for field in ('onset_global', 'first_key_rt', 'confirm_rt', 'confirm_global', 'total_rt'):
                    self.assertNotEqual(row[field], '', (row['ranking_id'], field))
                self.assertEqual(events[row['ranking_id']][-1]['event'], 'confirm')
                self.assertEqual({e['probe_pos'] for e in events[row['ranking_id']]}, {row['probe_pos']})
                with open(self.tmp / 'rankings' / f"{row['ranking_id']}.json", encoding='utf-8') as f:
                    saved = json.load(f)
                self.assertEqual((saved['record']['ranking_id'], saved['record']['change_roles'] or ''),
                                 (row['ranking_id'], row['change_roles']))
                self.assertEqual(len(saved['events']), len(events[row['ranking_id']]))
            for pos, row in enumerate(probe_rows, start=1):
                self.assertEqual((row['ranking_type'], row['probe_pos']), ('counterfactual', str(pos)))
                self.assertEqual(row['change_domain'], SCHEDULE[block_index] if kind == 'competence' else '')
                self.assertNotEqual(row['change_rt'], '')
                self.assertEqual(row['reset_rt'] == '', pos == 1)              # reset screen only before probe 2
            self.assertNotEqual(probe_rows[0]['change_roles'], probe_rows[1]['change_roles'])
            self.assertEqual((probe_rows[0]['kendall_from_initial'], probe_rows[1]['kendall_from_initial']),
                             ('1', '0'))


# ── LabJack / Neon events ─────────────────────────────────────────────────────
# The whole-session sequence (both groups, every block) is in tests/test_experiment_flow.py.

class _FlipWin:
    """Just enough of a window for callOnFlip: callbacks run (in order) on the next flip()."""

    def __init__(self):
        self._callbacks = []

    def callOnFlip(self, function, *args, **kwargs):
        self._callbacks.append((function, args, kwargs))

    def flip(self):
        callbacks, self._callbacks = self._callbacks, []
        for function, args, kwargs in callbacks:
            function(*args, **kwargs)


class _RecordingNeon:
    def __init__(self):
        self.events = []

    def call_on_flip(self, win, names, **meta):
        win.callOnFlip(self.enqueue_events, names, metadata=meta)

    def enqueue_events(self, names, metadata=None):
        for name in [names] if isinstance(names, str) else names:
            self.events.append((name, (metadata or {}).get('trial_index')))

    def names(self):
        return [name for name, _ in self.events]


class TestRankingEventCodes(unittest.TestCase):
    def test_codes_follow_the_phase(self):
        from hardware import events as hw_events
        self.assertEqual(hw_events._RANKING_START_TRIG, {1: 11, 2: 12})
        self.assertEqual({kind: codes for kind, codes in hw_events._RANKING_ONSET_TRIG.items()},
                         {'baseline': {1: 13, 2: 14}, 'change': {1: 15, 2: 16}, 'reset': {1: 17, 2: 18},
                          'revised': {1: 21, 2: 22}})
        self.assertEqual(hw_events._RANKING_CONFIRM_TRIG, {1: 23, 2: 24})
        self.assertEqual(hw_events._RANKING_END_TRIG, {1: 31, 2: 32})

    def test_every_ttl_code_is_unique(self):
        from hardware import labjack
        seen = {}
        for name in dir(labjack):
            if name.startswith('TRIG_') and name != 'TRIG_RESET':
                seen.setdefault(getattr(labjack, name), []).append(name)
        # animal-encoded choice codes are base + 0..23
        for base in ('TRIG_P1_CHOICE1', 'TRIG_P1_CHOICE2', 'TRIG_P2_CHOICE1', 'TRIG_P2_CHOICE2'):
            for animal, index in labjack.ANIMAL_IDX.items():
                if index:
                    seen.setdefault(getattr(labjack, base) + index, []).append(f"{base}+{animal}")
        self.assertEqual({code: names for code, names in seen.items() if len(names) > 1}, {})
        for code in seen:
            self.assertTrue(1 <= code <= 255, code)          # 8 EIO data lines

    def test_labels(self):
        from hardware import events as hw_events
        ttl, neon, win = [], _RecordingNeon(), _FlipWin()
        with mock.patch.object(hw_events, 'send_trigger', lambda handle, code, *a, **k: ttl.append(code)):
            hw_events.callonflip_ranking_start(win, neon, None, 2, 3)
            self.assertEqual((ttl, neon.names()), ([], []))  # nothing before the flip
            win.flip()
            hw_events.callonflip_ranking_onset(win, neon, None, 2, 3, 'change', 'PROBE1_SYNERGY_CHANGE', 1)
            win.flip()
            hw_events.on_ranking_confirm(neon, None, 2, 3, 'PROBE1_SYNERGY', 1)
            hw_events.on_ranking_no_response(neon, 2, 3, 'PROBE2_COMPETENCE', 'timeout', 2)
            hw_events.on_ranking_end(neon, None, 2, 3, 'aborted')
        self.assertEqual(ttl, [12, 16, 24, 32])               # no TTL for a timeout
        self.assertEqual(neon.events, [
            ('P2_BLOCK_03_RANKING_START', None),
            ('P2_BLOCK_03_RANKING_PROBE1_SYNERGY_CHANGE_ONSET', 1),
            ('P2_BLOCK_03_RANKING_PROBE1_SYNERGY_CONFIRM', 1),
            ('P2_BLOCK_03_RANKING_PROBE2_COMPETENCE_TIMEOUT', 2),
            ('P2_BLOCK_03_RANKING_END_ABORTED', None),
        ])

    def test_block_ranking_passes_hardware_group_and_position(self):
        import task.block as block_mod
        seen = {}

        def fake_make_env(*args, **kwargs):
            seen['env'] = (args[3], args[5], kwargs)
            return 'ranking_env'

        def fake_run(ranking_env, block_index, presentation_pos, conditions=None, show_intro=True):
            seen['run'] = (ranking_env, block_index, presentation_pos, conditions, show_intro)
            return SimpleNamespace(aborted=False)

        env = SimpleNamespace(win=None, global_clock=None, stim=STIM, subject_id='x', session_id='S',
                              handle='LJ', neon_client='NEON', counterbalance_group='B')
        with mock.patch.object(block_mod, 'make_ranking_env', fake_make_env), \
             mock.patch.object(block_mod, 'run_block_rankings', fake_run):
            block_mod.run_block_ranking(env, 5, 2)
        self.assertEqual(seen['env'], ('x', 'S', {'lj_handle': 'LJ', 'neon': 'NEON', 'counterbalance_group': 'B'}))
        self.assertEqual(seen['run'], ('ranking_env', 5, 2, None, True))   # Inference-matched, intro shown

    def test_esc_in_the_ranking_ends_the_session(self):
        import task.block as block_mod
        env = SimpleNamespace(win=mock.Mock(), global_clock=None, stim=STIM, subject_id='x', session_id=None,
                              handle=None, neon_client=None, counterbalance_group=None)
        with mock.patch.object(block_mod, 'make_ranking_env', lambda *a, **k: None), \
             mock.patch.object(block_mod, 'run_block_rankings', lambda *a, **k: SimpleNamespace(aborted=True)), \
             mock.patch.object(block_mod.core, 'quit') as quit_mock:
            block_mod.run_block_ranking(env, 0, 0)
        env.win.close.assert_called_once()
        quit_mock.assert_called_once()


class TestRankingEventsScreen(ScreenBase):
    """Events during real ranking screens: flip alignment, timeout, Esc."""

    def setUp(self):
        super().setUp()
        from hardware import events as hw_events
        self.n_flips, self.in_flip = 0, False
        real_flip = self.win.flip

        def counting_flip(*args, **kwargs):
            self.n_flips += 1
            self.in_flip = True
            try:
                return real_flip(*args, **kwargs)
            finally:
                self.in_flip = False

        self.win.flip = counting_flip
        self.addCleanup(delattr, self.win, 'flip')
        self.ttl = []
        patcher = mock.patch.object(hw_events, 'send_trigger',
                                    lambda handle, code, *a, **k: self.ttl.append((code, self.n_flips, self.in_flip)))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.neon = _RecordingNeon()

    def run_rankings(self, block_index, *scripts, show_intro=False):
        import task.ranking.assessments as assessments

        def one_frame_intro(win, text, advance_key='space'):
            win.flip()

        env = self.env(*scripts)
        env.lj_handle, env.neon = 'LJ', self.neon
        with mock.patch.object(assessments, 'show_instructions', one_frame_intro):
            return run_block_rankings(env, block_index, 0, show_intro=show_intro)

    def codes(self):
        return [code for code, _, _ in self.ttl]

    def test_flip_alignment_with_intro(self):
        def ten_frame_feedback(win, draw):                         # the confirm must not wait for this
            for _ in range(10):                                    # fixed frames: independent of the refresh rate
                draw(True)
                win.flip()

        with mock.patch.object(flow, '_show_confirmation_feedback', ten_frame_feedback):
            out = self.run_rankings(0, BASELINE_KEYS, CONTINUE, _script('return'), CONTINUE, CONTINUE,
                                    _script('return'), show_intro=True)
        self.assertFalse(out.aborted)
        self.assertEqual(self.codes(), [11, 13, 23, 15, 21, 23, 17, 15, 21, 23, 31])
        start, baseline_onset, confirm = self.ttl[:3]
        self.assertEqual((start[1], start[2]), (1, True))          # the intro's flip
        self.assertTrue(baseline_onset[2])
        self.assertGreater(baseline_onset[1], start[1])
        self.assertFalse(confirm[2])
        # the confirm goes out at the key press, before the 10 feedback frames that follow it
        next_onset = self.ttl[3]
        self.assertGreaterEqual(next_onset[1] - confirm[1], 10)
        for code, _, in_flip in self.ttl:
            self.assertEqual(in_flip, code not in (23, 31), code)

        # the intro does not change what is saved
        rows = self.rows('rankings.csv')
        self.assertEqual([r['ranking_id'] for r in rows], ['b0_baseline', 'b0_probe1_synergy',
                                                           'b0_probe2_synergy'])
        # two synergy probes: the probe number keeps their Neon labels apart
        prefix = 'P1_BLOCK_00_RANKING'
        self.assertEqual(self.neon.names(), [
            f'{prefix}_START', f'{prefix}_BASELINE_ONSET', f'{prefix}_BASELINE_CONFIRM',
            f'{prefix}_PROBE1_SYNERGY_CHANGE_ONSET', f'{prefix}_PROBE1_SYNERGY_ONSET', f'{prefix}_PROBE1_SYNERGY_CONFIRM',
            f'{prefix}_RESET_ONSET',
            f'{prefix}_PROBE2_SYNERGY_CHANGE_ONSET', f'{prefix}_PROBE2_SYNERGY_ONSET', f'{prefix}_PROBE2_SYNERGY_CONFIRM',
            f'{prefix}_END_COMPLETE'])
        self.assertEqual([index for name, index in self.neon.events if 'PROBE' in name or 'RESET' in name],
                         [1, 1, 1, 2, 2, 2, 2])

    def test_without_intro_start_goes_out_with_the_baseline_onset(self):
        self.run_rankings(3, BASELINE_KEYS, CONTINUE, _script('return'), CONTINUE, CONTINUE, _script('return'))
        self.assertEqual(self.codes(), [12, 14, 24, 16, 22, 24, 18, 16, 22, 24, 32])   # block 3 is phase_2
        self.assertEqual(self.ttl[0][1], self.ttl[1][1])
        self.assertEqual(self.neon.names()[:2], ['P2_BLOCK_03_RANKING_START', 'P2_BLOCK_03_RANKING_BASELINE_ONSET'])
        self.assertEqual(self.neon.names()[-1], 'P2_BLOCK_03_RANKING_END_COMPLETE')
        self.assertEqual([n for n in self.neon.names() if n.endswith('_CONFIRM') and 'PROBE' in n],
                         ['P2_BLOCK_03_RANKING_PROBE1_COMPETENCE_CONFIRM', 'P2_BLOCK_03_RANKING_PROBE2_COMPETENCE_CONFIRM'])

    def test_baseline_timeout_is_neon_only_and_ends_the_ranking(self):
        with mock.patch.object(R, 'RANKING_MAX_TIME', 0.3):
            out = self.run_rankings(0, _script('space'))
        self.assertEqual((out.baseline.status, out.revised), ('timeout', []))
        self.assertEqual(self.codes(), [11, 13, 31])               # no confirm
        self.assertEqual(self.neon.names(), ['P1_BLOCK_00_RANKING_START', 'P1_BLOCK_00_RANKING_BASELINE_ONSET',
                                             'P1_BLOCK_00_RANKING_BASELINE_TIMEOUT',
                                             'P1_BLOCK_00_RANKING_END_TIMEOUT'])

    def test_esc_on_a_revised_ranking(self):
        out = self.run_rankings(0, BASELINE_KEYS, CONTINUE, _script('escape'))
        self.assertTrue(out.aborted)
        self.assertEqual(self.codes(), [11, 13, 23, 15, 21, 31])
        self.assertEqual(self.neon.names()[-2:], ['P1_BLOCK_00_RANKING_PROBE1_SYNERGY_ABORTED',
                                                  'P1_BLOCK_00_RANKING_END_ABORTED'])
        self.assertEqual(self.rows('rankings.csv')[-1]['status'], 'aborted')

    def test_esc_on_the_change_and_reset_screens(self):
        out = self.run_rankings(0, BASELINE_KEYS, _script('escape'))
        self.assertTrue(out.aborted)
        self.assertEqual(self.neon.names()[-2:], ['P1_BLOCK_00_RANKING_PROBE1_SYNERGY_CHANGE_ABORTED',
                                                  'P1_BLOCK_00_RANKING_END_ABORTED'])
        self.neon.events.clear()
        self.ttl.clear()
        out = self.run_rankings(0, BASELINE_KEYS, CONTINUE, _script('return'), _script('escape'))
        self.assertTrue(out.aborted)
        self.assertEqual(self.codes()[-2:], [17, 31])
        self.assertEqual(self.neon.names()[-2:], ['P1_BLOCK_00_RANKING_RESET_ABORTED',
                                                  'P1_BLOCK_00_RANKING_END_ABORTED'])


if __name__ == '__main__':
    unittest.main()
