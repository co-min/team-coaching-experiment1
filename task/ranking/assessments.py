"""
assessments.py
--------------
평가(assessment) 하나를 처음부터 끝까지 실행하고, 각 순위의 결과를 저장합니다.

    run_block_rankings  블록 끝: 안내 화면 → 공유 기준(baseline) 팀 점수 순위 1번
                        → 기준 순위 확신도 (순위가 그대로 보이는 채로, config.confidence)
                        → probe 1: 가상 변화 안내 → 수정 순위 (기준 순위에서 출발)
                        → "원래 상황으로" 안내
                        → probe 2: 가상 변화 안내 → 수정 순위 (다시 기준 순위에서 출발)

두 수정 순위는 같은 기준 순위에서 출발하고(1번 수정 결과와 무관), 두 가상 변화는
각각 원래 속성값에 따로 적용됩니다(Attributes.with_change). 기준 순위가 완료되지
않으면(시간 초과 등) 수정 순위는 진행하지 않습니다 — 빈 자리를 채워 넣지 않습니다.

확신도(CONFIDENCE_ENABLED 일 때): 기준 순위가 저장된 "뒤"에 한 번 묻고 confidence.csv 에 씁니다.
기준 순위가 시간 초과면 화면 없이 'skipped' 행만 남깁니다. 확신도에서 Esc 면 probe 없이 중단.
probe(수정 순위) 뒤에는 확신도를 묻지 않습니다.

블록의 phase, 순위 도메인, 가상 변화 조건과 그 순서(Inference-matched Balanced)는 모두 "원래 블록 번호"로
스케줄에서 찾습니다 (config.ranking). 제시 위치(presentation_pos)는 기록에만 쓰입니다.
두 probe 는 모두 그 블록에서 추론하는 속성을 바꾸므로 속성이 같을 수 있습니다. 그래서 probe 는 위치로
구별합니다: ranking_id (= JSON 파일 이름) 는 b{블록}_probe{위치}_{속성}, Neon 라벨은 PROBE{위치}_{속성},
기준 순위 행의 probe_order 는 'synergy:A+B>synergy:B+D' 처럼 대상까지 적습니다.

숨은 속성(시너지 / 능력)은 순위로 묻지 않습니다. 그 평가는 별도 모듈의
High / Medium / Low 평가 페이지가 맡습니다.

정답은 Performance(i, j, d) = S(i, j) × (C_i(d) + C_j(d)) 이며, 원래 자극 표
(items.load_attributes)에서 계산합니다. 학습 시행에 쓰인 "순위로 변환된 점수"가 아닙니다.

선택지 표시 순서는 (참가자 id, ranking_id) 로 만든 seed 로 섞습니다.
그래서 같은 참가자·같은 순위는 언제 다시 실행해도 같은 순서가 나오고(재현 가능),
그 순서는 결과에 기록됩니다.

LabJack / Neon 이벤트 (hardware/events.py, 코드 P1 / P2 는 "원래 블록"의 phase)
    안내 화면 flip            11 / 12   P{p}_BLOCK_{bb}_RANKING_START
    기준 순위 첫 flip         13 / 14   ..._RANKING_BASELINE_ONSET
    확신도 화면 첫 flip       25 / 26   ..._RANKING_BASELINE_CONFIDENCE_ONSET
    확신도 Space 로 확정      27 / 28   ..._RANKING_BASELINE_CONFIDENCE_{1-4}_CONFIRM
    가상 변화 화면 첫 flip    15 / 16   ..._RANKING_PROBE{n}_{KIND}_CHANGE_ONSET
    "원래 상황으로" 첫 flip   17 / 18   ..._RANKING_RESET_ONSET          (probe 2 앞)
    수정 순위 첫 flip         21 / 22   ..._RANKING_PROBE{n}_{KIND}_ONSET
    Enter 로 제출             23 / 24   ..._RANKING_{BASELINE|PROBE{n}_{KIND}}_CONFIRM
    시간 초과 / Esc           Neon 만   ..._{화면}_TIMEOUT / ..._{화면}_ABORTED
    순위 평가 끝              31 / 32   ..._RANKING_END_{COMPLETE|TIMEOUT|ABORTED}
화면 안의 키 입력 하나하나는 보내지 않습니다 (ranking_events.csv 에 있음).
"""

