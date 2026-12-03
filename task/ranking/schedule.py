"""
schedule.py
-----------
블록별 performance 순위 도메인과 probe 순서 스케줄을 검사합니다.

    ranking_domain            이 블록의 순위 도메인
    probe_label               probe 하나의 이름, 예: 'synergy:A+B', 'competence:C'
    probe_order               이 블록의 probe 이름들, 제시 순서대로 (예: ('synergy:A+B', 'synergy:B+D'))
    ranking_domain_problems   도메인 스케줄 자체의 균형 검사 (실행 전)
    probe_condition_problems  probe 조건 스케줄 자체의 검사 (실행 전)
    saved_ranking_problems    저장된 rankings.csv 행이 스케줄을 따랐는지 검사 (실행 후)

두 스케줄 모두 "원래 블록 번호"로 찾습니다. 제시 순서(그룹 A/B)와 상관없습니다.

도메인 스케줄 규칙 (블록 6개, 도메인 3개 기준)
    1. 블록 수 = 과제의 블록 수
    2. 모르는 도메인이 없음
    3. 각 도메인은 phase 마다 같은 횟수(phase_1 에 1번, phase_2 에 1번) 나옴
       → phase 마다 맞으면 전체 횟수(2번)도 저절로 맞습니다.
    4. 같은 도메인이 연속한 두 블록에 나오지 않음 (원래 블록 번호 순서 기준)

probe 조건 규칙 (config.ranking.PROBE_CONDITIONS, Inference-matched Balanced)
    1. 블록 수 = 과제의 블록 수
    2. 블록마다 probe 가 2개
    3. 두 probe 모두 그 블록에서 "추론해야 하는" 속성을 바꿈 (PROBE_KIND_BY_PHASE:
       phase_1 → synergy, phase_2 → competence)
    4. 역할 코드가 올바름 (competence 1명, synergy 서로 다른 2명, A–D 중)
    5. 한 블록의 두 probe 는 서로 다른 대상(동물 / 짝)을 바꿈

저장 데이터 규칙 (행 하나씩)
    - ranking_id 가 겹치지 않음 (같은 속성의 probe 두 개가 서로 덮어쓰지 않음)
    - 행의 도메인·phase 가 그 블록의 스케줄과 같음
    - 블록마다 기준(baseline) 순위는 하나, baseline_id 는 자기 자신, probe 순서가 스케줄과 같음
    - 수정(revised) 순위는
        같은 블록의 완료된 기준 순위를 가리킴, 같은 도메인
        출발 순위(initial_ranking) = 기준 순위의 최종 순위 (두 probe 모두)
        probe_pos 의 속성(change_kind)과 대상(change_roles)이 그 블록의 스케줄과 같음,
        (블록, probe_pos) 마다 하나
        competence 변화는 순위 도메인의 실력을 바꿈, synergy 변화는 도메인이 없음

검사 함수는 모두 "문제 문장의 목록"을 돌려줍니다. 빈 목록이면 통과입니다.
psychopy를 쓰지 않으므로 테스트에서 창 없이 import할 수 있습니다.
"""

from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from config.ranking import PERFORMANCE_RANKING_DOMAINS, PROBE_CONDITIONS, PROBE_KIND_BY_PHASE

# probe 조건 하나: (속성, 역할 코드, 새 값), 예: ('synergy', ('A', 'B'), 0.8)
Condition = Tuple[str, Tuple[str, ...], float]


def ranking_domain(block_index: int) -> str:
    """이 블록의 performance 순위 도메인."""
    return PERFORMANCE_RANKING_DOMAINS[block_index]


def probe_label(kind: str, roles: Sequence[str]) -> str:
    """probe 하나의 이름: 속성과 바뀌는 대상, 예: 'synergy:A+B', 'competence:C'.
    같은 속성의 probe 두 개를 구별하므로 rankings.csv 의 probe_order 열에 씁니다."""
    return f"{kind}:{'+'.join(sorted(roles))}"


