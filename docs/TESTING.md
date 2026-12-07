# 테스트 방법 정리

모든 명령은 **프로젝트 루트**(`team_managing-v4/`)에서 실행한다.
하드웨어(LabJack, Neon)는 별도 표시가 없으면 꺼진 상태로 돈다.

| 목적 | 명령 | 키 입력 | 소요 |
|---|---|---|---|
| 자동 테스트 전부 | `python -m unittest discover -s tests -v` | 없음 | ~1–2분 |
| 블록 하나 실제 플레이 | `python -m tools.test_single_block --block 0` | 직접 | 블록 1개 |
| 화면 하나만 미리보기 | `python -m tools.preview_*` | 직접 | 짧음 |
| 세션 전체 (6블록) | `python main.py` | 직접 | 실험 전체 |
| 연습 세션 | `python practice_main.py --block 0` (`1`, `all`) | 직접 | 블록당 3 trial |

> 6블록 세션 전체(A·B 두 그룹)는 `tests/test_experiment_flow.py`가 키 입력 없이 끝까지 돌린다.
> 단, 학습 trial은 가짜(무응답)이고 estimate·ranking 화면은 실제 화면이다.

---

## 1. 자동 테스트 (`tests/`)

```bash
python -m unittest discover -s tests -v        # 전부
python -m unittest tests.test_ranking -v       # 하나만
```

| 파일 | 내용 | 창 |
|---|---|---|
| `test_counterbalance.py` | 블록 순서 A/B 카운터밸런스 규칙 | 없음 |
| `test_forced_first_schedule.py` | forced-first CSV 균형·도메인 순서·동물 그룹 | 없음 |
| `test_scoring.py` | trial별 최적 점수(forced first 반영), 달성률, 순위표에 들어가는 세션(완료·호환 pilot 포함, 미완료·다른 점수표 제외), `optimal_feedback_score` 열 유무와 무관하게 같은 계산 | 없음 |
| `test_estimate.py` | estimate 문항·정답·저장 | 열림 |
| `test_confidence.py` | 확신도: 문구·키(←/→ 이동, 양 끝에서 멈춤), estimate END → 확신도 순서, 기준 순위 뒤·probe 1 앞, onset TTL·Neon·onset_global·rt 시계가 같은 flip, Esc / 시간 초과 / skipped 행, 이전 키 무시 | 열림 |
| `test_ranking.py` | ranking / probe 조건·저장, ranking LabJack 코드·Neon 이벤트 | 열림 |
| `test_trial_flow.py` | Phase 1/2 trial을 가짜 키 입력으로 실제 실행, LabJack 코드·Neon 이벤트 확인 (~1분) | 열림 |
| `test_experiment_flow.py` | `main.main()` 세션 전체를 A·B 그룹으로 실행: 블록 순서, estimate → 확신도 → ranking → 다음 블록, rankings.csv, confidence.csv 18행, LabJack·Neon 순서 (~1분) | 열림 |
| `test_practice.py` | 연습 세션: 동물 세트·표·레벨, 3-trial 스케줄, 기준 순위·probe 변화, estimate 정답, 세션 폴더 번호, 공유 모듈 기본값 그대로 | 없음 |
| `test_practice_flow.py` | `practice.main.main()`을 `--block 0` / `1`(재실행 → ses-002) / `all`로 실행: 실제 trial·피드백, 저장 파일·행 수, 정답이 연습 표에서 나오는지, 출력이 `practice/data` 안에만 있는지, LabJack·Neon 미사용 (~1분) | 열림 |

- `test_trial_flow`는 `send_trigger`를 기록기로 바꾸고 Neon은 `FakeNeon`을 쓰므로 하드웨어로는 아무것도 나가지 않는다.
- 창이 뜨는 테스트 중에는 마우스/키보드를 건드리지 않는다.

---

## 2. 블록 하나 실제 플레이 — `tools/test_single_block.py`

```bash
python -m tools.test_single_block --block 0                 # 블록 ID 0–5
python -m tools.test_single_block --block 1 --eng           # 영어
python -m tools.test_single_block --block 3 --subject pilot01 --labjack --neon
```

흐름 (`main.run_block`과 같은 함수 사용):

```
지시문 → trial 1–7 → 중간 estimate → 확신도 → trial 8–15 → 끝 estimate → 확신도
→ performance ranking → 확신도 → probe 1 → "변경 해제" → probe 2 → 종료
```

- 창 모드, 피험자 입력창 없음 (`--subject`, 기본값 `test`)
- 카운터밸런스 무시: 항상 "block 1 / 1", 휴식 화면 없음
- 시작 시 해당 블록의 probe 조건(변경 내용, 동물, 표시 레벨)을 출력
- 저장: `data/test_single_block/block{N}_{session}/sub-{id}/` (실제 데이터 폴더와 분리)
- 끝나면 저장된 trials / estimates / rankings를 스케줄과 자동 대조해서 문제를 출력

---

## 3. 화면 미리보기 (trial 없음, 하드웨어 없음)

### estimate
```bash
python -m tools.preview_estimate                                   # block 0 + 1, middle
python -m tools.preview_estimate --blocks 1 --checkpoints middle,end
python -m tools.preview_estimate --blocks 0 --checkpoints end --with-ranking
python -m tools.preview_estimate --eng --fullscr
```
키: ← LOW, ↓ MEDIUM, → HIGH, Space 확정, Esc 중단. 각 estimate 뒤 확신도: ← / → 로 1–4 중 이동(첫 입력은 ←=2, →=3), Space 확정.
저장: `data/preview/sub-{id}/{session}/estimates.csv`, `confidence.csv` — 끝나면 정답과 함께 출력.

### ranking
```bash
python -m tools.preview_ranking                              # block 0, 1 / group A
python -m tools.preview_ranking 002 --blocks 0,1,2,3,4,5     # 전체 스케줄, group B 순서
python -m tools.preview_ranking --group B --blocks 2,3
python -m tools.preview_ranking --blocks 2 --eng
```
저장: `data/preview/sub-{id}/{session}/` (rankings.csv, ranking_events.csv, rankings/*.json)

### feedback
```bash
python -m tools.preview_feedback                     # cooking, stage 1–6
python -m tools.preview_feedback --domain tennis
python -m tools.preview_feedback --stages 1,6
python -m tools.preview_feedback --score 7.5
python -m tools.preview_feedback --block 2 --eng --fullscr
```

### ending (리더보드)
```bash
python -m tools.preview_ending                  # subject 000, 750점, 20분 30초
python -m tools.preview_ending 002 980 600      # subject / 점수 / 경과 초
```
Space 닫기, Esc 즉시 종료.

---

## 4. 세션 전체 — `python main.py`

6블록 + 카운터밸런스(홀수 ID = A, 짝수 = B) + 휴식 + 엔딩까지 실제 실험 그대로.

테스트로 돌릴 때 `config/settings.py`에서:
- `WINDOW_FULLSCR = False` (창 모드) — **실험 전 `True`로 되돌릴 것**
- `USE_NEON = False` 확인
- 피험자 ID는 실제와 겹치지 않게 (예: `999`) — 저장 위치가 실제 데이터 폴더 `data/sub-XXX/`

---

## 5. 실험 전 / 후 점검

```bash
python tools/check_neon.py                              # Neon 연결 확인 (USE_NEON=True일 때)
python -m tools.make_forced_first_schedule              # forced-first CSV 균형 리포트 + 검증
python tools/check_frame.py --sub sub-003               # 프레임 드랍 확인
python tools/check_frame.py --sub sub-003 --save        # drop_report.csv 저장
```