import random
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from config import confidence as C
from config.ranking import PROBE_CONDITIONS, RANKING_KEYS
from config.ranking_strings import rt
from config.settings import BLOCK_PHASES
from config.strings import t
from hardware.events import (
    PHASE_INT, callonflip_ranking_onset, callonflip_ranking_start, on_ranking_confirm, on_ranking_end,
    on_ranking_no_response,
)
from hardware.neon import NullNeonClient
from recording.confidence_writers import append_confidence_row
from recording.ranking_writers import save_ranking
from recording.stimuli_loader import StimulusSet
from task.confidence.run import (
    ConfidenceResponse, ConfidenceSpec, build_confidence_row, run_confidence, skipped_response,
)
from task.confidence.view import ConfidenceView
from task.ranking.flow import (
    ABORTED, COMPLETE, TIMEOUT, RankingResult, run_revised_ranking, run_sequential_ranking, show_change_screen,
    show_reset_screen,
)
from task.ranking.items import Attributes, Change, RankItem, RankingSpec, load_attributes, pair_items, role_map
from task.ranking.record import build_ranking_record
from task.ranking.schedule import probe_label, ranking_domain
from task.ranking.view import ChangeDisplay, RankingView, domain_label, key_names
from task.screens.instructions import show_instructions


@dataclass
class RankingEnv:
    """모든 순위 화면이 함께 쓰는 실행 환경."""
    win:          Any                       # PsychoPy 창
    global_clock: Any                       # 세션 전체 시계
    source:       Any                       # 키 입력: task.ranking.inputs.KeySource (또는 ScriptedSource)
    stim:         StimulusSet               # 자극 정보 (블록별 동물, 역할 코드, 색 등)
    attrs:        Attributes                # 원래(가상 변화 전) 속성값 — 절대 수정하지 않음
    subject_id:   str
    subject_dir:  Path                      # 결과 파일을 쓸 폴더
    session_id:   Optional[str] = None
    counterbalance_group: Optional[str] = None   # 'A' | 'B' (task.schedule.counterbalance_group)
    lj_handle:    Any = None                # LabJack 핸들. None 이면 TTL 을 보내지 않음
    neon:         Any = field(default_factory=NullNeonClient)   # Neon 이벤트 (기본: 보내지 않음)
    confidence_source: Any = None           # 확신도 키 입력 (CONFIDENCE_KEYS). None 이면 확신도 시작 때 실제 키보드로 만듦


def make_ranking_env(win, global_clock, stim: StimulusSet, subject_id: str, subject_dir: Path,
                     session_id: Optional[str] = None, lj_handle=None, neon=None,
                     counterbalance_group: Optional[str] = None) -> RankingEnv:
    """실제 키보드(RANKING_KEYS)와 원래 자극 표의 속성값으로 RankingEnv 를 만듭니다."""
    from task.ranking.inputs import KeySource
    if neon is None:
        neon = NullNeonClient()
    return RankingEnv(win=win, global_clock=global_clock, source=KeySource(), stim=stim,
                      attrs=load_attributes(stim.synergy, stim.competence_csv),
                      subject_id=subject_id, subject_dir=subject_dir,
                      session_id=session_id, counterbalance_group=counterbalance_group,
                      lj_handle=lj_handle, neon=neon, confidence_source=KeySource(C.CONFIDENCE_KEYS))


