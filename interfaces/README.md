# interfaces — 프로세스 간 메시지 계약

운용 코어(C++), 관제 화면(Qt), 시뮬레이터·AI 에이전트·도구(Python)가 주고받는 메시지를 한 곳에서 정의한다. 배경은 [20. 시스템 구조 개편 계획](../docs/architecture/20_system_reform.md) 5장, 미들웨어 선택 근거는 [ADR-0002](../docs/decisions/ADR-0002-dds-middleware.md)에 있다.

| 파일 | 내용 |
|---|---|
| `atc.idl` | 메시지 정의 (OMG IDL, 모듈 `atc::v1`) — **원본** |
| `generated/python/atc/` | Python 생성 코드 (직접 수정 금지, `generate.sh`로만 갱신) |
| `generate.sh` | 생성 + 왕복 검사 |
| `check_roundtrip.py` | 메시지 직렬화 → 역직렬화 동일성 검사, 500 플롯 묶음 인코딩 시간 |

## 규칙

1. **실제값 금지**: 어떤 메시지에도 GroundTruth를 싣지 않는다. 항공기는 호출부호·시스템 항적 번호·SSR 코드로만 식별한다(UUID 금지).
2. **대량 메시지는 배열 묶음**: 틱마다 수백 건씩 오가는 플롯·ADS-B·시스템 항적은 필드별 배열(structure of arrays)로 한 틱에 한 메시지를 보낸다. 구조체 배열보다 Python 직렬화가 약 12배 빠르다([비교 시험](../spikes/middleware/README.md)).
3. **상태는 키 인스턴스**: 스트립·MOA·STCA·명령 상태처럼 "현재 값"이 의미 있는 것은 키를 두고 인스턴스마다 최신값 하나를 유지한다. 끝나면 dispose한다.
4. **호환**: 모든 타입은 `@appendable`이다. 필드는 **끝에만 추가**한다. 삭제·순서 변경·타입 변경이 필요하면 `atc::v2` 모듈을 새로 만든다. 열거형은 final이다: 값을 끝에 더하면 옛 값의 번호는 그대로지만, 그 열거형을 쓰는 타입은 이전 IDL로 만든 프로세스와 통신되지 않는다(0-6c5l의 `TickPhase` → `TimeSync`; 모든 프로세스가 같은 저장소에서 돌 때는 문제없다).
5. **IDL 함정**: 식별자 충돌은 대소문자를 구분하지 않는다(멤버 `callsign` 뒤에 타입 `Callsign`을 쓰면 오류 → `::atc::v1::Callsign`). 열거값은 모듈 범위를 공유하므로 열거형마다 접두어를 붙인다.

## 토픽과 QoS

