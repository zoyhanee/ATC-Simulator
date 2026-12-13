# 21. 0-2 엔진 분리 설계 — 시뮬레이터 ↔ 코어

* 작성일: 2026-12-13
* 상태: 진행 중 — 조각 A·B 완료 (2026-12-13), 다음 조각 C
* 상위 문서: [20. 시스템 구조 개편 계획](20_system_reform.md) 6장 0-2
* 관련: [ADR-0002 DDS](../decisions/ADR-0002-dds-middleware.md), [메시지 계약](../../interfaces/README.md)
* 브랜치: `refactor/phase0-split`

---

## 1. 목표와 원칙

`SimulationEngine` 하나에 섞여 있는 시뮬레이터 기능(실제값·물리·교통·모의 상대)과 운용 기능(항적·비행자료·STCA·명령 기록)을 나눈다. 둘 사이는 `interfaces/atc.idl`의 메시지로만 통신한다.

1. **한 조각씩**: 경계를 한 번에 다 자르지 않는다. 조각(A~F)마다 메시지 경계 하나를 실제로 세우고 검증한다.
2. **결과 동일**: 각 조각이 끝나면 기존 테스트가 전부 통과하고, 골든 검사(3장)에서 47개 사례가 **기록 단위로 동일**해야 한다. 동작을 바꾸는 일(항적 번호, SSR 상관 등)은 0-3에서 따로 한다.
3. **같은 프로세스 먼저**: 0-2 동안은 `InProcessBus`(같은 프로세스, 결정적)로 통신한다. 모든 메시지는 발행할 때 직렬화 → 역직렬화를 거쳐, 받는 쪽이 계약에 없는 것을 쓸 수 없게 한다. 프로세스 분리(DDS)는 조각 F에서 한다.
4. **실제값 다리(truth bridge)는 드러내 둔다**: 결과를 똑같이 유지하려고 남겨 두는 실제값 의존은 한곳(파사드)에 모으고 목록으로 관리한다(5장). 0-3에서 모두 없앤다.

## 2. 패키지 구조

| 패키지 | 쪽 | 내용 |
|---|---|---|
| `bus/` | 공통 | 메시지 버스. `bus.v1`(생성된 IDL 타입), `bus.topics`(토픽 이름·타입), `InProcessBus` |
| `sim/` | 시뮬레이터 | 실제값을 다루는 부품. 조각 A: `sim.radar_plots.RadarPlotGenerator`, 조각 B: `sim.pilot.PseudoPilot` |
| `core/` | 운용 코어 | 메시지만 보고 동작하는 부품. 조각 A: `core.tracker.RadarTracker` (1단계에서 C++로 이식할 대상) |
| 기존 패키지 | — | 조각이 진행되면서 `sim/`·`core/`로 옮겨 간다. 옮기는 동안은 기존 API를 파사드로 유지한다 |

## 3. 검증: 골든 검사

`tools/golden_check.py`가 고정된 47개 사례를 다시 돌려 세션 로그를 만들고, 두 결과를 기록 하나하나 비교한다.

* 사례: `logs/`의 세션 39개를 기록된 입력으로 재시뮬레이션 + 헤드리스 규칙 기반 실행 8개(WAO 1·2·3·5·6 HARD 조우 투입, SURGE, 개루프 SURGE, WAO1 고정 시나리오)
* 비교: 헤더의 작성 시각만 빼고 모든 기록이 같아야 한다. `replay --verify`(위치 허용오차, 이벤트 개수만 비교)보다 엄격하다.
* 기준선: 개편 전 코드(`91e6cbd`)로 기록. 같은 코드를 두 번 돌려 47/47 동일함을 먼저 확인했다.
* 이미 있던 비결정성: 예전 데모 시나리오(ARRIVAL·CONFLICT)는 항공기 ID를 무작위(uuid4)로 만든다. 비교할 때 ID를 처음 나온 순서로 바꿔 비교한다. WAO 시나리오는 결정적이다.
* 이미 있던 실패: 스키마 1.0 로그 1개(`session_WAO1_20261120_152000`)는 개편 전에도 재생되지 않는다. 같은 오류가 나는지를 비교한다.

```bash
python -m tools.golden_check record /tmp/golden_after
python -m tools.golden_check compare <기준선 폴더> /tmp/golden_after     # identical 47, different 0
```

## 4. 조각 계획