@dataclass(frozen=True)
class Probe:
    """가상 변화 probe 하나: 블록 안에서 몇 번째인지, 어느 도메인의 팀 점수를, 어떤 변화를 가정하고 묻는지.

    수정 순위는 domain 으로 묻습니다 (기준 순위와 같은 도메인).
    competence 변화는 반드시 같은 도메인의 실력을 바꿔야 합니다.
    """
    position: int           # 1 또는 2
    domain:   str
    change:   Change

    def __post_init__(self):
        if self.change.kind == 'competence' and self.change.domain != self.domain:
            raise ValueError(f"competence change on {self.change.domain!r} "
                             f"but the ranking domain is {self.domain!r}: {self}")


@dataclass(frozen=True)
class ProbeCondition:
    """도메인과 순서가 정해지지 않은 가상 변화 조건. 도메인·순서 스케줄과 따로 정의합니다.

    for_domain(domain, position) 으로 그 블록의 순위 도메인과 probe 위치에 묶어 Probe 를 만듭니다.
        competence : 그 도메인의 실력을 value 로 바꿈
        synergy    : 도메인과 상관없이 짝의 시너지를 value 로 바꿈 (효과는 그 도메인의 팀 점수로 평가)
    """
    kind:     str
    roles:    Tuple[str, ...]
    value:    float

    def for_domain(self, domain: str, position: int) -> Probe:
        """이 조건을 순위 도메인 domain, 블록 안의 위치 position 에 묶은 Probe."""
        if self.kind == 'competence':
            change_domain = domain          # 순위 도메인의 실력을 바꿈
        else:
            change_domain = None            # synergy 는 도메인과 상관없음
        change = Change(self.kind, self.roles, self.value, domain=change_domain)
        return Probe(position, domain, change)


@dataclass
class BlockRankings:
    """run_block_rankings 의 결과: 공유 기준 순위 하나와 그 뒤의 수정 순위들."""
    baseline: RankingResult
    revised:  List[RankingResult] = field(default_factory=list)
    aborted:  bool = False                  # 어느 화면에서든 Esc 로 중단했는지 (확신도 화면 포함)
    confidence: Optional[ConfidenceResponse] = None   # 기준 순위 확신도 (꺼져 있으면 None). status 는 따로


def block_conditions(block_index: int) -> List[ProbeCondition]:
    """이 블록의 실험용 가상 변화 조건들, 제시 순서대로 [probe 1, probe 2].

    config.ranking.PROBE_CONDITIONS[block_index] (Inference-matched Balanced 구성) 에서 "원래 블록 번호"로
    찾습니다. 두 조건은 같은 속성(그 블록에서 추론하는 속성)일 수 있으므로 속성이 아니라 위치로 구별합니다.
    """
    conditions = []
    for kind, roles, value in PROBE_CONDITIONS[block_index]:
        conditions.append(ProbeCondition(kind, tuple(roles), value))
    return conditions


def block_probes(block_index: int, conditions: Sequence[ProbeCondition],
                 domain: Optional[str] = None) -> List[Probe]:
    """이 블록의 probe 들을 conditions 의 순서대로 만듭니다 (위치 1, 2, ...).

    conditions : 제시 순서대로의 ProbeCondition 목록 (예: block_conditions(block_index))
    domain     : 순위 도메인. None 이면 PERFORMANCE_RANKING_DOMAINS[block_index] — 원래 블록 번호로
                 찾으므로 제시 순서와 상관없습니다. (연습 세션만 직접 넘김)
    """
    if domain is None:
        domain = ranking_domain(block_index)
    probes = []
    for position, condition in enumerate(conditions, start=1):
        probes.append(condition.for_domain(domain, position))
    return probes


# ── 도우미 ────────────────────────────────────────────────────────────────────

def _spec(env: RankingEnv, block_index: int, phase: str, ranking_id: str, **spec_fields) -> RankingSpec:
    """이 블록의 동물·역할 정보를 채운 RankingSpec 을 만듭니다.

    spec_fields : ranking_type, domain 등 RankingSpec 의 나머지 필드
    """
    group = tuple(env.stim.animal_groups[block_index])
    roles = role_map(group, env.stim.char_code)
    return RankingSpec(ranking_id=ranking_id, block_index=block_index, phase=phase, group=group,
                       roles=roles, **spec_fields)