| 토픽 | 타입 | 보내는 쪽 → 받는 쪽 | 신뢰성 | 내구성 | 이력 | 키 |
|---|---|---|---|---|---|---|
| `atc_v1_session` | SessionInfo | 시뮬레이터 → 모두 (코어는 `setup`·`seed`·`trainee_position`·`config_json`·`live_civil`로 세션 계획을 다시 만든다, 0-6c5o; `ai_wao`·`ai_resolve_conflicts`로 코어 안 AI WAO를 만든다, 0-6c6a; `recorded`·`checkpoint_interval_s`로 녹화 여부와 검사점 틱을 정한다, 0-6c6b; `tick_rate_hz`로 코어 시계의 틱 빈도를 맞춘다(0이면 세션을 거부), 0-6c6c; 시드는 uint32 안이어야 함) | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 1 | session_id |
| `atc_v1_time` | TimeSync | 시뮬레이터 ↔ 코어 | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_heartbeat` | Heartbeat | 모든 프로세스 | BEST_EFFORT | VOLATILE | KEEP_LAST 1 | process |
| `atc_v1_sensor_status` | SensorStatus | 시뮬레이터·게이트웨이 → 코어·화면 | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 1 | sac, sic |
| `atc_v1_plots` | PlotBatch | 시뮬레이터·게이트웨이 → 코어 | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_adsb` | AdsbBatch | 시뮬레이터·게이트웨이 → 코어 | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_day_plan` | PlannedFlight | 비행계획 편성·시뮬레이터(민항) → 콘솔 (세션 중에 낸 계획을 코어는 `atc_v1_flight_plan_filed`로 받음, 0-6c3c3b) | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 1 | callsign |
| `atc_v1_flight_plan_filed` | PlannedFlight | 시뮬레이터 → 코어 (훈련 전용; 세션 중에 낸 계획, `order`와 함께. 같은 계획이 콘솔용으로 `atc_v1_day_plan`에도 선다) | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_coordination` | Coordination | 시뮬레이터(상대 포지션) ↔ 코어 | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_system_tracks` | SystemTrackBatch | 코어 → 화면·에이전트·녹화 | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 1 | — |
| `atc_v1_flight_strips` | FlightStrip | 코어 → 화면·에이전트 | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 1 | callsign |
| `atc_v1_moa_board` | MoaState | 코어 → 화면·에이전트 | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 1 | moa_id |
| `atc_v1_aerodromes` | AerodromeState | 코어 → 화면 | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 1 | base_id |
| `atc_v1_flight_ended` | FlightEnded | 코어 → 화면 (끝난 편조, 늦게 붙은 콘솔용) | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 1 | callsign |
| `atc_v1_stca` | StcaAlert | 코어 → 화면·에이전트 | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 1 | pair_id |
| `atc_v1_events` | Event | 코어 → 녹화·화면·시뮬레이터(점수 0-6c5g, 자기 이벤트의 id: `order`가 있는 메시지 0-6c5h) | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 200 | — |
| `atc_v1_sim_events` | Event | 시뮬레이터 → 코어 (훈련 전용; 번호 없이 `order`와 함께 보내면 코어가 번호를 매겨 `atc_v1_events`로) | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_command_state` | CommandState | 코어 → 화면·에이전트 | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 1 | command_id |
| `atc_v1_control_input` | ControlInput | 화면·에이전트 → 코어 | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_control_result` | ControlResult | 코어 → 입력 측 | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_clearance` | ClearanceIssued | 코어 → 시뮬레이터 (훈련 전용; `executed_event`는 그 지시를 기록한 이벤트) | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_command_progress` | CommandProgress | 시뮬레이터 → 코어 (훈련 전용; 지시의 진행, `order`와 함께) | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_core_state` | CoreSnapshot | 코어 → 시뮬레이터 (훈련 전용; 시뮬레이터가 읽는 코어 상태 사본, 세션 시작·틱 사이(받은 것이 있을 때)·틱 안의 넘김 자리마다) | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_ai_setting` | AiSetting | 시뮬레이터 → 코어 (훈련 전용; 교관이 켜고 끈 코어 안 AI WAO, 세션 시작과 요청 때 틱 사이 왕복으로, 0-6c5y) | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_ai_notes` | AiNotes | 코어 → 시뮬레이터 (훈련 전용; 코어 안 AI WAO의 호출부호마다 마지막 판단 이유, 바뀐 틱에만, 교관 화면용, 0-6c5z) | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_sim_control` | SimControl | 콘솔(교관·훈련 진행) → 시뮬레이터 (훈련 전용) | RELIABLE | VOLATILE | KEEP_ALL | — |
| `atc_v1_sim_status` | SimStatus | 시뮬레이터 → 콘솔 (훈련 전용) | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 8 | host |
| `atc_v1_sim_setup` | SimSetup | 시뮬레이터 → 콘솔 (세션 설정 JSON, 훈련 전용) | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 1 | host |
| `atc_v1_instructor` | InstructorPicture | 시뮬레이터 → 교관 화면 (훈련 전용, 읽는 쪽이 있을 때만) | RELIABLE | TRANSIENT_LOCAL | KEEP_LAST 1 | — |

* **TRANSIENT_LOCAL**: 화면이 나중에 접속하거나 재시작해도 현재 스트립·MOA·경보·최근 이벤트 200건을 바로 받는다. 비교 시험에서 MOA 40개를 별도 요청 없이 24 ms 만에 받았다.
* **Heartbeat**: LIVELINESS AUTOMATIC, lease 1 s. 비교 시험에서 프로세스 강제 종료를 약 0.75 s 만에 감지했다.
* **이중화(3단계)**: 코어가 보내는 토픽에 OWNERSHIP EXCLUSIVE + 강도(주 10 / 대기 5), lease 0.5 s를 적용한다. 비교 시험에서 주 프로세스를 죽이고 약 0.5 s 만에 대기 프로세스로 넘어갔다.
* 이벤트 녹화기는 세션 시작 전에 떠 있어야 한다. 늦게 뜨면 KEEP_LAST 200 밖의 이벤트를 잃는다.

## lockstep 시간 프로토콜 (훈련·리플레이)

```text
시뮬레이터                                     코어
  ├─ (세션 시작) SessionInfo ───────────────────▶  세션 정보로 계획을 다시 만들어 연다
  ├─ TimeSync(0, PHASE_BETWEEN_TICKS) ──────────▶
  │◀──────────── CoreSnapshot (CSP_START) ───────┤
  │◀──────────── TimeSync(0, PHASE_BETWEEN_TAKEN) ┤
  ├─ (틱 사이) 교관 입력·시작 배치 Coordination, AI 켜기·끄기 AiSetting ▶
  ├─ TimeSync(N-1, PHASE_BETWEEN_TICKS) ────────▶
  │◀──────────── CoreSnapshot (틱 사이, 운영이 받은 것이 있을 때만) ┤
  │◀──────────── TimeSync(N-1, PHASE_BETWEEN_TAKEN) ┤
  ├─ PlotBatch / AdsbBatch / Coordination / Event(sim_events) (틱 N 운영 단계) ─▶
  ├─ TimeSync(N, PHASE_INPUT_COMPLETE) ─────────▶  틱 N 1단계 (입력·추적기·에이전트·명령)
  │                                              ├─ SystemTrackBatch, ControlResult ...
  │◀──────────── AiNotes (AI 판단 이유가 바뀐 틱만, 0-6c5z) ┤
  │◀──────────── ClearanceIssued (틱 N 발령분) ──┤
  │◀──────────── CoreSnapshot (명령 처리 뒤) ────┤
  │◀──────────── TimeSync(N, PHASE_COMMANDS_DONE) ┤
  ├─ 모의 조종사가 지시 반영, 물리 전진, 분리 상실 평가
  ├─ Event(sim_events) / CommandProgress (틱 N 비행 단계) ─▶
  ├─ TimeSync(N, PHASE_FLIGHT_DONE) ────────────▶  틱 N 2단계 (진행 반영·STCA·관계·비행자료)
  │                                              ├─ FlightStrip, StcaAlert ...
  │◀──────────── CoreSnapshot (틱 끝) ───────────┤
  │◀──────────── Event (틱 N, 시뮬레이터 이벤트는 order와 함께) ┤
  │◀──────────── TimeSync(N, PHASE_TICK_DONE) ───┤
  ├─ 실제값 관계·점수 → 틱 N+1
