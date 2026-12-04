"""
Centralized participant-facing text (Korean / English).

Language is picked from settings.MODE_ENG at call time.
"""

from config import settings


def _lang() -> str:
    return "en" if settings.MODE_ENG else "ko"


# ── generic key -> {lang: template} ───────────────────────────────────────────

_STRINGS: dict[str, dict[str, str]] = {
    "inst_phase1": {
        "ko": "[라운드 {block_num} / {total_blocks}]\n\n"
              "이번 라운드에서는 각 동물의 개인 실력이 보여요.\n"
              "팀워크는 숨겨져 있어요.\n"
              "이번 라운드의 총점을 최대한 높여 보세요.{forced_note}\n\n"
              "[Space] 키를 눌러 시작",
        "en": "[{block_num} / {total_blocks}]\n\n"
              "In this block, you can see each character's individual skill.\n"
              "Teamwork is hidden.\n"
              "Your goal is to maximize your total score in this block.{forced_note}\n\n"
              "Press [Space] to start",
    },
    "inst_phase2": {
        "ko": "[라운드 {block_num} / {total_blocks}]\n\n"
              "이번 라운드에서는 동물 사이의 팀워크가 보여요.\n"
              "개인 실력은 숨겨져 있어요.\n"
              "이번 라운드의 총점을 최대한 높여 보세요.{forced_note}\n\n"
              "[Space] 키를 눌러 시작",
        "en": "[Block {block_num} / {total_blocks}]\n\n"
              "In this block, you can see the teamwork between characters.\n"
              "Individual skill is hidden.\n"
              "Your goal is to maximize your total score in this block.{forced_note}\n\n"
              "Press [Space] to start",
    },
    # Inserted into inst_phase1/2 as {forced_note} only when FIRST_CHOICE_MODE == 'forced'
    "inst_forced_note": {
        "ko": "\n첫 번째 동물은 이미 정해져 있어요. 나머지 세 마리 중에서 짝을 골라 주세요.",
        "en": "\nThe first character is already assigned for you. Choose a partner from the remaining three.",
    },
    "inst_break": {
        "ko": "잠시 휴식 시간입니다.\n\n계속할 준비가 되면 실험자에게 알려 주세요.",
        "en": "Take a short break.\n\nLet the experimenter know when you are ready to continue.",
    },

    # ── ending screen ────────────────────────────────────────────────────────
    "ending_title":              {"ko": "과제가 끝났습니다", "en": "Task complete"},
    "ending_subtitle":           {"ko": "참여해 주셔서 감사합니다.", "en": "Thank you for participating"},
    "ending_leaderboard_header": {"ko": "순위표  (정답률 기준)", "en": "Leaderboard  (by accuracy)"},
    "ending_me_tag":             {"ko": "  ← 나", "en": "  ← You"},
    "ending_rank_label":         {"ko": "{rank}위", "en": "#{rank}"},
    "ending_stats": {
        "ko": "정답률  {accuracy}   ·   총 점수  {score}점   ·   소요시간  {elapsed}",
        "en": "Accuracy  {accuracy}   ·   Total Score  {score}   ·   Elapsed  {elapsed}",
    },
    "ending_rank_summary": {"ko": "전체 {total}명 중  {rank}위", "en": "Rank {rank} of {total}"},
    "ending_exit_prompt":  {"ko": "[ Space ] 키를 눌러 종료", "en": "Press [ Space ] to exit"},
    "ending_elapsed_fmt":  {"ko": "{m}분 {s:02d}초", "en": "{m}m {s:02d}s"},

    # ── feedback screen ──────────────────────────────────────────────────────
    "feedback_bubble": {
        "ko": "{score}점이야.",
        "en": "{score} points.",
    },
    "feedback_block_score":  {"ko": "이번 라운드 점수: {score}점", "en": "Block score: {score}"},

    # ── attribute estimate (task/estimate) ───────────────────────────────────
    "estimate_intro_synergy": {
        "ko": "{checkpoint}\n\n지금까지의 경험을 바탕으로\n각 동물 쌍의 팀워크를 추정해 주세요.\n\n"
              "{low} 낮음    {mid} 보통    {high} 높음\n고른 뒤 [{confirm}] 키로 확정해요.\n\n[{confirm}] 키를 눌러 시작",
        "en": "{checkpoint}\n\nBased on your experience,\nestimate the teamwork between each pair of characters.\n\n"
              "{low} Low    {mid} Medium    {high} High\nThen press [{confirm}] to confirm.\n\nPress [{confirm}] to start",
    },
    "estimate_intro_competence": {
        "ko": "{checkpoint}\n\n지금까지의 경험을 바탕으로\n각 동물의 {domain} 개인 실력을 추정해 주세요.\n\n"
              "{low} 낮음    {mid} 보통    {high} 높음\n고른 뒤 [{confirm}] 키로 확정해요.\n\n[{confirm}] 키를 눌러 시작",
        "en": "{checkpoint}\n\nBased on your experience,\nestimate each character's individual skill in {domain}.\n\n"
              "{low} Low    {mid} Medium    {high} High\nThen press [{confirm}] to confirm.\n\nPress [{confirm}] to start",
    },
    # Competence estimate whose questions ask about more than one domain (the intro names none;
    # each question shows its own domain at the top).
    "estimate_intro_competence_mixed": {
        "ko": "{checkpoint}\n\n지금까지의 경험을 바탕으로\n각 문항의 상단에 표시된 미션에서\n"
              "해당 동물의 개인 실력이 어느 정도인지 추정해 주세요.\n\n"
              "{low} 낮음    {mid} 보통    {high} 높음\n고른 뒤 [{confirm}] 키로 확정해요.\n\n[{confirm}] 키를 눌러 시작",
        "en": "{checkpoint}\n\nBased on your experience,\nestimate each character's individual skill\n"
              "in the mission shown at the top of each question.\n\n"
              "{low} Low    {mid} Medium    {high} High\nThen press [{confirm}] to confirm.\n\nPress [{confirm}] to start",
    },
    "estimate_checkpoint_middle": {"ko": "중간 평가", "en": "Middle-block estimate"},
    "estimate_checkpoint_end":    {"ko": "마지막 평가", "en": "End-of-block estimate"},
    "estimate_title_synergy":     {"ko": "팀워크 평가", "en": "TEAMWORK ESTIMATE"},
    "estimate_title_competence":  {"ko": "개인 실력 평가", "en": "INDIVIDUAL SKILL ESTIMATE"},
    "estimate_counter_pair":      {"ko": "팀 {n} / {total}", "en": "Pair {n} / {total}"},
    "estimate_counter_animal":    {"ko": "동물 {n} / {total}", "en": "Character {n} / {total}"},
    "estimate_question_synergy": {
        "ko": "이 두 동물의 팀워크는 어느 정도일까요?",
        "en": "How good is the teamwork\nbetween these characters?",
    },
    "estimate_question_competence": {
        "ko": "이 동물의 {domain} 개인 실력은 어느 정도일까요?",
        "en": "How good is this character's\nindividual skill in {domain}?",
    },
    "estimate_level_low":  {"ko": "낮음", "en": "LOW"},
    "estimate_level_mid":  {"ko": "보통", "en": "MEDIUM"},
    "estimate_level_high": {"ko": "높음", "en": "HIGH"},
    "estimate_hint_choose":  {"ko": "{low} {mid} {high} 키로 고르세요", "en": "Select with {low} {mid} {high}"},
    "estimate_hint_confirm": {"ko": "[{confirm}] 확정", "en": "[{confirm}] Confirm"},

    # ── confidence rating (task/confidence) ──────────────────────────────────
    "confidence_question_estimate": {
        "ko": "방금 추정한 답변 전반에 대해 얼마나 확신하나요?",
        "en": "How confident are you in your estimates overall?",
    },
    "confidence_question_ranking": {
        "ko": "방금 정한 순위에 대해 얼마나 확신하나요?",
        "en": "How confident are you in your ranking?",
    },
    "confidence_level_1": {"ko": "전혀 확신이 없다", "en": "Not at all confident"},
    "confidence_level_2": {"ko": "약간 확신이 있다", "en": "Slightly confident"},
    "confidence_level_3": {"ko": "어느 정도 확신이 있다", "en": "Moderately confident"},
    "confidence_level_4": {"ko": "매우 확신이 있다", "en": "Very confident"},
    "confidence_hint_choose":  {"ko": "{left}/{right} 키로 고르세요", "en": "Choose with {left}/{right}"},
    "confidence_hint_confirm": {"ko": "[{confirm}] 확정", "en": "[{confirm}] Confirm"},
}


def t(key: str, **kwargs) -> str:
    """Look up a localized string by key, formatting with kwargs if given."""
    template = _STRINGS[key][_lang()]
    return template.format(**kwargs) if kwargs else template


# ── domain display names ──────────────────────────────────────────────────────

_DOMAIN_NAMES = {
    "cooking":   {"ko": "요리", "en": "Cooking"},
    "repairing": {"ko": "수리", "en": "Repairing"},
    "tennis":    {"ko": "테니스", "en": "Tennis"},
}


def domain_name(domain: str) -> str:
    return _DOMAIN_NAMES.get(domain, {}).get(_lang(), domain)