def _shuffled(env: RankingEnv, spec: RankingSpec) -> List[RankItem]:
    """선택지를 재현 가능한 무작위 순서로 섞어 돌려줍니다.

    seed 는 "참가자 id|ranking_id" 문자열입니다. 따라서
        - 같은 참가자의 같은 순위 → 항상 같은 순서 (다시 실행해도 동일)
        - 참가자나 순위가 다르면 → 다른 순서
    random.Random(seed) 로 전용 난수 생성기를 만들어, 실험의 다른 난수에 영향을 주지 않습니다.
    """
    items = pair_items(spec.group, env.stim.char_code)
    seed = f"{env.subject_id}|{spec.ranking_id}"
    random.Random(seed).shuffle(items)
    return items


def _save(env: RankingEnv, result: RankingResult, change_level: Optional[str] = None,
          change_level_from: Optional[str] = None) -> RankingResult:
    """결과를 기록으로 바꿔 파일에 씁니다 (JSON + rankings.csv + ranking_events.csv)."""
    record, events = build_ranking_record(result, env.attrs, env.subject_id, env.session_id, change_level,
                                          change_level_from)
    save_ranking(env.subject_dir, record, events)
    return result


def _rounded(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return round(value, 5)


def change_level(stim: StimulusSet, change: Change) -> tuple:
    """가상 변화의 새 값이 과제의 색 규칙에서 몇 단계인지: (단계 이름, 색).

    competence : 학습 과제의 테두리 색 규칙 (stim.competence_level / stim.comp_color)
    synergy    : synergy 표의 값들을 크기순으로 정렬했을 때의 위치 (stim.synergy_level)
                 표에 없는 값이면 ValueError (화면에 보여 줄 색이 없기 때문).
    단계 규칙은 recording/stimuli_loader.py 한 곳에만 있고, 속성 평가(task/estimate)도 같은 규칙을 씁니다.
    """
    if change.kind == 'competence':
        return stim.competence_level(change.value), stim.comp_color(change.value)
    return stim.synergy_level(change.value), stim.synergy_color[change.value]


def original_level(stim: StimulusSet, attrs: Attributes, change: Change) -> tuple:
    """가상 변화 "전" 값의 단계: (단계 이름, 색). change_level 과 같은 규칙."""
    return change_level(stim, replace(change, value=attrs.value_of(change)))


def change_display(env: RankingEnv, spec: RankingSpec, change: Change) -> tuple:
    """가상 변화를 화면에 보여 줄 정보: (ChangeDisplay, 원래 단계 이름, 새 단계 이름).

    역할 코드를 동물 이름으로 바꾸고, 참가자용 문장을 만듭니다.
    """
    level_from, color_from = original_level(env.stim, env.attrs, change)
    level, color = change_level(env.stim, change)

    animals = []
    for role in change.roles:
        animals.append(spec.roles[role])

    old, new = rt(f"level_{level_from}"), rt(f"level_{level}")
    if change.kind == 'competence':
        text = rt("change_competence", domain=domain_label(change.domain), old=old, new=new)
    else:
        text = rt("change_synergy", old=old, new=new)
    return ChangeDisplay(change.kind, animals, color_from, color, text), level_from, level


# ── 진입점 ────────────────────────────────────────────────────────────────────

def run_block_rankings(env: RankingEnv, block_index: int, presentation_pos: int,
                       conditions: Optional[Sequence[ProbeCondition]] = None,
                       show_intro: bool = True, domain: Optional[str] = None) -> BlockRankings:
    """블록 끝의 순위 평가 전체: 안내 → 공유 기준 순위 → probe 1 → 변화 취소 안내 → probe 2.

    block_index      : 원래 블록 번호. phase·도메인·가상 변화 조건과 그 순서는 이것으로 찾습니다.
    presentation_pos : 이 참가자에게 이 블록이 몇 번째로 제시되는지 (0부터, 기록용)
    conditions       : 제시 순서대로의 가상 변화 조건 [probe 1, probe 2].
                       None 이면 실험용 조건 block_conditions(block_index) (테스트만 다른 값을 넘김)
    show_intro       : False 면 안내 화면을 건너뜀 (테스트). 시작 이벤트는 그때 기준 순위의 첫 flip 에 나감
    domain           : 순위 도메인. None 이면 ranking_domain(block_index) (연습 세션만 직접 넘김)
    반환              : BlockRankings
    부작용            : 순위마다 즉시 파일에 저장합니다 (중간에 중단돼도 앞의 결과는 남음).
                       LabJack / Neon 이벤트를 보냅니다 (모듈 설명 참고).

    기준 순위가 완료(complete)되지 않으면 — 중단이든 시간 초과든 — 일부만 고른
    순위를 그대로 저장하고 수정 순위는 진행하지 않습니다.
    Esc 로 중단되면 out.aborted 가 True 이고, 그 다음은 호출하는 쪽이 정합니다.
    """
    phase_number = PHASE_INT[BLOCK_PHASES[block_index]]

    # 시작 이벤트는 다음 flip 에: 안내 화면, 또는 안내가 없으면 기준 순위의 첫 화면.
    callonflip_ranking_start(env.win, env.neon, env.lj_handle, phase_number, block_index)
    if show_intro:
        show_instructions(env.win, rt("rank_intro_performance", key=key_names()['select']),
                          advance_key=RANKING_KEYS['select'][0])

    out = _run_rankings(env, block_index, presentation_pos, conditions, domain)

    if out.aborted:
        outcome = ABORTED
    else:
        outcome = out.baseline.status      # complete, 또는 기준 순위가 시간 초과면 timeout
    on_ranking_end(env.neon, env.lj_handle, phase_number, block_index, outcome)
    return out


def _run_rankings(env: RankingEnv, block_index: int, presentation_pos: int,
                  conditions: Optional[Sequence[ProbeCondition]], domain: Optional[str] = None) -> BlockRankings:
    """run_block_rankings 의 본체: 기준 순위 → probe 들. 안내 화면과 시작·끝 이벤트는 바깥에서."""
    phase = BLOCK_PHASES[block_index]
    if domain is None:
        domain = ranking_domain(block_index)
    if conditions is None:
        conditions = block_conditions(block_index)
    probes = block_probes(block_index, conditions, domain)

    # 기준 순위 행에 실제로 실행할 probe 들을 대상까지 적어 둡니다, 예: 'synergy:A+B>synergy:B+D'
    labels = []
    for probe in probes:
        labels.append(probe_label(probe.change.kind, probe.change.roles))

    # 1단계: 공유 기준 순위 (현재 속성으로 팀 점수 예측)
    baseline_id = f"b{block_index}_baseline"
    baseline_spec = _spec(env, block_index, phase, baseline_id, ranking_type='performance', domain=domain,
                          baseline_id=baseline_id, presentation_pos=presentation_pos,
                          counterbalance_group=env.counterbalance_group,
                          probe_order='>'.join(labels))
    prompt = rt("rank_prompt_performance", domain=domain_label(domain))
    confidence_views = None
    if C.CONFIDENCE_ENABLED:
        # 미리 만들어 둠: 기준 순위 제출 직후 확신도가 지체 없이 나타나도록
        confidence_views = _ranking_confidence_views(env, baseline_spec)
    on_onset, on_end = _ranking_events(env, block_index, 'baseline', 'BASELINE')
    baseline = run_sequential_ranking(env.win, env.global_clock, env.source, baseline_spec,
                                      _shuffled(env, baseline_spec), prompt, on_onset=on_onset, on_end=on_end)
    _save(env, baseline)
    out = BlockRankings(baseline, aborted=baseline.aborted)
    if baseline.status != COMPLETE:
        if baseline.status == TIMEOUT and C.CONFIDENCE_ENABLED:
            _save_confidence(env, baseline_spec, baseline, skipped_response('baseline_timeout'))
        return out

    # 1.5단계: 기준 순위 확신도 (기준 순위는 이미 저장됨, 순위는 화면에 그대로)
    if C.CONFIDENCE_ENABLED:
        out.confidence = _run_baseline_confidence(env, baseline_spec, baseline, confidence_views)
        if out.confidence.aborted:
            out.aborted = True
            return out

    # 두 수정 순위가 함께 쓰는 출발 순위. 튜플이라 1번 수정이 바꿀 수 없습니다.
    original = tuple(baseline.final)

    # 2단계: probe 들 (두 번째부터는 앞의 변화가 취소됐음을 먼저 알림)
    for probe in probes:
        reset = None
        if probe.position > 1:
            on_onset, _ = _ranking_events(env, block_index, 'reset', 'RESET', probe.position)
            reset = show_reset_screen(env.win, env.global_clock, env.source, domain, on_onset=on_onset)
            if reset['aborted']:
                _static_screen_aborted(env, block_index, 'RESET', probe.position)
                out.aborted = True
                return out

        revised = _run_probe(env, baseline_spec, probe, original, reset)
        if revised is None:                 # 가상 변화 화면에서 중단
            out.aborted = True
            return out
        out.revised.append(revised)
        if revised.aborted:
            out.aborted = True
            return out
    return out


def _ranking_confidence_views(env: RankingEnv, baseline_spec: RankingSpec) -> tuple:
    """기준 순위 확신도 화면: (배경 RankingView, ConfidenceView).

    배경은 기준 순위 화면과 같은 배치이고, 맨 위 안내 문장 자리에 확신도 질문이 들어갑니다.
    척도는 오른쪽 열(선택지가 있던 자리)에 놓입니다.
    """
    n_items = len(pair_items(baseline_spec.group, env.stim.char_code))
    background = RankingView(env.win, n_items, baseline_spec.group, baseline_spec.domain,
                             t("confidence_question_ranking"), mode='sequential')
    scale = ConfidenceView(env.win, question=None, center=(background.option_x, 0), scale=0.6)
    return background, scale


def _baseline_confidence_spec(baseline_spec: RankingSpec, baseline: RankingResult) -> ConfidenceSpec:
    """기준 순위 확신도의 기록 정보. assessment_id 는 rankings.csv 의 ranking_id 와 같습니다."""
    return ConfidenceSpec(assessment='ranking', assessment_id=baseline_spec.ranking_id,
                          block_idx=baseline_spec.block_index, phase=baseline_spec.phase,
                          phase_number=PHASE_INT[baseline_spec.phase], checkpoint='baseline',
                          presentation_pos=baseline_spec.presentation_pos, n_items=len(baseline.display_order),
                          ranking_domain=baseline_spec.domain,
                          ranking_shown='|'.join(item.key for item in baseline.final) or None,
                          ranking_shown_animals='|'.join(item.label for item in baseline.final) or None)


def _save_confidence(env: RankingEnv, baseline_spec: RankingSpec, baseline: RankingResult,
                     response: ConfidenceResponse) -> ConfidenceResponse:
    """확신도 한 줄을 confidence.csv 에 씁니다."""
    spec = _baseline_confidence_spec(baseline_spec, baseline)
    append_confidence_row(env.subject_dir, build_confidence_row(spec, response, env.subject_id, env.session_id,
                                                                env.counterbalance_group))
    return response


def _run_baseline_confidence(env: RankingEnv, baseline_spec: RankingSpec, baseline: RankingResult,
                             views: tuple) -> ConfidenceResponse:
    """완료된 기준 순위를 보여 준 채로 확신도를 묻고 저장합니다. Esc 면 status 'aborted'."""
    background, scale = views
    source = env.confidence_source
    if source is None:
        from task.ranking.inputs import KeySource
        source = env.confidence_source = KeySource(C.CONFIDENCE_KEYS)
    ranking = list(baseline.final)
    response = run_confidence(env.win, env.global_clock, source, scale,
                              _baseline_confidence_spec(baseline_spec, baseline), env.neon, env.lj_handle,
                              background=lambda: background.draw_confirmed_ranking(ranking))
    return _save_confidence(env, baseline_spec, baseline, response)


def _probe_screen(probe: Probe) -> str:
    """probe 의 Neon 라벨 부분, 예) 'PROBE1_COMPETENCE'."""
    return f"PROBE{probe.position}_{probe.change.kind.upper()}"


def _ranking_events(env: RankingEnv, block_index: int, kind: str, screen: str,
                    probe_pos: Optional[int] = None) -> tuple:
    """화면 하나의 (on_onset, on_end) — flow.py 가 정해진 순간에 부르는 하드웨어 이벤트.

    kind   : 'baseline' | 'change' | 'reset' | 'revised' (TTL 코드를 고름)
    screen : Neon 라벨 부분 ('BASELINE', 'RESET', 'PROBE1_SYNERGY_CHANGE', 'PROBE1_SYNERGY' 등)
    on_end(status) : 제출(complete) → TTL + Neon CONFIRM, 시간 초과·중단 → Neon 만
    """
    phase_number = PHASE_INT[BLOCK_PHASES[block_index]]

    def on_onset():
        callonflip_ranking_onset(env.win, env.neon, env.lj_handle, phase_number, block_index, kind, screen,
                                 probe_pos)

    def on_end(status):
        if status == COMPLETE:
            on_ranking_confirm(env.neon, env.lj_handle, phase_number, block_index, screen, probe_pos)
        else:
            on_ranking_no_response(env.neon, phase_number, block_index, screen, status, probe_pos)

    return on_onset, on_end


def _static_screen_aborted(env: RankingEnv, block_index: int, screen: str, probe_pos: int) -> None:
    """안내 화면(가상 변화 / 원래 상황으로)에서 Esc: Neon 에만 알림."""
    phase_number = PHASE_INT[BLOCK_PHASES[block_index]]
    on_ranking_no_response(env.neon, phase_number, block_index, screen, ABORTED, probe_pos)


def _run_probe(env: RankingEnv, baseline_spec: RankingSpec, probe: Probe, original: Sequence[RankItem],
               reset: Optional[Dict]) -> Optional[RankingResult]:
    """probe 하나: 가상 변화 안내 → 수정 순위(original 에서 출발) → 저장.

    reset : 이 probe 앞에 보여 준 "원래 상황으로" 화면의 결과 (1번째 probe 는 None)
    반환   : 수정 순위 결과. 가상 변화 화면에서 Esc 로 중단하면 None
    """
    spec = replace(baseline_spec, ranking_id=f"b{baseline_spec.block_index}_probe{probe.position}_{probe.change.kind}",
                   ranking_type='counterfactual', probe_pos=probe.position, change=probe.change)

    block_index = baseline_spec.block_index
    screen = _probe_screen(probe)

    display, level_from, level = change_display(env, spec, probe.change)
    on_onset, _ = _ranking_events(env, block_index, 'change', f"{screen}_CHANGE", probe.position)
    change_screen = show_change_screen(env.win, env.global_clock, env.source, display, probe.domain,
                                       on_onset=on_onset)
    if change_screen['aborted']:
        _static_screen_aborted(env, block_index, f"{screen}_CHANGE", probe.position)
        return None

    on_onset, on_end = _ranking_events(env, block_index, 'revised', screen, probe.position)
    revised = run_revised_ranking(env.win, env.global_clock, env.source, spec, list(original),
                                  rt("rank_prompt_revised", domain=domain_label(probe.domain)), display,
                                  on_onset=on_onset, on_end=on_end)

    # 안내 화면들의 시간 정보를 수정 순위 결과에 붙여 저장
    revised.change_onset_global = _rounded(change_screen['onset'])
    revised.change_rt = change_screen['rt']
    if reset is not None:
        revised.reset_onset_global = _rounded(reset['onset'])
        revised.reset_rt = reset['rt']
    _save(env, revised, change_level=level, change_level_from=level_from)
    return revised