| 조각 | 경계 | 메시지 | 시뮬레이터 쪽 | 코어 쪽 |
|---|---|---|---|---|
| **A** | 관측 | `PlotBatch`, `SensorStatus` | 레이더 사이트별 플롯 생성(잡음·회전·탐지 조건) | 항적 처리(최신 플롯·수직속도·소실) |
| B | 명령 | `ControlInput`, `ControlResult`, `ClearanceIssued`, `CommandState` | 모의 조종사(지시를 항공기 목표값에 반영) | 검증·권한·명령 기록·결정 기록 |
| C | 운용 | `PlannedFlight`, `Coordination`, `FlightStrip`, `MoaState` | 출격 생성, 상대 포지션(출발관제·항공통제사·ACC), 지연·초과 보고 | MOA 현황판, 이양 상태, 스트립·ETA, CDCM, 식별 |
| D | 안전 | `StcaAlert` | 분리 상실 판정·점수(실제값 기준 평가) | STCA |
| E | 엔진 | `Event`, `TimeSync` | `SimulatorEngine` | `CoreEngine` + 이벤트 id 일원화 |
| F | 프로세스 | 위 전부 | 시뮬레이터 프로세스 | 코어 프로세스 (`DdsBus`, lockstep) |

조각 E까지는 하나의 조정자가 지금과 같은 틱 순서로 양쪽을 호출한다(이벤트 순서·id가 같게 유지된다). 조각 F에서 TimeSync lockstep으로 바꾼다.

## 5. 실제값 다리 (0-3에서 제거)

| 번호 | 위치 | 내용 | 0-3에서 |
|---|---|---|---|
| T1 | `RadarNetworkObservationModel.observe` | 코어 항적(Mode S 주소 키)을 실제 항공기 ID로 되돌려 관측을 만든다 | 시스템 항적 번호 + 비행계획 상관 |
| T2 | 같은 곳 | 허가 heading·고도·속도·순항·선회 방향·연료를 실제 상태에서 복사 | 코어 비행자료(스트립)가 원천 |
| T3 | 같은 곳 | `TrackQuality.in_coverage`를 시뮬레이터 탐지 기하에서 가져옴 | 코어가 사이트 정보로 계산하거나 삭제 |
| T4 | 같은 곳 | 사라진 항공기의 항적을 즉시 삭제 | 플롯이 끊기면 소실 시간(36 s) 뒤 삭제 |
| T5 | `RadarPlotGenerator` | 처음 잡히는 표적은 가장 가까운 사이트가 회전과 무관하게 즉시 플롯(코어 항적 유무를 시뮬레이터가 흉내) | 실제처럼 다음 회전에서 탐지, 또는 유지 결정 |
| T6 | `PlotBatch.vertical_rate_fpm` | 기준 플롯이 없을 때 쓰는 수직율을 실제값에서 줌(Mode S 보고 모델) | 유지 여부 결정 |
| T7 | `PlotBatch.heading_deg`·`ground_speed_kt` | 플롯에 잡음 섞인 실제 방향·속도를 실음(CAT048에는 없음) | 추적기가 위치 변화로 추정 |
| T8 | `ControlBoundary.process` (조각 B) | 명령 검증(항공기 존재, 상승 한도·속도 범위, 현재 고도의 마하 환산, 항법 유무)이 시뮬레이터 항공기를 읽음 | 코어 비행자료(기종 성능·항적 고도)로 검증 |
| T9 | `AircraftLabels` (조각 B) | 호출부호 없는 항공기(예전 데모·시험)는 ID 앞 8자리로 부름 | 모든 항공기가 비행계획 호출부호를 가짐 |
| T10 | `ControlBoundary.receive` (조각 B) | 계약 밖 명령 클래스·계약 한도를 넘는 값은 메시지 없이 예전 경로로 처리(`stats`에 집계) | 계약 확장 또는 거부 |

## 6. 조각 A: 관측 분리 (구현)

```text
실제값 ──▶ RadarPlotGenerator (sim) ──PlotBatch──▶ InProcessBus ──▶ RadarTracker (core)
                │ last_plots (화면 이력, 0-4까지)                         │ Mode S 주소별 항적
                └──────────── RadarNetworkObservationModel (파사드: T1~T4) ◀┘
```