def probe_order(block_index: int, conditions: Optional[Sequence[Sequence[Condition]]] = None) -> Tuple[str, ...]:
    """이 블록의 probe 이름들, 제시 순서대로 (예: ('synergy:A+B', 'synergy:B+D')).

    conditions : 블록별 probe 조건. None 이면 config.ranking.PROBE_CONDITIONS
    """
    if conditions is None:
        conditions = PROBE_CONDITIONS
    labels = []
    for kind, roles, _ in conditions[block_index]:
        labels.append(probe_label(kind, roles))
    return tuple(labels)


# ── 스케줄 검사 (실행 전) ─────────────────────────────────────────────────────

def ranking_domain_problems(schedule: Sequence[str], phases: Sequence[str],
                            domains: Sequence[str]) -> List[str]:
    """스케줄이 규칙을 어기는 곳을 문장 목록으로 돌려줍니다. 빈 목록이면 통과.

    schedule : 블록별 순위 도메인 (예: PERFORMANCE_RANKING_DOMAINS)
    phases   : 블록별 phase (settings.BLOCK_PHASES)
    domains  : 과제의 도메인 목록 (settings.DOMAINS)
    """
    # 규칙 1: 블록 수가 다르면 나머지 검사는 의미가 없으므로 바로 돌려줍니다.
    if len(schedule) != len(phases):
        return [f"schedule has {len(schedule)} blocks, task has {len(phases)}"]

    problems = []
    problems += _unknown_domain_problems(schedule, domains)        # 규칙 2
    problems += _phase_count_problems(schedule, phases, domains)   # 규칙 3
    problems += _back_to_back_problems(schedule)                   # 규칙 4
    return problems


def _unknown_domain_problems(schedule: Sequence[str], domains: Sequence[str]) -> List[str]:
    """규칙 2: 과제에 없는 도메인 이름이 있는지."""
    unknown = []
    for domain in schedule:
        if domain not in domains and domain not in unknown:
            unknown.append(domain)

    if unknown:
        return [f"unknown domains {sorted(unknown)}"]
    return []


def _phase_count_problems(schedule: Sequence[str], phases: Sequence[str],
                          domains: Sequence[str]) -> List[str]:
    """규칙 3: phase 마다 각 도메인이 같은 횟수 나오는지 (phase 당 3블록 ÷ 3도메인 = 1번)."""
    problems = []
    n_domains = len(domains)

    for phase in sorted(set(phases)):
        # 이 phase 에 속한 블록들의 도메인만 모읍니다.
        domains_in_phase = []
        for block_index in range(len(schedule)):
            if phases[block_index] == phase:
                domains_in_phase.append(schedule[block_index])

        n_blocks = len(domains_in_phase)
        if n_blocks % n_domains != 0:
            problems.append(f"{phase}: {n_blocks} blocks cannot be split evenly over {n_domains} domains")

        expected = n_blocks // n_domains
        for domain in domains:
            actual = domains_in_phase.count(domain)
            if actual != expected:
                problems.append(f"domain {domain}: {actual} {phase} blocks, expected {expected}")
    return problems


def _back_to_back_problems(schedule: Sequence[str]) -> List[str]:
    """규칙 4: 같은 도메인이 연속한 두 블록에 나오지 않는지."""
    problems = []
    for block_index in range(1, len(schedule)):
        previous_domain = schedule[block_index - 1]
        current_domain = schedule[block_index]
        if current_domain == previous_domain:
            problems.append(f"blocks {block_index - 1} and {block_index} both use {current_domain}")
    return problems