```

틱 사이에 시뮬레이터가 보낸 것(세션 시작, 교관의 활주로·바람; 정지 중에도)은 그때마다 왕복한다(0-6c5p, 사용자 결정 2026-12-17 "틱 사이 왕복"). 교관의 AI 켜기·끄기(`AiSetting`)도 같은 왕복으로 간다(0-6c5y, 사용자 결정 "시뮬레이터가 틱 사이에 전달"). 코어는 안의 에이전트를 켜거나 끄고, 보내는 상태가 바뀌지 않으므로 `CoreSnapshot` 없이 표시로만 답한다. 시뮬레이터는 `PHASE_BETWEEN_TAKEN`을 받은 뒤 다음 틱으로 가므로 교관 입력은 지금처럼 바로 반영된다. 두 표시의 stamp는 마지막으로 끝난 틱(세션 시작은 0)이다.

그림은 두 프로세스의 순서다. 한 프로세스 엔진(`runtime/simulation_engine.py`)도 0-6c5q부터 같은 순서로 돈다: 시뮬레이터의 운영 단계와 플롯 뒤에 `PHASE_INPUT_COMPLETE`, 코어의 틱 끝 뒤에 `PHASE_TICK_DONE`, 그 뒤에 시뮬레이터의 틱 끝(실제값 관계·점수). 그래서 시뮬레이터의 틱 끝에 보낸 메시지는 그 쪽의 다음 표시(보통 다음 틱의 `PHASE_INPUT_COMPLETE`, 그 사이에 틱 사이 왕복이 있으면 `PHASE_BETWEEN_TICKS`)가 센다.

DDS는 같은 writer가 보낸 같은 토픽의 순서만 보장한다. 시간 표시가 그 앞에 보낸 다른 토픽 메시지보다 먼저 도착할 수 있다. 그래서 `TimeSync.sent`에 지난 표시 뒤에 보낸 메시지 수를 토픽별로 싣고, 받는 쪽은 표시를 받은 뒤 자기가 읽는 토픽마다 그 수만큼 받을 때까지 기다린다(0-6c3b1). 코어 → 시뮬레이터(`PHASE_TICK_DONE`과 그 틱의 출력)도 같다. 틱 중간의 두 표시(`PHASE_COMMANDS_DONE`, `PHASE_FLIGHT_DONE`, 0-6c5l; 사용자 결정 "왕복 두 번", "새 표시 단계 추가")도 같은 방식으로 수를 싣는다. 한 프로세스 엔진도 0-6c5m부터 네 표시 모두에(0-6c5p부터 틱 사이의 두 표시에도) 보낸 쪽의 수를 싣는다(쪽마다 `bus/counting.py`의 `CountingBus`로 세며, 0-6c5s부터 `gate_core`이면 코어가 시뮬레이터 표시의 수를 기다리고, 0-6c5t부터 `split_core`이면 코어 쪽 `runtime/core_side.py`가 버스에서 시뮬레이터 표시를 읽어 그 수만큼 받고 답한다). 0-6c5v부터 `split_core`이면 시뮬레이터도 `runtime/sim_side.py`가 코어 표시의 수만큼만 코어 메시지를 받는다. 키 있는 `SessionInfo`는 따로 도는 코어에서 그것을 닫는 `PHASE_BETWEEN_TICKS`보다 늦게 올 수 있으므로, 0-6c5w부터 그 표시가 `sent`에 세션 수를 함께 싣고(`topics.ANNOUNCED`), 코어는 새 `SessionInfo`가 올 때까지 기다린다(키마다 마지막 표본만 남으므로 수는 "하나 이상"이라는 뜻). `bus/lockstep.py`는 지금 `PHASE_INPUT_COMPLETE`·`PHASE_TICK_DONE`만 쓴다. 한 토픽의 앞쪽 `count`개가 그 틱의 메시지다(토픽마다 쪽당 writer 하나). 먼저 온 다음 틱의 메시지는 다음 표시까지 남는다. 셀 수 있는 것은 키 없는 토픽이다. 키 있는 상태 토픽(스트립·MOA 현황판·STCA ...)은 키마다 마지막 표본만 남으므로 세지 않고(`sent`에 없음) 상태로 읽는다. 세션 알림만 예외로 알린다(위).

### 구현 (0-2 조각 F1)

* `bus/counting.py`: `CountingBus`. 공유 버스 위에 한 쪽이 보낸 키 없는 토픽 메시지를 세는 층(0-6c5m). 엔진의 두 쪽과 `bus/lockstep.py`가 쓴다.
* `bus/gate.py`: `GatedBus`. 받는 쪽의 버스 보기로, 상대 쪽이 센 토픽의 읽개가 상대 표시가 들여보낸 메시지만 내준다(0-6c5s). 부품이 저마다 읽는 코어가 쓴다.
* `bus/lockstep.py`: `LockstepSimulator`·`LockstepCore`. 각 쪽은 그 틱의 메시지를 `publish`로 보내 수를 세고, 표시에 싣는다. 자기가 보내는 토픽은 읽지 않는다. 두 프로세스 시험은 `bus/test/test_lockstep.py`(틱당 왕복 약 0.7 ms, Python 양쪽).
* `bus/dds.py` `DdsBus`가 위 표의 QoS를 쓴다. 엔진은 `ATC_BUS=dds`로 DDS 버스를 쓰고, 여러 프로세스가 한 세션을 이루려면 `ATC_BUS_PARTITION`에 같은 이름을 준다.

## 현재 Python 구조와의 대응

| 현재 | 메시지 |
|---|---|
| `runtime.observation_model.RadarPlot` | `PlotBatch` (항공기 UUID 대신 SSR 코드·Mode S) |
| `operations.radar_sites.RadarSite` | `SensorStatus` |
| `Observation.aircraft_states` + `TrackQuality` | `SystemTrackBatch` |
| `operations.TrackInfo` + `Sortie` + 허가값 | `FlightStrip` (`ClearedValues`는 코어 비행자료가 원천) |
| `operations.moa_board.MOAStatus` | `MoaState` |
| `operations.runway.RunwayState` | `AerodromeState` (활주로 방향은 차트 자료에서 이름으로) |
| `conflict.prediction.PredictedConflict` | `StcaAlert` (UUID 대신 호출부호·항적 번호) |
| `runtime.decision.Decision` | `Decision` (목표는 열거형) |
| `commands.*Command` 14종 | `Command` = 호출부호 + `CommandBody` 공용체 (변환: `runtime/control_boundary.py` `CommandCodec`) |
| 명령의 `origin`·`decision_id` | `ControlInput.agent`·`ControlInput.decision_ref` |
| `runtime.command_registry.CommandRecord` | `CommandState`, `ControlResult` |
| `runtime.sim_event.SimEvent` | `Event` (`data`는 JSON 문자열 그대로) |
| 콘솔의 정지·배속·재시작·시나리오 적재, 교관의 활주로·바람·AI·민항 전환, 녹화 메모 | `SimControl` → `SimStatus` (요청 번호와 결과, 0-4d2), 세션 설정은 `SimSetup` (0-4d3) |
| 교관 화면의 실제 LOS 쌍·항공기 자체 경로·점수·AI 판단 이유 | `InstructorPicture` (시뮬레이터의 실제값, 훈련생 화면에는 없음) |
| `operations.day_plan` 편조 | `PlannedFlight` |
| 상대 포지션 모의(출발관제·항공통제사·ACC), 지연 보고 | `Coordination` |
