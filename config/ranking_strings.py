"""
Participant-facing text for the ranking assessments (Korean / English).

Same lookup as config/strings.py; merged into it at integration time.
"""

from config.strings import _lang

_STRINGS: dict[str, dict[str, str]] = {
    # ── intro screens ────────────────────────────────────────────────────────
    "rank_intro_performance": {
        "ko": "이번 블록의 팀 선택을 모두 마쳤어요.\n이제 예상 점수에 따라 팀의 순위를 매겨 주세요.\n\n[{key}] 키를 눌러 시작",
        "en": "You have completed all team selections in this block.\nNow rank the teams by their expected scores.\n\n"
              "Press [{key}] to start",
    },

    # ── prompts (top of the ranking screen) ──────────────────────────────────
    "rank_prompt_performance": {
        "ko": "{domain}에서의 예상 점수에 따라 팀의 순위를 매겨 주세요.\n예상 점수가 가장 높은 팀부터 고르세요.",
        "en": "Rank the teams by their expected score in {domain}.\nStart with the team with the highest expected score.",
    },
    "rank_prompt_revised": {
        "ko": "오른쪽에 보이는 변화를 상상해 보세요.\n이 변화가 일어났을 때 {domain}에서의 예상 점수에 따라 팀의 순위를 매겨 주세요.\n"
              "원래 순위를 그대로 두거나 순서를 바꿀 수 있어요.",
        "en": "Imagine the change shown on the right.\nRank the teams by their expected score in {domain} under this change.\n"
              "You may keep your original ranking or change the order.",
    },

    # ── column headers / rank labels ─────────────────────────────────────────
    "rank_header_ranking": {"ko": "나의 순위", "en": "Your ranking"},
    "rank_header_options": {"ko": "선택할 수 있는 팀", "en": "Available teams"},
    "rank_label":          {"ko": "{n}위", "en": "#{n}"},
    "rank_top_caption":    {"ko": "가장 높은 점수", "en": "Highest score"},
    "rank_bottom_caption": {"ko": "가장 낮은 점수", "en": "Lowest score"},

    # ── key hints (bottom of the screen) ─────────────────────────────────────
    "hint_sequential": {
        "ko": "{up} {down} 이동    ·    {select} 선택    ·    {undo} 취소",
        "en": "{up} {down} move    ·    {select} choose    ·    {undo} undo",
    },
    "hint_sequential_done": {
        "ko": "{confirm} 순위 확정    ·    {undo} 다시 고르기",
        "en": "{confirm} confirm ranking    ·    {undo} undo",
    },
    "hint_revised": {
        "ko": "{up} {down} 이동    ·    {select} 집기    ·    {undo} 되돌리기    ·    {confirm} 제출",
        "en": "{up} {down} move    ·    {select} pick up    ·    {undo} undo    ·    {confirm} submit",
    },
    "hint_revised_held": {
        "ko": "{up} {down} 위치 옮기기    ·    {select} 내려놓기",
        "en": "{up} {down} move this team    ·    {select} place team",
    },
    "rank_confirmed": {"ko": "순위가 확정되었습니다", "en": "Ranking confirmed"},

    # ── hypothetical change ──────────────────────────────────────────────────
    "change_title": {"ko": "이렇게 상상해 보세요", "en": "Imagine this"},
    "change_competence": {
        "ko": "이 캐릭터의 {domain} 개인 실력이 '{old}'에서 '{new}'으로 바뀌어요.",
        "en": "This character's individual skill in {domain} changes from {old} to {new}.",
    },
    "change_synergy": {
        "ko": "두 캐릭터 사이의 팀워크가 '{old}'에서 '{new}'으로 바뀌어요.",
        "en": "The teamwork between the two characters changes from {old} to {new}.",
    },
    "change_rest_same": {
        "ko": "그 밖의 모든 것은 그대로예요.\n(이 변화는 지금 질문에만 적용돼요.)",
        "en": "Everything else stays the same.\n(This change applies only to the current question.)",
    },
    "change_continue": {"ko": "[{key}] 키를 눌러 계속", "en": "Press [{key}] to continue"},

    # ── between the two probes ───────────────────────────────────────────────
    "reset_title": {"ko": "원래 상황으로", "en": "Back to the original situation"},
    "reset_body": {
        "ko": "앞의 변화는 더 이상 적용되지 않아요.\n모든 것이 원래 상태로 돌아가요.\n\n"
              "다음 질문은 처음에 매긴 순위에서 시작해요.",
        "en": "The previous change no longer applies.\nEverything returns to its original state.\n\n"
              "The next question starts from your original ranking.",
    },

    "level_low":  {"ko": "낮음", "en": "low"},
    "level_mid":  {"ko": "보통", "en": "medium"},
    "level_high": {"ko": "높음", "en": "high"},
}


def rt(name: str, /, **kwargs) -> str:
    """Look up a localized ranking string by name, formatting with kwargs if given."""
    template = _STRINGS[name][_lang()]
    return template.format(**kwargs) if kwargs else template