def probe_condition_problems(conditions: Sequence[Sequence[Condition]], phases: Sequence[str],
                             kind_by_phase: Mapping[str, str] = PROBE_KIND_BY_PHASE,
                             roles: str = 'ABCD', n_probes: int = 2) -> List[str]:
    """probe 조건 스케줄이 규칙을 어기는 곳을 문장 목록으로 돌려줍니다. 빈 목록이면 통과.

    conditions    : 블록별 probe 조건 (예: PROBE_CONDITIONS), 각 블록은 (속성, 역할 코드, 새 값) 의 목록
    phases        : 블록별 phase (settings.BLOCK_PHASES)
    kind_by_phase : phase → 그 블록에서 추론하는(probe 가 바꾸는) 속성
    """
    # 규칙 1
    if len(conditions) != len(phases):
        return [f"probe conditions have {len(conditions)} blocks, task has {len(phases)}"]

    problems = []
    for block_index, block in enumerate(conditions):
        # 규칙 2
        if len(block) != n_probes:
            problems.append(f"block {block_index}: {len(block)} probes, expected {n_probes}")
        expected_kind = kind_by_phase[phases[block_index]]
        targets = []
        for position, (kind, probe_roles, _) in enumerate(block, start=1):
            label = f"block {block_index} probe {position}"
            # 규칙 3
            if kind != expected_kind:
                problems.append(f"{label}: changes {kind!r}, block {block_index} ({phases[block_index]}) "
                                f"infers {expected_kind!r}")
            # 규칙 4
            n_roles = 1 if kind == 'competence' else 2
            if (len(probe_roles) != n_roles or len(set(probe_roles)) != len(probe_roles)
                    or any(role not in roles for role in probe_roles)):
                problems.append(f"{label}: roles {list(probe_roles)} invalid for a {kind} change")
            targets.append(probe_label(kind, probe_roles))
        # 규칙 5
        if len(set(targets)) != len(targets):
            problems.append(f"block {block_index}: probes change the same target {targets}")
    return problems


# ── 저장 데이터 검사 (실행 후) ────────────────────────────────────────────────

def saved_ranking_problems(rows: Sequence[Mapping[str, str]], schedule: Sequence[str],
                           phases: Sequence[str], probe_conditions: Sequence[Sequence[Condition]]) -> List[str]:
    """rankings.csv 의 행들이 스케줄을 따랐는지 검사합니다. 빈 목록이면 통과.

    rows             : csv.DictReader 로 읽은 rankings.csv 행 (모든 값은 문자열, None 은 빈 칸 '')
    probe_conditions : 블록별 probe 조건 (예: PROBE_CONDITIONS)
    일부 블록만 실행했어도 저장된 행만 검사하므로 그대로 쓸 수 있습니다.
    """
    problems = []

    # 수정 순위에서 자기 기준 순위를 찾을 수 있도록 ranking_id 로 찾아보는 사전을 만듭니다.
    # 같은 id 가 두 번 나오면 한 순위가 다른 순위를 덮어쓴 것입니다 (JSON 파일 이름도 id).
    rows_by_id = {}
    for row in rows:
        if row['ranking_id'] in rows_by_id:
            problems.append(f"{row['ranking_id']}: ranking_id saved more than once")
        rows_by_id[row['ranking_id']] = row

    baselines_per_block: Dict[int, int] = {}
    revised_per_probe: Dict[Tuple[int, str], int] = {}

    for row in rows:
        block_index = _block_index_or_none(row, len(schedule))
        if block_index is None:
            problems.append(f"{row['ranking_id']}: block_index {row['block_index']!r} "
                            f"is not a block of the schedule (0–{len(schedule) - 1})")
            continue

        problems += _block_match_problems(row, block_index, schedule, phases)
        if row['ranking_type'] == 'performance':
            baselines_per_block[block_index] = baselines_per_block.get(block_index, 0) + 1
            problems += _baseline_row_problems(row, block_index, probe_conditions)
        if row['ranking_type'] == 'counterfactual':
            key = (block_index, row['probe_pos'])
            revised_per_probe[key] = revised_per_probe.get(key, 0) + 1
            problems += _revised_row_problems(row, block_index, rows_by_id, probe_conditions)

    for block_index, count in sorted(baselines_per_block.items()):
        if count > 1:
            problems.append(f"block {block_index}: {count} baseline rankings, expected one shared baseline")
    for (block_index, probe_pos), count in sorted(revised_per_probe.items()):
        if count > 1:
            problems.append(f"block {block_index}: {count} revised rankings for probe {probe_pos}")
    return problems


def _block_index_or_none(row: Mapping[str, str], n_blocks: int) -> Optional[int]:
    """행의 block_index 를 정수로 돌려줍니다. 숫자가 아니거나 스케줄 범위 밖이면 None."""
    text = row['block_index']
    if not text.isdigit():          # '' 나 '-1' 처럼 0 이상의 정수가 아닌 값
        return None
    block_index = int(text)
    if block_index >= n_blocks:
        return None
    return block_index