* `RadarNetworkObservationModel`의 공개 API(`observe`, `last_plots`, `covering`, `in_coverage`, `site_geometry`, `sigma_at`, `sites`)는 그대로 둔다. 시나리오·엔진·화면·테스트는 바뀌지 않는다.
* `PlotBatch`에 `heading_deg`, `ground_speed_kt`, `vertical_rate_fpm`을 끝에 추가했다(T6·T7, `@appendable`).
* 플롯 선택 규칙도 그대로다: 한 틱에 여러 사이트가 잡으면 거리(0.01 NM 반올림)가 가장 가까운 플롯, 같으면 먼저 나온 플롯을 쓴다. 표준편차는 반올림 전 거리로 계산한다.
* 조각 A의 코어 쪽(`core/tracker.py`)은 실제값을 전혀 import하지 않는다. 1단계 C++ 이식의 첫 대상이다.

### 6.1 조각 A 검증 결과 (2026-12-13)

| 항목 | 결과 |
|---|---|
| 테스트 | 536개 전부 통과 (기존 522 + 새 14: 버스 5, 플롯 생성 4, 추적기 4, 코어 경계 1) |
| 골든 검사 | **47/47 기록 단위 동일** (개편 전 코드 대비) |
| 속도 | SURGE 90분 헤드리스 8.6 s → 9.2 s, 가장 긴 리플레이 146.7 s → 147.4 s |
| 콘솔 | WAO6 HARD AI·조우 투입 15분 화면 정상 (항적·데이터블록·이력·현황판·이벤트) |
| 코어 경계 | `core/test/test_boundary.py`: `core/`는 시뮬레이터·기존 엔진 패키지를 import하지 않음 |

## 7. 조각 B: 명령 분리 (구현)

```text
화면·에이전트 명령 ──▶ ControlInput (bus) ──▶ 코어: 해석·검증·권한 ──┬─ 비행 지시 ──▶ ClearanceIssued (bus) ──▶ PseudoPilot (sim)
                                                              └─ MCRC 명령(이양·MOA·식별·Commit) ──▶ 운용 상태에 반영
                                           코어 ──▶ ControlResult (bus)
```

* `runtime/control_boundary.py`: `CommandCodec`(14종 명령 ↔ `v1.Command`, 무손실), `AircraftLabels`(ID ↔ 호출부호), `ControlBoundary`(엔진의 명령 경로).
* 엔진은 메시지에서 **다시 만든 명령**으로 검증·기록·이벤트를 만든다. 그래서 메시지에 빠진 정보가 있으면 골든 검사에서 바로 드러난다. 기존 API 호환을 위해 결과(`last_command_results`)는 제출된 원래 객체를 가리키고, `command_id`·`status`도 원래 객체에 옮겨 적는다.
* `sim/pilot.py`: 비행 지시를 항공기 목표값으로 바꾸는 코드는 여기 한 곳뿐이다(`PseudoPilot.apply`). 기존 명령 클래스의 `execute()`도 같은 함수를 부른다.
* 계약 변경(`@appendable`, 끝에 추가): `ControlInput.agent`(입력 주체), `ControlInput.decision_ref`(앞서 보낸 결정 id), `FixRef.alt_ft`. `IdentityCode`는 `AUTO`를 담도록 4자로 늘렸다.
* `ClearanceIssued.command_id`는 코어가 곧 기록할 명령 id(`CommandRegistry.peek_id`)다.

### 7.1 조각 B 검증 결과 (2026-12-13)

| 항목 | 결과 |
|---|---|
| 테스트 | 544개 전부 통과 (새 8: 명령 경계 5, 모의 조종사 3) |
| 골든 검사 | **47/47 기록 단위 동일** (개편 전 코드 대비) |
| 메시지 경로 사용 | 리플레이 명령 344건, 헤드리스 WAO6 64건 전부 메시지 경로 (예전 경로·인코딩 실패 0건) |
| 콘솔 | WAO1 HARD AI·조우 투입 20분 정상 (AI 이양·직항·분리 조치 반영) |

## 8. 남은 위험

* 조각 C(`operations/operations.py`, 1,204줄)는 출격 생성과 현황판이 한 함수 안에서 얽혀 있다. 함수 단위로 먼저 나눈 뒤 메시지 경계를 세운다.
* 상태 변화 이벤트(`TURN_STARTED` 등)와 명령 완료(`COMPLETED`)는 실제값에서 나온다. 조각 B·E에서는 시뮬레이터 쪽 이벤트로 두고, 운용에서 항적으로 판정할지는 0-3에서 정한다.