def _block_match_problems(row: Mapping[str, str], block_index: int,
                          schedule: Sequence[str], phases: Sequence[str]) -> List[str]:
    """행의 phase·도메인이 그 블록의 스케줄과 같은지."""
    problems = []
    ranking_id = row['ranking_id']
    expected_phase = phases[block_index]
    expected_domain = schedule[block_index]

    if row['phase'] != expected_phase:
        problems.append(f"{ranking_id}: phase {row['phase']!r}, block {block_index} is {expected_phase!r}")
    if row['domain'] != expected_domain:
        problems.append(f"{ranking_id}: domain {row['domain']!r}, "
                        f"block {block_index} is scheduled for {expected_domain!r}")
    return problems


def _baseline_row_problems(row: Mapping[str, str], block_index: int,
                           probe_conditions: Sequence[Sequence[Condition]]) -> List[str]:
    """기준 순위 행 하나: 자기 자신이 공유 기준이고, probe 순서가 스케줄과 같은지."""
    problems = []
    ranking_id = row['ranking_id']
    if row['baseline_id'] != ranking_id:
        problems.append(f"{ranking_id}: baseline_id {row['baseline_id']!r} should be its own id")
    expected_order = '>'.join(probe_order(block_index, probe_conditions))
    if row['probe_order'] != expected_order:
        problems.append(f"{ranking_id}: probe order {row['probe_order']!r}, "
                        f"block {block_index} is scheduled for {expected_order!r}")
    return problems


def _revised_row_problems(row: Mapping[str, str], block_index: int, rows_by_id: Mapping[str, Mapping[str, str]],
                          probe_conditions: Sequence[Sequence[Condition]]) -> List[str]:
    """수정(counterfactual) 순위 행 하나."""
    problems = []
    ranking_id = row['ranking_id']

    # 같은 블록의 완료된 공유 기준 순위에서 출발했는지
    baseline = rows_by_id.get(row['baseline_id'])
    if baseline is None:
        problems.append(f"{ranking_id}: baseline {row['baseline_id']!r} not saved")
    else:
        if baseline['ranking_type'] != 'performance' or baseline['block_index'] != row['block_index']:
            problems.append(f"{ranking_id}: baseline {row['baseline_id']!r} is not this block's baseline")
        if baseline['domain'] != row['domain']:
            problems.append(f"{ranking_id}: domain {row['domain']!r}, its baseline uses {baseline['domain']!r}")
        if baseline['status'] != 'complete':
            problems.append(f"{ranking_id}: revised after a {baseline['status']!r} baseline")
        if row['initial_ranking'] != baseline['final_ranking']:
            problems.append(f"{ranking_id}: started from {row['initial_ranking']!r}, "
                            f"shared baseline is {baseline['final_ranking']!r}")

    # probe 위치의 속성과 대상이 스케줄과 같은지 (같은 속성의 두 probe 는 대상으로 구별)
    order = probe_order(block_index, probe_conditions)
    probe_pos = row['probe_pos']
    if not probe_pos.isdigit() or not 1 <= int(probe_pos) <= len(order):
        problems.append(f"{ranking_id}: probe_pos {probe_pos!r} outside 1–{len(order)}")
    else:
        saved = probe_label(row['change_kind'], row['change_roles'].split('+'))
        if saved != order[int(probe_pos) - 1]:
            problems.append(f"{ranking_id}: probe {probe_pos} is {saved!r}, "
                            f"block {block_index} is scheduled for {order[int(probe_pos) - 1]!r}")

    # competence 변화 → 순위 도메인의 실력을 바꿔야 함
    if row['change_kind'] == 'competence' and row['change_domain'] != row['domain']:
        problems.append(f"{ranking_id}: competence change on {row['change_domain']!r}, "
                        f"ranking domain is {row['domain']!r}")

    # synergy 변화 → 도메인이 없어야 함 (CSV 에서는 빈 칸)
    if row['change_kind'] == 'synergy' and row['change_domain'] != '':
        problems.append(f"{ranking_id}: synergy change has a domain {row['change_domain']!r}")
    return problems
