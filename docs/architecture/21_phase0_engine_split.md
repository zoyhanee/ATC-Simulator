# 21. 0-2 엔진 분리 설계 — 시뮬레이터 ↔ 코어

* 작성일: 2026-12-13
* 상태: 진행 중 — 조각 A~E·F1 완료 (2026-12-14), 0-3a(항적 번호·SSR 상관)·0-3b(코어 비행자료: 허가값·연료)·0-3c(코어 입력: 명령 검증·CDCM·STCA) 완료 (2026-12-15), 0-3d(실제값 다리 제거, 결과가 바뀌는 조각)·후속(속도 추정 전 항적) 완료 (2026-12-15). F2(프로세스 분리)는 0-3(코어가 실제값 대신 자기 항적·비행자료를 씀) 뒤
* 상위 문서: [20. 시스템 구조 개편 계획](20_system_reform.md) 6장 0-2
* 관련: [ADR-0002 DDS](../decisions/ADR-0002-dds-middleware.md), [메시지 계약](../../interfaces/README.md)
* 브랜치: `refactor/phase0-split`

---

## 1. 목표와 원칙

`SimulationEngine` 하나에 섞여 있는 시뮬레이터 기능(실제값·물리·교통·모의 상대)과 운용 기능(항적·비행자료·STCA·명령 기록)을 나눈다. 둘 사이는 `interfaces/atc.idl`의 메시지로만 통신한다.

1. **한 조각씩**: 경계를 한 번에 다 자르지 않는다. 조각(A~F)마다 메시지 경계 하나를 실제로 세우고 검증한다.
2. **결과 동일**: 각 조각이 끝나면 기존 테스트가 전부 통과하고, 골든 검사(3장)의 모든 사례(47개, C2부터 48개)가 **기록 단위로 동일**해야 한다. 동작을 바꾸는 일(항적 번호, SSR 상관 등)은 0-3에서 따로 한다.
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

`tools/golden_check.py`가 고정된 사례(리플레이 39 + 헤드리스 10, 조각 C2에서 헤드리스 1개, 0-3e에서 1개 추가)를 다시 돌려 세션 로그를 만들고, 두 결과를 기록 하나하나 비교한다.

* 사례: `logs/`의 세션 39개를 기록된 입력으로 재시뮬레이션 + 헤드리스 규칙 기반 실행 10개(WAO 1·2·3·5·6 HARD 조우 투입, SURGE, 개루프 SURGE, WAO6 HARD 오후, WAO1 고정 시나리오, WAO1 HARD 합성 ADS-B 40분)
* 비교: 헤더의 작성 시각만 빼고 모든 기록이 같아야 한다. `replay --verify`(위치 허용오차, 이벤트 개수만 비교)보다 엄격하다.
* 기준선: 개편 전 코드(`91e6cbd`)로 기록. 같은 코드를 두 번 돌려 47/47 동일함을 먼저 확인했다. 사례를 더할 때는 개편 전 코드(`git archive 91e6cbd`)에 지금의 `golden_check.py`만 넣어 그 사례의 기준 기록을 만든다. 예외: 합성 ADS-B 사례(0-3e)는 `tools/synthetic_adsb.py`가 개편 전 코드에 없어, 그 사례를 더한 직전 코드(0-3d 후속)로 기준을 기록했다. 0-3d부터 기준선은 결과를 바꾼 조각 뒤의 코드다(12.6).
* 이미 있던 비결정성: 예전 데모 시나리오(ARRIVAL·CONFLICT, 0-3e에서 은퇴)는 항공기 ID를 무작위(uuid4)로 만들었다. 비교할 때 ID를 처음 나온 순서로 바꿔 비교한다(지금 사례에는 영향 없음, 그대로 둠). WAO 시나리오와 훈련(DRILL-*)은 결정적이다.
* 이미 있던 실패: 스키마 1.0 로그 1개(`session_WAO1_20261120_152000`)는 개편 전에도 재생되지 않는다. 같은 오류가 나는지를 비교한다.

```bash
python -m tools.golden_check record /tmp/golden_after
python -m tools.golden_check compare <기준선 폴더> /tmp/golden_after     # identical 49, different 0
```

## 4. 조각 계획

| 조각 | 경계 | 메시지 | 시뮬레이터 쪽 | 코어 쪽 |
|---|---|---|---|---|
| **A** | 관측 | `PlotBatch`, `SensorStatus` | 레이더 사이트별 플롯 생성(잡음·회전·탐지 조건) | 항적 처리(최신 플롯·수직속도·소실) |
| **B** | 명령 | `ControlInput`, `ControlResult`, `ClearanceIssued`, `CommandState` | 모의 조종사(지시를 항공기 목표값에 반영) | 검증·권한·명령 기록·결정 기록 |
| **C** | 운용 | `PlannedFlight`, `Coordination`, `FlightStrip`, `MoaState` | 출격 생성, 상대 포지션(출발관제·항공통제사·ACC), 지연·초과 보고 | MOA 현황판, 이양 상태, 스트립·ETA, CDCM, 식별 |
| **D** | 안전 | `StcaAlert` | 분리 상실 판정·점수(실제값 기준 평가) | STCA |
| **E** | 엔진 | `Event`, `TimeSync` | `SimulatorEngine` | `CoreEngine` + 이벤트 id 일원화 |
| **F1** | 버스 | 위 전부, `TimeSync` | DDS 버스로 같은 흐름 | `DdsBus`, lockstep 프로토콜(두 프로세스 시험) |
| F2 | 프로세스 | 위 전부 | 시뮬레이터 프로세스 | 코어 프로세스 (0-3 뒤) |

조각 F1까지는 하나의 조정자가 지금과 같은 틱 순서로 양쪽을 호출한다(이벤트 순서·id가 같게 유지된다). 코어가 아직 실제값(`World`)을 직접 읽으므로(5장 T1~T17) 코어를 다른 프로세스로 떼어내는 F2는 0-3 뒤로 미뤘다(2026-12-14 결정). F2에서 조정자를 TimeSync lockstep으로 바꾼다.

## 5. 실제값 다리 (0-3에서 제거)

| 번호 | 위치 | 내용 | 0-3에서 |
|---|---|---|---|
| T1 | `RadarNetworkObservationModel.observe` | 코어 항적(Mode S 주소 키)을 실제 항공기 ID로 되돌려 관측을 만든다 | **0-3a: 상관된 항적은 비행계획(호출부호 → 코어 비행 id)으로 찾음.** 미상관 항적(실측 ADS-B·계획 없는 예전 시나리오)만 남음(T14·T9와 함께 제거). **0-3e 제거**(운용 있는 시나리오): 미상관 항적은 Mode S 주소로 코어의 ADS-B 비행(`operations/adsb.py`)을 찾고, 계획도 ADS-B 식별도 없는 항적은 보이지 않음. 운용이 없는 예전 시나리오만 남음(T9). 0-3e에서 예전 시나리오 은퇴, 엔진 단위 시험에만 남음 |
| T2 | 같은 곳 | 허가 heading·고도·속도·순항·선회 방향·연료를 실제 상태에서 복사 | **0-3b 제거**: 코어 비행자료(`core/flight_data.py`)가 원천 |
| T3 | 같은 곳 | `TrackQuality.in_coverage`를 시뮬레이터 탐지 기하에서 가져옴 | **0-3c 제거**: 코어 추적기가 판단(가장 느린 사이트의 1회전 안에 플롯이 있으면 커버리지 안) |
| T4 | 같은 곳 | 사라진 항공기의 항적을 즉시 삭제 | **0-3d 제거**: 코어가 끝낸 비행(`CO_FLIGHT_TERMINATED`, 임무 완료)의 항적만 바로 지우고, 다른 상관 항적은 소실 시간(36 s)까지 coast. 미상관 항적은 항공기와 함께 지움(T1). **0-3e**: 미상관 항적은 코어의 ADS-B 비행이 끝날 때(보고 60 s 없음) 지우고, ADS-B 비행도 없는 항적은 바로 지움 |
| T5 | `RadarPlotGenerator` | 처음 잡히는 표적은 가장 가까운 사이트가 회전과 무관하게 즉시 플롯(코어 항적 유무를 시뮬레이터가 흉내) | **0-3d 제거**: 덮는 사이트의 빔이 지나갈 때 처음 플롯(최대 1회전 12 s 늦음) |
| T6 | `PlotBatch.vertical_rate_fpm` | 기준 플롯이 없을 때 쓰는 수직율을 실제값에서 줌(Mode S 보고 모델) | **0-6b1 정리**: Mode S EHS가 내려 보내는 기압 고도 변화율(BDS 6,0, CAT048 I048/250)이라 실제 레이더도 받는 센서 값. 다리가 아니라 센서 모델로 둔다(동작 그대로) |
| T7 | `PlotBatch.heading_deg`·`ground_speed_kt` | 플롯에 잡음 섞인 실제 방향·속도를 실음(CAT048에는 없음) | **0-3d 제거**: 생성기는 0을 보내고, 추적기가 최근 24 s 플롯 위치의 가중 최소제곱으로 추정 |
| T8 | `ControlBoundary.process` (조각 B) | 명령 검증(항공기 존재, 상승 한도·속도 범위, 현재 고도의 마하 환산, 항법 유무)이 시뮬레이터 항공기를 읽음 | **0-3c 제거**(코어가 관리하는 비행): `commands/flight_view.py` — 비행계획 기종의 성능, 시스템 항적 고도, 비행자료의 경로 유무. 비행계획이 없는 항공기·기종을 모르는 실측 ADS-B는 예전대로. **0-3e 제거**(ADS-B): 실측 ADS-B는 코어의 ADS-B 비행으로 보아 피드의 기종 성능(기종이 없으면 기본 여객기, 시뮬레이터와 같음), 시스템 항적 고도, 경로 없음. 남은 것: 비행계획이 없는 항공기(T9)·예전 시나리오. **0-6b1 제거**: 운용 코어가 있으면 코어가 관리하지 않는 비행은 명령에 없는 것("Aircraft does not exist."). 시뮬레이터 항공기로 검증하는 것은 운용 없는 엔진 단위 시험에만 |
| T9 | `AircraftLabels` (조각 B), 관측 파사드 | 호출부호 없는 항공기(예전 데모·시험)는 ID 앞 8자리로 부르고, 그 항적은 비행계획과 상관되지 않아 T1 경로로 관측을 만듦 | 모든 항공기가 비행계획 호출부호를 가짐 (예전 데모 시나리오에 계획 부여 또는 은퇴). **0-3e 정리**: 예전 데모 시나리오(ARRIVAL·CONFLICT)를 은퇴하고 비행계획 위의 WAO 훈련(DRILL-TRANSIT·DRILL-CONFLICT)으로 바꿈(12.14). 시나리오로 띄우는 항공기는 모두 비행계획을 가짐. 운용 없이 세계에 항공기만 넣는 엔진 단위 시험에만 남음 |
| T10 | `ControlBoundary.receive` (조각 B) | 계약 밖 명령 클래스·계약 한도를 넘는 값은 메시지 없이 예전 경로로 처리(`stats`에 집계). 0-3b부터 이 경로의 비행 지시는 코어 비행자료에 반영되지 않음(지금까지 사례 0건) | **0-6b1 제거**: 거부(`COMMAND_REJECTED`, 사유 "outside the command contract"·"not encodable: …"). 계약 밖에서 항공기를 바로 바꾸는 길은 없다. 실제 명령 14종은 모두 계약 안 |
| T11 | `SimulatedPositions` (조각 C1) | 모의 상대 포지션이 코어의 이양 상태·MOA 현황판·출격 단계와 실제 항공기 위치를 직접 읽어 행동 시점을 정함 | 상대 포지션이 코어가 내보내는 `FlightStrip`·`MoaState`와 자기 감시 정보로 판단 (C3부터). **0-6b3b 좁힘**: 상대 포지션이 코어 상태를 `CoreView`로만 읽음(그 메시지에 실을 사실, 아직 같은 프로세스) |
| T12 | `Sortie` 객체 (조각 C) | 출격 계획(이륙 시각·임무 시간·지연·초과)과 운용 상태(단계·배정 MOA·해제 시각)가 한 객체에 있어 시뮬레이터와 코어가 같은 객체를 봄. 시뮬레이터는 보고 표시(`reported`, `overrun_reported`)만 씀(0-6b3a에서 걷어냄) | `PlannedFlight`(계획)와 코어 스트립(상태)으로 나눔. **0-4b3 콘솔 쪽**: 하루 계획을 `PlannedFlight`로 발행(배경 출격 표시 `background` 추가), 스트립 베이는 계획·스트립·현황판·연장 보고 이벤트로 그림(14.4). 코어가 군 계획을 버스로 접수하는 것과 시뮬레이터가 `Sortie`를 읽고 쓰는 것(상대 포지션)은 남음. **0-6b3a**: 시뮬레이터는 `Sortie`에 더 쓰지 않음. 연장 보고 표시(`overrun_reported`, 새 `overrun_from`)는 코어가 `CO_MOA_DELAY`를 받을 때 정함(스크립트 지연도 같게, 콘솔 쪽 보기와 일치). 시뮬레이터가 `Sortie`를 읽는 것은 T11·T20. **0-6b3c**: 시뮬레이터는 세션을 만들 때 계획을 복사한 자기 대본(`sim/exercise_script.py`: 출격·민항 계획·스크립트 지연)으로 띄운다. 세션 시작 뒤 낸 민항 계획(조우)은 코어처럼 `DAY_PLAN`에서 읽는다. 코어가 군 계획을 버스로 접수하는 것은 남음 **0-6c3c3b**: 세션 중에 낸 계획은 키 없는 `atc_v1_flight_plan_filed`(틱 안의 자리와 함께)로 코어와 시뮬레이터 대본에 가고, `DAY_PLAN`은 콘솔용 사본만 남음 |
| T13 | `Operations._flight_activated`·`_auto_identify_civil` (조각 C2) | 코어가 CDCM 판정(연료·성능)과 민항 ADIZ 식별(위치)에 실제 항공기를 읽음 | **0-3c 일부 제거**: 비행 시작 때의 CDCM 판정은 보고된 위치(`CO_FLIGHT_ACTIVATED` value/value2)와 조종사 연료 보고로(민항 진입 때의 ADIZ 식별은 0-3c에서 아직 실제 위치였음). 4초마다 다시 하는 민항 ADIZ 식별(`_auto_identify_civil`)은 아직 실제 위치 — 시스템 항적 위치로 바꾸면 경계 근처 시각이 달라져 0-3d(동작이 바뀌는 조각)로. **0-3d 제거**: 4초 식별은 코어 공중상황의 시스템 항적 위치로, 대상은 코어가 아는 민항 비행(계획이 있는 활성 비행 + 실측 ADS-B, T14). 민항 진입 때 식별도 보고된 진입 위치로. 남은 것: 수동 식별 해제(`clear_manual_identity`)의 재식별과, 위치 보고가 없는 진입의 대체 경로가 실제 위치를 읽음. **0-3e 제거**: 수동 식별 해제는 코어가 아는 민항 비행만, 시스템 항적 위치로 다시 식별(항적이 아직 없으면 4초 식별에 맡김). 위치 보고 없이 시작한 민항은 U(미상)로 두고 4초 식별이 항적으로 정함, 군 출격의 CDCM은 위치 없음으로 A(`assess_sortie` 삭제). 시뮬레이터는 늘 위치를 보내므로 실제 동작은 같음 |
| T14 | `operations/live_traffic.py`, `operations/encounters.py` (0-3e부터 `sim/live_traffic.py`, `sim/encounters.py`) | 실측 ADS-B 입력이 코어 상태(이양 ACC·호출부호·식별·이벤트)를 직접 씀. 분리 훈련 조우 투입이 코어 민항 계획 목록에 직접 추가하고 이양 상태를 읽음 | ADS-B는 `AdsbBatch` → 코어 항적 개시·상관(0-3). 조우는 `PlannedFlight`. **0-3e ADS-B 제거**: 시뮬레이터(`sim/live_traffic.py`)는 보고를 `AdsbBatch`로 내고, 코어(`operations/adsb.py`)가 받아 이양 ACC·호출부호·ADIZ 식별을 정함(입력 부분). **0-3e 조우 제거**: 조우 투입(`sim/encounters.py`)은 민항 계획을 `PlannedFlight`(경로·순항 고도·속도·`encounter_for`, `topics.DAY_PLAN`)로 내고 코어(`operations/flight_plans.py`)가 접수. 조우를 겨누는 데 실제값(시뮬레이터 항공기의 위치·고도·속도·항법)을 읽는 것은 훈련 교통 생성기(시뮬레이터 쪽)의 몫이라 그대로 둔다(설계 판단, 다리 아님. 사용자 방향은 12.14). 투입 시점에 코어의 이양·출격·MOA를 읽는 것은 남음(T11과 같은 성격). ADS-B 비행의 스트립·데이터 블록도 코어의 ADS-B 비행에서(12.11). 수동 식별 해제(T13), 명령 검증(T8)도 0-3e에서 코어 자료로 **0-6c3c3b**: 세션 중에 낸 계획은 키 없는 `atc_v1_flight_plan_filed`(틱 안의 자리와 함께)로 코어와 시뮬레이터 대본에 가고, `DAY_PLAN`은 콘솔용 사본만 남음 |
| T15 | `operations/flight_data.py` (조각 C3) | `FlightStrip`의 항법 모드·허가값(`cleared`)·연료를 실제 항공기 목표값에서 복사. 그래서 공중 비행은 연료가 줄 때마다(거의 매 틱) 스트립을 다시 냄 | **0-3b 제거**: 코어 비행자료에서. 연료는 분 단위로 반올림해 1분에 한 번만 바뀜. 비행자료가 없는 실측 ADS-B 항적만 예전대로(T14). **0-3e 제거**: ADS-B 비행은 허가값 없음(보고 항적, HEADING). 스트립의 기종·편대·출발/도착지도 계획·출격·ADS-B 비행에서, 스트립은 코어가 관리하는 비행에만 |
| T16 | `SimulationEngine._predict_conflicts`, `conflict/prediction.py` (조각 D) | STCA 입력 항적이 관측(T1·T2)에서 오고 비행 규칙은 실제 항공기에서 읽음. 항공기가 시뮬레이션에서 사라지면 경보가 바로 끝나고, 실제값 기준 분리 상실 중인 쌍은 경보에서 뺌 | **0-3c 일부 제거**: 입력 항적은 관측(코어 항적 + 비행자료) 전체, 비행 규칙은 비행자료(`flight_rules_of`, 지금은 전부 IFR), 경보 유지 범위는 시스템 항적 ∪ 코어가 관리하는 비행, 경보 쌍 호출부호는 코어. 남은 것: 실제값 분리 상실 중인 쌍 제외 — 0-3d. **0-3d 제거**(코어 경로): 분리 상실 중인 쌍도 경보. 비행계획이 없는 시나리오·TRUTH 비교 경로만 예전대로. **0-3e**: 예전 시나리오 은퇴로 계획 없는 경로는 엔진 단위 시험에만 남음(T9). TRUTH 비교 경로는 검증용으로 둠 |
| T17 | `Observation.losses`, 화면 LOS 표시 (조각 D) | 에이전트 관측과 콘솔이 시뮬레이터의 분리 상실(실제값)을 받음 | 운용 코어 메시지에는 없음. 훈련 평가 화면(교관용)으로만. **0-3e 제거**(에이전트): `Observation.losses`를 뺐다(읽는 에이전트가 없었음, 골든 10/10 동일). 남은 것: 콘솔 화면의 LOS 표시(`ui/tracks.py`·`ui/app.py`가 `engine.last_conflicts`를 읽음) — 0-4에서 교관 화면으로. **0-4d2 제거**(콘솔): 분리 상실은 시뮬레이터의 교관 화면(`InstructorPicture`)으로만. 남은 것: 관계 그래프의 `conflictsWith Active`(T18) |
| T18 | `runtime/entity_catalog.py`, `runtime/relationships.py` (0-6 감사에서 찾음) | 비행 단계(시뮬레이터에 항공기가 있는지, 항법 모드, ADS-B 항공기의 metadata)와 관계(`operates`·`holdsAt`·`navigatesTo`·`follows`·`locatedIn`·`conflictsWith Active`)를 실제값에서 만든다. 0-6a에서 둘을 코어 체크포인트에 넣었지만 실제값이 섞여 있다 | 0-6b2: 코어가 아는 것으로 만드는 관계와 실제값 관계로 나누고, 병합 도구가 합친다. **0-6b2 제거**: 비행 단계는 코어 자료로(`flight_known`, 코어의 HOLD 허가, 코어 ADS-B 비행). 관계는 코어 그래프(`world.relationships`)와 실제값 그래프(`world.truth_relationships`, 체크포인트의 실제값 부분)로 나눔. 남은 것: 실제값 그래프가 코어의 비행 목록(`flight_refs`)과 STCA 경보를 읽음(0-6b3에서 메시지로). **0-6b4a 좁힘**: 실제값 그래프는 그 둘을 `CoreView`(`flight_refs`·`stca_alerts`)로만 읽음(같은 프로세스, 틱의 같은 시점). **0-6c3c2 제거**: 둘 다 코어가 보내는 `CoreSnapshot`(비행 목록, STCA 예측)에서 옴 |
| T19 | `SimulationEngine`의 IDEAL·RADAR 관측 모델 (0-6 감사) | 이 관측 모델을 고르면 코어의 공중상황이 실제값이다. RADAR는 허가 목표·연료까지 복사한다. 기본(레이더 망)은 해당 없음 | 0-6b4: 시뮬레이터 쪽 센서 모델로 옮기거나 은퇴(결정 필요). **0-6b4b 제거**(사용자 결정 2026-12-16: 은퇴): 세션의 관측은 레이더망(RADAR_NET)뿐. `WAO1-SCRIPT`도 레이더망, IDEAL·단일 RADAR로 녹화한 로그는 재생하지 않음. 실제값(IDEAL)은 세션 없는 엔진 단위 시험에만 |
| T20 | `sim/traffic.py`, `sim/encounters.py`, `runtime/state_events.py`, `sim/engine.py`(점수), 분리 상실 평가의 `excluded_pairs`, `PseudoPilot`의 호출부호, 교관 활주로·바람 (0-6 감사) | 시뮬레이터가 코어의 MOA 현황판·출격 상태·SSR 표·활주로·민항 계획 목록·이양 소유자·호출부호 표를 직접 읽거나 고친다 | 0-6b3: 시뮬레이터는 버스 자료(스트립·현황판·계획·협조)와 자기 기록만 본다. **0-6b3b 좁힘**: 상대 포지션·교통·조우·점수·상태 변화 이벤트는 코어 상태를 `sim.core_view.CoreView` 하나로만 읽는다(이양 소유·제안, 다음 포지션, MOA 현황판, 출격 단계·배정 MOA·해제 시각·비행 id, CDCM 판정, SSR 부호, 활주로 출발 지점). 읽기마다 실을 메시지를 적어 두고 읽은 횟수를 센다. 아직 같은 프로세스에서 그 순간의 코어 객체를 읽는다(순서 유지). 남은 것: 교관 화면·활주로·바람(`sim/host.py`), `PseudoPilot`의 호출부호, 분리 상실 평가의 `excluded_pairs`. 출격·민항 계획 자료는 0-6b3c에서 시뮬레이터 대본으로(T12). **0-6b3d 제거**: 교관의 활주로·바람은 협조 메시지(`CO_ACTIVE_RUNWAY`·`CO_SURFACE_WIND`)로 코어에 알림. 교관 화면의 호출부호, 조종사가 허가받은 항공기를 찾는 것, 분리 상실 평가에서 뺄 쌍(무기통제 중인 출격)은 `CoreView`(호출부호·이양 소유)로 읽음. 남은 것: 콘솔에 내는 하루 계획(`operations.sorties`로 발행), 조우의 `engine_bus()`, 대본을 `operations.traffic`으로 찾는 것. **0-6b4a**: 하루 계획은 시뮬레이터 대본(`SortiePlan`, `planned_moa` 추가)으로 발행. 남은 것(조우·실측 ADS-B가 버스를 `operations.engine_bus()`로, 시뮬레이터 부분이 대본을 `operations.traffic`으로 찾음)은 시뮬레이터 부분이 아직 `Operations` 안에 있는 구조라 0-6c(프로세스 분리)에서 함께. **0-6c3a 제거**: 시뮬레이터 몫을 `sim.operations.SimulatedOperations`로 옮겨 `engine_bus()`와 `operations.traffic`을 없앰. **0-6c3c2**: `CoreView`의 사본은 코어가 보내는 `CoreSnapshot` 메시지로만 만든다(남은 것은 `ssr_code_for` 호출, 0-6c3c3). **0-6c3c3a 제거**: SSR 코드는 시뮬레이터가 자기 대본에서 배정해 계획에 싣고 코어는 그 코드를 받는다. `CoreView`는 코어 객체를 쥐지 않는다 |
| T21 | 공유 객체 `CommandRecord`, `CivilFlight`, `DelayInjection` (0-6 감사) | 시뮬레이터가 코어 명령 기록의 진행 상태(EXECUTING·COMPLETED·CANCELLED), 민항 계획의 `spawned`·`aircraft_id`, 지연 주입의 `reported`를 쓴다 | 0-6b3: 명령 진행은 시뮬레이터 이벤트로, 계획 투입은 협조 메시지로, 지연 주입은 시뮬레이터 것. **0-6b3a 제거**: 명령 진행은 시뮬레이터가 `(command_id, 상태, 틱)`으로 보고하고(`StateEventTracker.drain_progress`) 코어가 기록에 씀(`CoreEngine.apply_command_progress`, 지금은 프로세스 안 대기열, F에서 메시지). **0-6c3c1**: 진행은 `CommandProgress` 메시지, 명령 대체의 취소는 코어가 스스로 씀. 민항 `spawned`·`aircraft_id`는 코어가 `CO_FLIGHT_ACTIVATED`를 받을 때 쓰고 시뮬레이터는 자기 기록(`civil_started`)을 둠. 지연·초과 보고 여부는 시뮬레이터 기록(`delays_reported`·`overruns_reported`), `DelayInjection.reported` 삭제. **0-6b3c**: 지연 주입은 시뮬레이터 대본의 복사본(`sim.exercise_script`)으로 읽음 |
| T22 | 명령의 호출부호 해석(`AircraftLabels.resolve`), CDCM·커밋의 항공기 존재 판정(`world.has_entity`) (0-6 감사) | 코어가 명령의 호출부호를 시뮬레이터 항공기 목록에서 찾고, 커밋 대상이 있는지·CDCM이 남았는지·커밋을 끝낼지를 시뮬레이터에 항공기가 있는지로 정한다 | **0-6b1 제거**: 호출부호는 코어의 비행(`flight_id_of`), 존재는 코어가 시작했고 끝내지 않은 비행 또는 아직 추적하는 ADS-B 비행(`Operations.flight_known`) |

## 6. 조각 A: 관측 분리 (구현)

```text
실제값 ──▶ RadarPlotGenerator (sim) ──PlotBatch──▶ InProcessBus ──▶ RadarTracker (core)
                │ last_plots (화면 이력, 0-4까지)                         │ Mode S 주소별 항적
                └──────────── RadarNetworkObservationModel (파사드: T1)    ◀┘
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
* `ClearanceIssued.command_id`는 코어가 곧 기록할 명령 id(`CommandRegistry.peek_id`)다. **0-6c3c1**: 코어가 명령을 기록한 뒤 지시를 보내므로 기록된 id와 그 `COMMAND_EXECUTED` id(`executed_event`)를 싣는다.

### 7.1 조각 B 검증 결과 (2026-12-13)

| 항목 | 결과 |
|---|---|
| 테스트 | 544개 전부 통과 (새 8: 명령 경계 5, 모의 조종사 3) |
| 골든 검사 | **47/47 기록 단위 동일** (개편 전 코드 대비) |
| 메시지 경로 사용 | 리플레이 명령 344건, 헤드리스 WAO6 64건 전부 메시지 경로 (예전 경로·인코딩 실패 0건) |
| 콘솔 | WAO1 HARD AI·조우 투입 20분 정상 (AI 이양·직항·분리 조치 반영) |

## 8. 조각 C: 운용 분리

`Operations.update`의 14단계는 한 함수 안에서 시뮬레이터 쪽(항공기 생성·이동, 상대 포지션의 판단)과 코어 상태 변경(현황판·이양·출격 단계·식별·이벤트)을 섞는다. 세 번에 나눈다. 각 단계 뒤 골든 검사 전 사례 동일을 확인한다.

| 단계 | 범위 | 메시지 |
|---|---|---|
| **C1** (구현) | 상대 포지션: 출발관제의 이양 제의; 항공통제사의 이양 수락·임무 시작·지연·초과 보고·임무 종료; 통과 비행에서 다른 WAO·접근관제의 수락·제의·착륙 | `Coordination` (`CO_HANDOFF_OFFER`·`CO_HANDOFF_ACCEPT`, `CO_MISSION_STARTED`·`CO_MISSION_COMPLETED`, `CO_MOA_DELAY`, `CO_FLIGHT_TERMINATED`) |
| **C2** (구현) | 비행 시작·종료: 출격 이륙, 다른 부대 MOA 점유 편대(시작 시·늦게), 계획 민항 진입·이탈; 다른 WAO의 CDCM. 실측 ADS-B와 조우 투입은 T14로 남김 | `CO_FLIGHT_ACTIVATED`·`CO_FLIGHT_TERMINATED`, `CO_IDENTITY_SET`(새 종류) |
| **C3** (구현) | 코어가 비행 스트립·MOA 현황판을 메시지로 내보내고, 데이터 블록·에이전트 관측의 비행자료 필드를 스트립에서 읽음 | `FlightStrip`, `MoaState` |

```text
SimulatedPositions (sim) ──Coordination (bus)──▶ CoordinationLink ──▶ Operations.apply_coordination (core)
   │ 행동 시점 판단 (T11)                                          │ 이양·현황판·출격 단계 변경 + 이벤트
   └─ 자기 항공기 조종 (MOA 체공, 통과 비행 직항, 착륙·임무 후 삭제)
```

* `sim/positions.py` (`SimulatedPositions`): 상대 포지션의 규칙(`weapons_controller_can_accept`, `transit_ready_for`)과 행동. 코어 상태는 바꾸지 않는다 — `operations/test/test_coordination.py`가 소스를 검사한다(이양·현황판 변경 호출, 이벤트 발행, 출격 단계·해제 시각 대입 금지).
* `operations/coordination.py` (`CoordinationLink`): 메시지를 만들어 엔진 버스(`atc_v1_coordination`)에 싣고, 받아서 코어에 넘긴다. 같은 프로세스에서는 보내는 즉시 적용하므로 상태 변화와 이벤트 순서가 예전과 같다. 0-6c3b2부터는 코어가 메시지의 틱 안 자리(`order`)에서 적용한다(`SimulatorLink`, 16.3). 엔진 없이 만든 `Operations`는 자기 `InProcessBus`를 쓴다.
* `Operations.apply_coordination`: 종류별 처리. 처리하지 않는 종류는 `ValueError`. 기존 공개 메서드(`weapons_controller_can_accept`, `transit_ready_for`)는 위임으로 남겼다.
* 한 틱 안의 순서도 그대로다: 항공통제사 수락은 `HANDOFF_ACCEPTED` → `MISSION_STARTED` 뒤에 체공 지시, 임무 종료는 `MISSION_COMPLETED`·`MOA_RELEASED` 뒤에 항공기 삭제. 항공기 목표값은 이벤트 내용에 들어가지 않으므로 순서가 바뀌어도 기록은 같다.
* 계약 변경: 실제 이름 길이에 맞춰 `PositionId` 12→24자(`DEP-GANGNEUNG`, `WC-MOA 10`), `MoaId` 12→16자, `BaseId` 8→16자(`GANGNEUNG`).

C2에서 바뀐 것:

* `sim/traffic.py` (`SimulatedTraffic`): 항공기를 만들고(출격·점유 편대·민항) 없앤다(민항 경로 끝). 만든 뒤 `CO_FLIGHT_ACTIVATED`를 보낸다 — 출격은 출발관제(`DEP-…`)가 활주로(`text`)와 함께, 점유 편대는 그 MOA 관제석이 `moa_id`와 함께, 민항은 ACC가 보낸다. 출격은 이어서 출발관제의 이양 제의를 보낸다.
* 코어(`_flight_activated`): 호출부호로 비행계획을 찾아 항공기 ID(`aircraft_id_for`, 계획 호출부호 기반)·호출부호·소유 포지션·식별을 등록하고, 출격 단계·MOA 예약(또는 점유)·CDCM 판정·`AIRCRAFT_SPAWNED`(또는 배경 `MISSION_STARTED`)를 만든다. 순서는 예전 한 함수 안의 순서와 같다.
* 다른 WAO의 CDCM: 시뮬레이터가 이륙 60 s 뒤 `CO_IDENTITY_SET`(text = 식별 코드)을 보내고 코어가 `set_identity`로 처리한다. 출격마다 훈련생 CDCM 지연 보고(코어)와 같은 반복문 안에서 번갈아 처리해 이벤트 순서를 지킨다. 반복문 분리는 조각 E에서 틱 순서와 함께 정한다.
* `ACC_POSITION`·`departure_position`은 `operations/position_names.py`로 옮겼다(`operations.operations`에서 계속 import 가능).
* 계약 변경: `CoordinationKind`에 `CO_IDENTITY_SET`을 끝에 추가. `CO_FLIGHT_ACTIVATED` 필드 뜻을 정리(IDL 주석).
* 골든 검사에 오후 WAO6 HARD 120분 헤드리스 사례(`headless_WAO6_HARD_pm_s1`)를 더했다. KT-1 복귀가 출발관제 → WAO3·WAO5 → WAO6 → 사천 접근관제 → 착륙까지 지나간다. 기준 기록은 개편 전 코드(91e6cbd)로 만들었다.

C3에서 바뀐 것:

* `operations/flight_data.py`: `strip_for`(항공기 → `FlightStrip`), `moa_state`(MOA → `MoaState`), `strip_fields`(스트립 → `TrackInfo`의 비행자료 필드), `FlightDataPublisher`(틱 끝에 내용이 바뀐 스트립·MOA 상태만 엔진 버스에 발행, DDS 키 인스턴스와 같은 방식).
* `Operations.track_info`: 소유·제의·식별·Commit·출격 단계·MOA·다음 포지션·CDCM 책임 등 비행자료 필드를 **스트립을 거쳐** 만든다. 감시 필드(호출부호·기종·항법 모드·연료·ADS-B 정보)는 항적에서 그대로 읽는다. 화면과 에이전트가 보는 값이 이미 계약을 통과하므로, 0-4(화면 분리)·0-5(에이전트 분리)에서는 읽는 곳만 바꾸면 된다.
* 엔진은 틱 끝(관계 갱신 뒤, 이벤트 수거 전)에 `publish_flight_data`를 부른다(0-6c5k부터 코어 관계와 `CSP_TICK_END` 뒤, 실제값 관계 전).
* 민항(출격 아님)은 `kind = KIND_CIVIL`이고 `status`는 쓰지 않는다(`FS_SCHEDULED`로 채우고 읽을 때 무시).
* `PlannedFlight` 발행과 `Sortie` 객체 분리(T12)는 하지 않았다. 계획을 쓰는 곳(시나리오 생성·계획 편집기·화면 타임라인)이 많아 0-4와 함께 한다.

### 8.1 조각 C1 검증 결과 (2026-12-13)

| 항목 | 결과 |
|---|---|
| 테스트 | 549개 전부 통과 (새 5: 조정 경계) |
| 골든 검사 | **47/47 기록 단위 동일** (개편 전 코드 대비) |
| 메시지 경로 사용 | 짧은 순 43개 사례 전부 조정 메시지 사용. 예: 헤드리스 WAO1 SURGE 90분 — 제의 14, 수락 13, 임무 시작 13, 지연 6, 종료 12 |
| 콘솔 | WAO1 HARD AI 40분 정상 (출발관제 이양 제의, 항공통제사 수락·현황판 해제 시각, MOA 해제 이벤트) |

통과 비행 착륙(`CO_FLIGHT_TERMINATED`)은 기존 47개 사례 안에서 일어나지 않아 C1에서는 단위 테스트로만 확인했다. C2에서 KT-1 복귀 사례를 추가했다(8.2).

### 8.2 조각 C2 검증 결과 (2026-12-13)

| 항목 | 결과 |
|---|---|
| 테스트 | 554개 전부 통과 (조정 경계 테스트 5 → 10: 출격·점유 편대·민항 시작/종료, 다른 WAO CDCM, `sim/traffic.py` 소스 검사) |
| 골든 검사 | **48/48 기록 단위 동일** (개편 전 코드 대비, 새 KT-1 사례 포함) |
| 메시지 경로 사용 | 헤드리스 WAO1 SURGE 90분: 비행 시작 68, 종료 39, CDCM 보고 1. 새 오후 WAO6 사례: 시작 67, 종료 38(착륙 4 포함), 이양 제의 21·수락 18, CDCM 보고 6 |
| 콘솔 | WAO6 HARD AI·조우 투입 25분 정상 (점유 편대 현황판·해제 시각, 출격 이륙·이양, 임무 시작) |

### 8.3 조각 C3 검증 결과 (2026-12-13)

| 항목 | 결과 |
|---|---|
| 테스트 | 557개 전부 통과 (새 3: 버스의 스트립·현황판이 코어 상태와 같음(WAO1 전 세션, 60 s마다), `track_info` 필드가 예전 직접 읽기와 같음, 바뀌지 않으면 재발행 안 함) |
| 골든 검사 | **48/48 기록 단위 동일** (개편 전 코드 대비) |
| 계약 | 헤드리스 3개 사례(WAO6 SURGE 실측 민항, 오후 KT-1, WAO3 조우)에서 스트립 204,984건·MOA 상태 137건 전부 CDR 직렬화 통과 |
| 속도 | 읽는 쪽 없음: SURGE 90분 9.0 s → 10.1 s, 가장 긴 리플레이 146.2 s → 148.7 s. 스트립을 받는 쪽이 붙으면 헤드리스가 50~80% 느려짐(Python CDR, T15 때문에 거의 매 틱 발행) |
| 콘솔 | WAO1 HARD AI 40분, 선택 항적 패널(소유·제의·MOA·계획 MOA·CDCM·임무 시간) 정상 |

## 9. 조각 D: 안전 분리 (구현)

```text
관측 (T1·T2) ──▶ system_tracks (다리, T16) ──▶ ConflictPredictor ──▶ StcaMonitor (core) ──▶ StcaAlert (bus, 쌍마다 키 인스턴스)
                                                                       └─▶ CONFLICT_PREDICTED 이벤트
실제값 ──▶ ConflictDetector ──▶ SeparationEvaluation (sim) ──▶ LOSS_OF_SEPARATION·SEPARATION_RESTORED 이벤트, 점수
```

* `core/stca.py`: 예측기(`ConflictPredictor`, `conflict/prediction.py`에서 그대로 옮김), 추측 항법(`dead_reckon`), 경보 수명(`StcaMonitor`: 예측되면 발령, 마지막 예측 뒤 `hold_s` 유지, 제외되거나 항적이 없어지면 해제), `StcaAlert` 발행(바뀔 때만 발행, 끝나면 dispose).
* `core/separation.py`: 분리 기준(수평 5 NM, 수직 1,000 ft / FL410 위 2,000 ft)을 코어로 옮겼다. `conflict/separation.py`는 다시 내보내기만 한다. 시뮬레이터의 분리 상실 판정도 같은 기준을 쓴다.
* `sim/evaluation.py` (`SeparationEvaluation`): 실제값 기준 분리 상실과 그 이벤트. 점수(`scoring/`)와 함께 시뮬레이터 평가기에 속한다.
* `conflict/prediction.py`: 엔진의 관측을 STCA 항적으로 바꾸는 다리(`system_tracks`)만 남았다(T16). 예전 이름(`SystemTrack`, `ConflictPredictor` 등)은 다시 내보낸다.
* `InProcessBus.dispose`: 키 인스턴스를 끝낸다. 독자는 메시지 사이에 `Disposed(마지막 표본)`를 받는다(DDS의 NOT_ALIVE_DISPOSED).
* `StcaAlert.first_track`·`second_track`은 0이다. 시스템 항적 번호는 0-3에서 붙인다.
* 점수 계산(`_update_score`)과 예외 쌍(항공통제사 관제 중인 두 편대)은 엔진에 남겼다. 시뮬레이터 엔진과 코어 엔진을 나누는 조각 E에서 각자 자리로 간다.

### 9.1 조각 D 검증 결과 (2026-12-13)

| 항목 | 결과 |
|---|---|
| 테스트 | 563개 전부 통과 (새 6: 경보 발령·유지·해제, 제외·항적 소실, 키 메시지 발행·변경·dispose, 추측 항법, 예측기, 엔진 경로). 엔진 내부 필드를 쓰던 시험 1개는 `engine.stca.alerts`로 고침 |
| 골든 검사 | **48/48 기록 단위 동일** (개편 전 코드 대비). 사례 전체에 STCA 이벤트 930줄, 분리 상실 212줄 |
| 메시지 경로 | 헤드리스 WAO1·WAO2 조우, WAO6 SURGE 실측 민항: STCA 이벤트 14건 = 새 `StcaAlert` 인스턴스 14 = dispose 14, 표본 254건(유지 중 19) |
| 코어 경계 | `core/stca.py`·`core/separation.py`도 시뮬레이터·기존 엔진 패키지를 import하지 않음 (`core/test/test_boundary.py`) |
| 속도 | 가장 긴 리플레이 148.7 s → 155.3 s, SURGE 90분 10.1 s → 10.5 s |

## 10. 조각 E: 엔진 분리 (구현)

```text
SimulationEngine (조정자: 틱 순서 고정, 예전 속성 이름은 양쪽으로 위임)
 ├─ SimulatorEngine (sim/engine.py)      시나리오 갱신 · 유도·동역학 · 상태 변화 이벤트 · 분리 상실 평가 · 점수 · 시나리오 결과
 ├─ CoreEngine (runtime/core_engine.py)  권한·근무 배치 · 결정 기록 · 명령(제어 경계) · 예약 이벤트 · STCA · 비행자료 발행
 └─ EventStream (runtime/event_stream.py) 이벤트 → Event 메시지, 틱 표시 → TimeSync 메시지
```

* `SimulationEngine`은 조정자다. 틱마다 양쪽 단계를 예전과 같은 순서로 부르므로 이벤트 순서와 id가 그대로다(0-6c5q부터는 두 프로세스의 순서로 부르며, 이벤트 순서와 id는 그대로다). 예전 속성 이름(`command_queue`, `stca_hold_s`, `scoring_enabled`, `last_conflicts` 등)은 담당 쪽 속성으로 위임한다(읽기·쓰기). 그래서 화면·도구·시험은 바뀌지 않았다.
* `CoreEngine`은 시뮬레이터 패키지(`sim`, `scenario`, `physics`, `navigation`, `scoring`)를, `SimulatorEngine`은 코어 쪽(`commands`, `core`, `runtime.core_engine`)을 import하지 않는다(`runtime/test/test_engine_split.py`).
* **이벤트 id 일원화**: id(`"<틱>.<n>"`)는 `World.emit` 한 곳에서 틱마다 하나의 번호로 붙는다. 시뮬레이터 이벤트(분리 상실, 상태 변화)와 코어 이벤트가 일어난 순서대로 번호를 받는다. `EventStream`은 틱 끝에 그 이벤트를 세션 로그와 같은 id로 `Event`(`atc_v1_events`) 메시지로 낸다(구독자가 있을 때만 만든다). 프로세스를 나누는 F에서는 시뮬레이터 이벤트도 코어가 번호를 붙이도록 코어로 보낸다. 0-6c3b2에서 이렇게 바꿨다(사용자 결정 2026-12-16 "코어가 번호", 16.3).
* **TimeSync**: 관측·에이전트 결정까지 끝나면(0-6c5q부터는 시뮬레이터의 운영 단계와 플롯 뒤, 코어가 틱을 시작하기 전) `PHASE_INPUT_COMPLETE`(sender `sim`), 틱 끝에 `PHASE_TICK_DONE`(sender `core`). 0-6c5l부터 명령 처리 뒤 `PHASE_COMMANDS_DONE`(core), 비행 단계 뒤 `PHASE_FLIGHT_DONE`(sim)도 낸다. 0-6c5m부터 표시마다 보낸 쪽이 지난 표시 뒤 보낸 키 없는 토픽 메시지 수를 싣지만, 한 프로세스에서는 아무도 기다리지 않는다(0-6c5s부터 `gate_core`이면 코어가 시뮬레이터 표시의 수를 기다리고, 0-6c5t부터 `split_core`이면 코어 쪽이 버스의 표시를 읽어 답한다). 0-6c5p부터 틱 사이 왕복의 `PHASE_BETWEEN_TICKS`(sim)·`PHASE_BETWEEN_TAKEN`(core)도 낸다. F에서 lockstep 신호가 된다.
* 아직 남은 직접 연결(F에서 메시지로):
  * `CoreEngine.on_command_executed` → `SimulatorEngine.state_events.command_executed`: 실행된 비행 명령을 시뮬레이터가 따라가며 상태 변화·명령 완료 이벤트의 원인으로 잇는다. F에서는 `ClearanceIssued.command_id`로 잇는다. **0-6b3a**: 이제 기록 대신 `command_id`만 넘긴다. **0-6c3c1 제거**: 시뮬레이터는 지시(`ClearanceIssued.executed_event`)로 잇고, 명령 대체는 코어가 낸다.
  * `SimulatorEngine.state_events.drain_progress` → `CoreEngine.apply_command_progress`: 조정자가 틱마다 두 번(명령 처리 뒤, 상태 기록 뒤) 시뮬레이터의 명령 진행 보고를 코어 기록에 넘긴다(0-6b3a). **0-6c3c1 제거**: `CommandProgress` 메시지로.
  * `Operations.update`: 모의 상대 포지션·교통(시뮬레이터)과 현황판·이양·CDCM(코어)을 한 함수 안에서 번갈아 부른다(조각 C, 이벤트 순서 보존).
  * 관측 파사드(`RadarNetworkObservationModel`): 플롯 생성(시뮬레이터)과 추적기(코어)를 조정자가 한 번에 부른다(조각 A).
  * `world.relationships.maybe_update(engine)`: 관계 그래프가 양쪽 결과를 함께 읽는다. **0-6b2**: 코어 그래프(`world.relationships`)와 실제값 그래프(`world.truth_relationships`)로 나눴다. 실제값 그래프가 코어의 비행 목록(`EntityCatalog.flight_refs`)과 STCA 경보를 읽는 것만 남음(16.2). **0-6b4a**: `CoreView`(`flight_refs`·`stca_alerts`)로 읽는다. **0-6c3c2**: 둘 다 `CoreSnapshot` 메시지로.
  * 같은 `World`(실제값)를 양쪽이 쥐고 있다(T1~T17).
* 조정자의 `reset()`은 양쪽 `reset()`을 부른 뒤 시나리오를 다시 시작한다.

### 10.1 조각 E 검증 결과 (2026-12-13)

| 항목 | 결과 |
|---|---|
| 테스트 | 566개 전부 통과 (새 3: 양쪽 import 경계, `Event`·`TimeSync` 흐름(600틱, 이벤트 id·종류·출처·대상·data 일치, 틱마다 표시 두 개), 예전 속성 위임). 기존 시험은 고치지 않음 |
| 골든 검사 | **48/48 기록 단위 동일** (개편 전 코드 대비) |
| 계약 | 헤드리스 3개 사례의 이벤트 1,445건 전부 `Event`로 직렬화(세션 로그 건수와 같음). 분류: 명령 456, 수명 282, 운용 277, 상태 변화 263, 결정 145, 안전 22 |
| 속도 | 구독자 없음: 가장 긴 리플레이 155.3 s → 152.8 s, SURGE 90분 10.5 s → 10.6 s. 이벤트 구독자를 붙여도 헤드리스 차이 0.2 s 이내 |
| 콘솔 | WAO1 HARD AI·조우 3분 화면이 조각 D와 같음(STCA 경보·AI 분리 조치) |

## 11. 조각 F1: DDS 버스와 lockstep (구현)

* `bus/dds.py` (`DdsBus`): `InProcessBus`와 같은 API(`reader`·`take`, `publish`, `dispose`, `has_readers`, `clear`, `published`·`disposed`)를 Cyclone DDS로. 토픽 QoS는 `interfaces/README.md` 표 그대로(쓰는 쪽). 읽는 쪽은 키 없는 흐름을 KEEP_ALL로 받아(이벤트 포함) take 사이에 잃지 않는다.
  * 버스마다 참가자 하나, 토픽마다 쓰는 쪽 하나. 파티션은 기본이 버스마다 고유(같은 기계의 병렬 실행이 섞이지 않음), 함께 일하는 프로세스는 같은 파티션 이름을 준다(`ATC_BUS_PARTITION`).
  * 같은 프로세스의 독자는 `publish`가 돌아오면 이미 받아 있다(Cyclone 로컬 전달). 그래서 틱 안의 '발행 → 바로 take'가 `InProcessBus`와 똑같이 동작한다.
  * 키 토픽은 인스턴스마다 마지막 표본 하나(KEEP_LAST 1). 끝난 인스턴스는 `Disposed(마지막 표본)`로 온다. 늦게 붙은 독자는 살아 있는 인스턴스만 받는다(TRANSIENT_LOCAL).
* `bus.default_bus()`: 엔진에 버스를 주지 않으면 `ATC_BUS=dds`일 때 `DdsBus`, 아니면 `InProcessBus`. 콘솔·헤드리스·리플레이·시험이 코드 변경 없이 DDS로 돈다. `golden_check.py record --bus dds`.
* 레이더 플롯도 엔진 버스를 탄다: 관측 파사드에 `attach_bus`를 두고 엔진이 붙인다(전에는 파사드 자체 버스, 0-6c5c부터 엔진이 쪽마다 자기 반쪽을 붙인다).
* `bus/lockstep.py`: `LockstepSimulator`(틱 N 입력 뒤 `PHASE_INPUT_COMPLETE`, 코어의 `PHASE_TICK_DONE`까지 대기), `LockstepCore`(표시까지의 입력을 받아 처리 뒤 `PHASE_TICK_DONE`), `wait_for_readers`(세션 시작 시 상대 프로세스 발견 대기). 한 쓰는 쪽의 표본은 쓴 순서로 오므로 표시 전 입력은 모두 표시보다 먼저 도착한다.
* `golden_check.py`: 헤더의 생성 비행계획 날짜(`day_plan.date`, 실행한 날)도 비교에서 뺀다. 날짜가 바뀐 날 처음 드러났다.

### 11.1 조각 F1 검증 결과 (2026-12-14)

| 항목 | 결과 |
|---|---|
| 테스트 | `InProcessBus` 571개 전부 통과, **`ATC_BUS=dds`로 571개 전부 통과**(155.8 s). 새 5: DDS 흐름 순서·즉시 전달, 키 인스턴스·dispose·늦은 독자, 파티션 분리, 엔진 900틱 이벤트가 두 버스에서 같음, 두 프로세스 lockstep |
| 골든 검사 | **`InProcessBus` 48/48, `DdsBus` 48/48 기록 단위 동일** (개편 전 코드 대비) |
| lockstep | 시뮬레이터(시험 프로세스)·코어(별도 프로세스) 200틱, 틱마다 0~2개 입력이 정확히 그 틱에 처리됨. 왕복 **틱당 0.53 ms** (같은 VM, 양쪽 Python) |
| 속도 (DDS) | SURGE 90분 10.6 s → 14.7 s, 오후 KT-1 120분 13.1 s → 18.3 s, 가장 긴 리플레이 152.8 s → 157.1 s. 늘어난 시간 대부분은 매 틱 바뀌는 스트립 발행(T15)의 직렬화 |

## 12. 0-3: 실제값 다리 제거 — 0-3a 항적 번호·SSR 상관 (구현)

```text
비행계획 (코어) ──SSR 코드 배정──▶ Sortie·CivilFlight (계획, T12)
      │                                   │ 시뮬레이터가 항공기를 만들 때 트랜스폰더에 설정
      │                                   ▼
      │                  RadarPlotGenerator ──PlotBatch(mode3a)──▶ RadarTracker (코어)
      │                                                             │ 항적 번호, 코드로 상관
      └── {코드: 호출부호}, 호출부호 → 비행 id ───────────────────────▶ 관측 파사드 ──▶ 관측 (키 = 비행 id)
                                                                    └──▶ SystemTrackBatch (구독자 있을 때)
```

* `operations/ssr.py` (`SsrCodes`): 비행계획마다 4자리 8진 코드를 준다. 군 출격 4001~4777, 민항 2001~3777(가정, 공식 할당 아님), 특수 코드(0000·1200·2000·7000·7500·7600·7700) 제외. 세션 시작 때 출격(이륙 시각·호출부호 순)·민항(진입 시각 순)에 배정하고, 나중에 더해진 계획(조우 투입)은 처음 물을 때 배정한다(`Operations.ssr_code_for`). 그래서 같은 세션 설정이면 코드가 같다. **0-6c3c3a**: 훈련에서는 시뮬레이터가 비행계획 쪽으로서 코드를 배정한다(`sim.exercise_script`, 코어와 같은 순서). 조우 계획은 그 코드를 싣고 오고 코어는 받아 쓴다(`SsrCodes.adopt`).
* 시뮬레이터: `SimulatedTraffic`이 출격·점유 편대·민항 항공기를 만들 때 `metadata["transponder_3a"]`에 계획 코드를 넣고, 엔진이 플롯 생성기에 트랜스폰더 조회 함수를 준다. 플롯의 `mode3a`와 `PLOT_MODE3A_VALID`. 실측 ADS-B 항공기는 코드를 싣지 않는다(실제 squawk가 계획 코드와 겹칠 수 있음, T14).
* 코어 `RadarTracker`: 새 항적마다 시스템 항적 번호(1부터, 9999 다음 1), 마지막 Mode 3/A 코드(코드 없는 플롯은 이전 코드 유지), 상관된 호출부호(`set_flight_plans`로 받은 `{코드: 호출부호}`), 마지막 사이트(SAC/SIC). `batch()`가 `SystemTrackBatch`를 만든다. 플롯과 항적의 연관은 아직 Mode S 주소로 한다.
* 관측 파사드: 상관된 항적은 `flight_id(호출부호)`(코어 비행 id = `Operations.aircraft_id_for`)로 관측 키를 정한다. 실제 항공기 ID로 되돌리는 T1은 미상관 항적에만 남았다(`correlated`·`uncorrelated` 집계). `TrackQuality`에 `track_number`·`mode3a`·`callsign`을 더했다. `SystemTrackBatch`는 엔진 버스에 구독자가 있을 때만 발행한다(Python CDR 비용).
* 세션 로그는 바꾸지 않았다(스키마 1.5 그대로). 항적 번호·코드 기록은 녹화 분리(0-6) 때 스키마 1.6으로 한다.
* 함께 고친 것: `LockstepCore.next_tick`이 시뮬레이터가 앞서 간 경우(틱 표시 두 개 이상) 다음 틱의 입력까지 가져가던 문제 — 시각 표시가 있는 입력은 자기 틱까지 보관한다. (0-6c3b1부터는 표시에 실린 토픽별 수로 나눈다.)

### 12.1 0-3a 검증 결과 (2026-12-14)

| 항목 | 결과 |
|---|---|
| 테스트 | 575개 통과, 2개 건너뜀(pyarrow 없음). 새 6: SSR 코드 블록·특수 코드·안정성, 항적 번호·상관·코드 유지, `SystemTrackBatch` 버스 통과, WAO6 세션 전 항적 상관(호출부호·코드 일치, 미상관 0), 계획 없는 시나리오는 미상관 경로, lockstep 앞선 입력 보관. `ATC_BUS=dds`로 core·bus·sim 시험 통과 |
| 골든 검사 | **48/48 기록 단위 동일** (개편 전 코드 대비, 기준선은 이 VM에서 `git archive 91e6cbd`로 다시 만듦) |
| 상관 | WAO6 SURGE 30분: 상관 31,675 항적·틱, 미상관 0 |
| 속도 | SURGE 90분 헤드리스(이 VM): 개편 전 10.3 s, F1 13.4 s, 0-3a 13.9 s |

### 12.2 0-3b: 코어 비행자료 — 허가값·연료 (구현)

```text
코어가 발령한 지시 (ClearanceIssued) ─────────────┐
상대 포지션의 지시 (Coordination CO_CLEARANCE) ───┼─▶ FlightDataStore (core/flight_data.py) ──▶ 관측의 허가값·연료
비행계획 (민항 순항 고도·속도) ────────────────────┤                                       └──▶ FlightStrip.cleared·fuel·nav_mode
조종사 연료 보고 (Coordination CO_PILOT_REPORT) ───┘ + 틱마다 1분/분 소모
```

* `core/flight_data.py` (`FlightDataStore`, `FlightClearance`): 비행마다 항법 상태(LNAV/HEADING/HOLD), 허가 heading·선회 방향, 허가 고도, 지정 속도(kt·마하)·순항, Direct 지점, 체공 지점, 지정 수직속도, 연료 추정. 시뮬레이터를 import하지 않는다.
  * `apply_clearance`: 코어가 발령한 비행 지시(`ClearanceIssued`와 같은 `v1.Command`). 모의 조종사(`sim/pilot.py`)와 같은 뜻으로 반영. `ControlBoundary`가 검증을 통과한 지시에 `Operations.issued_clearance`로 부른다(`ClearanceIssued`는 0-6c3c1부터 `COMMAND_EXECUTED`를 기록한 뒤 나감).
  * `apply_reported`: 상대 포지션이 준 지시(`CO_CLEARANCE`). 있는 값만 바뀐다.
  * `open`: 비행 시작 때. 민항은 비행계획의 순항 고도·속도.
  * `report_fuel` + `burn`: 조종사 연료 보고 뒤 틱마다(코어 틱 끝) 1분/분. 모의 항공기와 같은 식이라 값이 같다.
* 상대 포지션이 보고하는 지시(`sim/traffic.py`·`sim/positions.py`): 출발관제의 출발 허가(초기 heading·상승 한도·순항), 다른 부대 점유 편대의 MOA 체공, 항공통제사 수락 뒤 MOA 체공(중간 고도), 통과 비행을 받은 다른 WAO·접근관제의 유도(포지션이나 고도가 바뀔 때만; 매 틱 바뀌는 방위 heading은 보고하지 않음). 비행 시작 때 조종사 연료 보고.
* 계약 변경: `CoordinationKind`에 `CO_CLEARANCE`, `Coordination`에 `@optional ClearedValues cleared`를 끝에 추가(`@appendable`). `ClearedValues`와 그 열거형을 `Coordination`보다 앞으로 옮겼다(형 자체는 같음). `interfaces/generate.sh`로 다시 생성.
* 관측 파사드: 관측 상태를 실제 상태의 사본(`replace`)이 아니라 **항적(감시) + 코어 비행자료**로 새로 만든다. 비행자료가 없는 비행(실측 ADS-B, 계획 없는 예전 시나리오)은 허가값·연료가 없다.
* 뜻이 바뀐 것: LNAV·체공 중인 비행의 `target_heading`은 없다(FMS가 계산하는 방향은 시스템이 모름; `direct_to`·`holding_fix`로만 앎). `turn_direction`은 마지막 지시의 선회 방향으로 남는다(실제값은 선회가 끝나면 지워짐). `target_speed`는 kt로 지정한 경우에만 있다. 이 값들은 세션 로그(`radar`의 `cfl_ft`·`sel_hdg`·`fuel_min`은 실제값)와 STCA·AI 판단에 쓰이지 않아 기록이 같다.
* 함께 고친 것: `FlightDataPublisher`는 스트립·현황판 구독자가 없으면 메시지를 만들지 않는다(구독자가 생기면 전부 다시 발행). SURGE 90분 13.7 s → 12.9 s.

### 12.3 0-3b 검증 결과 (2026-12-14)

| 항목 | 결과 |
|---|---|
| 테스트 | 578개 통과, 2개 건너뜀. 새 3: 지시별 비행자료 반영(모의 조종사와 같은 뜻), 세션 전 틱에서 비행자료 = 항공기의 허가 고도·마하·순항·항법 모드·연료, 항공기 목표값을 몰래 바꿔도 관측·스트립은 비행자료를 따름. `ATC_BUS=dds`로 core·bus·sim·조정 시험 통과 |
| 골든 검사 | **48/48 기록 단위 동일** (개편 전 코드 대비) |
| 일치 검사 | 오후 WAO6 HARD 120분(KT-1 통과·착륙 포함) 96,578건, WAO1 HARD 조우 60분 41,883건, WAO6 SURGE 60분 54,283건: 허가 고도·마하·순항·항법 모드·연료 차이 0. heading 차이는 다른 WAO·접근관제가 유도하는 통과 비행의 매 틱 방위 변화(1,934건, 보고하지 않기로 한 것)뿐 |
| 조정 메시지 | 오후 WAO6 HARD 120분: `CO_CLEARANCE` 49, `CO_PILOT_REPORT` 31 |
| 속도 | SURGE 90분 헤드리스(이 VM): 12.9 s (개편 전 10.3 s) |

### 12.4 0-3c: 코어가 자기 자료로 판단 — 명령 검증·CDCM·STCA 입력 (구현)

* **명령 검증 (T8)**: `BaseCommand.require_flight` → `Operations.flight_view`. 코어가 관리하는(이양 기록이 있는) 비행은 비행계획 기종의 성능(상승 한도·속도 범위), 시스템 항적 고도(마하 → kt 환산), 비행자료의 경로 유무(`route`: 민항 비행계획 경로, Direct 지점; 레이더 유도에도 남고 상대 포지션의 유도로 지워짐)로 검증한다. 엔진이 틱마다 관측을 코어 공중상황(`Operations.set_picture`)으로 준다. 항적이 없으면 마하 범위만 본다. 비행계획이 없는 항공기·기종을 모르는 실측 ADS-B는 `FlightView.of_aircraft`(T8 그대로).
* **CDCM·민항 식별 (T13 일부)**: 시뮬레이터가 비행을 시작할 때 조종사 연료 보고(`CO_PILOT_REPORT`)를 먼저 보내고, `CO_FLIGHT_ACTIVATED`의 value/value2에 시작 위치(위도/경도)를 싣는다(IDL 주석). 코어는 그 위치·연료로 CDCM을 판정한다(`assess_reported`). 민항 진입 때 ADIZ 식별은 0-3d에서 이 위치로 바꿨다. 비행자료 `open`은 먼저 온 연료 보고를 지키도록 바꿨다.
* **STCA 입력 (T16 일부)**: 관측의 비행 전체를 STCA 항적으로(`observed_tracks`), 비행 규칙은 비행자료, 경보 유지 범위는 시스템 항적 ∪ 코어가 관리하는 비행(관리하는 비행은 항적을 잠깐 잃어도 유지, 계획 없는 항적은 항적과 함께 끝), 경보 쌍 호출부호는 코어(계획 없는 항공기만 T9). 항공통제사 관제 중인 쌍의 제외도 이양 기록(`HandoffManager.owners`)으로 정한다.
* **커버리지 (T3)**: 코어 추적기가 가장 느린 사이트 1회전 안에 플롯이 있으면 커버리지 안으로 본다(`RadarTracker.in_coverage`). 읽는 곳은 없다.
* 일치 검사(0-3c 전): 오후 WAO6 HARD 120분·WAO1 HARD 조우 60분, 비행 뷰 138,461건에서 성능·경로 유무 차이 0, 마하 0.9 환산 차이 최대 1.6 kt(항적 고도 100 ft 단위).

### 12.5 0-3c 검증 결과 (2026-12-15)

| 항목 | 결과 |
|---|---|
| 테스트 | 583개 통과, 2개 건너뜀. 새 5: 코어 비행 뷰로 검증(항공기를 몰래 바꿔도 코어 판단), 항적 없을 때 마하 범위만, CDCM이 보고값으로 같은 판정, 계획 없는 항적은 항적과 함께 경보 종료, 추적기 커버리지. STCA 경보 유지 시험은 비행을 코어가 관리하게 고침(계획 없는 항적은 0-3c부터 항적과 함께 끝나므로). `ATC_BUS=dds`로 core·bus·sim·조정·명령 시험 통과 |
| 골든 검사 | **48/48 기록 단위 동일** (개편 전 코드 대비) |
| 속도 | SURGE 90분 헤드리스(이 VM): 12.7 s |

### 12.6 0-3d: 실제값 다리 제거 — 결과가 바뀌는 조각 (구현)

0-3a~c와 달리 이 조각은 **결과를 바꾸는 것이 목적**이다. 그래서 골든 검사의 '기록 단위 동일'은 개편 전 코드가 아니라 같은 코드 두 번 실행으로 확인하고, 바뀐 결과는 지표로 비교한 뒤 새 기준선으로 삼는다.

* **방향·속도 (T7)**: `RadarPlotGenerator`는 `PlotBatch.heading_deg`·`ground_speed_kt`를 0으로 보낸다(필드는 형 호환으로 남김). `RadarTracker`가 최근 `velocity_window_s`(24 s, 12 s 사이트 두 회전) 플롯 위치를 국지 평면(NM)에 놓고 가중 최소제곱(가중치 1/σ²)으로 속도 벡터를 구한다. 플롯이 `velocity_min_span_s`(10 s) 이상 걸쳐야 추정하고, 그 전에는 이전 추정을 유지한다(새 항적: 0°/0 kt, `velocity_known` 거짓). 하한을 10 s로 둔 것은 겹치는 사이트의 플롯이 몇 초 간격으로 와서 3 s 구간 추정은 잡음이 커서다(100 NM에서 방향 표준편차 약 9°, 속도 약 72 kt; 12 s 구간은 2°, 18 kt). 직선 맞춤이라 선회 중 추정은 창의 가운데 시각 값이어서 약 12 s 늦고, 선회하는 동안 속도도 작게 나온다.
* **첫 탐지 (T5)**: 생성기의 항적 개시 즉시 플롯과 코어 소실 규칙 흉내(`_tracked`, `max_coast_s`)를 없앴다. 새 표적은 덮는 사이트의 빔이 다음에 지나갈 때 처음 플롯된다.
* **항적 삭제 (T4)**: 관측 파사드가 진실(`truth`)로 항적을 거르던 것을 없앴다. 상관된 항적은 코어가 끝낸 비행(`Operations.flight_ended`: `CO_FLIGHT_TERMINATED`, `CO_MISSION_COMPLETED`)이면 바로 지우고(`RadarTracker.drop`), 아니면 소실 시간까지 coast한다. 미상관 항적은 T1이라 항공기와 함께 지운다. `RuleBasedWAO`의 분리 규칙은 track_info가 없는 상대(항공기가 사라진 coast 항적)를 건너뛴다.
* **STCA (T16 나머지)**: 코어 경로(`stca_source == "OBSERVED"`, 운용 있음)에서 실제값 분리 상실 쌍을 경보에서 빼지 않는다. 비행계획이 없는 시나리오·TRUTH 비교 경로는 예전대로 뺀다.
* **민항 ADIZ 식별 (T13 나머지)**: `_auto_identify_civil`이 `world.aircraft()` 대신 코어가 아는 민항 비행(`_civil_tracks`: 진입한 민항 계획 중 끝나지 않은 것, 실측 ADS-B 추적 목록)을 돌고, 위치는 코어 공중상황(`Operations.picture`, 직전 틱 관측)의 시스템 항적이다. 항적이 없으면 식별을 유지한다. 비행계획 없이 세계에만 넣은 민항 항공기(시험·예전 시나리오)는 다시 식별하지 않는다. 진입 때 식별은 `CO_FLIGHT_ACTIVATED`의 보고 위치로 한다.
* **지표 비교**: `python -m tools.golden_check metrics A B` — 사례마다 분리 상실 수·지속 시간, STCA 경보 수, 분리 상실을 경보 시점으로 나눈 수(앞서 경보 / 상실 중에야 경보 / 경보 없음), 경고 시간(중앙값/최소), 분리 상실 중에 난 경보, 분리 상실로 이어지지 않은 경보, AI 분리 조치(`SEPARATION` 결정) 수와 그 뒤 300 s 안에 같은 쌍의 분리 상실 수, 바뀐 이벤트 종류별 개수. 한쪽에만 있거나 실패한 사례는 이름을 따로 출력. `--json`은 전체 값.

### 12.7 0-3d 검증 결과 (2026-12-15, 클라우드 VM)

| 항목 | 결과 |
|---|---|
| 테스트 | 589개 통과, 2개 건너뜀(pyarrow 없음). 새 6: 플롯 위치로 방향·속도 추정, 짧은 구간에서 추정 유지, 항적 즉시 삭제(`drop`)(`core/test/test_tracker.py`), 끝나지 않은 비행의 coast, 끝난 비행의 즉시 삭제, 분리 상실 쌍 STCA 경보(`core/test/test_without_ground_truth.py`, 셋 다 0-3c 코드에서 실패 확인). 바꾼 시험: 첫 플롯 시각(생성기·네트워크), 화면 시험의 첫 플롯 대기, ADIZ 시험에 민항 계획. `ATC_BUS=dds`로 core·bus·sim·레이더 네트워크 시험 통과 |
| 결정성 | 0-3c 코드 2회 9/9, 0-3d 코드 2회 9/9 기록 단위 동일 (헤드리스 사례) |
| 리플레이 사례 | `logs/`(39개)는 git에 없어 이 VM에서 돌리지 못함. Mac에서 기준선(0-3c 코드)과 0-3d를 기록해 `metrics`로 비교해야 함 |
| 속도 | 헤드리스 9개 합계 111 s → 115 s(4 작업자 병렬, 참고값, 차이는 측정 잡음 수준) |

헤드리스 9개 사례 지표(0-3c → 0-3d). '상실 중 경보'는 분리 상실이 시작된 뒤에야 그 쌍에 난 경보다(T16 제거로 생김).

| 사례 | 분리 상실 | 상실 시간 s | 경보 | 앞서 경보 / 상실 중 경보 / 경보 없음 | 경고 시간 중앙값 s | AI 분리 조치 / 뒤이은 상실 |
|---|---|---|---|---|---|---|
| WAO1 HARD 조우 | 0 → 1 | 0 → 18 | 6 → 7 | 0/0/0 → 1/0/0 | – → 54 | 5 / 0 |
| WAO1 SURGE | 1 | 41 | 3 → 4 | 1/0/0 | 120 → 108 | 4 / 0 |
| WAO2 HARD 조우 | 0 | 0 | 2 | – | – | 2 / 0 |
| WAO3 HARD 조우 | 0 | 0 | 0 → 1 | – | – | 0 |
| WAO5 HARD 조우 | 0 | 0 | 1 | – | – | 1 / 0 |
| WAO6 HARD 조우 | 0 | 0 | 1 | – | – | 1 / 0 |
| WAO6 HARD 오후 | 1 | 34 | 4 → 5 | 1/0/0 | 211 → 199 | 0 |
| WAO6 SURGE 개루프 | 2 | 148 → 147 | 6 | 1/0/1 → 1/1/0 | 111 → 99 | 0 |
| WAO1 고정 시나리오 | 0 | 0 | 0 | – | – | 0 |
| **합계** | **4 → 5** | **223 → 240** | **23 → 27** | **3/0/1 → 4/1/0** | **120 → 104** | **13 / 0** |

분리 상실로 이어지지 않은 경보는 19 → 21. 경고 시간 최소는 111 → 54 s.

* 분리 상실이 난 세 사례(WAO1 SURGE, WAO6 HARD 오후, WAO6 SURGE 개루프)의 경고 시간이 12 s씩 짧아졌다. 조우 경보는 13~36 s 늦게 나온다(대부분 13~17 s): 새 표적은 빔이 지나갈 때 처음 잡히고(T5), 방향·속도는 플롯이 10 s 이상 쌓여야 추정된다(T7). 모든 조우에서 AI 분리 조치는 그대로 나왔고 조치 뒤 분리 상실은 없다.
* WAO6 SURGE 개루프에서 경보 없던 분리 상실 1건이 상실 중 경보로 바뀌었다(T16 제거).
* 새 분리 상실 1건(WAO1 HARD 조우, TIGER B·WOLF C 군용기끼리, 1000 ft·0.63 NM, 18 s)은 54 s 앞서 경보가 났다. 개편 전 기록에는 이 쌍의 경보가 없다: 명령 시각이 달라져 궤적이 바뀐 결과다. AI 분리 규칙은 조우 항공기와의 경보만 처리한다.
* MOA 재배정이 13 → 22로 늘었다. WAO6 HARD 오후의 TALON L이 2 s마다 MOA 9W와 12W 사이를 다섯 번 오갔다(예상 대기가 600 s 기준을 몇 초 넘어 12W로 옮긴 뒤, 12W의 예상 대기가 1800 s 넘게 나와 다시 옮김). 원인은 속도가 아직 추정되지 않은 새 항적의 0 kt였다. 수정은 12.8.

### 12.8 0-3d 후속: 속도 추정 전 항적 (구현·검증, 2026-12-15)

12.7의 MOA 재배정 왕복은 항적이 새로 생기면 방향·속도가 추정될 때까지 0 kt로 보이는 데서 왔다. TALON L은 대기 선회 중 항적이 새로 시작됐고, `RuleBasedWAO._nearest_available`이 도착 예정 시각을 거리/속도로 계산하는데 속도가 0이라 모든 MOA가 '도착 때 비어 있음'으로 보였다. 그래서 가장 가까운 MOA로 옮기고, 다음 판단에서 그 MOA의 대기가 길어 다시 옮겼다.

* `TrackQuality.velocity_known`: 관측이 항적마다 방향·속도 추정 여부를 싣는다(실제값·단일 레이더 관측은 늘 참).
* `RuleBasedWAO`: 속도가 추정되지 않은 항적은 예상 대기·재배정·대기 선회 판단을 미룬다. MOA가 비었을 때의 이양과 대기 선회 해제는 속도가 필요 없어 그대로 한다.
* STCA(`ConflictPredictor`): 속도가 추정되지 않은 항적이 낀 쌍은 앞을 내다보지 않고 현재 분리만 본다(`StcaTrack.velocity_known`). 정지 표적으로 외삽하지 않고, 이미 분리 상실이면 경보한다.
* 시험 3개 추가(`core/test/test_without_ground_truth.py`: 품질 표시, STCA 현재 분리만, MOA 왕복 없음). STCA·왕복 시험은 수정 전 코드에서 실패 확인. 전체 592개 통과, 2개 건너뜀. `ATC_BUS=dds` 시험 통과.

헤드리스 9개 합계(0-3c → 0-3d 수정 전 → 수정 후):

| 지표 | 0-3c | 0-3d 수정 전 | 수정 후 |
|---|---|---|---|
| 분리 상실(시간 s) | 4 (223) | 5 (240) | 5 (241) |
| 경보 | 23 | 27 | 23 |
| 앞서 경보 / 상실 중 경보 / 경보 없음 | 3/0/1 | 4/1/0 | 4/1/0 |
| 경고 시간 중앙값/최소 s | 120/111 | 104/54 | 103/44 |
| 분리 상실로 이어지지 않은 경보 | 19 | 21 | 17 |
| AI 분리 조치 (뒤이은 상실) | 13 (0) | 13 (0) | 11 (0) |
| MOA 재배정 | 13 | 22 | 12 |
| 실행된 명령 / 대체된 명령 | 572/72 | 621/103 | 570/56 |

* 수정 전 → 후로 줄어든 경보 4건은 모두 분리 상실로 이어지지 않은 경보다: WAO1 SURGE 2건(AI 분리 조치도 4 → 2), WAO3 조우 1건, WAO6 HARD 오후 1건. 재배정 왕복이 없어져 궤적이 달라진 사례다.
* WAO1 HARD 조우의 새 분리 상실(TIGER B·WOLF C) 경보가 2355 → 2365 s로 늦어졌다(경고 시간 54 → 44 s). 그때 WOLF C의 항적이 새로 생겨 속도 추정 전이었고(2354~2363 s), 예전에는 정지 표적 외삽이 경보를 냈다. 궤적·분리 상실 시각은 같다.
* 0-3d 코드 두 번 기록 9/9 동일.

새 골든 기준선은 이 수정을 포함한 0-3d 코드로 기록한다. 이후 조각의 '기록 단위 동일'은 이 기준선과 비교한다.

### 12.9 0-3e: ADS-B를 코어 입력으로 (구현)

0-3e는 남은 실제값 다리를 없애는 조각이다. 첫 부분은 실측 ADS-B(T14 절반)와 미상관 항적의 관측(T1)이다. 결과를 바꾸지 않는 것이 목표라, 골든 검사는 0-3d 후속 기준선과 기록 단위로 비교한다.

* **입력 (T14)**: `LiveTrafficManager`를 `sim/live_traffic.py`로 옮겼다. 세계에 항공기를 넣고 움직이는 일과 `AIRCRAFT_SPAWNED`·`AIRCRAFT_REMOVED` 이벤트는 그대로 시뮬레이터가 하고, 코어 상태(이양 ACC, 호출부호 등록, ADIZ 식별)는 더 쓰지 않는다. 대신 갱신마다 받은 보고를 `AdsbBatch`(`topics.ADSB`)로 낸다. `AdsbBatch`에 피드의 기체 DB 항목인 기종(`aircraft_type`)과 등록부호(`registration`)를 더했다(CAT021 밖의 정보, IDL appendable).
* **코어 (T14)**: `operations/adsb.py`의 `AdsbFlights`가 `AdsbBatch`를 읽어 Mode S 주소마다 ADS-B 비행(`flight_id`: 주소의 UUID5)을 만든다. 처음 보는 주소는 ACC에 배정하고, 호출부호(없으면 등록부호, 그것도 없으면 주소)를 등록하고, 보고 위치를 보고 나이만큼 외삽한 위치로 ADIZ 식별을 한다. 호출부호가 바뀌면 다시 등록한다. 보고가 `max_age_s`(60 s) 넘게 없으면 비행을 지운다. 4초 민항 재식별(`_civil_tracks`)의 대상도 이 목록이다. 운용 틱 순서는 `live_traffic.update` 바로 뒤.
* **관측 (T1)**: 플롯 생성기는 항공기 자신의 Mode S 주소(실측 ADS-B: `metadata.adsb_hex`)를 쓰고, 없으면 모의 주소(0x2000000부터, ICAO·비ICAO 범위 밖이라 실측 주소와 겹치지 않음)를 붙인다. ADS-B 비행 id는 시뮬레이터 항공기 id와 같다(`traffic.reports.adsb_flight_id`, 주소를 정규형으로 바꿔 계산). 관측 파사드는 비행계획과 상관되지 않은 항적을 그 주소의 ADS-B 비행으로 관측하고, ADS-B 비행도 없으면 보이지 않게 한다(`unidentified` 집계). 운용이 없는 예전 시나리오(ARRIVAL·CONFLICT)만 T1 경로가 남는다(T9, 12.14에서 시나리오 은퇴).
* **골든 사례**: 헤드리스 사례에 실측 ADS-B가 없어서 `tools/synthetic_adsb.py`로 만든 합성 피드(15편, KADIZ·JADIZ 진입, 보고 끊김, 늦게 오는 호출부호, 호출부호 변경, 스쿼크 변경, 군용 보고; 시드 고정)를 쓰는 사례 `headless_WAO1_HARD_adsb_s1`(40분)을 더했다. 헤드리스 사례는 10개.
* 화면 시험 2개(`ui/test/test_visibility.py`, `test_display_settings.py`)의 항공기는 비행계획이 있는 민항으로 바꿨다. 계획도 ADS-B도 없는 항공기는 0-3e부터 화면에 나오지 않는다.

### 12.10 0-3e ADS-B 검증 결과 (2026-12-14, 클라우드 VM)

| 항목 | 결과 |
|---|---|
| 테스트 | 601개 통과, 2개 건너뜀(pyarrow 없음). 새 9(`operations/test/test_adsb.py`): 메시지만으로 ACC 배정·호출부호·KADIZ 식별, 등록부호·주소 대체와 호출부호 변경, 외삽 위치 식별, 보고 끊김 뒤 삭제와 같은 id로 복귀, 비ICAO 주소 왕복, 항적이 항공기가 아닌 ADS-B 비행으로 관측됨, 식별 없는 항적은 관측되지 않음, 시뮬레이터·코어의 같은 비행 id(대소문자 무관), 모의 주소가 실측 주소 범위 밖. `ATC_BUS=dds`로 버스·ADS-B·실측 교통 시험 통과. IDL 왕복 검사 통과 |
| 결정성 | 기준선(0-3d 후속 코드 + 새 도구) 2회 10/10 기록 단위 동일 |
| 골든 | 0-3e ADS-B 코드 vs 기준선: 10/10 기록 단위 동일(합성 ADS-B 사례 포함) |
| 리플레이 사례 | `logs/`(39개)는 Mac에만 있어 돌리지 못함. 실측 ADS-B가 든 리플레이 사례는 Mac에서 기준선과 비교해야 함 |

### 12.11 0-3e: 조우 교통을 비행계획으로, 스트립·데이터 블록을 코어 자료로 (구현)

* **조우 교통 (T14)**: `EncounterInjector`를 `sim/encounters.py`로 옮겼다(훈련 교통 생성은 시뮬레이터 몫). 조우 비행을 코어 민항 계획 목록에 직접 넣지 않고 `PlannedFlight`로 `topics.DAY_PLAN`에 낸다. `PlannedFlight`에 민항 계획의 경로(`RoutePoint` 목록)·순항 고도·속도와 훈련 전용 `encounter_for`를 더했다(IDL appendable. pip의 `idlc`가 이 VM(Linux)에서 멈춰 생성 코드 `interfaces/generated/python/atc/v1`은 손으로 고쳤고, 왕복 검사로 확인). 민항 계획의 `takeoff_time_s`는 관제 구역 진입 시각이다. 코어의 `FlightPlanInbox`(`operations/flight_plans.py`)가 같은 틱에 읽어 민항 계획으로 접수하고(이미 있는 호출부호, 경로·고도·속도가 없는 계획은 무시. 읽기 전에 같은 호출부호로 두 번 내면 나중 것, 읽기 전에 철회(dispose)되면 버림), 시뮬레이터 민항 교통이 다른 계획처럼 띄운다. 조우는 시뮬레이터 항공기의 실제값(위치·고도·속도·항법)으로 겨눈다: 훈련 교통 생성기는 시뮬레이터 쪽이라 실제값을 읽는 것이 맞다(설계 판단, 실제값 다리가 아님. 사용자 방향은 12.14). 투입 시점 판단 가운데 교육생 소유·배정 MOA는 아직 코어의 이양·출격·MOA를 직접 읽는다: 모의 상대 포지션(T11)과 같은 성격이라 그때 함께 정한다.
* **세션 재시작**: 조우 투입은 세션이 리셋될 때 낸 계획을 철회한다(`EncounterInjector.withdraw`, `SimulationEngine.reset`). DDS에서 `DAY_PLAN`은 TRANSIENT_LOCAL이라, 철회하지 않으면 다음 세션의 코어(늦게 붙은 구독자)가 지난 세션의 조우 계획을 다시 접수한다.
* **스트립 (T14·T15)**: `strip_for(ops, flight_id)`는 시뮬레이터 항공기를 받지 않는다. 기종·편대는 출격 또는 민항 계획, 출발·도착지는 민항 계획(이동 출격은 도착 기지의 ICAO), 실측 ADS-B는 코어의 ADS-B 비행(피드의 기종, 노선 조회)에서 온다. 노선 조회(`traffic.routes`, 피드의 노선 DB)는 시뮬레이터와 코어가 함께 쓴다. 코어는 ADS-B 비행의 허가값을 갖지 않아 허가값은 비고 항법 모드는 HEADING(보고 항적)이다. 스트립 발행은 세계의 항공기가 아니라 코어가 관리하는 비행(이양 소유자가 있고 끝나지 않은 비행)을 돈다.
* **데이터 블록 (`Operations.track_info`)**: 모든 값을 스트립·코어 비행자료·ADS-B 비행에서 만든다. 연료는 비행자료의 조종사 보고 추정값, 대기 선회 지점은 허가값. 코어가 모르는 비행은 None. 에이전트 관측의 데이터 블록은 관측된 항적(비행 id)마다 만든다(예전: 세계의 항공기 중 관측된 것).
* **기록**: 세션 로그와 데이터셋 도구가 항공기마다 남기는 항적 정보는 훈련 기록이라 시뮬레이터 항공기 값을 그대로 쓴다(`recording/track_info.py`의 `recorded_track_info`, 예전 `track_info`와 같은 값).

### 12.12 0-3e 조우·스트립 검증 결과 (2026-12-15, 클라우드 VM)

| 항목 | 결과 |
|---|---|
| 테스트 | 새 7: 접수된 민항 계획이 코어 계획이 되어 비행함, 이미 접수한 호출부호·경로 없는 계획·군 계획은 접수 안 함, 읽기 전 두 번 낸 계획은 나중 것·철회된 계획은 버림, 리셋 뒤 지난 세션의 계획을 다시 접수하지 않음(`operations/test/test_flight_plans.py`), ADS-B 비행의 데이터 블록이 메시지에서(기종·노선·보고 시각·HEADING, 코어가 모르는 비행은 None), 데이터 블록이 시뮬레이터 항공기를 바꿔도 그대로이고 기록용은 항공기 값, 스트립은 코어가 관리하는 비행에만(`operations/test/test_track_info.py`). `ATC_BUS=dds` 통과(리셋 테스트는 철회를 빼면 DDS에서 실패함을 확인). IDL 왕복 검사에 `PlannedFlight` 추가 |
| 골든 | 조우 이동 뒤, 스트립·데이터 블록 뒤 각각 기준선(12.10)과 10/10 기록 단위 동일 |

### 12.13 0-3e: 식별 해제·위치 없는 시작·ADS-B 명령 검증 (구현과 검증, 2026-12-15, 클라우드 VM)

* **수동 식별 해제 (T13)**: `clear_manual_identity`는 시뮬레이터 항공기를 읽지 않는다. 코어가 아는 민항 비행(활성 민항 계획 + ADS-B 비행)만, 코어 공중상황의 시스템 항적 위치에서 ADIZ로 다시 식별한다. 항적이 아직 없거나 코어가 모르는 비행이면 바꾸지 않는다(수동 표시만 지움, 4초 식별이 이어받음). `Operations.civil_identity_for`·`adiz_of`(항공기를 받는 도우미)는 지웠고, 화면 팝업의 ADIZ 이름은 화면이 보여 주는 관측 상태(시스템 항적, 첫 관측 전에만 항공기)로 직접 계산한다.
* **위치 보고 없는 시작 (T13)**: `CO_FLIGHT_ACTIVATED`에 위치가 없으면 민항은 식별 U, 군 출격의 CDCM 판정은 "no position reported"(A). 예전엔 시뮬레이터 항공기를 읽었다. 모의 교통은 늘 위치를 보내므로 시험 메시지에만 해당한다.
* **명령 검증 (T8)**: 실측 ADS-B 비행도 코어가 관리하는 비행으로 본다(`Operations.flight_view`): 성능은 피드의 기종, 고도는 시스템 항적, 경로 없음. 성능·경로 판단은 예전과 같다(시뮬레이터의 ADS-B 항공기도 같은 기종 성능, 항법 없음). 고도는 시스템 항적이라 실제 고도보다 늦을 수 있고, 항적이 없으면 마하 범위만 본다.
* **검증**: 테스트 612개 통과, 2개 건너뜀(새 4: 시스템 항적으로 재식별, 코어가 모르는 비행은 해제해도 식별 유지, 위치 없는 민항 시작은 U, ADS-B 비행의 명령 검증 기종. 기존 `test_assessment`에 위치 없는 판정 추가). 관련 테스트 `ATC_BUS=dds` 통과. 골든 10/10 기록 단위 동일(12.12 대비).
* **남은 실제값 다리**: T6(Mode S 수직율, 유지 제안), T9(비행계획 없는 항공기·예전 시나리오: 은퇴할지 계획을 줄지 결정 필요), T10(계약 밖 명령), T11·T12(모의 상대 포지션·`Sortie` 분리, 0-4 범위), T16(계획 없는 시나리오·TRUTH 비교 경로, T9와 함께 정함), T17의 콘솔 LOS 표시(에이전트 관측에서는 0-3e에서 뺌). 에이전트용 비행계획 화면(`operations/flight_plan.py`의 `build_flight_plan`)은 아직 항공기를 읽는다(0-5에서 스트립으로).

### 12.14 0-3e: 예전 데모 시나리오 은퇴, WAO 훈련 시나리오 (구현과 검증, 2026-12-15, 클라우드 VM)

* **사용자 방향 (2026-12-15)**: 민항 교통은 실측 ADS-B에서 받는다. 군용기는 실측 자료가 없으므로 WAO 시뮬레이터 콘솔에서 모의하고 통제를 연습하며, 자료가 충분히 쌓이면 그것으로 AI 관제 모델을 학습시킨다. 예전 데모 시나리오는 은퇴하고 새로 만든다. 분리 훈련 조우(`sim/encounters.py`)는 이 방향 안에서 연습용으로 모의 민항기를 더하는 도구다.
* **은퇴**: 비행계획 없이 항공기를 띄우던 ARRIVAL·CONFLICT 데모와 그 부속(`scenario/simple_arrival_scenario.py`·`conflict_scenario.py`·`spawn_manager.py`·`spawn_schedule.py`·`factories/`)과 시험을 지웠다. 화면 시나리오 목록·명령줄·리플레이에서 뺐고, 그 이름의 예전 로그는 리플레이가 `ValueError`로 거절한다(Mac의 리플레이 사례에 있으면 함께 정리 필요).
* **새 훈련 (`scenario/drill_scenario.py`)**: `DrillScenario`는 `WAOScenario` 위에서 짧은 WAO1 훈련을 만든다. 출격 하나(FALCON01, 수원 → MOA 88, F-5E 2기, T+60 s 이륙)를 기지 출발에서 받아 MOA로 허가하고 무장통제로 넘기면 끝나며, 30분이 한도다. WAO1 포지션 전용이고, 훈련 종류와 조우 설정을 세션 설정에 기록해 리플레이가 같은 훈련을 다시 만든다.
  * `DRILL-TRANSIT`: 위 흐름만.
  * `DRILL-CONFLICT`: 같은 출격이 교육생 관제로 MOA 직행을 시작하면 조우 투입이 수렴하는 민항 비행(ENC01)을 비행계획으로 접수시킨다. 분리 지시가 필요하다.
  * 실측 민항 ADS-B(`live_traffic`)를 함께 돌릴 수 있다. 화면 시작 화면·명령줄·리플레이에 연결했다.
* **검증**: 테스트 592개 통과, 2개 건너뜀(지운 예전 시나리오 시험 빠짐. 새 6: 모르는 훈련·WAO1 밖 포지션 거절, TRANSIT은 인계로 끝남, CONFLICT는 ENC01을 띄우고 AI가 분리해 분리 상실 없음, 훈련 기록 리플레이 동일, 은퇴한 이름의 로그 거절). 엔진 단위 시험의 시나리오 수명 주기 시험은 훈련 시나리오로 옮겼다. 골든 10/10 기록 단위 동일(12.13 대비, 헤드리스 사례는 예전 데모를 쓰지 않음).
* **남은 실제값 다리**: T6(Mode S 수직율, 유지 제안), T10(계약 밖 명령), T11·T12(모의 상대 포지션·`Sortie` 분리, 0-4 범위), T17의 콘솔 LOS 표시. 운용 없는 엔진 경로(T1·T8·T9·T16의 계획 없는 경로, 코어 권한 부여·호출부호 대체)는 시나리오에서는 쓰지 않고 엔진 단위 시험에만 남았다. 에이전트용 비행계획 화면(`build_flight_plan`)은 0-5에서 스트립으로.

## 13. 남은 위험

* 화면(`ui/`)과 AI 에이전트는 아직 `Operations`의 사전·객체(현황판·출격·이양)를 직접 읽는 곳이 많다(데이터 블록·관측만 스트립 경유). 0-4·0-5에서 버스 구독으로 바꾼다.
* 스트립 발행량: T15 때문에 공중 비행은 거의 매 틱 스트립을 다시 낸다. 화면 프로세스가 Python으로 구독하면 CDR 비용이 크다(8.3). 0-3에서 허가값·연료를 코어 비행자료로 옮기면 바뀔 때만 발행된다. 그 전에 화면을 분리하면 발행 주기를 레이더 주기(수 초)로 묶는 방안을 검토한다.
* `Sortie` 객체를 시뮬레이터와 코어가 함께 쓰는 동안(T12)은 경계 검사가 소스 검사에 그친다. 0-4와 함께 나눈다. **0-6c4a**: 코어는 세션 계획의 사본을 갖고, 시뮬레이터는 같은 계획에서 자기 대본을 만든다(공유 객체 없음).
* 조각 F2(프로세스 분리)는 틱 순서를 바꿔야 한다: 지금은 명령 처리(코어) 뒤에 모의 조종사·이동(시뮬레이터)이 같은 틱에 온다. lockstep에서는 틱 N 입력 → 코어 처리 → 허가 지시가 시뮬레이터에 틱 N+1 이동 전에 도착하는 순서로 정하고, 그때부터 골든 검사는 '기록 단위 동일' 대신 이벤트 동일 + 수치 허용오차(20 문서 7장) 비교가 필요할 수 있다.
* 0-3d 뒤 새 항적은 플롯이 10 s 이상 쌓여야(사이트 하나만 보면 두 번째 회전, 약 12 s) 방향·속도가 생긴다. 그동안 STCA는 그 항적을 현재 분리로만 보고, AI는 예상 대기·재배정 판단을 미룬다(12.8). 화면은 아직 0 kt를 그대로 쓴다: 교육생의 MOA 재배정 메뉴(모든 MOA가 도착 때 비어 보임), 명령 창의 도착 예정 시각. 0-4a에서 `SystemTrackBatch.velocity_known`을 더했고(14.1), 데이터 블록은 0-4b1에서(14.2), 재배정 메뉴·도착 예정 시각은 0-4b2에서 고쳤다(14.3). 스트립 베이의 도착 예정은 0-4b3에서(14.4).
* 0-3d의 리플레이 39개 사례는 아직 돌리지 않았다(`logs/`가 Mac에만 있음). 기록된 사람 입력을 재생하므로 결과가 크게 벌어질 수 있다. 그 가운데 은퇴한 ARRIVAL·CONFLICT 로그가 있으면 이제 재생되지 않으니 사례에서 뺀다.
* SSR 코드 블록(군 4001~4777, 민항 2001~3777)은 가정이다. 0-3d는 코드 블록에 의존하지 않는다(상관은 코드 일치만 봄).
* 골든 기준선은 VM의 임시 폴더에만 있어 세션이 바뀌면 다시 만들어야 한다(이 VM에서 약 6분). 가장 긴 사례(리플레이 WAO1 SURGE 실측 민항)가 약 170초로, 명령 한 번 실행 한도(180초)에 가깝다.
* 개편으로 헤드리스가 느려졌다: SURGE 90분 10.3 s → 12.9 s(이 VM, +25%, 0-3b 후). 남은 몫은 `track_info`가 틱마다 항공기마다 두 번 스트립을 만드는 것(약 4 s/90분 중 일부), 관측 파사드·플롯 생성. 화면·에이전트가 버스로 옮겨 가면(0-4·0-5) `track_info` 대신 발행된 스트립을 읽게 되어 줄어든다.
* 화면은 아직 실제값을 읽는 곳이 있다: 명령 창·관제 지시 패널의 허가값(`aircraft.state.target_*`), 항적을 그릴 항공기 목록(`world.aircraft()`), 선택 항적·팝업(`ui/app.py`의 `_draw_selected`·`_draw_popup`)과 데이터 블록 줄(`ui/tracks.py`의 `_block_lines`)이 읽는 항공기의 항법 모드·기종·편대·분류·연료·metadata. `Operations.track_info`는 0-3e부터 코어 자료지만 화면의 이 자리들은 아직 항공기를 읽는다. 0-4에서 스트립·시스템 항적 구독으로 바꾼다.
* 상태 변화 이벤트(`TURN_STARTED` 등)와 명령 완료(`COMPLETED`)는 실제값에서 나온다. 조각 B·E에서는 시뮬레이터 쪽 이벤트로 두고, 운용에서 항적으로 판정할지는 0-3에서 정한다.

## 14. 0-4: 화면을 별도 프로세스로

목표(20 문서 0-4): pygame 콘솔이 코어 메시지만 읽고, 입력은 `ControlInput`으로만 보낸다. 지금 화면은 시뮬레이터 항공기 ID(UUID)를 열쇠로 `engine.world`·`aircraft.state`·`Operations`를 직접 읽는다(`ui/app.py`·`tracks.py`·`clearance.py`·`command_window.py`·`strip_bay.py`). 버스의 열쇠는 호출부호·항적 번호라서 화면의 찾기를 모두 바꿔야 한다. 조각으로 나눈다.

| 조각 | 내용 |
|---|---|
| 0-4a | 화면용 공중상황 `console/picture.py`(`ConsolePicture`)를 버스 메시지만으로 만든다. 빠진 발행(세션, 레이더 사이트, 스트립 종료, 속도 추정 여부)을 채운다 |
| 0-4b | 화면 그리기(항적·데이터 블록·선택 항적·팝업·경보·MOA 현황판·이양 대기·스트립 베이)를 `ConsolePicture`로 바꾼다. 항공기 ID 대신 호출부호·항적 번호. 데이터 블록·MOA 재배정 메뉴·도착 예정 시각의 0 kt는 `velocity_known`으로 '모름'을 보인다. 둘로 나눈다: 0-4b1 레이더 스코프(항적·데이터 블록·이력 점·경보선·팝업·경보·MOA 현황판·이양 대기, 14.2), 0-4b2 오른쪽 패널(선택 항적·허가 작성기·명령 창·MOA 재배정 메뉴, 14.3), 0-4b3 스트립 베이(하루 계획을 버스로, T12와 함께, 14.4) |
| 0-4c | 입력을 `ControlInput`으로만(코어가 외부 `ControlInput`을 받게; 지금은 같은 프로세스 되돌림만). 결정 기록도 `ControlInput.decision`으로(14.5) |
| 0-4d | 콘솔을 별도 프로세스로(DDS, `ATC_BUS=dds`). 정적 자료(공역·MOA·기지·차트·ADIZ·기종 성능)는 콘솔이 같은 자료 파일에서 읽고, 세션별 값은 `SessionInfo`에서. 진행 제어(정지·배속·재시작·시나리오 적재)와 교관 조작(활주로·바람)은 콘솔 입력이 아니므로 별도 시뮬레이터 제어 통로로(0-4c에서 옮김). 셋으로 나눈다: 0-4d1 정적 자료·세션 값·활주로·이벤트 줄을 버스와 자료 파일에서(14.6), 0-4d2 시뮬레이터 제어 통로와 교관 화면(진행 제어·시나리오 적재·활주로·바람·AI·점수·녹화기·세션 끝), 0-4d3 콘솔 프로세스와 시뮬레이터·코어 프로세스를 나눠 띄우기(늦게 붙은 콘솔이 끝난 출격을 아는 것 포함) |

실제값을 보여 주는 것(분리 상실 LOS 표시 T17, 점수, 항공기 경로·허가값, 관측이 없을 때 실제 상태로 대체)은 운용 콘솔이 아니라 교관 화면 몫이다. 0-4b에서 콘솔에서 빼고 교관용 겹쳐 보기로 모은다(시뮬레이터 쪽 자료). 모의 상대 포지션(T11)·`Sortie` 분리(T12)는 스트립 베이·계획 편집기를 버스로 옮길 때(0-4b·0-4d) 함께 정한다.

### 14.1 0-4a: 화면용 공중상황 (구현과 검증, 2026-12-15, 클라우드 VM)

* **`ConsolePicture`** (`console/picture.py`): 세션(`SessionInfo`)·레이더 사이트(`SensorStatus`)·시간·시스템 항적(`SystemTrackBatch`, 항적 번호 열쇠, 호출부호로 찾기)·스트립(호출부호)·MOA 현황판·STCA 경보(쌍)·이벤트(최근 500건)를 받아 최신 상태를 들고 있다. `bus`만 가져온다(시험으로 확인). `SessionInfo`를 받으면 세션 시작으로 보고 항적·스트립·현황판·경보·이벤트를 비운다(재시작 때 다시 발행).
* **세션 발행**: `SimulationEngine`이 시나리오 적재·재시작 때 `SessionInfo`(교육생 포지션, T+0 현지 시각, 관측 모델, 시나리오 이름, 세션 설정 JSON)를 낸다.
* **레이더 사이트 발행**: 레이더망 관측 모델이 버스에 붙을 때 사이트마다 `SensorStatus`를 낸다(항적의 마지막 플롯 SAC/SIC → 사이트 코드).
* **늦게 붙는 콘솔**: DDS에서는 세션·사이트가 TRANSIENT_LOCAL이라 나중에 만든 읽기에도 온다. 같은 프로세스 버스도 `topics.LATCHED`(세션·사이트)는 열쇠마다 마지막 표본을 들고 있다가 새 읽기에 먼저 준다. 다른 토픽은 예전대로(VOLATILE과 같음).
* **스트립 종료**: 코어가 더 관리하지 않는 비행(끝남, 소유 없음)의 스트립 인스턴스를 dispose한다(IDL 주석대로). 예전엔 마지막 스트립이 남았다. 읽는 쪽이 없어 발행을 건너뛸 때도 그때까지 낸 스트립·MOA 상태를 dispose한다(DDS는 TRANSIENT_LOCAL로 인스턴스를 들고 있어, 그사이 끝난 비행이 다시 붙은 콘솔에 남지 않게).
* **재시작**: 엔진 재시작 때 옛 세션의 스트립·MOA 상태·STCA 경보를 dispose하고, 아직 안 읽힌 옛 세션 메시지를 버린 뒤(`bus.clear()`) 새 `SessionInfo`를 낸다. 그러지 않으면 콘솔이 세션 시작으로 비운 뒤 옛 항적·스트립을 다시 받았다(검토에서 재현).
* **속도 추정 여부**: `SystemTrackBatch.velocity_known`(IDL appendable, 끝에 추가, 생성 코드는 손으로 고치고 왕복 검사)을 더했다. 추정 전 항적의 0 kt를 화면이 '모름'으로 보일 수 있다(0-4b).
* **시스템 항적 발행 시점**: 코어가 끝낸 비행·ADS-B 비행이 없는 항적을 지운 뒤에 낸다(예전엔 지우기 전이라 한 틱 더 보였다). 관측과 같은 항적 집합이다.
* **훈련 시나리오 관측**: `DRILL-*`은 레이더망(RADAR_NET) 관측을 쓴다(콘솔이 시스템 항적을 받도록. 관측 종류·사이트 목록은 세션 설정에 기록하고, 관측 기록이 없는 앞선 훈련 로그는 IDEAL로 재생). IDEAL·RADAR(단일) 관측은 시스템 항적을 내지 않아 버스 콘솔에 항적이 없다: 비교·예전 세션용으로 남기고, `WAO1-SCRIPT`(IDEAL)는 0-4d 전에 정한다. (0-4b1에서 해결: IDEAL·RADAR(단일)도 엔진이 시스템 항적을 낸다, 14.2)
* **검증**: CONFLICT 훈련(AI) 334틱 동안 매 틱 `ConsolePicture`의 시간·스트립·MOA 현황판·항적(번호·위치·고도·호출부호·속도 추정 여부)이 코어와 같다. ENC01–FALCON01 STCA 경보가 보이고, 새 항적은 속도 '모름'에서 시작한다. 늦게 붙은 콘솔이 세션·사이트를 받고, 안 읽은 메시지가 쌓인 채 재시작해도 옛 항적·스트립·경보가 돌아오지 않으며, 끝난 비행의 스트립이 빠진다. DDS 버스(`ATC_BUS=dds`)에서도 같은 시험 통과. 기존 스트립 버스 시험은 종료(dispose)를 반영해 관리 중인 비행만 비교하도록 고쳤다. 테스트 599개 통과, 2개 건너뜀. 골든 10/10 기록 단위 동일(12.14 대비).

### 14.2 0-4b1: 레이더 스코프를 버스 자료로 (구현과 검증, 2026-12-15, 클라우드 VM)

* **열쇠**: 스코프의 항적은 시스템 항적 번호, 비행은 호출부호다. 선택(`ConsoleApp.selected`)·팝업(`popup`)은 호출부호, 데이터 블록 수동 위치·이력 점·Shift+클릭 정보는 항적 번호를 열쇠로 쓴다. 상관되지 않은 항적은 선택되지 않는다(명령할 비행이 없다).
* **항적·데이터 블록** (`ui/tracks.py`): `ConsolePicture`의 항적과 그 비행의 스트립만 읽는다(시험으로 확인: `engine`·`world`·`operations`·`state`를 읽지 않고 시뮬레이터·코어 모듈을 가져오지 않음). 기호는 스트립의 식별 부호(스트립이 없으면 U), 블록 색은 스트립의 소유자·이양 제안, 허가 고도는 스트립의 허가값(코어 비행 자료), 세 번째 줄은 출격 종류·배정 MOA·대기(`NAV_HOLD`)·목적지·기종·커밋 대상. 속도를 아직 추정하지 못한 항적(`velocity_known` 거짓)은 속도 벡터를 그리지 않고 속도 자리에 `--`를 보인다.
* **이력 점**: 시스템 항적이 새 플롯을 받은 틱(플롯 나이 0.5 s 미만)마다 항적 위치에 점을 찍는다. Shift+클릭 정보의 사이트는 항적의 마지막 플롯 SAC/SIC → `SensorStatus` 코드이고, 사이트에서의 거리·방위는 사이트 위치와 점 위치로 계산한다. 사이트를 모르는 그림(IDEAL·단일 RADAR)에서는 사이트·거리·Mode C 줄을 보이지 않는다(그 고도는 Mode C 응답이 아님). 예전에는 시뮬레이터의 원시 플롯 위치였고, 이제는 추적기가 낸 항적 위치다(실제 콘솔의 이력 표시와 같음). 원시 플롯(`PLOTS`)은 항적과 묶여 있지 않아 쓰지 않는다.
* **경보**: 고리·선·경보 목록은 코어 STCA 경보(`StcaAlert`, 호출부호 쌍)에서 온다. 분리 상실(LOS, T17)은 실제값이라 교관 겹쳐 보기에서만 보인다.
* **교관 겹쳐 보기**: 화면 층 `INSTR`(INSTRUCTOR 단추, 기본 꺼짐). 켜면 실제 분리 상실 쌍(빨간 고리·선, 경보 목록의 `LOS ... (truth)`), 선택한 항공기의 실제 경로·대기 지점, 점수(`--scoring`일 때)를 보인다. 시뮬레이터 쪽 자료라서 0-4d에서는 교관 화면(시뮬레이터 프로세스) 몫이다.
* **팝업·이양 대기·MOA 현황판**: 팝업은 항적(고도·방향·속도·Mode S·SSR)과 스트립(기종·종류·소유자·MOA·출발/도착·연료)으로, 이양 대기는 교육생 포지션에 제안된 스트립(`offered_to`·`offered_at_s`)으로, MOA 현황판은 `MoaState`로 그린다. MOA 이름·종류와 ADIZ 구역은 정적 자료(지금은 `Operations.airspace`, 0-4d에서 자료 파일).
* **빠진 발행 채움**:
  * IDEAL·단일 RADAR 관측은 코어 추적기가 없어 시스템 항적을 내지 않았다. 엔진이 관측된 비행마다 항적 하나(처음 나타난 순서로 번호, 코어가 아는 호출부호, `TRACK_IDEAL`/`TRACK_RADAR`)를 낸다. `WAO1-SCRIPT`와 예전 IDEAL 로그 재생도 버스 콘솔에 그려진다(14.1에서 0-4d 전에 정하기로 한 것 중 화면 쪽).
  * 상관되지 않은 항적 중 Mode S 주소로 ADS-B 비행으로 식별된 것은 그 비행의 호출부호를 `SystemTrackBatch.callsign`에 싣는다(`RadarTracker.batch(names)`). 추적기 항적은 여전히 상관되지 않은 상태다. 그러지 않으면 실 ADS-B 민항기가 스트립과 이어지지 않아 U·번호로만 보였다.
* **아직 코어를 직접 읽는 곳(0-4b2·0-4c)**: 오른쪽 패널(선택 항적, 허가 작성기, 명령 창, MOA 재배정 메뉴)과 스트립 베이는 `flight_aircraft(callsign)`(코어의 `Operations.flight_id_of` → 시뮬레이터 항공기) 다리를 거쳐 예전대로 그린다. 명령도 이 다리로 비행 ID를 얻어 보낸다(0-4c에서 `ControlInput`의 호출부호로). 팝업의 수동/자동 식별 표시는 `Operations.manual_identities`를 읽는다(버스에 없음). Shift+클릭 정보의 시각도 `Operations.clock_offset_s`를 읽는다: `SessionInfo.start_clock_s`는 시계 없는 세션과 자정을 구분하지 못한다(시각 표시 `sim_clock`과 함께 0-4c).
* **버스에 아직 없는 것**: 경로 그럴듯함(예전 블록·팝업의 `?`, 실 ADS-B 경로 조회 결과; 지금은 표시 안 함), ADS-B 등록 기호, 수동/자동 식별, 비행 경로 구간.
* **검증**: UI 시험 31개(새 4개: 스코프 모듈이 버스 자료만 읽음, 새 항적의 속도 `--`와 벡터 없음, 블록·기호가 스트립에서 오고 STCA 고리가 코어 경보에서 오며 클릭이 호출부호를 선택, 실제값은 교관 겹쳐 보기에서만)와 콘솔 시험(IDEAL 관측의 시스템 항적, 번호 유지), ADS-B 항적 호출부호 시험 통과. 기존 UI 시험은 열쇠를 항적 번호·호출부호로 바꿨다.

### 14.3 0-4b2: 오른쪽 패널을 버스 자료로 (구현과 검증, 2026-12-15, 클라우드 VM)

* **비행 보기** (`console/flight.py`, `ConsoleFlight`): 호출부호 하나의 시스템 항적과 스트립. 위치·고도·방향·속도·수직율은 항적, 소유자·이양·출격 종류·단계·배정 MOA·CDCM·커밋·연료는 스트립, 허가값(방향·선회 방향·고도·속도·Mach·순항 복귀)은 스트립의 `cleared`(코어 비행 자료), 성능은 스트립 기종의 성능표(정적 자료)에서 온다. `bus`와 `knowledge`(위치·성능표)만 가져온다(시험으로 확인). 항적이 없으면 `state`가 없다(레이더 접촉 없음). 명령은 호출부호로 보낸다(0-4c, 14.5; 예전에는 코어의 비행 ID `id`를 실었다).
* **선택 항적 패널·명령 창·허가 작성기**: `ConsoleApp._selected()`가 시뮬레이터 항공기 대신 `ConsoleFlight`를 준다. 예전에 읽던 시뮬레이터 값이 바뀐 곳:
  * 허가값(SEL·CLR·CFL, 작성기의 시작값)은 항공기 자신의 목표값이 아니라 코어 비행 자료다. 경로 비행(LNAV) 중 항공기가 스스로 잡는 방향은 허가값이 아니라서 `---`로 보인다.
  * 레이더 줄은 항적의 마지막 플롯(출처·사이트·나이·오차)에서 온다. 예전의 신뢰도(conf)는 버스에 없어 뺐다. IDEAL 그림에서는 보이지 않는다(예전과 같음).
  * ADS-B 줄(hex·등록부호·스쿼크)은 항적의 Mode S 주소·Mode 3/A 코드 줄로 바꿨다. 등록부호는 버스에 없다.
  * RESUME 단추는 시뮬레이터 항공기에 항법이 있을 때가 아니라 스트립의 항법 모드가 경로(LNAV)가 아닐 때(방향 지시·대기 중) 켜진다. 경로가 없는 비행이면 코어가 명령을 거절한다(명령 검증 T8).
  * 명령 창은 항적이 없는 비행에는 명령을 받지 않는다(예전에는 실제 상태로 대신했다). 작성 중이던 허가도 항적을 잃으면 보내지 않고 지운다. 커밋 대상은 스트립이 발행된 비행이어야 한다.
  * 속도를 아직 추정하지 못한 항적(`velocity_known` 거짓)은 방향·속도를 `---`, 도착 예정 시각을 `-:--:--`(명령 창은 `--`)로 보인다.
* **MOA 재배정 메뉴**: MOA 상태는 코어 현황판 메시지(`MoaState`: 활성·점유·해제 예정·예약), 거리·도착 시각은 항적에서. 속도를 모르면 도착 때 비었는지 판단하지 않고 `FREE NOW, SPEED ?`/`BUSY NOW, SPEED ?`로만 보인다(예전에는 0 kt를 1 kt로 계산해 모든 MOA가 도착 때 비어 보였다, 13장). 해제 예정이 없는 점유는 `BUSY`(예전에는 무한대 시간을 그리다 멈출 수 있었다).
* **스코프의 MOA 색·점유 표시**도 `MoaState`에서(0-4b1에서 빠졌던 곳).
* **명령 쪽 정리**: 직행(DCT MOA/DEST)·대기·이양 제안·재배정은 배정 MOA·목적 기지·다음 포지션을 출격 객체가 아니라 스트립에서 읽는다(MOA·기지 위치는 정적 공역 자료). 커밋 대상은 스트립이 있는 호출부호. 결정 기록은 0-4c에서 `ControlInput.decision`으로 옮겼다(14.5).
* **지운 것**: 쓰이지 않던 예전 허가 작성 패널(`_draw_clearance`)과 그 휠 처리. `ConsoleApp.seen()`도 지웠다(관측을 직접 읽던 다리). `flight_aircraft`는 교관 겹쳐 보기(실제 경로)에만 남았다.
* **남은 틈**: 허가 작성기(마우스 휠·클릭 방향)는 속도를 아직 추정하지 못한 항적에서도 항적의 방향을 시작값으로 쓴다(예전부터 같음).
* **아직 코어·시뮬레이터를 직접 읽는 곳**: 스트립 베이(`build_flight_plan`: 출격 객체·시뮬레이터 항공기·코어 현황판). 예정 출격(이륙 전)은 스트립이 아직 없어 하루 계획(`PlannedFlight`, T12)을 버스로 내야 옮길 수 있다: 0-4b3(14.4에서 옮김). 계획 편집기는 0-4d. AI 판단 이유(`agent.rationale`)는 같은 프로세스의 AI를 읽는다(AI 관제사가 별도 프로세스가 되면 결정 기록으로). **0-6c5z부터** 코어가 `AiNotes`로 따로 보낸다(사용자 결정 "코어가 따로 보냄").
* **검증**: 새 시험 6개(명령 창·비행 보기 모듈이 시뮬레이터·코어를 읽지 않음; 시뮬레이터 항공기 고도를 바꿔도 패널·명령 창은 시스템 항적 고도를 보임; 속도를 모르면 재배정 메뉴가 도착 판단을 하지 않음; 레이더 줄의 출처, IDEAL은 없음; 항적을 잃으면 작성 중 허가를 보내지 않음; 발행되지 않은 커밋 대상은 보내지 않음). 기존 UI 시험은 비행 보기로 바꿨다.

### 14.4 0-4b3: 스트립 베이를 버스 자료로 (구현과 검증, 2026-12-15, 클라우드 VM)

* **하루 계획 발행** (`sim/day_plan.py`): 훈련에서는 시뮬레이터가 비행계획 편성 노릇을 한다. 세션 시작(재시작 포함) 때 `SessionInfo` 다음에 세션의 출격을 호출부호마다 `PlannedFlight`(군, 종류·기종·편대·기지·이륙 시각·계획 MOA·임무 시간·통과 목적지·이양 순서)로 `topics.DAY_PLAN`에 내고, 세션이 끝나면(재시작) 철회한다. 콘솔은 레이더 사이트처럼 계획을 `SessionInfo`로 지우지 않고 철회로만 지운다(DDS에서는 계획이 `SessionInfo`보다 먼저 올 수 있어서). 그래서 재시작은 안 읽힌 메시지를 버린(`bus.clear()`) 뒤에 철회한다. 계획이지 상태가 아니다(배정 MOA·단계는 스트립). 같은 프로세스 버스도 `DAY_PLAN`을 `topics.LATCHED`(호출부호 열쇠)로 들고 있어 나중에 만든 콘솔도 받는다(DDS는 원래 TRANSIENT_LOCAL). 코어의 계획 접수함(`FlightPlanInbox`)은 군 계획을 받지 않는다(예전과 같음): 코어는 아직 시나리오에서 출격을 직접 받는다(T12의 남은 몫).
* **`PlannedFlight.background`** (IDL appendable, 끝에 추가, 생성 코드는 손으로 고치고 왕복 검사): 훈련 전용 배경 출격(다른 부대·세션 전에 잡힌 MOA 사용, MOA 관제석이 바로 맡음, `Sortie.initial_moa_occupant`). 교육생 WAO가 관제하지 않아 스트립에 없고, MOA 시간표에서 자기 부대 색이 아니다.
* **콘솔의 하루 계획 보기** (`console/day_plan.py`, `build_day_plan`): 교육생 포지션의 출격(기지가 그 WAO, 통과는 이양 순서에 그 WAO, 배경 출격 아님)마다 계획 + 스트립. 단계는 스트립의 상태·소유자·이양 제안·항법 모드에서, 스트립이 없으면 예정(SCHED), 스트립이 이번 세션에 끝났으면(`ConsolePicture.ended`) 끝(DONE). 도착 예정은 이륙 전이면 계획(기지 → MOA 입구, 이륙 + 5분 + 500 kt), 이륙 뒤면 시스템 항적(속도를 아직 모르면 보이지 않음, 항적이 없을 때와 같음. 다만 MOA 대기 순서에는 최저 속도로 남아 뒤 출격의 대기 시간은 그대로다). MOA 점유·해제 예정은 `MoaState`, 점유 연장 시작은 코어 이벤트 `MOA_DELAY_REPORTED`의 예전 해제 시각(`ConsolePicture.moa_delays`). `bus`와 정적 자료(위치·거리 계산)만 가져온다(시험으로 확인). 스트립 베이(`ui/strip_bay.py`)는 이것만 그린다(시뮬레이터·코어를 읽지 않음, 시험으로 확인). 시간 눈금은 `SessionInfo.start_clock_s`.
* **예전과 달라진 것**: 속도를 아직 추정하지 못한 항적의 도착 예정·진입·종료·대기가 비어 보이고 시간표 막대가 없다(예전에는 150 kt로 계산해 보임). 스트립 정렬도 그만큼 바뀐다(도착 예정이 없으면 이륙 시각으로). 점유 연장 표시(시간표의 주황 구간, 스트립의 EXT)는 계획된 임무 초과뿐 아니라 각본 지연 보고에도 나온다(둘 다 MOA 관제석의 지연 보고).
* **남은 틈(0-4d)** (끝난 출격은 0-4d3 `FlightEnded`로 해결, 14.8): 늦게 붙은 콘솔(별도 프로세스)은 이미 끝난 출격을 모른다(끝난 스트립은 dispose되어 늦은 읽기에 오지 않음): 끝난 출격이 예정으로 보이고 시간표·대기에 들어간다. 지난 연장 보고(이벤트)도 받지 못한다. 지금 콘솔은 세션 시작 전에 붙어 해당 없음. 0-4d에서 코어가 끝난 비행을 늦은 읽기에도 알리게 한다(예: 끝난 스트립을 `FS_COMPLETE`로 세션 끝까지 유지). 시험 구역(MOA 현황판에 없는 곳)에서 임무 중인 출격의 종료 시각은 스트립에 없어 비어 보일 수 있다(예전에는 출격 객체의 해제 시각).
* **`operations/flight_plan.py`**(`build_flight_plan`)는 코어·시뮬레이터에서 읽는 같은 보기로 남겼다(오프라인 분석). 에이전트는 쓰지 않는다. 시험이 콘솔 보기를 이것과 맞춘다.
* **검증**: SURGE 두 세션(WAO1 seed 4, WAO2 seed 7, AI) 1800틱 동안 10틱마다 콘솔 보기와 예전 보기가 같다: 스트립(호출부호·단계·배정 MOA·종류·소유자·기지·이륙 시각·목적지·이륙 여부), 도착 예정·진입·종료·대기(속도를 모르는 항적 자신만 빼고, 그 뒤 출격 포함), 연장 표시, 시간표(속도를 모르는 항적이 없을 때). 검토에서 WAO1·2·3·5·6 SURGE, 두 훈련, WAO1-SCRIPT도 비교했다(차이는 속도를 모르는 항적과 각본 지연의 연장 표시뿐). 재시작 시험은 다른 하루 계획으로 바꿔 지난 계획이 남지 않음을 본다. 새 시험 7개(위 비교, 세션 시작 때 모든 출격이 계획에서 예정으로, 속도를 모르면 도착 예정 없음, 배경 출격은 현황판에만, 재시작 뒤 새 세션 계획만·늦게 붙은 콘솔도 받음, 군 계획은 민항으로 접수되지 않음; 스트립 베이·하루 계획 보기 모듈이 시뮬레이터·코어를 읽지 않음).

### 14.5 0-4c: 입력을 `ControlInput`으로 (구현과 검증, 2026-12-15, 클라우드 VM)

* **콘솔이 보내는 것** (`console/control.py`, `ConsoleControl`): 한 번의 송신·조작마다 `ControlInput` 하나를 버스에 낸다. 명령은 `v1.Command`(호출부호), 결정은 `ControlInput.decision`(목표·근거·고른 명령 요약·상황), `origin` HUMAN, `agent` "HUMAN", `decision_ref`는 그 결정 id. 결정은 공중상황에서만 만든다: 같은 호출부호의 STCA 경보(코어 경보 메시지), 배정 MOA(군 스트립), 식별 I/A는 군 비행이면 CDCM. 결정 id는 예전 형식(`WAO1-HUMAN-<틱>-<n>`, 다음 틱). 관측 id는 비워 보내고 코어가 받을 때 채운다(예전처럼 직전 관측). `bus`만 가져온다(시험으로 확인).
* **화면 쪽**: 허가 작성기·명령 창·단추·팝업이 시뮬레이터 비행 ID 대신 호출부호로 명령을 만든다(`ConsoleApp.send`). `ConsoleFlight.id`와 `ConsoleApp.human_decision`·`submit`을 지웠다. 화면은 더 이상 `engine.submit_command`·`submit_decision`을 부르지 않는다. 재생 중에는 예전처럼 보내지 않는다.
* **코어가 받는 것** (`runtime/control_boundary.py` `intake`, `CoreEngine.receive_inputs`): 틱 처음(관제 에이전트보다 먼저)에 밖에서 온 `ControlInput`을 모두 받아 결정은 이번 틱 결정 기록에(에이전트보다 앞), 명령은 대기열 명령보다 먼저 처리한다. 하나의 입력에는 `ControlResult` 하나(명령마다 결과, 결정 이벤트 id). 결정이 있는 입력의 명령은 모두 그 결정에서 나온 것으로 기록한다(`decision_ref`가 없어도). 읽을 수 없는 입력과 한 틱 안에 같은 입력 id로 다시 온 입력(같은 포지션의 콘솔 둘)은 모든 명령을 거절로 답한다. 틱 안에서 코어 자신의 입력(에이전트·재생·시험 명령, 예전처럼 명령마다 하나)을 되돌려 받을 때 밖의 입력이 끼어 오면 다음 틱으로 미룬다(별도 프로세스 대비). 늦게 돌아온 자기 입력과 DDS의 dispose 알림은 밖의 입력으로 받지 않는다. 콘솔에서 계약을 넘는 값(문자열 길이)은 보내지 않고 화면에 알린다.
* **계약 변경**: `Decision.selected`의 명령 요약 길이를 64자에서 128자로(대기 명령 요약이 64자를 넘음; 생성 코드는 손으로 고치고 왕복 검사).
* **예전과 달라진 것**: MOA 재배정(재배정·직행·고도)은 결정 셋이 아니라 결정 하나에 명령 셋이다(한 번의 입력 = 결정 0~1개 + 그 명령). 결정의 명령 요약에서 커밋 대상이 비행 ID가 아니라 호출부호다. 요약의 숫자는 메시지 값(실수, 예: `altitude=24000.0`)이고 대기 명령의 진입 방향은 0.1도로 반올림한다. 분리(SEPARATION) 목표 추정은 코어 예측 목록 대신 STCA 경보 메시지(8초 유지)에서 본다. 명령마다 따로 검증·적용하는 것은 예전과 같다(입력 단위 원자 처리는 아님).
* **남은 틈(0-4d)**: 화면은 아직 같은 프로세스의 엔진을 직접 돌리고 읽는다: 틱 진행·시간(`engine.tick`·`time`), 이벤트 줄(틱 결과 이벤트), 점수(교관), 녹화기, 진행 제어·교관 조작(활주로·바람), 팝업의 수동/자동 식별(`Operations.manual_identities`), 교관 겹쳐 보기(`flight_aircraft`). 재생은 기록된 명령을 예전처럼 엔진 대기열에 넣는다. 콘솔은 `ControlResult`를 아직 읽지 않는다(거절은 코어 이벤트 줄로 보임).
* **검증**: 새 시험 24개(`console/test/test_control.py`: 이양 수락이 결정과 함께 가고 결정 원인·관측 id·`ControlResult`가 맞음, 재배정은 결정 하나와 명령 셋·결과 하나, 모르는 호출부호는 거절 결과, 결정이 공중상황에서 만들어짐(CDCM 포함), 틱 안에 끼어 온 밖의 입력은 다음 틱으로, 콘솔이 만드는 명령 12종의 요약이 코어가 해석한 예전 명령의 요약과 같음(수직 속도는 콘솔에 없음), 커밋 요약은 호출부호, 같은 입력 id의 두 번째 입력은 거절, AI와 같은 틱이면 교육생 결정·명령이 먼저, 대기 명령 요약이 잘리지 않음, 늦게 온 자기 입력은 밖의 입력이 아님). 기존 UI 시험(콘솔 명령이 사람 결정으로 기록됨, 허가 하나는 결정 하나)도 새 길로 통과.

### 14.6 0-4d1: 정적 자료와 세션 값을 버스·자료 파일에서 (구현과 검증, 2026-12-15, 클라우드 VM)

* **정적 자료** (`console/statics.py`, `ConsoleStatics`): 콘솔이 공역(기지·MOA·시험 구역·WAO 포지션·차트·ADIZ)을 시뮬레이터와 같은 자료 파일에서 `build_airspace`로 만든다. 어떤 MOA·시험 구역인지는 `SessionInfo`가 알린다(새 필드 `moas`·`test_areas`). 시나리오마다 다시 만든 공역이 시뮬레이터 공역과 같음을 확인했다(경유점 UUID만 다름). 레이더 사이트는 세션의 `SensorStatus`(없으면 예전처럼 기본 목록), 기지의 사용 활주로는 차트의 활주로 방향을 `AerodromeState`의 이름으로 찾는다. 이 모듈은 자료 읽기 모듈(`operations.data.korea_mcrc`·`operations.adiz`·`operations.runway`·`operations.radar_sites`)만 가져오고 코어·시뮬레이터 상태는 읽지 않는다(시험으로 확인).
* **세션 값**: 교육생 포지션은 `SessionInfo.trainee_position`, 시각은 새 필드 `has_clock`과 `start_clock_s`(0은 자정과 '시각 없음'이 겹쳐 0-4c까지 `Operations`에 물었음), 화면 시간은 `TimeSync`(틱 끝의 시간이 엔진 시간과 같음).
* **활주로·바람**: 새 메시지 `AerodromeState`(토픽 `atc_v1_aerodromes`, 기지마다 한 인스턴스, TRANSIENT_LOCAL·in-process 유지). 코어(`FlightDataPublisher`)가 세션 시작 바로 뒤와 틱마다 바뀐 것만 낸다. 스트립을 읽는 쪽이 없어도 내고, 그때 스트립·현황판을 거둘 때도 남긴다(틱마다 거뒀다 다시 내지 않게). 콘솔은 세션이 바뀌어도 지우지 않는다(세션마다 모든 기지를 다시 냄). 스코프의 활주로·바람과 교관 기지 창의 표시가 이것으로 그린다(조작 단추는 아직 `Operations`, 0-4d2).
* **수동 식별**: `FlightStrip.identity_manual`(새 필드). 팝업의 MANUAL/AUTO ID와 AUTO 단추가 이것을 본다. 팝업의 ADIZ 이름은 정적 자료의 ADIZ로.
* **이벤트 줄**: 틱 결과가 아니라 코어의 `Event` 메시지에서(`ConsolePicture.take_events`). 군 비행의 식별 I/A 이벤트를 CDCM 줄로 대신 보이는 판단은 스트립(없으면 하루 계획)의 분류로. 같은 시나리오 넷을 1500틱 돌린 이벤트 줄이 예전과 글자까지 같음을 확인했다.
* **계약 변경**: `SessionInfo`에 `has_clock`·`moas`·`test_areas`, `FlightStrip`에 `identity_manual`, 새 `AerodromeState`(모두 끝에 추가; 생성 코드는 손으로 고치고 왕복 검사).
* **검토에서 고친 것**: 교관의 활주로·바람 변경은 틱을 기다리지 않고 바로 버스에 낸다(정지 중에도 창과 스코프가 바뀜). 재설정 때 활주로의 dispose는 하루 계획처럼 버스를 비운 뒤에 낸다(콘솔이 세션을 넘어 지니므로). 레이더 사이트 캐시는 메시지 값으로 비교, 아직 가져가지 않은 이벤트 목록은 길이 제한, 활주로 방향 찾기는 세션마다 캐시. 남겨 둔 것: 스트립도 하루 계획도 없는 군 비행(DDS에서 스트립보다 이벤트가 먼저 온 경우)의 식별 I/A 이벤트는 CDCM 줄과 함께 한 줄 더 보일 수 있다.
* **남은 틈(0-4d2·0-4d3)**: 화면은 아직 같은 프로세스에서 엔진을 만들고 돌린다: 시나리오 적재·설정 화면·계획 편집기, 틱 진행과 정지·배속, 세션 끝(`engine.is_finished`), AI 켜고 끄기, 실시간 교통 전환, 녹화기(허가 메모 포함), 재생, 교관 겹쳐 보기(실제 분리 상실·경로·점수)와 활주로·바람 조작. 세션 적재 줄의 출격 수는 `Operations`에서 센다. AI 판단 이유는 같은 프로세스의 AI를 읽는다. 늦게 붙은 콘솔이 끝난 출격을 모르는 틈(14.4)은 그대로다.
* **검증**: 전체 시험 650개 통과(2개는 pyarrow 없어 건너뜀). 골든 10건이 0-4c 결과와 같음(콘솔만 바뀜). DDS로 콘솔·버스·명령 시험 76개 통과, 왕복 검사(`SessionInfo`·`AerodromeState` 견본 추가) 통과. 새 시험 9개(`console/test/test_statics.py`: 다시 만든 공역이 시뮬레이터 공역과 같음(시험 구역 포함), 시각 없는 세션, 활주로·바람이 첫 틱 전에 오고 교관 변경을 따름, 정지 중 교관 변경이 바로 보임, 스트립을 읽는 쪽이 없어도 활주로를 거뒀다 다시 내지 않음, 재설정 뒤에도 활주로(늦게 붙은 콘솔 포함), 레이더 사이트가 세션 센서와 같음, 이벤트 줄이 틱 결과 이벤트와 같음, 수동 식별이 스트립에). 화면 스모크: 시나리오 셋을 그리며 900틱, 시나리오 넷의 1500틱 이벤트 줄이 예전과 같음.

### 14.7 0-4d2: 시뮬레이터 제어 통로와 교관 화면 (구현과 검증, 2026-12-15, 클라우드 VM)

* **시뮬레이터 쪽 한 객체** (`sim/host.py`, `SimulatorHost`): 엔진, 시나리오(민항 실시간·녹화 재생 포함), AI WAO, 세션 녹화기, 세션 재생, 진행 속도(정지·배속)를 갖는다. 콘솔(`ui/app.py`)은 이것을 직접 만지지 않고 버스로만 다룬다. 0-4d2에서는 아직 콘솔과 같은 프로세스에서 돌고, 콘솔이 화면마다 펌프한다(`_drive`; 헤드리스·시험은 `step`·`settle`). 콘솔이 호스트를 만지는 곳은 `__init__`·`step`·`settle`·`_drive`·`close`·`main`뿐이다(AST 시험). 0-4d3에서 이 자리가 별도 프로세스가 된다.
* **새 메시지**: `SimControl`(토픽 `atc_v1_sim_control`, 콘솔 → 시뮬레이터: 정지·재개·한 틱·배속·재시작·시나리오 적재·활주로·바람·AI·민항 전환·녹화 메모), `SimStatus`(`atc_v1_sim_status`, 시뮬레이터 → 콘솔: 상태·배속·배속 잠금·시나리오·재생 여부·민항 방식·AI·녹화·점수 사용·ADS-B 상태·마지막 요청 번호와 결과·세션 설정 JSON, 바뀔 때만, KEEP_LAST 8), `InstructorPicture`(`atc_v1_instructor`, 교관 화면: 실제 분리 상실 쌍, 항공기 자체 경로·체공 지점, 점수, AI 판단 이유; 읽는 쪽이 있을 때만 틱마다 한 번). 콘솔 쪽은 `console/sim_link.py`(`SimLink`): 자기 요청의 거절 이유를 모아 화면에 "SIM: ..."으로 보인다.
* **세션 설정** (`scenario/session_setup.py`, `SessionSetup`): 시나리오·설정 화면 값(확정한 하루 계획 포함)·민항 방식·AI를 JSON으로. 콘솔은 이것으로 적재를 요청하고, 시뮬레이터는 돌고 있는 세션의 설정을 `SimStatus.setup_json`으로 알린다(설정 화면이 이 값으로 열림). 계획 편집기는 자기 복사본을 고치고 적재 때만 보낸다.
* **한 버스에서 엔진 바꾸기**: 적재·재시작·민항 전환마다 새 엔진을 같은 버스에 만든다. 그래서 엔진이 끝날 때 자기 것을 거둔다(`SimulationEngine.close`): 세션의 스트립·MOA·하루 계획·활주로, 레이더 사이트, `SessionInfo`(늦게 붙은 콘솔이 끝난 세션을 지금 세션으로 알지 않게), 그리고 코어·관측·운용의 읽기 통로(`Reader.close`, in-process와 DDS 모두), 코어 자기 참가자(0-6c5x). 시나리오가 시작하다 실패해도 그때까지 연 읽기 통로를 닫는다. 버스 비우기(`bus.clear`)는 제어 통로(`SIM_CHANNEL`)를 건드리지 않는다(같은 묶음의 거절 결과·적재 직후 요청이 사라지지 않게). 콘솔은 `SessionInfo`가 올 때마다 새 세션으로 본다(같은 세션 번호로 다시 적재해도).
* **진행 제어**: 정지 중에만 한 틱(N), 배속은 1·2·4·8·16·32(실시간 민항은 1로 잠금), 한 번에 64틱까지. 콘솔은 답이 오기 전 두 번째 키 입력을 자기 요청 값으로 계산한다(정지·배속·AI). 적재 요청은 시나리오 이름·난이도·녹화 없는 REPLAY를 먼저 거르고, 그래도 시작하지 못하면 이전 설정을 처음부터 다시 시작하고 거절을 알린다. 같은 설정(재시작)마저 실패하면 아무것도 진행하지 않고 끝남으로 알린다.
* **교관 조작**: 활주로·바람은 정지 중에도 바로 바뀌어 보인다(`AerodromeState`). AI를 켜고 끄면 녹화에 메모가 남고 교관 화면의 AI 이유가 바로 바뀐다. 허가의 무선 문구 메모는 `SC_NOTE`(허용한 종류만). 교관 겹쳐 보기(실제 LOS·선택 항공기의 자체 경로·점수)와 AI 이유는 `InstructorPicture`에서만 그린다.
* **검토에서 고친 것**: 재시작·민항 전환이 실패하면 닫힌 엔진을 계속 돌려 화면이 죽던 문제(이제 멈춤), 시작하다 실패한 엔진의 읽기 통로 누수, 정지 중 교관 화면을 껐다 켜면 비던 문제(in-process도 마지막 한 장을 유지), 끝난 세션의 `SessionInfo`가 남던 문제, 적재가 버스를 비우며 제어 통로의 요청·결과를 지우던 문제, 오래된 상태로 계산하던 연속 키 입력, 계획 편집기가 시뮬레이터 설정을 직접 고치던 별칭, 0초 헤드리스 화면에 교관 겹쳐 보기가 없던 문제, 콘솔을 다시 켜면 요청 번호가 겹칠 수 있던 문제.
* **남은 틈(0-4d3)** (프로세스 분리, 이력 점, 설정 분리, 설정 화면 순서는 0-4d3에서 해결, 14.8): 시뮬레이터는 아직 콘솔 프로세스 안에 있다. 고속에서 이력 점을 틱마다 모으는 것은 같은 프로세스 콜백에 기대고 있어, 프로세스를 나누면 묶음 단위가 된다. `SimStatus`가 하루 계획 전체를 담은 설정 JSON을 상태가 바뀔 때마다(ADS-B 나이 글자는 초마다) 다시 보내므로 DDS에서는 설정을 따로 떼는 것이 좋다. 바람 단추를 한 화면 안에 여러 번 누르면 마지막 상태 기준이라 한 번 분만 바뀐다. DDS에서 콘솔이 막 떴을 때 상태·세션이 오기 전에 설정 화면이 열릴 수 있다(예전부터 있던 순서 문제). 시작 실패 뒤 대체는 이전 세션을 처음부터 시작한다(진행 중이던 세션은 잃음). AI 이유는 AI가 켜져 있을 때만 보인다(예전에는 꺼도 마지막 이유가 보였음).
* **검증**: 전체 시험 669개 통과(2개는 pyarrow 없어 건너뜀). 골든 10건이 0-4d1 결과와 같음. DDS로 콘솔·버스·명령·제어 통로 시험 95개 통과, 왕복 검사(`SimControl`·`SimStatus`·`InstructorPicture` 견본 추가) 통과. 새 시험 19개(`sim/test/test_host.py` 15개: 정지·한 틱·배속과 거절, 재시작 뒤 읽기 통로 수가 같음, 엔진이 닫히면 읽기 통로가 없음, 적재·설정 보고·거절, 정지 중 활주로·바람, AI·녹화 메모·민항 거절, 교관 화면은 읽는 쪽이 있을 때만, 호스트가 엔진만 돌린 결과와 같음, 설정 JSON 왕복, 시작 실패 처리, 민항 전환, 늦게 붙은 콘솔, 정지 중 교관 화면 다시 켜기, 연속 키 입력, 제어 통로가 세션 끝을 넘김; `ui/test/test_sim_channel.py` 4개: 콘솔이 호스트를 만지는 곳, 키로 정지·배속·한 틱, 정지 중 교관 활주로, AI와 교관 겹쳐 보기). 화면 스모크: WAO1 30초, 교관 겹쳐 보기를 켠 DRILL-CONFLICT 120초 캡처.

### 14.8 0-4d3: 콘솔과 시뮬레이터를 별도 프로세스로 (구현과 검증, 2026-12-15, 클라우드 VM)

* **띄우는 법**: 시뮬레이터는 화면 없이 혼자 돈다(`python -m sim --scenario WAO1 ...`, 세션 인자는 콘솔과 같음, `sim/cli.py`). 콘솔은 `python -m ui.app --remote`로 붙는다. 둘 다 DDS(`ATC_BUS=dds`)를 쓰고, 파티션은 `ATC_BUS_PARTITION`(없으면 `atc-local`). 콘솔이 시뮬레이터를 직접 띄우려면 `python -m ui.app --spawn-sim ...`: 자식 프로세스를 `atc-<pid>` 파티션에 띄우고 콘솔이 끝날 때 거둔다(헤드리스 캡처면 `--paused`로 띄워 틱 단위로 진행). 예전처럼 한 프로세스에서 돌리는 것(`python -m ui.app`)도 그대로 된다. `--remote` 콘솔이 닫혀도 시뮬레이터는 계속 돈다(Ctrl-C로 멈춤). 시작 줄에 콘솔이 붙는 명령을 보인다.
* **세션 설정을 따로** (`SimSetup`, 토픽 `atc_v1_sim_setup`, TRANSIENT_LOCAL KEEP_LAST 1, 열쇠 `host`): 하루 계획 전체가 든 설정 JSON을 `SimStatus`에서 떼어, 설정이 바뀔 때만 보낸다. 상태는 이제 작다(ADS-B 나이 글자가 초마다 바뀌어도 계획을 다시 보내지 않음). 콘솔의 설정 화면·계획 편집기는 첫 `SimSetup`을 받은 뒤에 열린다(14.7의 순서 문제 해결).
* **끝난 출격** (`FlightEnded`, 토픽 `atc_v1_flight_ended`, TRANSIENT_LOCAL KEEP_LAST 1, 열쇠 호출부호): 코어 비행자료가 끝난 비행을 세션 끝까지 알린다. 늦게 붙은 콘솔도 끝난 출격을 예정으로 보지 않는다(14.4의 틈 해결). 세션이 끝나면 거둔다.
* **요청 다시 보내기와 중복 거르기**: `SimLink`는 답이 없는 요청을 1초마다 다시 보내고, 10번 뒤 "no answer from the simulator"로 거절을 보인다. 시뮬레이터는 최근 처리한 요청 번호 256개를 기억해, 다시 온 요청은 실행하지 않고 결과만 다시 알린다. 프로세스가 나뉘어도 정지·한 틱·적재가 두 번 일어나지 않는다.
* **이력 점을 묶음에서**: 콘솔 공중상황이 항적 묶음을 모두 모아(`take_batches`) 묶음마다 이력 점을 만든다. 원격 콘솔이 여러 틱을 한 번에 읽어도 같은 자취가 그려진다(같은 프로세스 콜백에 기대던 14.7의 틈 해결). 공중상황의 시각은 항적 묶음의 시각으로도 앞으로 간다(`TimeSync`는 VOLATILE이라 늦게 붙은 콘솔이 못 받음).
* **설정 화면이 시뮬레이터를 잡음**: 설정 화면·계획 편집기가 열리면 정지 요청을 보내고, 닫힐 때 돌고 있었으면 재개한다(예전에는 콘솔이 펌프를 안 해서 멈췄음).
* **정지 중에도 늦은 콘솔에 그림**: 시뮬레이터 프로세스는 항적·스트립·MOA 현황판·이벤트를 읽는 쪽이 없어도 발행한다(`DdsBus.retain`). 그래서 정지 중에 붙은 콘솔도 지금 그림을 바로 받는다.
* **원격 콘솔의 헤드리스 진행**: `step`은 시뮬레이터를 정지시키고 한 틱 요청(`SC_STEP`)을 보낸 뒤 답과 다음 틱을 기다린다. `settle`은 답을 기다리고 0.2초 조용해질 때까지 읽는다. 시뮬레이터 상태·설정이 오기 전에는 세션 줄과 이벤트를 미뤄, 늦게 붙은 콘솔의 첫 줄에도 시나리오 이름이 나온다.
* **세션 경계 (DDS)**: 적재 직후 콘솔 대기열(또는 늦게 붙은 콘솔이 받는 이력)에 이전 세션의 항적·시각·이벤트가 남을 수 있다. 콘솔 공중상황은 새 `SessionInfo`보다 먼저 쓰인 것(DDS 원본 시각)을 버리고, 콘솔은 그 세션 뒤에 쓰인 `SimStatus`·`SimSetup`이 올 때까지 세션 줄을 미룬다. 한 세션의 쓰는 쪽은 모두 시뮬레이터 프로세스에 있어 시각을 비교할 수 있다. in-process 버스는 원본 시각이 없고 적재 때 대기열을 비우므로 예전 그대로다.
* **검토에서 고친 것**: 콘솔이 닫히면(제어 통로의 쓰는 쪽이 사라짐) DDS가 키 없는 토픽의 인스턴스를 끝났다고 알려 시뮬레이터가 죽던 문제(이제 키 있는 토픽만 `Disposed`를 줌, 버스 시험 추가). 적재 뒤 이전 세션 자료가 새 세션에 섞이고 시각이 멈추던 문제(위 세션 경계). 콘솔이 시작하자마자 이전 세션 이름으로 세션 줄을 쓰던 문제. `--spawn-sim`의 자식이 시작하다 죽어도 콘솔이 계속 기다리던 문제(이제 바로 끝남), 콘솔이 SIGTERM·SIGKILL로 끝나면 자식이 남던 문제(SIGTERM 처리, 자식은 부모가 바뀌면 멈춤). 설정 화면을 연 채 원격 콘솔을 닫으면 공유 시뮬레이터가 정지로 남던 문제. 원격 콘솔이 닫혀도 버스·읽기 통로가 남던 문제. 시뮬레이터가 멈춰도 콘솔이 준비된 것처럼 보이던 문제(이제 세션·상태·설정을 거두고 끝남). 헤드리스 기다림이 시간 초과를 조용히 넘기던 문제(이제 오류), 요청 포기를 약 30초로. 긴 콘솔 이름에서 요청 번호가 겹칠 수 있던 문제. `--paused`가 첫 상태 뒤에 걸리던 순서. `--remote --plan-editor`가 콘솔의 기본 시나리오로 편집기를 열던 문제.
* **남은 틈**: 한 파티션에 시뮬레이터는 하나를 가정한다. 녹화·재생은 시뮬레이터 프로세스에서 한다(녹화 파일이 시뮬레이터 쪽에 생김). 14.7의 바람 단추 연타, 시작 실패 뒤 대체, AI가 꺼졌을 때의 AI 이유는 그대로다. 콘솔 헤드리스 `step`은 시뮬레이터를 정지 상태로 둔다(캡처의 단추가 PAUSED). 세션 경계는 시뮬레이터 프로세스의 시계에 기대므로, 코어를 다른 기계로 떼면(이후 단계) 세션 번호 같은 다른 표시가 필요하다.
* **검증**: 전체 시험 678개 통과(2개는 pyarrow 없어 건너뜀). 골든 10건이 0-4d2 결과와 같음. DDS로 콘솔·버스·명령·제어 통로·두 프로세스 시험 104개 통과, 왕복 검사(`SimSetup`·`FlightEnded` 견본 추가) 통과. 새 시험 9개(`ui/test/test_sim_process.py` 4개: in-process 버스에서 늦게 붙은 원격 콘솔, 틱이 묶음으로 와도 같은 자취, 설정 화면이 시뮬레이터를 잡음, `python -m sim` 자식 프로세스와 DDS로 70틱 진행·정지 중에 붙은 콘솔·교관 화면·배속·WAO3 적재·늦게 붙은 콘솔·콘솔이 떠나도 도는 시뮬레이터·멈춘 시뮬레이터가 사라져 보임, 연속 5회 통과; `sim/test/test_host.py` 3개: 다시 보낸 요청은 한 번만 실행, 답 없는 요청 포기, 설정은 상태와 따로; `console/test/test_picture.py` 1개: 이전 세션의 남은 자료 버림; `bus/test/test_dds.py` 1개: 쓰는 쪽이 사라져도 키 없는 토픽은 끝나지 않음). 화면 스모크: 교관 겹쳐 보기를 켠 DRILL-CONFLICT 120초를 한 프로세스와 `--spawn-sim`으로 캡처해 비교, 정지·진행 단추만 다름. `--spawn-sim` 자식이 시작하다 죽으면 콘솔이 1초 만에 끝나고, 콘솔을 SIGKILL하면 자식도 멈춤.

## 15. 0-5: AI WAO를 에이전트 프로세스로

목표: `RuleBasedWAO`가 엔진 안 객체(운용 상태, 코어의 관측, 예측 목록)를 직접 읽지 않고, 콘솔처럼 코어의 버스 메시지만 보고 `ControlInput`으로만 명령한다. 그러면 AI를 따로 띄우거나 학습한 모델로 바꿔 끼울 수 있다. 엔진 안에서 도는 기존 길(골든 기준)은 그대로 둔다. 버스로 도는 AI는 한 틱 뒤에 명령이 들어가므로 결과가 조금 달라지고, 그 비교는 골든이 아니라 지표로 본다(골든 방식은 바꾸지 않음).

### 15.1 0-5a: 버스만 보고 결정하는 AI (구현과 검증, 2026-12-15, 클라우드 VM)

* **관측** (`agent/observation.py`): 콘솔 공중상황(`console.picture.ConsolePicture`)과 정적 자료(`console.statics`)로 에이전트 관측을 만든다. 비행은 호출부호가 있는 시스템 항적 중 비행 스트립이 있는 것(코어 관측은 코어가 아는 비행 전부지만, 스트립은 담당자가 있는 비행이라 에이전트가 다루는 비행은 같음), 위치·고도·방향·속도는 항적에서, 허가값·연료는 스트립에서, 데이터 블록은 스트립 필드를 `TrackInfo` 이름으로, MOA 현황판은 `MoaState`를 `MOAStatus`로, 경보는 STCA 경보 쌍(유지 중인 것 포함, 코어가 올린 순서). 코어에는 비행 id가 있지만 바깥 에이전트에는 없어서, 호출부호로 만든 id(`flight_id`, 프로세스·세션이 달라도 같음)로 묶고 명령을 보낼 때 호출부호로 되돌린다.
* **명령** (`agent/control.py`): 에이전트의 명령 객체를 콘솔 명령 빌더로 계약 명령(호출부호)으로 바꾼다. 코어 자기 코덱(`CommandCodec`)이 쓰는 것과 14종 모두 같다. 결정 기록은 `v1.Decision`으로 보내고, 코어가 읽은 결정(`decision_of`)이 원래 기록과 같다. 결정 하나와 거기서 나온 명령을 `ControlInput` 하나로 보낸다(`agent=RuleBasedWAO`, `origin=AI`, 발령 위치는 맡은 자리). 콘솔에 상승률 명령 빌더(`vertical_speed`)를 더했다.
* **실행기** (`agent/runner.py` `BusAgent`): 버스에서 공중상황을 읽고, 새 항적 묶음이 오면(코어의 다음 틱) 한 번 결정해 보낸다. 자리는 따로 주지 않으면 세션의 훈련 자리. 새 `SessionInfo`가 오면 에이전트를 새로 만든다(비행 기억은 세션의 것). 코어는 그 입력을 다음 틱 시작에 받는다(콘솔과 같음). 입력 번호에는 에이전트마다 다른 표시를 넣어 다시 띄운 에이전트가 같은 번호를 보내지 않는다. 한 틱을 읽지 못하거나(예외) 계약에 실리지 않는 입력(길이 넘침 등)은 기록하고 그 틱·그 입력만 건너뛴다.
* **늦게 붙어도 다 받음**: 스트립·MOA 현황판·STCA 경보는 바뀔 때만 보내므로, 콘솔이 이미 읽고 있을 때 늦게 붙은 에이전트는 바뀌지 않은 것을 못 받아 멈췄다(검토에서 찾음, 배정 MOA의 현황이 없음). in-process 버스도 이 셋을 DDS처럼 인스턴스마다 마지막 것을 붙잡아 둔다(`topics.LATCHED`). DDS는 원래 TRANSIENT_LOCAL이라 그대로다.
* **같은 결정인지 확인**: 엔진 안 AI를 그대로 두고 옆에 버스 AI(보내지 않음)를 붙여, 엔진 AI가 결정하는 바로 그 시점(스트립·현황판을 그 직전에 발행)에 버스 AI도 결정하게 했다. WAO1·2·3·6 HARD 조우 세션 3600틱씩에서 매 틱 결정과 명령이 같았다. 다른 것은 CDCM 여유 시간뿐이다: 코어는 정확한 연료를, 스트립은 분 단위로 반올림한 연료를 쓴다(판정 I/A는 같았음). 실제 관제사가 보는 것도 조종사가 보고한 분 단위 연료다.
* **버스 AI가 혼자 관제**: 엔진에 AI를 두지 않고 `BusAgent`가 매 틱 뒤 버스를 읽고 보내게 하면(명령이 한 틱 늦음) 세션이 끝까지 돈다. 골든 네 경우를 이렇게 돌려 지표로 비교했다: WAO1 HARD 조우는 분리 상실 1→0이지만 MOA 19H를 두 출격이 서로 다른 순서로 잡아 한 출격이 늦음(성공 7/7→6/7), WAO3 HARD 조우·WAO1 SURGE·WAO6 오후는 분리 상실·경보 수가 같음. 거절된 명령 수도 같았다.
* **에이전트가 엔진을 안 불러옴**: `agent.runner`를 불러와도 엔진·코어·운용 상태·시나리오·교통·녹화·화면 모듈이 실리지 않는다(시험으로 확인). 남은 결합: 에이전트가 쓰는 명령 클래스(`commands.*`)가 `runtime.world`(타입)와 `sim.pilot`(조종사 실행)을 불러온다. 상태를 읽지는 않지만, 에이전트가 계약 명령을 바로 만들게 하면 없어진다.
* **남은 틈 (0-5b에서 다룸, 15.2)**: 별도 프로세스로 띄우는 명령, 바깥 AI가 자리를 맡았다는 기록(지금은 엔진에 AI가 없으면 `CONTROLLER_STAFFED`가 HUMAN으로 남음), 시뮬레이터의 AI와 바깥 AI가 함께 켜지는 것 막기(둘이 같은 자리를 맡으면 결정 번호도 겹침), DDS에서 한 틱보다 늦게 오는 답 때문에 같은 명령을 두 번 보내는 것 막기.
* **검증**: 새 시험 9개(`agent/test`, 시험 목록에 추가: 같은 시점에 읽게 한 버스 AI와 엔진 AI가 WAO1 1500틱·WAO6 2200틱 동안 같은 결정·명령, 인수·이양·CDCM·이동·분리 결정이 모두 나옴; 명령 14종이 코어 코덱과 같음; 결정 왕복; 결정별 입력; 엔진을 안 불러옴; 버스 AI가 1500틱 동안 혼자 WAO1을 관제; 600틱 뒤에 붙은 에이전트가 콘솔과 같은 스트립·현황판·경보를 가짐). in-process 버스 시험 하나는 MOA 현황판이 붙잡히는 것에 맞춰 고침. 3600틱 네 자리 비교와 버스 AI 단독 지표 비교는 시험 밖에서 한 번 돌린 결과다. 골든 10건이 0-4d3 결과와 같음(엔진 길은 바뀌지 않음).

### 15.2 0-5b: AI WAO 프로세스 (구현과 검증, 2026-12-15, 클라우드 VM)

```
python -m sim --scenario WAO1        # 시뮬레이터와 코어 (DDS)
python -m agent                      # AI WAO (다른 터미널, 세션의 훈련 자리)
python -m ui.app --remote            # 보는 콘솔 (선택)
```

* **프로그램** (`agent/__main__.py`): `ATC_BUS=dds`, `ATC_BUS_PARTITION`(없으면 `atc-local`)으로 시뮬레이터와 만난다. `--position`(기본: 세션의 훈련 자리), `--no-separation`(분리 해소 안 함), `--max-seconds`, `--quiet`. 초당 50번 버스를 보고, 30초마다 보낸 입력·막은 입력·실패 수를 찍는다. 시뮬레이터보다 먼저 떠도, 도는 세션에 붙어도, 새 세션을 불러와도 따라간다. Ctrl+C로 멈춘다. DDS 파티션과 그 규칙(`LOCAL_PARTITION`, `use_dds`)은 시뮬레이터 모듈을 불러오지 않도록 `bus`로 옮겼다(`sim.cli`는 다시 내보냄).
* **틱이 끝난 뒤 결정**: 다른 프로세스에서는 한 틱의 메시지가 나뉘어 늦게 온다(항적은 틱 중간, 답은 그 뒤, 스트립·현황판·경보와 `TimeSync PHASE_TICK_DONE`은 틱 끝). 그래서 마지막 결정 뒤 항적 묶음이 왔고, 가장 새 자료의 틱을 코어가 끝냈을 때 한 번 결정한다(다음 틱 항적이 먼저 와 있으면 그 틱이 끝나길 기다림). 코어가 2틱 넘게 앞서 가면(에이전트가 느림) 있는 것으로 결정한다. 엔진 틱 안에서 부르는 그림자 시험은 새 항적 묶음마다 결정한다(`whole_ticks=False`).
* **같은 명령 두 번 막기**: 보낸 입력은 코어가 답(`ControlResult`)하고 그 틱을 끝낼 때까지 기다리는 것으로 둔다. 그 사이 같은 비행에 대한 입력은 보내지 않는다(옛 상황을 보고 다시 낸 것, 입력이 코어의 다음 틱보다 늦게 닿았을 때). 막은 결정은 에이전트 기억에도 남기지 않는다: `RuleBasedWAO`는 결정할 때 기억을 바꾸므로(분리 조치한 쌍, 이동 중인 MOA 등) 결정 전에 해당 비행의 기억을 떠 두었다가(`remember`) 막힌 비행은 되돌린다(`restore`). 검토에서 찾음: 되돌리지 않으면 막힌 분리 조치가 다시 나오지 않는다. 실제로 보낸 입력만 기다리는 것으로 두고, 30틱 넘게 답이 없으면 놓는다. in-process에서는 답이 다음 결정 전에 오므로 막히는 것이 없다(시험으로 확인). DDS 32배속 1500틱(WAO1 HARD 조우)을 두 번 돌려 결정 수가 in-process와 같고(17), 막힌 것은 신원 지정·인수 중복 2건, 거절 0이었다.
* **한 자리에 AI 하나**: 시뮬레이터의 AI WAO가 켜져 있으면(`SimStatus.ai_enabled`, `python -m sim --ai`나 교관의 AI 단추) 에이전트는 결정하지 않고 기다린다. 끄면 그다음 틱부터 맡는다. 결정 번호가 겹칠 일도 없어진다.
* **누가 맡았는지 기록** (`CoreEngine._staff_from_outside`): 훈련 자리를 발령 위치로 한 바깥 입력이 오면 코어가 그 입력의 주체로 `CONTROLLER_STAFFED`를 남긴다. AI 입력(`origin=AI`, `agent`)은 `RuleBasedWAO@WAO1`, 콘솔 입력은 `HUMAN@WAO1`. 코어 안 컨트롤러가 그 자리를 맡고 있으면 그쪽이 우선이고, 끄면 마지막 바깥 주체로 돌아간다(없으면 HUMAN). 코어가 읽지 못한 입력은 담당을 바꾸지 않고, 엔진을 처음으로 되돌리면 바깥 담당도 지운다. 한계: 바깥 AI를 멈춰도 다음 바깥 입력이 올 때까지 기록은 그대로다. 콘솔과 바깥 AI가 같은 자리로 번갈아 보내면 바뀔 때마다 기록한다. 바깥 AI와 시뮬레이터 AI는 같은 이름(`RuleBasedWAO@WAO1`)이라, 바깥 AI가 한 번 맡은 뒤 시뮬레이터 AI를 켰다 끄면 그 사이 바뀜이 기록되지 않는다(누가 보냈는지는 입력의 `origin`으로 구분). 리플레이(기록된 담당 사용)와 엔진 안 경로는 바뀌지 않는다.
* **검증**: 새 시험 4개(`agent/test/test_process.py`: 시뮬레이터 AI가 켜진 동안 에이전트가 입력을 안 보내고 끄면 맡으며 담당 기록이 내부 AI→HUMAN→에이전트; 답 없는 입력의 비행은 막고 다른 비행은 보냄, 답이 온 틱이 끝나면 놓음; 막힌 결정의 기억을 되돌림; `python -m sim`과 `python -m agent`를 따로 띄워 700틱 동안 인수·이양, 거절 1 이하, 담당 기록 HUMAN→에이전트). 0-5a 단독 관제 시험에 담당 기록과 막힘 0을 더함. 엔진을 안 불러오는지 보는 시험에 `agent.__main__`도 넣음. 골든 10건 동일.
* **남은 것**: 에이전트가 쓰는 명령 클래스의 엔진 쪽 import(15.1), 학습한 모델을 같은 자리에 끼우는 인터페이스(관측→결정 계약은 `agent.observation`/`agent.control`에 있음), 여러 자리를 맡는 에이전트.

## 16. 0-6: 녹화 분리와 lockstep 시간 규칙

목표(20 문서 5.4): 코어는 실제값 없이 자기가 본 것·안 것·한 것을 기록하고, 시뮬레이터는 실제값을 따로 기록한다. 병합 도구가 둘을 틱 단위로 합쳐 지금 세션 로그(스키마 1.5)를 만든다. 0-6a는 한 프로세스 안에서 두 기록을 나누고, 합친 것이 지금 로그와 기록 단위로 같음을 골든으로 확인한다.

### 16.1 0-6a: 코어 기록·실제값 기록·병합 도구 (구현과 검증, 2026-12-16, 클라우드 VM)

```
python -m tools.run_headless --position WAO1 --difficulty HARD --encounters --out s.jsonl --parts
python -m recording.merge s.core.ndjson s.truth.ndjson --check s.jsonl        # identical
python -m recording.merge s.core.ndjson s.truth.ndjson -o merged.jsonl [--partial]
```

* **두 녹화기** (`recording/parts.py`): 레이더 기록의 항적 필드를 출처대로 나눴다.

  | 기록 | 코어 (`CoreRecorder`) | 실제값 (`TruthRecorder`) |
  |---|---|---|
  | 이벤트 | 운용·명령·결정·STCA·담당(`CONTROLLER_STAFFED`)·코어가 받은 협조로 생긴 출현/종료 | 항공기 움직임(선회·상승·고도 도달 등), 기동 명령 완료·대체, 분리 상실·회복, ADS-B 수신·출현·종료 |
  | 레이더 항적 | `seen`(관제사가 본 것), 코어 비행자료(`owner`·`offered_to`·`assigned_moa`·`identity`·`planned_moa`) | 실제 위치·고도·방향·속도·상승률·허가 목표·연료, 모의 자료(`src`·호출부호·분류·기종·항법 모드·도착지), ADS-B `hex`·`rpt_age_s` |
  | 레이더 그 밖 | MOA 현황판, STCA 경보(항적 id) | 점수 |
  | 체크포인트 | 운용 상태·비행·관계, 정적 카탈로그 | 항공기 |
  | 그 밖 | 헤더, 콘솔 메모 | 결과(footer) |

* **이벤트의 출처**는 만드는 곳에서 정한다: `SimEvent.origin`(기본 `core`, 로그에는 안 씀). 시뮬레이터 쪽(`sim/evaluation.py`, `runtime/state_events.py`, `sim/live_traffic.py`)이 `sim`으로 만든다. `sim`이 아닌 것은 모두 코어 기록. 기동 명령의 대체(`COMMAND_SUPERSEDED`)는 상태 추적기(시뮬레이터 쪽)가 내므로 실제값 쪽에 둠(0-6c3c1부터는 두 지시를 낸 코어가 내므로 코어 쪽).
* **부분 파일**: 첫 줄은 부분 이름과 헤더(실제값 쪽은 짝 맞춤용 `schema_version`·`scenario`·`seed`·`created_utc`만), 나머지는 묶음 `{"phase": step|checkpoint|note|footer, "tick", "records"}`. 이름이 `.core.ndjson`·`.truth.ndjson`라 `*.jsonl`을 읽는 도구는 건너뛴다(`tools/export_dataset.py`에 `logs/*`처럼 넓은 패턴을 주면 함께 잡힘). 체크포인트·메모 묶음마다 디스크에 쓴다.
* **병합** (`recording/merge.py`): 틱 안에서 두 부분의 이벤트를 id 순으로, 그다음 레이더 기록(실제 항공기마다 코어의 항적·비행자료를 붙임, 경보 쌍은 시뮬레이터의 호출부호), 카탈로그, 체크포인트. 메모는 그것이 남겨진 틱 뒤에. 헤더는 코어 것, 결과는 실제값 것. 한쪽에만 있는 레이더·체크포인트, 다른 세션의 부분은 오류. 결과 파일은 다 쓴 뒤에 이름을 바꿔 반쯤 쓴 파일이 남지 않는다. 죽은 세션의 부분(마지막 줄이 잘림, 두 부분이 다른 곳에서 멈춤)은 `--partial`로 두 부분이 모두 가진 마지막 체크포인트까지 합친다.
* **`SessionRecorder`는 두 녹화기를 그 자리에서 합친 것**이다(같은 병합 함수). 이벤트만은 엔진이 낸 순서대로 쓴다(파일 병합은 id 순서: 지금은 둘이 같음, 골든이 확인). `parts=True`면 두 부분도 로그 옆에 쓴다. 헤드리스 `--parts`. 기본은 끔.
* **골든 검사가 병합도 확인**: 모든 사례를 부분과 함께 기록하고, 합친 것이 로그와 기록 단위로 같은지 manifest에 남긴다(`parts`). 다르면 부분을 남기고 `compare`가 다름으로 센다.
* **아직 경계를 넘는 것**(한 프로세스라서): 레이더 기록의 모의 자료와 코어 비행자료가 둘 다 엔진의 `step.track_info`(실제 항공기마다 만듦)에서 온다. 코어 체크포인트의 이양 목록이 실제 항공기 목록을 돈다. 이벤트 id(`<tick>.<n>`)는 World 하나의 번호다. 프로세스를 나누면(F2) 각 쪽이 자기 자료로 만들고 이벤트 id에 출처를 넣어야 한다. 사용자가 2026-12-16에 "코어가 번호"로 정해 id에 출처를 넣지 않고 코어가 모든 이벤트에 번호를 매긴다(0-6c3b2). 코어 부분에는 코어가 본 항적이나 비행자료가 있는 항공기만 실린다.
  0-6 감사에서 하나 더: 코어 체크포인트의 비행(엔티티 카탈로그)과 관계 그래프가 실제값으로 만들어진다(T18). 0-6b2에서 나눈다.
* **검증**: 새 시험 12개(`recording/test/test_parts.py`: 헤드리스 8분 세션의 두 부분을 합치면 로그와 같음; 코어 부분에 실제값 없음; 실제값 부분에 코어 자료 없음; ADS-B는 실제값 쪽; 메모 자리; CLI; 다른 세션·한쪽 레이더 거부; 죽은 세션 `--partial`; 모르는 출처는 코어; 사라진 항공기의 경보 쌍). 전체 시험 통과, 골든 10건 동일 + 10건 모두 합친 부분이 로그와 같음. 검토에서 찾은 것(이벤트 순서를 id로 다시 정렬하면 생길 수 있는 차이, 잘린 부분, 모르는 출처의 이벤트가 사라짐, 시뮬레이터에서 사라진 항공기의 경보 쌍, 코어 부분에 모든 실제 항공기가 실림)은 위처럼 고쳤다.

### 16.2 0-6b: 남은 실제값 다리 (2026-12-16 계획)

사용자 결정(2026-12-16): 프로세스를 나눠도 **틱 안의 순서는 지금대로** 둔다(골든은 기록 단위 동일 그대로). 그 전에 코어와 시뮬레이터가 서로의 객체를 바로 읽고 쓰는 곳을 모두 없앤다. 0-6 감사(코드 전체)에서 5장 목록 밖의 다리를 더 찾아 T18~T22로 올렸다. 한 프로세스 안에서는 결과가 같도록(골든 동일) 네 묶음으로 나눈다.

| 묶음 | 다리 | 내용 |
|---|---|---|
| 0-6b1 | T6, T8 나머지, T10, T22 | 코어 쪽: 명령 검증·호출부호·커밋·CDCM을 코어 자료로, 계약 밖 명령은 거부, Mode S 수직율은 센서 값으로 정리 |
| 0-6b2 | T18, 녹화 코어 체크포인트·`track_info` | 비행 단계·관계 그래프를 코어 몫과 실제값 몫으로 나누고 병합 도구가 합침 |
| 0-6b3 | T11, T12, T20, T21 | 시뮬레이터 쪽: 상대 포지션·교통 생성·조우·점수·조종사가 코어 객체 대신 버스 자료와 자기 기록을 봄. `Sortie`·`CivilFlight`·`CommandRecord`·`DelayInjection` 공유를 끝냄 |
| 0-6b4 | T19, 그 밖 | IDEAL·RADAR 관측 모델, 감사에서 나온 나머지 |

**`Operations.update` 안의 순서** (lockstep 비용을 정하는 것): 한 틱 안에서 코어와 시뮬레이터가 번갈아 일하고, 뒤 단계가 같은 틱의 앞 단계 결과를 읽는다(협조 메시지는 보내는 즉시 코어에 반영). 예약(코어) → 늦게 투입된 점유 출격(시뮬레이터) → 출격 투입(시뮬레이터, 앞 단계가 바꾼 출격 상태를 읽음) → CDCM(코어, 다른 WAO의 판정은 시뮬레이터) → 통과 비행(시뮬레이터, 자기가 보낸 인수의 결과를 읽음) → 조우 계획(시뮬레이터) → 계획 접수(코어, 같은 틱의 조우 계획) → 민항 투입(시뮬레이터, 같은 틱에 낸 계획을 자기 대본으로 읽음, 0-6b3c부터 코어의 접수를 보지 않음) → 실측 ADS-B(시뮬레이터) → ADS-B 접수(코어, 같은 틱의 보고) → 민항 자동 식별(코어) → 지연·연장 보고, 무기통제관 인수, 임무 종료, 민항 종료(시뮬레이터, 앞 단계가 바꾼 현황판을 읽음). 그다음 엔진의 명령 처리(코어) → 이동·평가(시뮬레이터) → STCA·비행자료(코어). 프로세스를 나누고 이 순서를 지키려면 한 틱에 여덟 번 넘게 주고받아야 한다(처음 추정한 세 번보다 많음). 0-6b가 끝나면 이 비용을 다시 재서 0-6c(lockstep)의 방식을 정한다.

#### 0-6b1: 코어 쪽 다리 (구현과 검증, 2026-12-16, 클라우드 VM)

* **명령의 호출부호**(T22): 코어는 명령의 호출부호를 자기 비행으로 찾는다(`Operations.flight_id_of`: 출격·계획 비행·코어가 이름 붙인 ADS-B 비행). 시뮬레이터 항공기 목록을 돌지 않는다. 같은 호출부호가 끝난 비행과 지금 나는 비행에 함께 있으면(실측 ADS-B에서 호출부호가 다른 항공기로 다시 나옴) 지금 나는 비행을 고른다. 시뮬레이터의 모의 조종사가 허가를 받을 항공기를 찾는 것(`PseudoPilot`)은 시뮬레이터 쪽이라 그대로(T20, 0-6b3).
* **비행이 있는지**(T22): `Operations.flight_known` — 코어가 시작했고(`CO_FLIGHT_ACTIVATED`) 아직 끝내지 않은(임무 완료·`CO_FLIGHT_TERMINATED`) 비행, 또는 코어가 아직 추적하는 ADS-B 비행. CDCM(다른 WAO의 판정과 교육생의 CDCM 지연 보고), 커밋 대상 검증, 항적을 잃은 커밋 해제(`TRACK_LOST`)가 이것을 본다. 시뮬레이터는 출격·민항 항공기를 지울 때 같은 틱에 코어에 알린다(임무 완료, 착륙·구역 이탈 때 종료). 실측 ADS-B는 알리지 않는다: 코어는 보고가 60 s 없으면 비행을 끝내고, 시뮬레이터도 같은 60 s에 항공기를 지우므로 지금은 같은 틱이다. 두 값이 달라지면 코어의 판단을 따른다(코어가 비행을 끝낼 때까지 커밋이 남음).
* **명령 검증**(T8 나머지): 운용 코어가 있으면 코어가 관리하지 않는 비행은 명령에 없는 것으로 거부한다("Aircraft does not exist."). 시뮬레이터 항공기로 검증하는 것은 운용 없는 엔진 단위 시험에만 남는다.
* **계약 밖 명령**(T10): 계약에 없는 명령 클래스나 계약 한도를 넘는 값(예: 24자를 넘는 포지션 이름)은 거부한다(`COMMAND_REJECTED`, 사유 "outside the command contract"·"not encodable: …", `stats`의 `outside`·`unencodable`). 값이 틀린 명령은 계약에 싣기 전에 거부되므로 명령 자신의 검증보다 먼저 걸린다(선회 방향은 명령 자신과 같은 사유). 예전처럼 계약을 건너뛰어 항공기를 바로 바꾸지 않는다. 실제 명령 14종은 모두 계약 안이라 시나리오 동작은 같다.
* **Mode S 수직율**(T6): Mode S EHS가 내려 보내는 기압 고도 변화율(BDS 6,0)이라 실제 레이더도 받는 센서 값이다. 다리가 아니라 센서 모델로 정리했다(IDL·생성기 설명만, 동작 그대로).
* **검증**: 골든 10건 동일(e28 대 e20), 합친 부분 10/10. 바뀐 시험 3개(계약 밖 명령은 거부, 코어가 모르는 항공기는 명령 검증에서 거부, 화면 시험의 가짜 교통에 민항 계획을 줌), 새 시험 2개(호출부호가 다른 ADS-B 항공기로 다시 나오면 지금 나는 비행, 선회 방향 사유). 검토에서 찾은 것(끝난 ADS-B 비행이 같은 호출부호를 잡고 있음, 모든 `KeyError`를 계약 밖으로 봄, ADS-B 종료 시각의 설명)은 고쳤다.

#### 0-6b2: 비행 단계·관계 그래프·녹화 항적 자료 (구현과 검증, 2026-12-16, 클라우드 VM)

* **비행 단계**(T18): `EntityCatalog.sync_flights`가 운용(`operations`)만 받는다. 비행이 있는지는 `flight_known`, 출격의 대기(HOLDING)는 코어 비행자료의 HOLD 허가, 실측 비행(LIVE)은 코어의 ADS-B 비행(호출부호·기종·출발·도착)에서 만든다. 시뮬레이터 항공기의 존재·항법 모드·metadata를 읽지 않는다. 실측 비행이 끝나는 시점은 코어의 ADS-B 종료(보고 없이 60 s)를 따른다(지금은 시뮬레이터가 지우는 틱과 같음).
* **관계 그래프 둘**(T18): `CoreRelationships`(`world.relationships`)는 구조·배치(staffs)·비행의 계획·MOA·커밋·조종사·항공기·관제 포지션을 코어 자료로 만든다. `TruthRelationships`(`world.truth_relationships`)는 시뮬레이터 세계만 보여 주는 `locatedIn`·`holdsAt`·`navigatesTo`·`follows`·Route `contains`·`conflictsWith`를 만든다. 두 그래프의 키는 겹치지 않는다. `conflictsWith`는 예측(STCA, 코어의 출력)과 분리 상실(실제값)을 한 그래프에 두어, 예측이 분리 상실이 돼도 `since`가 이어진다. 실제값 그래프는 비행 이름을 코어의 비행 목록(`EntityCatalog.flight_refs`, 복사본)으로 붙인다. 이것과 STCA 경보가 실제값 쪽이 코어에서 읽는 두 가지로 남는다(0-6b3에서 메시지로).
* **녹화**: 코어 체크포인트는 코어 관계만, 실제값 체크포인트는 실제값 관계를 담고 `recording.merge.merge_relationships`가 키 순서로 합친다(겹치는 키는 병합 오류). 레이더 기록의 두 반쪽은 `step.track_info`(시뮬레이터 자료, `simulated_track_info`)와 `step.flight_data`(코어가 보는 항적과 가진 비행의 비행자료, `core_flight_data`)에서 온다(0-6c5f부터 쪽마다의 틱 결과에서, 아래). 코어 체크포인트의 이양 목록은 시뮬레이터 항공기 대신 `Operations.flight_ids`(이양 기록·나는 비행·ADS-B 비행)를 돈다. 병합은 코어 항적이 없는 항공기를 미식별("U")·소유자 없음으로 읽어 예전 로그와 같다. 달라지는 경우는 하나: 코어가 끝낸 비행을 시뮬레이터가 아직 날리면 식별이 코어가 준 값 대신 "U"로 읽히고 이양 목록에서 빠진다(골든 10건에는 없음. 0-6b2 전 로그를 리플레이 검증하면 이 경우 체크포인트 operations 불일치로 나올 수 있음).
* **검증**: 골든 10건 동일(e30 대 e20, 검토 반영 뒤 e31), 합친 부분 10/10. 바뀐 시험: 관계 시험(`locatedIn`은 실제값 그래프에서), 부분 시험(실제값 체크포인트에 관계, 코어 체크포인트에 실제값 관계 없음).

#### 0-6b3a: 공유 객체 (구현과 검증, 2026-12-16, 클라우드 VM)

* **명령 진행**(T21): 시뮬레이터(`StateEventTracker`)는 코어의 `CommandRecord`를 쥐지 않는다. 실행된 비행 명령은 `command_id`로 받고, EXECUTING(처음 일으킨 움직임)·COMPLETED·CANCELLED(대체, 항공기 이탈)를 `(command_id, 상태, 틱)`으로 쌓는다. 조정자가 명령 처리 뒤와 상태 기록 뒤에 그것을 코어(`CoreEngine.apply_command_progress`)에 넘기고, 코어가 기록에 쓴다. 그 사이에 기록 상태를 읽는 곳이 없어 상태 이력은 예전과 같다. 지금은 프로세스 안 대기열이고 F에서 메시지가 된다. **0-6c3c1**: 진행은 `CommandProgress` 메시지(이동 단계)이고, 대체로 인한 취소는 코어가 스스로 쓴다.
* **민항 계획**(T21): 시뮬레이터는 자기가 띄운 민항 비행을 `civil_started`(호출부호 → 항공기 id)에 둔다. 계획의 `spawned`·`aircraft_id`는 코어가 `CO_FLIGHT_ACTIVATED`를 받을 때 쓴다(협조 메시지는 보내는 즉시 반영되므로 같은 시점).
* **지연·연장 보고**(T21·T12): 스크립트 지연과 하루 계획의 임무 연장을 이미 보고했는지는 시뮬레이터 기록(`delays_reported`·`overruns_reported`)으로 본다. `DelayInjection.reported`는 지웠다. 연장 표시(`Sortie.overrun_reported`)와 새 `overrun_from`(처음 대체된 해제 시각)은 코어가 `CO_MOA_DELAY`를 받을 때 쓴다. 그래서 스크립트 지연도 연장으로 그린다. 콘솔 쪽 보기(`MOA_DELAY_REPORTED`로 그림)와 같아졌다(예전에는 코어 보기에서 빠져 있었음). 스트립의 연장 시작도 `해제 − overrun_s`(실제값 대본) 대신 보고된 이전 해제 시각이다.
* **검증**: 골든 10건 동일(e32 대 e20), 합친 부분 10/10. 전체 705개 통과. 새 시험: 스크립트 지연도 코어의 시간표에 연장으로 그림.

#### 0-6b3b: 시뮬레이터가 코어를 읽는 창구 (구현과 검증, 2026-12-16, 클라우드 VM)

* **`CoreView`**(T20): 모의 상대 포지션(`sim/positions.py`), 교통 생성(`sim/traffic.py`), 조우 투입(`sim/encounters.py`), 훈련 점수(`sim/engine.py`), 상태 변화 이벤트의 HOLDING_STARTED(`runtime/state_events.py`, 시뮬레이터가 `CoreView`를 넘김)가 코어 상태를 이 객체로만 읽는다. 읽는 것은 이양 소유·제안·제안 시각, 다음 포지션, MOA 현황판(목록·상태·진입 가능), 출격 단계·배정 MOA·해제 시각·코어가 시작한 비행 id·출격 호출부호, CDCM 판정, SSR 부호, 활주로 출발 지점이다. 각 읽기에 실을 메시지(`FlightStrip`·`MoaState`·`PlannedFlight`·`RunwayState`)를 적었다.
* **순서**: 아직 같은 프로세스에서 읽는 순간의 코어 객체를 읽는다. 사용자가 고른 "지금 순서 유지"에서 프로세스를 나누면 이 읽기들이 틱 안의 왕복이 된다. 세션의 창구는 하나(`CoreView.of(operations)`)이고 `reads`가 종류별 읽기 횟수를 세어 0-6c 비용을 잴 때 쓴다. `ssr_code_for`는 처음 쓸 때 코어가 부호를 배정하므로 순수한 읽기가 아니다(조우 비행처럼 코어에 아직 계획이 없는 비행). **0-6c3c3a**: 없앴다(시뮬레이터가 코드를 배정).
* **남은 것**: 출격·민항 계획 자료(이륙 시각·임무 시간·경로 등, T12의 나머지)는 아직 `Operations.sorties`·`civil_flights`에서 읽는다(읽기만). 교관 화면의 호출부호와 활주로·바람 변경(`sim/host.py`), `PseudoPilot`의 호출부호, 분리 상실 평가의 `excluded_pairs`, 정적 공역 자료와 시뮬레이터 설정(`operations.config`)도 그대로다. 시계(`operations.now`, TimeSync), 세션 설정(`trainee_position`), 항공기 id 규칙(`aircraft_id_for`), 스크립트 지연(`delays`)은 코어 상태가 아니라 창구 밖에 둔다. 조우 계획을 내는 버스(`operations.engine_bus()`)와 상대 포지션이 자기 교통 객체를 코어 객체를 거쳐 찾는 것(`ops.traffic`)도 남는다.
* **읽기 횟수**(참고): WAO1 생성 세션 1시간(3600틱, 규칙 기반 교육생)에서 창구 읽기는 틱당 평균 48번, 많게는 81번이었다. 대부분 매 틱 훑는 읽기(출격 단계 48%, 이양 제안 19%, MOA 상태 17%, 이양 소유 12%)다. 왕복 횟수는 읽기 수가 아니라 틱 안의 단계 수로 정해지므로(16.2의 순서), 0-6c에서 단계마다 묶어 보내는 비용으로 다시 잰다.
* **검증**: 골든 10건 동일(e36 대 e20), 합친 부분 10/10. 전체 706개 통과(새 시험: 시뮬레이터 파일이 코어 상태를 창구 밖에서 읽지 않음, `runtime/state_events.py`가 `sim`을 import하지 않음). DDS 부분 100개 통과.

#### 0-6b3c: 시뮬레이터의 계획 대본 (구현과 검증, 2026-12-16, 클라우드 VM)

* **대본**(T12): 시나리오가 만든 계획 하나를 코어(`Operations`)와 시뮬레이터가 따로 갖는다. 시뮬레이터 몫은 `sim/exercise_script.py`의 `ExerciseScript`로, 세션을 만들 때 복사한 출격 계획(`SortiePlan`: 기지·기종·편대·이륙 시각·임무 시간·종류·통과 목적지·이양 순서·배경 출격·임무 연장), 민항 계획(`CivilPlan`: 경로·고도·속도·출발지·목적지), 스크립트 지연이다. 따로 복사한 것이라 코어가 계획 기록에 쓰는 것(단계·배정 MOA·CDCM 등)이 시뮬레이터에 닿지 않고, 비행의 상태는 그대로 `CoreView`로 읽는다. 상대 포지션·교통 생성·조우 투입이 대본을 읽고, `Operations.sorties`·`civil_flights`·`delays`는 시뮬레이터 파일에서 읽지 않는다.
* **세션 중 낸 민항 계획**: 조우 계획은 지금처럼 `PlannedFlight`로 `DAY_PLAN`에 낸다. 시뮬레이터 대본도 코어의 계획 접수함처럼 그 토픽을 읽어(틱마다 호출부호당 마지막 계획, 철회한 계획은 버림, 이미 있는 호출부호와 경로 두 점·고도·속도가 없는 계획은 무시) 민항 비행을 띄우기 전에 더한다. 그래서 같은 틱에 코어가 접수하고 시뮬레이터가 띄우는 순서가 예전과 같다. 시뮬레이터는 코어가 접수했는지 보지 않고 자기 규칙으로 띄운다(지금 규칙은 같다).
* **남은 것**: 코어는 아직 시나리오에서 출격·민항 계획을 직접 받는다(군 계획의 버스 접수). 조우 투입이 대본을 `operations.traffic`을 거쳐 찾는 것, 교관 화면·`PseudoPilot`의 호출부호, `excluded_pairs`는 그대로다. 콘솔에 내는 하루 계획(`sim/day_plan.py`, 엔진이 `operations.sorties`로 발행)도 아직 코어의 출격 목록에서 만든다(계획 MOA가 대본에 없음). 쓰이지 않던 `Operations._place_occupant`를 지웠고, 상대 포지션의 CDCM 보고는 호출부호만 받는다.
* **검증**: 골든 10건 동일(e38 대 e20), 합친 부분 10/10. 전체 707개 통과(새 시험: 시뮬레이터 파일이 코어의 계획 목록을 읽지 않음, 대본이 코어 계획과 따로인 복사본. 협조 시험의 민항 계획은 시뮬레이터 대본에도 넣음). DDS 부분 100개 통과.

#### 0-6b3d: 교관 환경 설정과 남은 코어 읽기 (구현과 검증, 2026-12-16, 클라우드 VM)

* **활주로·바람**(T20): 교관이 바꾼 기지의 사용 활주로와 지상풍을 시뮬레이터 호스트(`sim/host.py`)가 코어 객체에 직접 쓰지 않고, 계약에 이미 있던 협조 메시지 `CO_ACTIVE_RUNWAY`(`text` = 활주로, 빈 값 = 바람에 따름)·`CO_SURFACE_WIND`(`value` = 방향, `value2` = 속도)로 보낸다(`from_position` = `INSTRUCTOR`, `origin` = `ORIGIN_INSTRUCTOR`). 세션이 멈춘 동안(엔진이 닫힘)은 "no session"으로 거절한다. 코어(`Operations._aerodrome_reported`)가 예전과 같은 이벤트(`ACTIVE_RUNWAY_CHANGED`·`WIND_CHANGED`, 출처 `INSTRUCTOR`)를 내며 바꾼다. 모르는 기지는 호스트가 정적 공역 자료로 거절하고(같은 "base …" 거절), 코어도 거절한다. 기록 재생(`replay/replay_session.py`)은 이벤트를 코어에 다시 적용하는 것이라 그대로다.
* **호출부호**(T20): `CoreView.callsign`(코어가 그 비행에 준 호출부호, `FlightStrip`)을 더했다. 교관 화면(분리 상실 쌍, 비행의 경로)과 의사 조종사가 허가받은 항공기를 찾는 것(`sim.pilot.FlyingAircraft`, 예전 `AircraftLabels.find`)이 이것으로 읽는다. 코어가 호출부호를 모르는 항공기는 예전처럼 id 앞 8자리로 부른다.
* **분리 상실 평가에서 뺄 쌍**(T20): 둘 다 무기통제 중인 출격은 MOA 블록으로 분리되므로 평가하지 않는다. 예전에는 조정자가 코어의 `excluded_pairs`를 시뮬레이터에 넘겼고, 이제 시뮬레이터(`SimulatorEngine.weapons_control_pairs`)가 자기 항공기의 이양 소유를 `CoreView.owner`로 읽어 같은 규칙으로 정한다. 코어의 STCA는 자기 `excluded_pairs`를 그대로 쓴다.
* **남은 것**: 콘솔에 내는 하루 계획(엔진이 `operations.sorties`로 발행), 조우 계획을 내는 버스(`operations.engine_bus()`)와 대본을 `operations.traffic`으로 찾는 것, 시계·세션 설정·정적 공역·시뮬레이터 설정은 0-6b3 범위 밖에 둔다(코어 상태가 아님). 교관 화면 점수와 AI 판단 이유는 시뮬레이터 쪽 자료다.
* **검증**: 골든 10건 동일(e40 대 e20), 합친 부분 10/10. 전체 709개 통과(새 시험: 코어가 활주로·바람 협조 메시지를 적용, 시뮬레이터가 빼는 쌍이 코어 STCA의 제외와 같음(1800틱), 시뮬레이터 파일에 호출부호·활주로·바람 직접 접근 없음). DDS 부분 100개 통과(다섯 번 중 한 번 시험 하나가 실패, 이름을 남기지 못함. 다시 돌린 네 번과 `sim/test/test_host.py` 여덟 번은 모두 통과).

#### 0-6b4a: 하루 계획과 실제값 그래프 (구현과 검증, 2026-12-16, 클라우드 VM)

* **하루 계획**(T20): 콘솔 스트립 베이에 내는 하루 계획(`DAY_PLAN`)을 코어의 `Sortie` 대신 시뮬레이터 대본(`sim.exercise_script.SortiePlan`)으로 낸다. 대본에 계획 MOA(`planned_moa`)를 더했다. 계획 값은 세션을 만든 뒤 바뀌지 않으므로 메시지는 같다.
* **실제값 그래프**(T18 나머지): 실제값 관계(`TruthRelationships`)가 읽는 코어의 비행 목록과 STCA 경보를 `CoreView`(`flight_refs`·`stca_alerts`)로 읽는다. 읽기 횟수에 들어가므로 0-6c에서 메시지로 실어야 할 목록에 남는다.
* **0-6c로 넘김**: 조우·실측 ADS-B가 버스를 `operations.engine_bus()`로 찾고 시뮬레이터 부분이 대본을 `operations.traffic`으로 찾는 것. 시뮬레이터 부분(상대 포지션·교통·조우·실측 ADS-B)이 아직 `Operations` 안에 있어서이며, 프로세스를 나눌 때 `Operations`를 코어 몫과 시뮬레이터 몫으로 나누면서 함께 없앤다. (0-6c3a에서 없앰)
* **T19(IDEAL·단일 RADAR 관측)는 결정 대기**: 관측 모델을 따로 주지 않는 `WAO1-SCRIPT`(`WAOScenario`)는 엔진 기본값 IDEAL로 돈다(골든 `headless_script_s7`도 IDEAL). 관측 기록이 없는 예전 로그도 IDEAL로 재생한다. 그래서 IDEAL을 은퇴하거나 옮기면 이 시나리오의 기록이 바뀐다.
* **검증**: 골든 10건 동일(e42 대 e20), 합친 부분 10/10. 전체 710개 통과(새 시험: 코어의 출격을 바꿔도 다시 낸 하루 계획은 대본의 값, 실제값 그래프가 `CoreView`로 읽음). DDS 부분 100개 중 99개 통과: 실패한 하나는 0-6b3d에서 이름을 남기지 못한 간헐 실패로, 실제 DDS 프로세스 둘의 lockstep 시험(`bus/test/test_lockstep.py::test_core_process_finishes_each_tick_before_the_next`)이다. 이 변경이 닿지 않는 파일이고, 바로 여섯 번 다시 돌려 모두 통과했다. 0-6c(lockstep)에서 원인을 본다.

#### 0-6b4b: IDEAL·단일 RADAR 관측 은퇴 (구현과 검증, 2026-12-16, 클라우드 VM)

사용자 결정(2026-12-16): 은퇴(추천 이유: AI 관제 모델의 학습 자료가 실제 레이더망 그림과 같아야 한다).

* **관측 모델**(T19): `make_observation_model`은 RADAR_NET만 만든다(다른 종류는 "retired" `ValueError`). 단일 레이더 모델(`RadarObservationModel`)과 그 커버리지 원을 지웠다. 엔진은 운용이 있는 세션의 관측이 코어 추적기를 거치지 않으면(시스템 항적을 내지 않는 모델) 시작하지 않는다. 엔진 기본값 `PerfectObservationModel`(IDEAL)은 운용 없는 엔진 단위 시험에만 남는다. 엔진이 IDEAL·단일 RADAR 그림의 시스템 항적을 대신 내던 길(0-4b1, `_publish_observed_tracks`)도 지웠다.
* **`WAO1-SCRIPT`**: `WAOScenario`가 레이더망 관측을 만들고(`radar_sites`로 녹화된 사이트 재사용), 세션 설정에 관측 종류와 사이트 목록을 기록한다(그래서 예전 IDEAL 로그와 구별된다). 골든 `headless_script_s7`은 새 기준이 된다.
* **선택지**: 설정 화면의 관측 버튼, `sim.cli`·`tools.run_headless`의 `--observation`을 뺐다. `WAOSessionConfig.observation`은 기록용으로 남는다(늘 RADAR_NET).
* **재생**: 세션 설정에 관측이 없거나 RADAR_NET이 아닌 로그(0-4 전 훈련 로그, 이 단계 전 `WAO1-SCRIPT` 로그, 단일 RADAR 로그)는 재생하지 않는다("cannot be replayed", 0-3e 예전 데모 은퇴와 같은 방식; 재생할 수 있는 시나리오 이름에만 이 확인을 하므로 은퇴한 데모 로그는 예전 메시지 그대로). Mac의 리플레이 사례 중 이런 로그는 골든에서 오류로 기록된다.
* **계약**: `TrackSource.TRACK_IDEAL`과 `SessionInfo.observation_model`은 계약에 그대로 둔다(IDL 설명만). 콘솔은 그 값을 받으면 예전처럼 그린다.
* **검증**: 골든 e44 대 e20은 9개 동일, `headless_script_s7` 1개만 다르다(헤더의 세션 설정에 관측·사이트가 생기고 그림이 레이더망으로 바뀜, 예상대로). 같은 코드의 e43 대 e44는 10/10 동일이라 이후 비교 기준은 e43/e44. 전체 시험 710 통과(2 건너뜀), DDS 버스 부분 101 통과, ruff 추가 오류 없음. Mac에서는 예전 IDEAL·`WAO1-SCRIPT` 로그 리플레이가 "cannot be replayed"로 기록되는지 확인이 남았다.

### 16.3 0-6c: lockstep 순서

#### 비용 측정과 결정 (2026-12-16, 클라우드 VM)

0-6b가 끝난 뒤 16.2의 순서를 프로세스 둘로 지킬 때의 비용을 쟀다(헤드리스 WAO1 1시간, 규칙 기반 교육생, 한 프로세스에서 1시간이 7.0 s, DDS 왕복 0.53 ms).

* **지금 순서 그대로**: 시뮬레이터가 코어를 읽기 전에 코어가 무엇을 바꿨으면 그때마다 코어 → 시뮬레이터 전달이 하나 필요하다. 틱당 평균 9.3번(9~13번). 1시간 세션이 약 25 s.
* **실제로 값이 달라지는 경우**: 같은 세션을 두 번 돌려 시뮬레이터가 읽는 값이 틱 첫머리 사본과 달라지는지 봤다. 운용 단계 안에서는 100틱에 0.4~0.6번(무기통제관의 MOA 상태·이양 제안, 조우의 비행 id, 출격 단계, 연장 보고), 실제값 그래프의 비행 목록은 100틱에 0.9~1.3번, 분리 상실 평가의 이양 소유는 0.3~0.5번, 같은 틱의 허가 0.2~0.4번, 명령 진행 0.5~0.9번이다.
* **고른 방식**(사용자 결정 2026-12-16: "왕복 두 번", 약 11 s/시간): 한 틱에 시뮬레이터 → 코어(운용 단계의 메시지와 레이더 플롯) → 코어 1단계(입력·추적기·에이전트·명령·허가) → 코어 → 시뮬레이터(허가와 코어 상태) → 시뮬레이터(이동·상태 기록·분리 상실 평가) → 시뮬레이터 → 코어(명령 진행) → 코어 2단계(명령 진행 반영·STCA·관계·비행자료) → 끝(TICK_DONE). 16.2의 "지금 순서 유지"를 바꾼다. 시뮬레이터가 같은 틱에 코어가 한 일을 한 틱 늦게 보게 되므로 결과가 달라질 수 있어, 골든 비교를 이벤트 일치와 수치 허용오차로 바꾸는 일(0-6c1, 20 문서 7장)을 함께 한다.

#### 0-6c1: 허용오차 골든 비교 (구현과 검증, 2026-12-16, 클라우드 VM)

```
python -m tools.golden_check compare --tolerant <기준선 폴더> /tmp/golden_after    # match 10, borderline 0, different 0
```

* **규칙**(20 문서 7장): 기본 `compare`는 그대로 기록 단위 완전 일치다. `--tolerant`는 기록의 종류와 순서, 이벤트의 종류·출처·대상·원인·틱과 숫자가 아닌 자료를 완전 일치로 보고, 잰 값의 숫자는 필드 이름마다 정한 허용오차 안이면 같다고 본다(`NUMERIC_TOLERANCES`, 로그가 반올림하는 단위의 1.5배: 위도·경도 1.5e-5°(약 1.5 m), 고도 1.5 ft, 방향 0.15°(359.9°와 0°는 0.1° 차이), 속도 0.15 kt, 상승률 1.5 ft/min, 연료·보고 나이 0.15, 거리·최근접 거리 0.015 NM, 분리 상실까지 시간 1.5 s). 시각(`time`·해제 시각)과 목록에 없는 실수는 크기 대비 1e-9, 목록에 없는 정수와 참/거짓은 완전 일치다. 이벤트 id(지금은 `<틱>.<번호>`)는 나타난 순서로 바꿔 비교한다(`id`·`cause`·`superseded_by`). 프로세스를 나눠 출처별로 번호를 매겨도 원인 관계가 같으면 같다.
* **경계 사례 목록**: `tools/golden_borderline.json`에 이름과 이유를 적은 사례는 달라도 실패로 세지 않고 `BORDERLINE`으로 따로 출력한다. 지금은 비어 있다.
* **검증**: e44 대 e48 일치 10, e43 대 e44 일치 10. 결과가 실제로 다른 두 쌍은 다르게 나온다: e44 대 e45(ADS-B 사례의 이양 이벤트가 하나 더 있음), e20 대 e44(`headless_script_s7`의 세션 설정과 그림). 새 시험 5개(`recording/test/test_golden_compare.py`: 허용오차 안의 위치는 같고 밖은 다름, 반올림 마지막 자리와 방향 360°는 같음, 이벤트 종류·정수 자료는 완전 일치, 번호가 달라도 순서가 같은 이벤트 id는 같고 원인이 바뀌면 다름, 경계 사례는 따로 출력). 전체 시험 717 통과(2 건너뜀), ruff 추가 오류 없음.

#### 0-6c2: 한 프로세스 안에서 왕복 두 번 순서 (구현과 검증, 2026-12-16, 클라우드 VM)

* **코어 상태 사본**(`sim.core_view.CoreState`): 시뮬레이터는 코어 객체를 읽는 순간이 아니라 lockstep이 코어 상태를 넘기는 세 곳에서 찍은 사본을 읽는다. `Operations.update` 첫머리(버스로는 지난 틱 끝의 상태: 이번 틱의 상대 포지션과 교통), 엔진의 명령 처리 뒤(이번 틱의 허가와 이양: 의사 조종사, 이동의 상태 이벤트, 분리 상실 평가), 코어 관계 뒤(이번 틱 끝의 상태: 실제값 그래프, 점수). 세션이 멈춘 동안 교관 화면은 마지막 사본을 읽는다. 사본은 이양 기록, MOA 현황판, 출격(단계·배정 MOA·해제 시각·비행 id·이륙 시각·CDCM 판정과 보고 부호), 호출부호, 코어가 가진 비행, 사용 활주로, STCA 경보, 비행 목록(처음 읽을 때)이다. `CoreView`의 읽기는 모두 사본에서 오고(`ssr_code_for`만 코어가 처음 쓸 때 부호를 배정하므로 그대로 호출), 쓰지 않게 된 `next_position`은 뺐다. 코어가 가진 비행(`flight_known`)은 코어의 `Operations.flight_known`(나는 비행과 ADS-B 비행)과 같은 범위로 찍는다. **0-6c3c2**: 사본은 코어가 보내는 `CoreSnapshot` 메시지로 만든다. **0-6c3c3a**: `ssr_code_for` 호출도 없앴다.
* **허가는 두 번째 전달과 함께**: 의사 조종사(`sim.pilot.PseudoPilot`)를 제어 경계에서 시뮬레이터(`SimulatorEngine.fly_clearances`)로 옮겼다. 코어는 명령 처리에서 `ClearanceIssued`를 내기만 하고, 시뮬레이터가 두 번째 사본을 받은 뒤 그 틱의 허가를 낸 순서대로 수행한다. 허가의 호출부호로 항공기를 찾는 것도 그 사본으로 하므로 같은 틱에 시작한 비행의 허가도 그 틱에 수행된다.
* **시뮬레이터가 자기 쪽에 두는 것**: 사본을 찍은 뒤 시뮬레이터가 스스로 한 일은 코어를 다시 읽지 않고 자기 기록으로 안다. 띄운 출격(`SimulatedTraffic.launched`, 같은 틱에 점유 출격을 놓고 다시 띄우지 않게), 채운 MOA(`CoreView.note_moa_filled`, 놓은 점유 출격과 무기통제관이 시작한 임무: 다음 사본까지 차 있는 것으로 읽음), 보고한 해제 시각(`CoreView.note_release`, 스크립트 지연과 임무 연장: 같은 틱의 연장 보고·임무 종료가 새 시각을 봄), 통과 비행이 다음에 넘길 포지션(대본의 이양 순서와 방금 받은 인수로 계산). 다른 WAO의 CDCM은 코어의 CDCM 단계에서 시뮬레이터 단계(`SimulatedPositions.cdcm_of_other_waos`, 출격 투입 바로 뒤)로 옮겼다. 코어의 CDCM 단계는 교육생의 CDCM 지연 보고와 항적을 잃은 커밋 해제만 한다.
* **아직 한 프로세스라 남는 것**: 협조 메시지는 보내는 즉시 코어에 반영되므로 코어의 운용 단계는 시뮬레이터 메시지를 예전 순서 그대로 본다. 프로세스를 나누면(0-6c3) 시뮬레이터의 운용 단계 메시지를 단계 표시와 함께 보내고 코어가 같은 순서로 다시 적용한다(0-6c3b2에서 단계 표시와 순번으로 바꿈).
* **검증**: 골든 e48 대 e44 10/10 동일, 합친 부분 10/10. 즉 이 골든 사례들에서는 한 틱 늦게 보는 것으로 결과가 바뀌지 않는다. 시뮬레이터가 자기가 채운 MOA를 기록하기 전(e45)에는 `headless_WAO1_HARD_adsb_s1`에서 무기통제관이 같은 틱에 점유 출격이 놓인 MOA 19H에 다른 출격(TIGER B)을 받아들였다. 전체 시험 712 통과(2 건너뜀; 새 시험: 사본은 다음 전달까지 코어의 변경을 보지 않고 시뮬레이터 자신의 변경은 바로 봄, 의사 조종사는 두 번째 사본 뒤에 허가를 수행). DDS 버스 부분 101개 중 100 통과.
* **lockstep 간헐 실패의 원인**(0-6b3d부터의 `bus/test/test_lockstep.py::test_core_process_finishes_each_tick_before_the_next`): 실패한 틱의 코어가 입력을 하나도 받지 못했다. 코어(`LockstepCore.next_tick`)는 입력 완료 표시(`TIME` 토픽)를 받으면 그 전에 보낸 입력(`COORDINATION` 토픽)이 이미 와 있다고 보는데, DDS는 토픽 사이의 도착 순서를 보장하지 않는다. 0-6c3에서 입력 완료 표시에 토픽별 입력 수를 싣고 코어가 그만큼 받을 때까지 기다리게 고친다(0-6c3b1에서 고침).

#### 0-6c3a: Operations를 코어 몫과 시뮬레이터 몫으로 나누기 (구현과 검증, 2026-12-16, 클라우드 VM)

* **나눈 것**: 시뮬레이터 몫(상대 포지션 `SimulatedPositions`, 교통 `SimulatedTraffic`, 연습 대본 `ExerciseScript`, 조우 투입, 실측 ADS-B, 협조 메시지를 보내는 `CoordinationSender`)을 `sim.operations.SimulatedOperations`로 옮겼다. `SimulatorEngine`이 세션마다 만들고(`bind_operations`) 자기 버스에 붙인다. 코어의 `operations.Operations`는 MOA 현황판·이양·CDCM·비행 계획·ADS-B 접수·협조 반영만 한다. 시뮬레이터가 세션 시작 때 코어에서 가져오는 것은 공역·설정·교육생 포지션·시드(세션 설정)와 대본의 원본(출격·민항 계획·지연)뿐이고, 그 뒤 코어 상태는 `CoreView`로만 읽는다. 항공기 id 규칙은 두 쪽이 같은 함수(`planned_flight_id`)를 쓴다. 실측 ADS-B의 경로 표는 시나리오가 코어에 따로 넘긴다(`adsb_routes`). 이로써 `Operations.engine_bus()`, `Operations.update`·`transit_ready_for`·`weapons_controller_can_accept`, `operations.traffic`·`positions`·`encounters`·`live_traffic`가 없어졌다.
* **틱 순서**: `Operations.update`가 하던 순서를 엔진의 조정자(`SimulationEngine._update_operations`)가 두 쪽 단계를 번갈아 불러 그대로 지킨다. 코어 틱 시작 → 시뮬레이터 틱 시작(사본) → 코어의 MOA 예약 → 시뮬레이터의 출격 투입 → 코어 CDCM → 시뮬레이터 통과 비행·조우 → 코어 비행 계획 접수 → 시뮬레이터 민항 시작·실측 ADS-B → 코어 ADS-B 접수 → 시뮬레이터 보고. 협조 메시지는 아직 보내는 즉시 코어가 받는다(`CoordinationSender.deliver` → `CoordinationLink.receive`). 이 즉시 반영과 단계 표시를 버스 메시지로 바꾸는 것은 0-6c3b(IDL 변경)이다.
* **세션 설정의 사본**: 시뮬레이터는 교육생 포지션을 세션 시작 때 한 번 가져온다. 세션 도중 코어 쪽만 바꾸던 시험(`test_simulated_wao_does_its_cdcm`)은 두 쪽을 함께 바꾸게 고쳤다.
* **검증**: 골든 e49 대 e44 완전 일치 10/10, 합친 부분 10/10. 전체 시험 717 통과(2 건너뜀), DDS 버스 부분 106 통과. ruff 추가 오류 없음. 세션 시작 때 놓는 점유 출격의 협조 메시지는 예전에 코어가 버스에 붙기 전이라 따로 만든 버스로 갔지만, 이제 엔진 버스로 간다(결과는 같음).

#### 0-6c3b1: lockstep 표시에 토픽별 메시지 수 (구현과 검증, 2026-12-16, 클라우드 VM)

* **IDL**(사용자 허락 2026-12-16: idlc를 Cyclone DDS 11.1.0 소스로 클라우드 작업 공간에 빌드): `TimeSync` 끝에 `sequence<TopicCount> sent`(토픽 이름과 수)를 더했다(`@appendable`이라 끝에 추가). 기존 IDL의 `@optional Callsign encounter_for`는 같은 구조체의 `callsign` 필드와 대소문자만 달라 idlc가 거부했으므로 파일 머리의 주석대로 `::atc::v1::Callsign`으로 고쳤다. 생성 코드는 공백 말고는 손으로 고친 것과 같았다.
* **프로토콜**(`bus/lockstep.py`): 각 쪽은 그 틱의 메시지를 lockstep 객체의 `publish`로 보내 토픽별로 세고, 다음 표시에 싣는다. 받는 쪽은 상대 표시를 받은 뒤 자기가 읽는 토픽마다 그 수만큼 받을 때까지 기다리고, 앞쪽 그 수만큼을 그 틱의 메시지로 넘긴다(먼저 온 다음 틱 메시지는 남김). 시뮬레이터 → 코어(입력과 `PHASE_INPUT_COMPLETE`)와 코어 → 시뮬레이터(출력과 `PHASE_TICK_DONE`, `LockstepSimulator.wait_done`이 출력을 돌려줌) 모두 같다. 한 번에 여러 표시가 와도 차례로 쓰고, 메시지를 기다리다 시간이 넘으면 그 표시를 다음 호출에 다시 쓴다. 시뮬레이터가 기다리지 않은 틱은 그 출력과 함께 버린다. 키 있는 상태 토픽은 키마다 마지막 표본만 남아 셀 수 없으므로 lockstep으로 읽지 않는다(만들 때 거부). 토픽마다 쪽당 writer 하나, 자기가 보내는 토픽은 읽지 않음, 세션 첫 메시지 전에 만듦이 전제다. 한 프로세스 엔진의 표시(`runtime/event_stream.py`)는 수를 싣지 않는다(0-6c5m부터 싣는다).
* **검증**: 부하(바쁜 루프 8개, 코어 4개) 아래 두 프로세스 시험 60/60 통과(고치기 전 30번에 1번 실패). 틱당 왕복 0.69 ms. 새 시험: 표시가 입력보다 먼저 와도 표시에 실린 수만큼 기다림, 시간 초과 뒤 다시 기다리면 같은 틱, 기다리지 않은 틱은 출력과 함께 버림, 키 있는 토픽은 거부. 골든 e50 대 e44 완전 일치 10/10(한 프로세스 엔진은 그대로). 전체 시험 721 통과(2 건너뜀), DDS 버스 부분 110 통과. ruff 추가 오류 없음.

#### 0-6c3b2: 이벤트 번호는 코어가, 시뮬레이터 메시지에 틱 안의 자리 (구현과 검증, 2026-12-16, 클라우드 VM)

* **결정**(사용자 2026-12-16 "코어가 번호"): 프로세스를 나눠도 이벤트 id는 `"<틱>.<n>"` 그대로 두고 코어가 모든 이벤트에 번호를 매긴다. 시뮬레이터는 이벤트를 번호 없이 틱 안의 자리(단계와 순번)와 함께 보내고, 코어는 그 자리 순서대로 지금과 같은 순서로 번호를 붙인다. 그래서 골든을 완전 일치로 비교할 수 있다.
* **IDL**: `enum SimStep`(틱 사이, 출격 투입, 통과 비행, 민항 시작, 보고, 이동, 분리 평가)과 `@appendable struct SimOrder { SimStep step; uint32 seq; }`를 더하고, `Coordination`과 `Event` 끝에 `@optional SimOrder order`를 더했다. 새 토픽 `atc_v1_sim_events`(`Event`, 시뮬레이터 → 코어, RELIABLE·VOLATILE·KEEP_ALL)는 번호 없는(`event_id` 빈 문자열) 시뮬레이터 이벤트를 나른다.
* **보내는 쪽**(`sim.outbox.SimOutbox`): 시뮬레이터의 이벤트와 협조 메시지는 모두 이 객체로 나간다. 각 단계는 `with outbox.step(...)`로 자기 단계를 표시하고(중첩되면 끝날 때 바깥 단계로 돌아감), 순번은 두 토픽에 걸쳐 하나로 늘어난다. 시뮬레이터 쪽(`sim/`, WAO 시나리오)에는 `world.emit` 호출이 없다(시험이 확인). 상태 이벤트(`StateEventTracker.update`)와 분리 평가(`SeparationEvaluation.update`)는 `world` 대신 보낼 함수를 받는다.
* **받는 쪽**(`runtime.simulator_link.SimulatorLink`, `CoreEngine.take_from_simulator`): 코어는 시뮬레이터 단계 하나가 끝날 때마다 그 단계의 메시지를 받아 순번 순서대로 적용한다(이벤트는 `world.emit`으로 번호를 붙이고, 협조 메시지는 `CoordinationLink.apply`). 다른 단계 표시의 메시지는 그 단계를 받을 때까지 남긴다. 틱 사이(교관의 비행장 상태, 세션 시작 때 놓는 점유 출격)의 메시지는 보낸 직후(`SimulationEngine.take_between_ticks`)와 운용 단계 첫머리에 받는다. 협조 메시지를 즉시 반영하던 `CoordinationSender.deliver`와 `CoordinationLink`의 reader는 없앴다.
* **받지 못한 메시지**: 코어가 한 단계의 협조 메시지 하나를 거부해도(`apply_coordination`의 `ValueError`) 시뮬레이터는 그 단계의 메시지에 이미 따라 움직였으므로, 코어는 그 단계의 나머지를 적용한 뒤 처음 거부를 낸다.
* **이벤트 자료**: 이벤트의 `data`는 JSON으로 건너가므로 코어가 번호를 붙인 이벤트의 자료는 세션 로그와 같은 모양이다(튜플은 리스트).
* **아직 한 프로세스라 남는 것**: 코어가 명령을 처리하며 부르는 `on_command_executed`가 시뮬레이터의 상태 이벤트 추적기를 직접 부르고, 거기서 나는 `COMMAND_SUPERSEDED`는 코어 단계 안에서 `world.emit`으로 번호를 받는다. 비행 계획(`DAY_PLAN`, 키 있는 토픽)과 실측 ADS-B에는 자리 표시가 없고 코어의 해당 단계에서 읽는다. 0-6c3c에서 다룬다(명령 대체와 진행은 0-6c3c1).
* **검증**: 골든 e51 대 e44 완전 일치 10/10, 합친 부분 10/10. 새 시험 3개(`runtime/test/test_engine_split.py`: 코어는 한 단계의 메시지를 시뮬레이터가 보낸 순서대로 번호를 붙이고 다른 단계 메시지는 남김, 거부한 협조 메시지가 그 단계의 나머지를 막지 않음, 시뮬레이터는 이벤트를 번호 없이 순번과 함께 보내고 코어가 같은 순서로 번호를 붙임). 전체 시험 724 통과(2 건너뜀), DDS 버스 부분 133 통과. ruff 추가 오류 없음.

#### 0-6c3c: 프로세스 분리 계획 (2026-12-16, 클라우드 VM)

0-6c3b2 뒤에 두 쪽이 아직 서로의 객체를 직접 건드리는 곳을 모두 찾았다. 하나씩 버스 메시지로 바꾸거나 프로세스마다 따로 두고, 조각마다 한 프로세스 골든이 그대로인지 확인한다.

* **c1 명령 진행과 대체**: 코어가 명령을 처리하며 시뮬레이터의 상태 추적기를 직접 부르던 것(`on_command_executed`)과 시뮬레이터가 코어 명령 기록에 넘기던 진행(`apply_command_progress`)을 버스로.
* **c2 코어 상태 메시지**: `CoreState` 사본(이양 상태, MOA 현황판, 출격 단계·배정 MOA·해제 시각·CDCM 판정과 보고 부호, 코어가 가진 비행, 항공기 id와 호출부호, 사용 활주로, STCA 경보)과 비행 목록(`flight_refs`)을 두 번째 전달과 틱 끝에 보내는 키 없는 메시지로. 키 있는 상태 토픽(`FlightStrip`, `MoaState` ...)은 lockstep이 셀 수 없고 틱 끝에만 나가므로 쓰지 않는다. 출발 지점 계산(`departure_geometry_on`)은 시뮬레이터가 자기 복사본으로. **0-6c3c2에서 구현**(아래).
* **c3 SSR 코드와 비행 계획 순서**: 조우 항공기의 SSR 코드를 누가 정할지(사용자에게 여쭘, 2026-12-16: 시뮬레이터가 정함, **0-6c3c3a에서 구현**). 조우 비행 계획은 통과 비행 단계에서 내고 같은 틱 민항 단계에서 띄우므로, 비행 계획에도 틱 안의 자리가 필요하다(`DAY_PLAN`은 키 있는 토픽). **0-6c3c3b에서 구현**(아래).
* **c4 세션 객체 나누기**: 시나리오 객체(코어 `Operations`와 시뮬레이터 몫을 함께 만듦, 결과 판정이 코어 출격 상태를 읽음), 관측 모델(플롯을 내고 같은 호출에서 받음), 실측 ADS-B 경로 표, 리플레이가 코어에 직접 쓰는 것(바람, 활주로, 근무 배치), 교관 화면의 AI 켜기를 프로세스마다 나눈다. 시나리오 객체와 결과 판정은 **0-6c4a에서**, 관측 모델은 **0-6c4b에서**, 리플레이의 바람·활주로와 호스트는 **0-6c4c에서**, ADS-B 경로 표는 **0-6c4d에서 구현**(아래). 리플레이의 근무 배치·결정·명령은 **0-6c5n**에서 코어 쪽 피드로.
* **c5 두 프로세스로 돌리기**: lockstep 왕복 두 번으로 시뮬레이터와 코어를 따로 띄우고, 녹화는 쪽마다 부분 파일을 남겨 `recording.merge`로 합쳐 골든과 비교한다.

#### 0-6c3c1: 명령 진행은 메시지로, 명령 대체는 코어가 (구현과 검증, 2026-12-16, 클라우드 VM)

* **명령 대체는 코어가**: 같은 축의 새 명령이 앞 명령을 대신하는 것은 두 명령을 낸 코어가 안다. 코어(`CoreEngine._supersede`)가 항공기와 축마다 따르고 있는 명령을 기억하고, 새 명령을 기록할 때 앞 명령을 `CANCELLED`로 바꾸고 `COMMAND_SUPERSEDED`를 낸다. 이벤트 자리와 내용은 예전과 같고, 출처만 코어라 녹화 부분 파일에서 코어 쪽에 실린다(합친 로그는 같음). 시뮬레이터가 완료나 취소를 알리면 코어는 그 명령을 더 따르지 않고, 이미 끝난 기록(대체로 취소된 명령)에 늦게 온 진행은 무시한다. 시뮬레이터 없이 코어만 돌려도 `COMMAND_SUPERSEDED`는 코어가 낸다.
* **같은 축을 바꾼 명령**: 시뮬레이터도 같은 항공기·축에서 다른 명령으로 바뀌면 앞 명령을 `CANCELLED`로 알린다. 보통은 코어가 이미 취소한 기록이라 무시되지만, 같은 호출부호가 겹쳐 코어와 시뮬레이터가 다른 항공기를 잡은 경우에도 명령이 열린 채 남지 않게 한다.
* **지시에 그 이벤트**: `ClearanceIssued` 끝에 `@optional Id executed_event`(그 지시를 기록한 `COMMAND_EXECUTED` id)를 더했다. 코어는 명령을 기록한 뒤 지시를 보낸다(`ControlBoundary.issue_clearance`). 시뮬레이터의 상태 추적기는 모의 조종사가 지시를 날릴 때(`StateEventTracker.follow`) 그 이벤트를 상태 변화의 원인으로 삼는다. 날 항공기가 없는 지시는 그때 취소로 알린다. `on_command_executed`와 `CommandRegistry.peek_id`는 없앴다.
* **진행 메시지**: 새 토픽 `atc_v1_command_progress`(`CommandProgress`: 명령 id, 상태, 틱의 자리)로 시뮬레이터가 `EXECUTING`·`COMPLETED`·`CANCELLED`를 이동 단계(`SS_MOTION`)에서 보내고, 코어는 그 단계를 받을 때(`SimulatorLink`) 명령 기록에 반영한다.

* **검증**: 골든 e53 대 e44 완전 일치 10/10, 합친 부분 10/10. 전체 시험 725 통과(2 건너뜀). 새 시험(`runtime/test/test_engine_split.py`: 지시는 자기 `COMMAND_EXECUTED`를 싣고, 명령 대체는 코어 출처이며 앞 명령은 취소, 진행은 이동 단계의 메시지로 와서 명령 기록이 따라감; 코어가 한 단계의 진행도 순서대로 받음). DDS 버스 부분 139 통과. ruff 추가 오류 없음.

#### 0-6c3c2: 코어 상태 사본은 메시지로 (구현과 검증, 2026-12-16, 클라우드 VM)

* **메시지**: 새 토픽 `atc_v1_core_state`(`CoreSnapshot`, 키 없음)에 시뮬레이터가 코어에서 읽는 것을 모두 싣는다. 이양 기록(`HandoffRef`), MOA 현황판(`MoaState`), 출격(`SortieRef`: 단계·배정 MOA·해제 시각·비행 id·이륙 시각·CDCM 판정과 보고 부호), 호출부호(`CallsignRef`), 코어가 가진 비행, 기지마다 사용 활주로 이름(`RunwayRef`), 코어의 마지막 STCA 예측(`StcaPair`), 코어의 비행 목록(`CatalogFlight`·`CatalogLink`, 예전 `flight_refs`)이다. 항공기는 UUID 문자열(`AircraftId`)로 부른다. 두 쪽이 같은 시드와 호출부호, ADS-B 주소로 같은 id를 만든다.
* **보내는 자리**(`CoreStatePoint`): 세션 시작(시뮬레이터가 이미 임무 중인 출격을 놓기 전), 틱 사이(0-6c5d부터 코어가 시뮬레이터의 틱 사이 메시지를 받았을 때만, 받은 즉시), 코어의 명령 처리 뒤, 틱 끝(코어의 관계와 STCA 예측 뒤). 코어(`CoreEngine.send_state`, `runtime/core_state.py`)가 보내고 시뮬레이터(`SimulatorEngine.take_core_state`)가 받아 `CoreView.take`로 사본을 만든다. 0-6c2의 세 곳에 세션 시작을 더했고, 사본에서 코어 객체를 읽는 곳은 없어졌다(`ssr_code_for`만 남음, 0-6c3c3).
* **바뀐 것이 없을 때**: 대부분의 넘김에서 상태가 지난번과 같다(300틱에 바뀐 것 10번). 그래서 코어는 바뀐 것이 없으면 내용 없이 `unchanged`만 보내고 시뮬레이터는 지난 사본을 다시 받은 것으로 한다(시뮬레이터가 적어 둔 MOA·해제 시각도 예전처럼 지운다). 매번 통째로 보냈을 때 틱이 약 세 배 느려졌고, 지금은 약 20% 느리다.
* **출발 지점**: `departure_geometry_on`을 공역과 설정만 쓰는 함수(`operations.runway.departure_geometry`, `aerodrome_for`)로 옮겼다. 시뮬레이터는 사본의 활주로 이름으로 자기가 계산하고, 코어의 `Operations`는 같은 함수를 부른다.
* **체크포인트**: 녹화기가 체크포인트에서 코어 관계를 먼저 새로 만든 뒤(코어 비행 목록 갱신) 코어 상태를 한 번 더 보내고 실제값 관계를 만든다(0-6c5e에서 바뀜: 틱 안에서, 아래). 예전에는 사본의 비행 목록을 처음 읽을 때 찍어서 이 순서가 저절로 맞았다.
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다. 전체 시험 726건 통과, DDS 버스 시험 140건 통과. 새 시험은 코어가 상태를 메시지로 보내고 바뀐 것이 없으면 `unchanged`만 보내는지, 시뮬레이터가 그 사본만으로 읽는지, `CoreView`가 코어 객체에서 부르는 것이 `ssr_code_for`뿐인지 본다. 메시지에 세션이나 보낸 쪽 표시가 없어서 버스 하나에 코어 하나, 시뮬레이터 하나이고, 받는 쪽은 세션 시작 전에 읽기를 시작해야 한다.

#### 0-6c3c3a: SSR 코드는 시뮬레이터가 배정 (구현과 검증, 2026-12-16, 클라우드 VM)

* **결정**: 조우 항공기의 SSR 코드는 시뮬레이터가 정한다(사용자 선택, 2026-12-16). 훈련에서 시뮬레이터는 비행계획 쪽(편성) 역할이므로 대본의 모든 계획에 코드를 준다.
* **배정**: `ExerciseScript`가 자기 `SsrCodes`로 출격(이륙 시각·호출부호 순), 민항(진입 시각·호출부호 순)에 코어와 같은 순서로 코드를 주고 `SortiePlan`·`CivilPlan`의 `ssr_code`에 둔다. 조우는 낼 때 대본에서 코드를 받아 `PlannedFlight.ssr_code`에 싣는다. 하루 계획 메시지(출격)도 코드를 싣는다. 트랜스폰더는 대본의 코드로 응답한다.
* **코어**: 낸 계획의 코드를 받는다(`SsrCodes.adopt`). 블록 밖이거나 특수 코드, 다른 비행의 코드이면 받지 않고 자기 코드를 준다. 시뮬레이터도 같은 규칙으로 같은 코드를 주므로 두 쪽이 어긋나지 않는다. 코어는 예전처럼 세션 시작 때 자기 계획에도 같은 순서로 코드를 준다(출격·민항 계획을 아직 직접 받음, T12).
* **없앤 것**: `CoreView.ssr_code_for`와 `CoreView`가 쥐던 코어 객체. 시뮬레이터가 코어 객체에서 부르는 것은 이제 없다. `Operations.ssr_code_for`는 코어에 직접 더한 계획(시험)용으로 남는다.
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e58). 전체 시험 728건 통과, DDS 버스 시험 146건 통과. 새 시험은 두 쪽 코드가 같은지, 낸 코드를 코어와 트랜스폰더가 쓰는지, 받을 수 없는 코드(다른 비행의 것, 비상 코드, 군 블록)는 두 쪽이 같은 새 코드로 바꾸는지 본다.

#### 0-6c3c3b: 세션 중에 낸 비행계획에 틱 안의 자리 (구현과 검증, 2026-12-16, 클라우드 VM)

* **문제**: 조우 계획은 시뮬레이터의 통과 비행 단계(`SS_TRANSITS`)에서 내고 같은 틱 민항 단계(`SS_CIVIL`)에서 띄운다. 코어는 그 사이에 계획을 받아야 한다. 그런데 계획이 오던 `atc_v1_day_plan`은 호출부호마다 마지막 표본만 남는 키 있는 토픽이라 lockstep이 셀 수 없다. 두 프로세스로 나누면 코어가 계획보다 활성화 협조를 먼저 받을 수 있다.
* **새 토픽**: `atc_v1_flight_plan_filed`(`PlannedFlight`, 키 없음, VOLATILE·KEEP_ALL). `PlannedFlight`에 `@optional SimOrder order`를 끝에 더했다. 시뮬레이터는 출력함(`SimOutbox.file_plan`)으로 계획을 내 이벤트·협조·진행과 같은 순번을 받는다. 코어는 `SimulatorLink.take`가 그 단계의 다른 메시지와 함께 순번대로 계획을 접수한다(`operations.flight_plans.FlightPlans.file`). 코어의 따로 있던 접수 단계(`take_flight_plans`)는 없앴다. 그 자리가 바로 `take(SS_TRANSITS)` 뒤였으므로 순서는 같다.
* **콘솔**: 같은 계획을 콘솔용으로 `atc_v1_day_plan`에도 세우고 세션이 끝나면 거둔다(예전과 같음). 코어는 이제 `atc_v1_day_plan`을 읽지 않는다. 세션 끝에 거두는 일은 버스를 비운 뒤로 옮겨, 열려 있는 콘솔에도 거둔 것이 닿는다.
* **접수 규칙**: 낸 순서대로 접수하고, 이미 있는 호출부호, 군 계획, 경로·고도·속도가 없는 계획은 무시한다. 시뮬레이터 대본도 같은 토픽을 같은 규칙으로 읽는다. 예전의 "한 틱 안에서 마지막 계획", "읽기 전에 거둔 계획은 버림"은 키 있는 토픽의 성질이었으므로 없어졌다(다시 내면 처음 것이 남음).
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e60). 전체 시험 729건 통과, DDS 버스 시험 147건 통과. 새 시험은 통과 비행 단계에서 낸 계획이 같은 틱 민항 단계 전에 코어에 접수되는지, 새 토픽이 키 없는(셀 수 있는) 토픽인지, 낸 순서대로 접수하는지 본다.

#### 0-6c4a: 세션 계획에서 양쪽을 따로 만든다 (구현과 검증, 2026-12-16, 클라우드 VM)

* **문제**: 시나리오가 코어 `Operations`를 만들고, 시뮬레이터 몫(`SimulatedOperations`)은 그 코어 객체에서 계획·정적 자료를 복사해 만들었다. 시뮬레이터가 코어 상태를 읽는 창구(`CoreView`)도 코어 객체를 열쇠로 찾았고(`CoreView.of`), 결과 판정은 코어의 출격 객체 단계를 직접 읽었다. 두 프로세스로 나누면 시뮬레이터 쪽에는 코어 객체가 없다.
* **세션 계획**: 시나리오는 설정과 시드만으로 `SessionPlan`(`scenario/session_plan.py`: 공역, 교육생 직위, 출격, 민항 계획, MOA 지연, 시드, 운영 설정, 바람, 시작 시각, 세션 설정, 하루 계획)을 만든다(`build_plan`). 코어는 `Operations.from_plan`으로 출격·민항 계획·지연·설정의 사본을 받고, 시뮬레이터는 같은 계획에서 자기 대본을 만든다. 서로를 보고 만들지 않으므로 프로세스마다 같은 설정에서 같은 계획을 만들 수 있다. 같은 호출부호의 출격이 둘이면 계획을 만들 때 거부한다.
* **창구**: `CoreView`는 시뮬레이터 몫이 하나 갖는다(`SimulatedOperations.core`, `SimulatorEngine.core_view`). 모의 조종사, 분리 평가, 점수, 교관 화면, 실제 세계 관계 그래프는 이 창구만 읽는다. 시뮬레이터 쪽 코드(`sim/engine.py`, `sim/operations.py`, `sim/pilot.py`, `sim/core_view.py`, `TruthRelationships`)에는 `world.operations`(코어 객체)를 읽는 곳이 없다.
* **결과 판정**: WAO 시나리오의 끝남·결과는 시뮬레이터 대본의 출격과 코어 상태 사본의 단계로 판정한다(`BaseScenario.bind_simulator`로 시뮬레이터 몫을 받음). 판정 시점은 틱 끝 사본을 받은 뒤라 예전과 같은 값이다. 코어의 `all_sorties_done`은 없앴다.
* **남은 것(c4)**: 관측 모델(플롯 생성과 추적기가 한 호출), ADS-B 경로 표(코어가 시뮬레이터의 실측 교통 객체에서 받음), 리플레이가 코어에 직접 쓰는 것, 교관 화면의 AI 켜기. 시뮬레이터 호스트(`sim/host.py`)는 아직 코어 객체에서 AI 에이전트와 기록 머리말을 만든다.
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e61). 전체 시험 730건 통과. 새 시험은 양쪽이 같은 계획에서 만들어지는지, 코어가 바꾼 출격이 계획에 닿지 않는지, 결과가 코어 상태 사본이 올 때에만 바뀌는지 본다.

#### 0-6c4b: 관측 모델을 두 호출로 (구현과 검증, 2026-12-16, 클라우드 VM)

* **문제**: 레이더망 관측 모델(`RadarNetworkObservationModel.observe`)은 한 호출에서 레이더 사이트의 플롯을 만들어 버스에 내고(시뮬레이터 몫), 같은 호출에서 그 플롯을 받아 추적기를 갱신하고 그림을 만들었다(코어 몫). 두 프로세스로 나누면 플롯을 내는 쪽과 받는 쪽이 다르다.
* **두 호출**: `publish_plots(truth, time)`는 생성기의 `PlotBatch`를 PLOTS 토픽에 낸다. `track(truth, time)`는 플롯을 받아 추적기를 갱신하고 그림을 만든다(truth는 비행계획 없는 시나리오의 T1 경로에만 읽음). `observe`는 둘을 차례로 불러, 엔진 없이 쓰는 모델과 시험에 그대로 남는다. 완전 관측 모델(`PerfectObservationModel`)도 같은 두 호출을 갖는다(플롯 없음, `track`은 실제값).
* **틱 순서**: 관측 단계에서 조정자가 시뮬레이터에 플롯을 내게 하고(`SimulatorEngine.publish_plots`), 이어서 코어 쪽 모델의 `track`을 부른다. 두 호출 사이에 다른 일이 없으므로 생성·전달·추적 순서는 예전과 같다(0-6c5q부터는 사이에 `PHASE_INPUT_COMPLETE`와 코어의 운영 단계·권한·근무·입력이 오지만, 플롯은 시뮬레이터 세계만 읽고 `track`은 예전 자리다).
* **남은 것(c4)**: ADS-B 경로 표(코어가 시뮬레이터의 실측 교통 객체에서 받음), 리플레이가 코어에 직접 쓰는 것(바람, 활주로, 근무 배치), 시뮬레이터 호스트(`sim/host.py`)가 코어 객체에서 만드는 AI 에이전트(교관 화면의 AI 켜기)와 기록 머리말. 관측 모델 객체 자체는 아직 두 쪽이 하나를 함께 쓴다(c5에서 프로세스마다 하나).
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e63). 전체 시험 732건 통과, DDS 버스 시험 150건 통과. 새 시험은 플롯을 시뮬레이터가 내고 그림은 코어가 만드는지(코어 쪽 호출만으로는 플롯이 생기지 않는지) 본다.

#### 0-6c4c: 리플레이의 교관 입력과 호스트는 시뮬레이터 쪽으로 (구현과 검증, 2026-12-16, 클라우드 VM)

* **문제**: 실시간에는 교관이 바꾼 활주로·바람을 시뮬레이터가 협조 메시지로 코어에 알리지만(0-6b3d), 리플레이는 기록된 바람·활주로를 코어 `Operations.set_wind`·`set_active_runway`에 직접 썼다. 시뮬레이터 호스트(`sim/host.py`)는 교관 화면의 AI WAO(`RuleBasedWAO`)와 녹화 머리말(교육생 직위, 세션 설정)을 코어 객체에서 만들었다.
* **교관 입력**: 두 협조 메시지를 `SimulatedOperations.instructor_runway`·`instructor_wind`로 모았다. 호스트와 리플레이가 같은 길로 보내고 바로 `take_between_ticks`로 코어가 받는다. 콘솔 값의 정규화(풍향 `% 360`, 풍속 0 이상)는 호스트가 하고, 리플레이는 기록된 값을 그대로 보낸다(기록된 360.0은 360.0으로 남음).
* **호스트**: AI WAO와 녹화 머리말은 세션 계획(`SimulatorHost.plan`)에서 만들고, 교관의 기지 확인은 시뮬레이터 쪽 공역으로 한다. 호스트의 `operations`(코어 객체)는 시험과 한 프로세스 화면이 읽는 데에만 남는다. 리플레이가 고정점을 찾는 것도 세션 계획의 공역으로 한다(0-6c5n부터 코어 운영의 공역, 0-6c5o부터 코어가 `SessionInfo`로 다시 만든 계획의 것).
* **남은 것(c4)**: ADS-B 경로 표(코어가 시뮬레이터의 실측 교통 객체에서 받음, 사용자에게 여쭘), 리플레이의 근무 배치·결정·명령은 콘솔 입력처럼 코어에 넣는다(c5에서 버스로; 0-6c5n에서 코어 쪽 피드가 로그에서 직접 넣는 것으로 바뀜). 관측 모델 객체는 아직 두 쪽이 하나를 함께 쓴다.
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e64). 전체 시험 733건 통과, DDS 버스 시험 151건 통과. 새 시험은 교관 바람이 시뮬레이터를 거쳐 받은 뒤에만 코어에 닿는지, 리플레이와 호스트가 코어 객체에 직접 쓰지 않는지 본다.

#### 0-6c4d: 코어가 실측 비행의 경로를 직접 조회한다 (구현과 검증, 2026-12-16, 클라우드 VM)

* **결정**: 실측 민항기의 출발·도착 공항은 코어가 자기 경로 조회(`traffic.routes.RouteLookup`, adsb.lol 경로 데이터베이스)로 직접 얻는다(사용자 선택, 2026-12-16). 실제 관제 시스템처럼 코어가 비행 정보를 스스로 조회하고, ADS-B 메시지(`AdsbBatch`)는 실제 ADS-B가 싣는 내용 그대로 둔다. 같은 호출부호를 시뮬레이터(실제값 기록용)와 코어가 따로 묻는다.
* **구현**: 코어 엔진이 경로 조회를 갖고(`CoreEngine.route_lookup`, `SimulationEngine(route_lookup=…)`), 세션을 묶을 때마다 코어의 ADS-B 비행(`operations.adsb`)에 붙인다. 시나리오는 더 이상 시뮬레이터의 실측 교통 객체에서 경로 표를 꺼내 코어에 넘기지 않는다(`Operations.from_plan`의 `adsb_routes` 없앰). 시뮬레이터 호스트는 실측 교통(LIVE)일 때 조회를 둘 만들어 하나는 실측 교통에, 하나는 코어에 주고 세션과 함께 켜고 끈다. 리플레이는 예전처럼 경로 조회 없이 돈다.
* **남은 것(c4)**: 리플레이의 근무 배치·결정·명령은 콘솔 입력처럼 코어에 넣는다(c5에서 버스로; 0-6c5n에서 코어 쪽 피드가 로그에서 직접 넣는 것으로 바뀜). 관측 모델 객체는 아직 두 쪽이 하나를 함께 쓴다(c5에서 프로세스마다 하나).

#### 0-6c5: 두 프로세스로 나누기 계획 (2026-12-16, 클라우드 VM)

0-6c4 뒤에도 한 프로세스라서 두 쪽이 함께 쓰는 것을 모두 찾았다. 조각마다 한 프로세스 골든이 그대로인지 확인하며 하나씩 나눈다.

* **실제값을 읽는 코어 경로**: 비행계획 없는 세션의 실제값 다리(T1·T9·T16)와 STCA 실제값 비교는 한 프로세스 전용으로 남긴다. 세션의 코어는 실제값을 받지 않는다. **0-6c5a에서 구현**(아래).
* **엔진을 넘기는 곳**: 관계 그래프에 조정자 대신 그 쪽 엔진을 넘긴다(0-6c5a). 틱 결과는 쪽마다 따로(**0-6c5f에서 구현**), 점수는 이벤트 메시지에서(**0-6c5g에서 구현**; 시뮬레이터 이벤트의 id를 시뮬레이터가 알도록 이벤트에 순번을 다시 싣는 것은 **0-6c5h에서 구현**), 검사점의 관계 갱신은 코어 2단계 안으로(**0-6c5e에서 구현**).
* **함께 쓰는 객체**: `World`(코어: 운영·목록·관계·이벤트, 시뮬레이터: 항공기·상태·실제값 관계), 관측 모델 객체(플롯 생성기와 추적기), 시계(조정자만 돌림; 0-6c5u부터 `split_core`의 코어는 시뮬레이터 표시로 맞추는 자기 시계), 시나리오 초기화(코어 `Operations`와 시뮬레이터 몫을 함께 만듦), 녹화기(두 부분을 바로 합침)를 쪽마다 하나씩으로. `World`와 시나리오 초기화는 **0-6c5b에서**, 관측 모델은 **0-6c5c에서 구현**(아래).
* **세션 시작·재설정·끝과 틱 사이 입력**: 시작 때의 왕복, 정지 중 교관 입력(둘 다 틱 사이 왕복, **0-6c5p에서 구현**), `bus.clear()`(프로세스 안에서만), 세션 끝 판정.
* **lockstep**: 지금 한 틱에 코어 → 시뮬레이터 전달이 세 번(`CSP_OPERATIONS`, `CSP_COMMANDS`와 허가, `CSP_TICK_END`와 이벤트)이다. `CSP_OPERATIONS`는 틱 사이 입력 뒤에만 바뀐다(WAO1 1500틱에 한 번). 표시(`TickPhase`)는 둘뿐이고, 부품들이 버스에 직접 내므로 lockstep이 세지 못한다. 버스 앞에 세는 층을 두고 틱 중간 표시를 더한다. 틱 중간 표시는 **0-6c5l에서 더했고**, 세는 층과 네 표시의 수는 **0-6c5m에서 구현했다**. 틱마다의 `CSP_OPERATIONS`는 **0-6c5d에서 없앴다**(아래).
* **조정자를 쪽마다의 호출로**: 틱의 운영 단계를 쪽마다 한 번에 부른다(**0-6c5i에서 구현**), 비행 단계도(**0-6c5j에서 구현**), 틱 끝 단계도(**0-6c5k에서 구현**). 틱 순서를 두 프로세스의 순서로(**0-6c5q에서 구현**). 코어의 틱 두 몫을 조정자 밖으로(**0-6c5r에서 구현**). 표시가 센 만큼만 코어에 내주는 문(**0-6c5s에서 구현**). 버스의 표시로 도는 코어 쪽(**0-6c5t에서 구현**). 코어 프로세스의 조립(**0-6c5u에서 구현**). 코어 표시가 센 만큼만 시뮬레이터에 내주는 문(**0-6c5v에서 구현**). 세션을 닫는 표시가 세션 알림을 함께 싣기(**0-6c5w에서 구현**). 코어가 DDS에 자기 참가자로 붙기(**0-6c5x에서 구현**). 교관의 AI 켜기·끄기를 틱 사이 왕복으로 코어에 전하기(**0-6c5y에서 구현**). 코어 안 에이전트의 판단 이유를 따로 보내기(**0-6c5z에서 구현**). 코어가 세션 알림으로 AI 에이전트를 스스로 만들기(**0-6c6a에서 구현**). 코어가 세션 알림으로 녹화 여부와 검사점 틱을 정하기(**0-6c6b에서 구현**). 세션 알림으로 코어 시계의 틱 빈도를 맞추기(**0-6c6c에서 구현**). 코어가 자기 세션의 끝을 스스로 처리하기(**0-6c6d에서 구현**). 코어를 자기 프로세스로 띄우고 시뮬레이터가 기다리기(**0-6c6e에서 구현**). 따로 띄운 코어가 세션 기록의 자기 부분을 쓰기(**0-6c6f에서 구현**).
* **마지막 조각**: 코어 프로세스 진입점(**0-6c6e에서 구현**, `python -m corehost`; 세션 계획은 `SessionInfo`로 다시 만듦, **0-6c5o에서 구현**; 리플레이면 코어 쪽 피드 `CoreInputFeed`를 함께 돌림, 0-6c5n), 시뮬레이터가 틱을 몰고, 쪽마다 녹화 부분을 남겨 `recording.merge`로 합친 뒤 골든과 비교한다(쪽마다 기록 부분을 쓰는 것은 **0-6c6f에서 구현**).

#### 0-6c5a: 세션의 코어는 실제값을 받지 않는다 (구현과 검증, 2026-12-16, 클라우드 VM)

* **실제값**: 조정자는 실제 분리 상실을 코어 STCA에 비행계획 없는 세션이나 STCA 실제값 비교일 때만 넘긴다(`CoreEngine.reads_ground_truth`, T16). 그런 실행은 한 프로세스 전용이다. 세션의 코어는 그 값을 쓰지 않았으므로 결과는 같다.
* **관계 그래프**: 코어 관계는 코어 엔진을, 실제값 관계는 시뮬레이터 엔진을 받는다(조정자를 받지 않음). 시뮬레이터 엔진도 세션 시계를 갖는다(`SimulatorEngine.clock`, 한 프로세스에서는 조정자가 돌림).
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e66). 전체 시험 735건 통과, DDS 버스 시험 153건 통과. 새 시험은 실제값에 분리 상실이 있어도 세션의 코어 STCA가 받지 않는지, 비행계획 없는 세션과 TRUTH 비교만 실제값을 읽는지, 두 관계 그래프가 각자 자기 쪽 엔진을 받는지 본다.

#### 0-6c5b: 세션의 코어는 자기 World를 갖는다 (구현과 검증, 2026-12-16, 클라우드 VM)

* **두 World**: 세션 시나리오(`builds_session_plan`)면 조정자가 코어 몫의 `World`를 따로 만든다(`SimulationEngine.core_world`). 코어의 운영(`Operations`)·목록·코어 관계·도메인 이벤트는 코어 World에, 항공기·상태·실제값 관계는 시뮬레이터 World(`SimulationEngine.world`)에 있다. 운영 단계도 쪽마다 자기 World로 부른다. 비행계획 없는 실행은 예전처럼 한 World를 함께 쓴다(한 프로세스 전용).
* **세션 계획**: 시나리오는 계획만 만들고 `world.operations`에 손대지 않는다. 코어가 계획에서 자기 운영을 만든다(`CoreEngine.open_session`), 시뮬레이터는 예전처럼 같은 계획에서 자기 몫을 만든다.
* **실제값 다리**: 세션의 코어는 시뮬레이터 World를 `CoreEngine.truth`로만 보고, 실제값을 읽는 실행(`reads_ground_truth`, STCA 실제값 비교)에서만 읽는다. 비행계획 없는 실행은 World를 함께 쓰므로 명령 검증(T8)과 통제 경계의 표지가 그것을 코어 World로 읽는다. 그래서 세션에서 비행계획 없는 항공기의 STCA 표지는 호출부호 대신 항적 번호(앞 8자리)다(T9). 실제 세션의 항공기는 모두 비행계획이나 ADS-B 호출부호가 있다.
* **바뀐 읽는 쪽**: 코어 운영은 `engine.operations`, 코어 목록·관계·이벤트는 `engine.core_world`로 읽는다(녹화 부분, 리플레이, 호스트, 데이터셋, 시험).
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e67). 전체 시험 737건 통과, DDS 버스 시험 154건 통과. 새 시험은 세션의 코어 World에 항공기가 없고 운영이 코어 World에만 있는지, 재설정 뒤에도 그대로인지, 시나리오가 `world.operations`에 손대지 않는지, 비행계획 없는 실행만 World를 함께 쓰는지 본다. 세션 계획을 만들면서 `builds_session_plan`을 밝히지 않은 시나리오는 시작할 때 거부한다.

#### 0-6c5c: 관측 모델은 쪽마다 하나씩 (구현과 검증, 2026-12-16, 클라우드 VM)

* **두 반쪽**: 레이더 관측 모델이 쪽마다 하나씩이다. 시뮬레이터 몫(`RadarPlotting`)은 플롯 생성기로 모의 항공기의 플롯을 버스에 내고, 레이더 사이트를 알리며(`SensorStatus`), 트랜스폰더 코드와 Mode S 주소, 사이트 탐지 기하와 마지막 플롯(콘솔의 항적 이력)을 갖는다. 코어 몫(`RadarPicture`)은 버스의 플롯을 추적기로 받아 시스템 항적을 만들고, 비행자료로 비행마다 관측을 만든다.
* **사이트**: 코어 추적기는 사이트를 시뮬레이터 생성기에서 받지 않고 같은 사이트 기록에서 만든다(`operations.radar_sites.sensor_statuses`, SAC·SIC 규칙도 그 모듈에). 시뮬레이터가 알리는 `SensorStatus`도 같은 함수로 만든다.
* **엔진**: 조정자는 시뮬레이터 몫으로 플롯·트랜스폰더를, 코어 몫으로 비행자료·항적을 부르고, 쪽마다 자기 반쪽을 버스에 붙이고 뗀다(`SimulationEngine.observation_plotting`·`observation_picture`). `RadarNetworkObservationModel`은 두 반쪽을 묶는 파사드로 남아 시나리오(사이트)와 엔진 없이 쓰는 모델·시험에 예전 API를 준다.
* **실제값 다리**: 비행계획 없는 실행에서 항적을 그 항공기로 보는 T1(Mode S 주소 → 모의 항공기)은 파사드가 한 프로세스에서만 코어 몫에 건넨다.
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e69). 전체 시험 738건 통과, DDS 버스 시험 156건 통과. 새 시험은 엔진의 두 반쪽이 각자 자기 쪽 객체인지, 코어 추적기가 사이트 기록만으로 시뮬레이터가 알린 사이트와 같은 사이트를 아는지, 코어 몫이 생성기를, 시뮬레이터 몫이 추적기를 쓰지 않는지, 코어 몫이 버스로 온 플롯으로 항적을 만드는지 본다.

#### 0-6c5d: 틱 사이 주고받기 (구현과 검증, 2026-12-16, 클라우드 VM)

* **틱마다 두 번**: 코어가 틱마다 보내던 `CSP_OPERATIONS` 사본을 없앴다. 지난 틱 끝(`CSP_TICK_END`) 뒤 코어 상태를 바꾸는 것은 시뮬레이터가 틱 사이에 보낸 메시지(세션 시작 때 임무 중인 출격, 교관의 활주로와 바람)뿐이다. 그래서 틱 안의 전달은 `CSP_COMMANDS`와 `CSP_TICK_END` 두 번이다(사용자 결정 "왕복 두 번").
* **틱 사이**: 코어가 틱 사이 메시지를 받으면(`CoreEngine.take_between_ticks`) 받은 것이 있을 때만 바로 자기 상태(`CSP_OPERATIONS`)로 답하고 시뮬레이터가 그 사본을 받는다. 받은 메시지 하나를 거절해도(ValueError) 나머지는 적용됐으므로 상태는 보낸 뒤 오류를 올린다. 틱 시작에서도 같은 호출로 아직 받지 않은 틱 사이 메시지를 받는다(받은 것이 없으면 아무것도 보내지 않음). `SimulatorLink.taken`이 받은 메시지 수를 센다.
* **세션 시작**: 예전처럼 `CSP_START` 사본, 시뮬레이터의 시작 배치, 틱 사이 주고받기 순서다. 시작 배치가 있으면 그 답이 첫 틱 전에 간다.
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e70). 전체 시험 739건 통과, DDS 버스 시험 157건 통과. 새 시험은 틱마다 사본이 두 번뿐인지, 아무것도 받지 않은 틱 사이 호출은 답하지 않는지, 교관의 바람이 활주로를 바꾸면 그 자리에서 한 번 답하고 시뮬레이터 사본이 바로 따라오는지 본다.

#### 0-6c5e: 검사점은 쪽마다 자기 엔진에서 (구현과 검증, 2026-12-16, 클라우드 VM)

* **관계 갱신**: 녹화기가 이번 틱 끝에 검사점을 남길 때(`checkpoint_due`, 두 부분이 같은 주기) 조정자가 틱 안에서 두 관계 그래프를 이번 틱으로 맞춘다. 코어 그래프는 틱 끝 상태(`CSP_TICK_END`)를 보내기 전에, 실제값 그래프는 시뮬레이터가 그 사본을 받은 뒤에. 전에는 실제값 검사점이 코어 그래프를 고치고 코어 상태를 한 번 더 보냈다. 이제 검사점 틱에도 코어 사본은 두 번이다.
* **검사점 부분**: 코어 부분의 검사점과 목록(`core_checkpoint`, `catalog_record`)은 코어 엔진에서, 실제값 부분의 검사점(`truth_checkpoint`)은 시뮬레이터 엔진에서 만든다. `recording/parts.py`는 조정자도 상대 쪽 엔진도 읽지 않는다.
* **리플레이 비교**: 녹화기 없이 도는 리플레이가 기록된 검사점과 비교할 때는(`checkpoint_record`) 조정자가 틱 밖에서 같은 갱신을 한다(`SimulationEngine.refresh_relationships`).
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e71). 전체 시험 740건 통과, DDS 버스 시험 158건 통과. 새 시험은 검사점 틱에도 코어 사본이 두 번뿐인지, 실제값 검사점에 실제값 관계가 있는지, 녹화 부분 모듈이 상대 쪽을 읽지 않는지 본다.

#### 0-6c5f: 틱 결과는 쪽마다 (구현과 검증, 2026-12-16, 클라우드 VM)

* **무엇이 바뀌었나**: 틱 결과(`SimulationStepResult`)를 조정자가 한 번에 만들던 것을 쪽마다 만든다. 코어 엔진의 `step_result`는 `CoreStepResult`(코어 이벤트, 명령 결과, 코어가 보인 공중상황, 비행계획 있는 세션을 녹화할 때 코어 비행자료)를, 시뮬레이터 엔진의 `step_result`는 `TruthStepResult`(시뮬레이터 이벤트, 분리 위반, 모든 항공기의 실제 상태, 비행계획 있는 세션을 녹화할 때 모의 자료, 점수, 시나리오 결과)를 만든다. 둘 다 틱 번호와 시각을 갖는다. 조정자는 `SimulationStepResult.join`으로 합쳐 화면·에이전트·시험이 읽던 결과를 그대로 내고, 두 부분을 `core`와 `truth`로 붙인다.
* **녹화**: `SessionRecorder`는 코어 부분 녹화기에 `step.core`를, 실제값 부분 녹화기에 `step.truth`를 넘긴다. 두 부분 모두 시각을 부분 결과의 `time`에서 읽는다(실제값 부분은 공중상황(`observation`)을 볼 수 없으므로. 공중상황 시각과 같은 시계). 실제값 부분의 모의 자료가 비어 있을 때 예전에는 공중상황의 코어 자료로 채웠는데, 이제 채우지 않는다. 녹화 중인 세션에 모의 항공기가 하나도 없고 추적기에 남은 항적만 있으면 실제값 레이더 기록에 그 항적의 호출부호(`callsigns`)가 빠진다(골든 10건에는 없음). 손으로 만든 결과(부분이 없음)는 예전처럼 통째로 넘긴다. 병합 로그의 이벤트 순서는 합친 결과의 이벤트 순서 그대로다.
* **아직 경계를 넘는 것**: 이벤트를 나누는 기준은 이벤트의 출처(`origin`)이고, 시뮬레이터 이벤트도 아직 코어가 번호를 매긴 목록에서 골라냈다(0-6c5h부터 세션에서는 EVENTS로 돌려받은 자기 이벤트). 시뮬레이터 이벤트가 버스(EVENTS)로 순번을 싣고 오는 것은 0-6c5h, 점수를 그 메시지에서 매기는 것은 0-6c5g. 모의 자료(`simulated_track_info`)의 형식은 코어의 `TrackInfo`를 빌려 쓴다.
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e72). 전체 시험 741건 통과, DDS 버스 시험 159건 통과. 새 시험은 두 부분 녹화기가 각각 자기 쪽 부분 결과만 받는지, 코어 부분에 시뮬레이터 이벤트가 없고 실제값 부분에는 시뮬레이터 이벤트만 있는지, 합친 결과의 이벤트가 두 부분의 이벤트와 같은지 본다.

#### 0-6c5g: 점수는 코어가 버스로 보낸 이벤트에서 (구현과 검증, 2026-12-16, 클라우드 VM)

* **무엇이 바뀌었나**: 시뮬레이터의 점수(`SimulatorEngine.score`)가 코어 World에서 꺼낸 이벤트 객체 대신, 코어가 그 틱에 `atc_v1_events`로 보낸 메시지를 읽는다(`take_core_events`, 메시지를 `runtime.event_stream.event_of`로 다시 이벤트로). 점수가 보는 것은 코어의 일(이양 인수, CDCM, CDCM 지연, 거부된 명령)이고, 모두 메시지의 `data_json`에 그대로 실린다.
* **읽는 때**: 시뮬레이터는 세션이 시작될 때(`bind_operations`) 이 토픽을 읽기 시작하고, 시작하자마자 한 번 비운다(DDS에서 이 토픽은 TRANSIENT_LOCAL이라 세션보다 오래 사는 버스에서는 새 읽기에 지난 세션의 마지막 이벤트들이 온다. 새 세션의 코어는 첫 틱 전에는 보내지 않는다. 다른 프로세스의 코어라면 이 이력이 늦게 올 수 있어 프로세스를 나눌 때 다시 본다), 비행계획이 없는 실행은 읽지 않는다(그때 점수는 분리 위반만 본다). 점수를 끈 세션도 메시지는 틱마다 비운다. 코어는 읽는 쪽이 있어야 이벤트를 메시지로 만드므로 이제 세션에서는 늘 만든다(골든 기록 시간은 눈에 띄게 늘지 않음).
* **아직 남은 것**: 이 메시지에는 시뮬레이터 이벤트도 섞여 있지만 어느 것이 자기 것인지 표시가 없다. 시뮬레이터가 자기 이벤트의 id를 알려면 코어가 받은 순번(`SimOrder`)을 다시 실어야 한다(0-6c5h에서 구현).
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e73). 전체 시험 743건 통과, DDS 버스 시험 161건 통과. 새 시험은 코어가 보낸 이벤트를 시뮬레이터가 같은 틱에 모두 읽는지, 코어가 만들지 않은 이벤트라도 버스에 있으면 점수에 들어가는지, 세션이 아니면 읽지 않는지, DDS 버스에서 다시 시작한 세션이 지난 세션의 이벤트를 읽지 않는지 본다.

#### 0-6c5h: 시뮬레이터 이벤트의 번호를 버스로 돌려받는다 (구현과 검증, 2026-12-16, 클라우드 VM)

* **무엇이 바뀌었나**: 코어가 시뮬레이터 이벤트에 번호를 매길 때 그 이벤트가 온 자리(`SimOrder`의 단계와 순번)를 이벤트에 남기고(`SimEvent.order`, 로그에는 쓰지 않음), `atc_v1_events`로 내보낼 때 메시지의 `order`에 그대로 싣는다. 코어 자기 이벤트의 메시지에는 `order`가 없다. 그래서 EVENTS를 읽는 쪽은 어느 이벤트가 시뮬레이터 것인지 안다(`event_of`가 출처를 `order`로 정함).
* **시뮬레이터 쪽**: 세션에서 시뮬레이터의 보낼 곳(`SimOutbox.sent`)이 보낸 이벤트를 순번별로 들고 있다가, 같은 순번의 EVENTS 메시지가 오면 코어가 준 id를 그 이벤트에 적는다(`take_core_events`). 틱 결과의 실제값 부분(`TruthStepResult.events`)은 이제 코어가 번호를 매긴 목록에서 골라낸 것이 아니라 시뮬레이터가 보낸 바로 그 이벤트들이고, 순서는 코어가 번호를 매긴 순서다. 틱 사이에 보낸 이벤트는 다음 틱 끝에 번호를 돌려받으므로 그때 들어간다. 순번은 보낼 곳마다 1부터 다시 세므로(세션마다 새 시뮬레이터), 순번이 같아도 단계와 종류(`kind`)까지 같아야 자기 이벤트로 본다. 다른 세션의 DDS 이력이 늦게 오는 경우를 막는 것이고, 프로세스를 나눌 때 다시 본다. 이벤트의 출처는 코어 메시지의 것(`sim`)으로 맞춘다. 비행계획 없는 실행(한 프로세스뿐)은 예전처럼 합친 목록에서 고른다.
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e74, 리뷰 반영 뒤 e75). 전체 시험 744건 통과, DDS 버스 시험 162건 통과. 새 시험은 시뮬레이터 이벤트의 EVENTS 메시지에만 `order`가 있는지, 실제값 부분의 이벤트가 시뮬레이터가 보낸 바로 그 객체이고 id와 순서가 합친 결과와 같은지, 번호를 기다리는 이벤트가 남지 않는지 본다.

#### 0-6c5i: 운영 단계는 쪽마다 한 번에 부른다 (구현과 검증, 2026-12-16, 클라우드 VM)

* **무엇이 바뀌었나**: 틱의 운영 단계(16.2)를 조정자가 코어와 시뮬레이터 단계를 번갈아 부르던 것을 쪽마다 한 번씩 부른다. 코어가 틱을 시작하고(`CoreEngine.begin_operations`) 틱 사이 메시지를 받은 뒤(0-6c5d와 같음), 시뮬레이터가 자기 네 단계(출격·통과·민항·보고)를 모두 돌리고(`SimulatorEngine.run_operations`), 그다음 코어가 자기 단계를 돌리며 시뮬레이터 각 단계의 메시지를 그 단계 자리에서 받는다(`CoreEngine.run_operations`: 예약 → SS_LAUNCH → CDCM 검토 → SS_TRANSITS → SS_CIVIL → ADS-B → SS_REPORT). 0-6c3b2·0-6c3c3b에 적은 번갈아 부르는 순서를 대신한다.
* **왜 같은가**: 시뮬레이터의 운영 단계는 코어를 사본(`CoreView`)으로만 읽고, 그 사본은 이 단계 안에서 바뀌지 않는다. 이 단계에서 시뮬레이터가 읽는 토픽은 자기가 보낸 비행계획(`FLIGHT_PLAN_FILED`)뿐이다. ADS-B는 SS_CIVIL에서만 나가므로 코어가 읽는 것도 같다. 메시지마다 단계가 실려 있어 코어가 번호를 매기는 순서가 예전과 같다.
* **달라지는 경우**: 코어가 어떤 단계의 조정 메시지를 거부하면(ValueError) 예전에는 그 틱의 뒤 시뮬레이터 단계가 돌지 않았는데, 이제 시뮬레이터 단계는 모두 돈 뒤이고 남은 단계의 메시지는 다음 틱에 그 자리에서 받는다(두 프로세스와 같은 모양. 골든·시험에는 없음).
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e76). 전체 시험 744건 통과, DDS 버스 시험 162건 통과. 조우 비행계획 시험은 코어가 SS_TRANSITS 자리에서 계획을 받고 그 전에는 없는지 보도록 고쳤다.

#### 0-6c5j: 비행 단계도 쪽마다 한 번에 부른다 (구현과 검증, 2026-12-16, 클라우드 VM)

* **무엇이 바뀌었나**: 코어가 명령을 처리하고 상태와 허가를 넘긴 뒤(`CSP_COMMANDS`), 시뮬레이터가 비행 단계를 한 번에 돌린다(`SimulatorEngine.fly`: 코어 상태 받기, 허가 비행, 유도와 운동, 상태 변화 이벤트와 허가 진행(SS_MOTION), 분리 위반(SS_SEPARATION)). 그다음 코어가 두 단계의 메시지를 차례로 받는다(`CoreEngine.take_flight`). 예전에는 SS_MOTION을 받은 뒤에 분리 위반을 셌다.
* **왜 같은가**: 분리 위반 평가는 모의 세계의 항공기와 시뮬레이터의 코어 사본(`CoreView`, 무장 통제 짝)만 읽는다. 코어가 SS_MOTION을 받을 때 바뀌는 것(이벤트 번호, 명령 기록, 따르는 허가)은 시뮬레이터가 읽지 않는다. 메시지마다 단계와 순번이 있어 코어는 여전히 SS_MOTION 이벤트에 먼저 번호를 매긴다.
* **달라지는 경우**: 코어가 SS_MOTION 메시지를 거부하면(ValueError) 분리 위반 평가는 이미 돈 뒤다. 그 단계에는 순서 없는 조정 메시지만 거부될 수 있는데 시뮬레이터는 늘 순서를 실으므로 실제로는 없다.
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e77). 전체 시험 744건 통과, DDS 버스 시험 162건 통과.

#### 0-6c5k: 틱 끝 단계도 쪽마다 한 번에 부른다 (구현과 검증, 2026-12-16, 클라우드 VM)

* **무엇이 바뀌었나**: 틱 끝을 쪽마다 한 번에 부른다. 코어(`CoreEngine.end_tick`)가 관계를 갱신하고(검사점이면 이 틱까지), 상태를 넘기고(`CSP_TICK_END`), 비행자료를 낸 뒤, 조정자가 코어 이벤트를 EVENTS로 낸다. 그다음 시뮬레이터(`SimulatorEngine.end_tick`)가 그 상태를 받아 실제값 관계를 갱신하고(검사점이면 이 틱까지), EVENTS를 읽어 점수를 매기고(점수를 끄면 없음), 시나리오 결과와 함께 돌려준다. 예전에는 시뮬레이터가 `CSP_TICK_END` 바로 뒤에 상태를 받고 실제값 관계를 갱신한 다음 코어가 비행자료와 이벤트를 냈다.
* **왜 같은가**: 상태 메시지는 `send_state`에서 이미 복사본이 되어 나가므로 그 뒤의 비행자료·이벤트가 바꾸지 못한다. 실제값 관계는 시뮬레이터의 코어 사본, 모의 항공기, 자기 공역과 분리 위반만 읽는다. 비행자료가 바꾸는 것은 코어 쪽뿐이고 시뮬레이터는 그 토픽들을 읽지 않는다. 시뮬레이터의 틱 끝은 버스에 아무것도 내지 않으므로 버스의 순서(코어 상태 → 비행자료 → 이벤트 → 틱 표시)도 같다. 비행계획 없는 실행에서는 시뮬레이터 쪽이 모두 바로 돌아온다. 검사점 여부는 두 쪽에 앞서 한 번 읽는다.
* **달라지는 경우**: 비행자료나 이벤트를 내다가 예외가 나면 예전과 달리 시뮬레이터는 그 틱 끝 상태를 받지 않고 실제값 관계도 갱신하지 않는다(골든·시험에는 없음).
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e78). 전체 시험 744건 통과, DDS 버스 시험 162건 통과.

#### 0-6c5l: 틱 중간 표시 두 단계 (구현과 검증, 2026-12-17, 클라우드 VM)

* **결정**: 한 틱의 왕복 두 번(사용자 결정 "왕복 두 번") 가운데 틱 중간의 두 전달을 알리는 방법으로, 기존 메시지에 수를 싣는 대신 `TickPhase`에 새 값을 더한다(사용자 결정 2026-12-17 "새 표시 단계 추가").
* **무엇이 바뀌었나**: `TickPhase` 끝에 `PHASE_COMMANDS_DONE`(2), `PHASE_FLIGHT_DONE`(3)을 더했다(옛 값 0·1은 그대로). idlc가 없어 생성 코드는 손으로 고쳤고, 왕복 검사(`interfaces/check_roundtrip.py`)에 `TimeSync` 견본을 더했다. 엔진은 틱마다 네 표시를 낸다: 결정 뒤 `PHASE_INPUT_COMPLETE`(sim), 허가와 `CSP_COMMANDS` 상태 뒤 `PHASE_COMMANDS_DONE`(core), `SimulatorEngine.fly`의 시뮬레이터 이벤트·명령 진행 뒤 코어가 받기 전에 `PHASE_FLIGHT_DONE`(sim), 마지막에 `PHASE_TICK_DONE`(core). 한 프로세스라 모두 수(`sent`)는 비어 있다(0-6c5m부터 싣는다). `bus/lockstep.py`는 아직 두 표시만 주고받고 틱 중간 표시는 단계로 걸러 버린다.
* **왜 같은가**: 표시는 자료를 싣지 않는다. TIME을 읽는 쪽은 `PHASE_TICK_DONE`만 보거나(에이전트, lockstep) 같은 틱 안에서 시계만 옮긴다(콘솔). DDS의 TIME은 모두 보관(keep-all)이고 TIME 메시지 수를 세는 코드나 시험은 없다. 틱마다 `TimeSync`를 두 번 더 낸다.
* **호환**: 열거형은 final이라 `TimeSync`의 타입이 바뀌었다. 이전 IDL로 만든 프로세스와는 `atc_v1_time`에서 통신되지 않는다(모든 프로세스가 같은 저장소에서 돌면 문제없음). `interfaces/README.md` 규칙 4에 적었다.
* **lockstep에 수를 실을 때**: 틱 중간 표시도 수를 실으면 받는 쪽은 상대의 모든 표시를 차례로 받아야 한다(`_next`는 다른 단계의 표시를 버리므로, 건너뛴 표시의 수를 잃는다).
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e79). 전체 시험 743건 통과(1건은 부하 중 `fc-list` 시간 초과로 글꼴을 못 읽은 화면 설정 시험으로, 다시 돌리면 통과하고 이 변경과 무관), DDS 버스 시험 175건 통과(에이전트 시험 포함). 틱 표시 시험은 네 표시의 틱·단계·보낸 쪽 순서를 본다.

#### 0-6c5m: 쪽마다 보낸 메시지를 세어 틱 표시에 싣는다 (구현과 검증, 2026-12-17, 클라우드 VM)

* **무엇을 하나**: 한 프로세스 엔진의 네 틱 표시가 lockstep 표시처럼 보낸 쪽이 지난 표시 뒤 보낸 메시지 수를 토픽별로 싣는다(`TimeSync.sent`). 두 프로세스로 나누면 받는 쪽이 이 수만큼 기다린다.
* **세는 층**(`bus/counting.py` `CountingBus`): 공유 버스를 감싼 한 쪽의 창. `publish`만 토픽별로 세고 나머지(읽기, dispose, clear ...)는 공유 버스로 넘긴다. 키 있는 토픽(`topics.KEYED`, DDS QoS 표와 같은지 시험)과 표시 토픽(`atc_v1_time`)은 세지 않는다. 엔진은 코어와 시뮬레이터에 각자의 창을 주고(`core_bus`, `sim_bus`), 부품들(코어의 제어 경계·STCA·비행자료·추적기, 시뮬레이터의 송신함·레이더 플롯·ADS-B·조우 계획)은 모르는 채 그 창으로 낸다. 코어 이벤트와 표시는 코어 창으로(0-6c5x부터 시뮬레이터 표시는 시뮬레이터 창 `sim_markers`로), 레이더 모델의 두 반쪽은 각 쪽 창에 붙인다(반쪽 없는 모델은 시뮬레이터 쪽). 비행장 상태는 코어 창, 하루 계획은 시뮬레이터 창, `SessionInfo`는 엔진 수준이라 공유 버스로 낸다(0-6c5w부터는 시뮬레이터 창으로 내고, 키가 있어도 센다: `topics.ANNOUNCED`). 세션이 끝나면 남은 수를 버린다. `bus/lockstep.py`의 쪽도 같은 층을 쓴다.
* **어느 표시가 무엇을 세나**: `PHASE_INPUT_COMPLETE`(sim)는 지난 틱 끝부터 운영 단계·관측까지 시뮬레이터가 보낸 것, `PHASE_COMMANDS_DONE`(core)는 지난 틱 끝부터 운영 단계·추적기·명령·허가·`CSP_COMMANDS`까지 코어가 보낸 것, `PHASE_FLIGHT_DONE`(sim)은 비행 단계의 것, `PHASE_TICK_DONE`(core)은 코어의 틱 끝과 이벤트. 한 프로세스에서는 시뮬레이터의 틱 끝이 `PHASE_TICK_DONE`보다 앞이라 그 메시지는 다음 틱의 `PHASE_INPUT_COMPLETE`가 센다(0-6c5q부터 틱 끝은 `PHASE_TICK_DONE` 뒤이고, 그 메시지는 여전히 시뮬레이터의 다음 표시가 센다). 제어 경계가 내는 콘솔 입력(`atc_v1_control_input`)은 한 프로세스의 제어기 입력이라 코어 쪽 수에 들어간다(에이전트를 어느 프로세스에 둘지는 D4).
* **왜 같은가**: 녹화는 `atc_v1_time`을 기록하지 않고, 표시의 수를 읽는 곳은 `bus/lockstep.py`뿐이다. 메시지 내용과 순서는 바뀌지 않는다.
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e81). 새 시험: 600틱 동안 엔진이 낸 키 없는 메시지가 모두 정확히 한 쪽 표시에 세어지고 토픽마다 한 쪽만 쓴다, `CountingBus`가 키 있는 토픽·표시·dispose를 세지 않는다, `topics.KEYED`가 DDS QoS 표와 같다. 코어 운영이 엔진 버스를 쓴다는 기존 시험은 코어 창과 그 밑의 공유 버스를 보게 고쳤다. 전체 시험 747건, DDS 버스 시험 178건 통과(에이전트 포함).

#### 0-6c5n: 리플레이의 코어 입력은 코어 쪽 피드가 직접 넣는다 (구현과 검증, 2026-12-17, 클라우드 VM)

* **결정**: 두 프로세스에서 리플레이의 기록된 근무 배치·결정·명령은 콘솔 입력 메시지(`ControlInput`)로 보내지 않고, 코어 쪽에서 로그를 읽어 그 틱에 직접 넣는다(사용자 결정 2026-12-17 "코어 쪽에서 직접"). 기록과 똑같이 재현되고(입력을 다시 검증하거나 번호를 새로 매기지 않음), 메시지가 없는 근무 배치도 같은 길로 간다.
* **구현**(`replay/replay_session.py`): 새 `CoreInputFeed`가 로그의 이벤트에서 근무 배치·결정·명령을 틱별로 모으고, `before_tick(core, tick)`으로 코어 엔진(`CoreEngine`)에 넣는다. 명령을 다시 만들 때 코어의 것만 읽는다: 항공기 id는 코어 World의 항공기(비행계획 없는 실행에서만 있음), 코어가 가진 계획 비행(`aircraft_id_for`, `flight_known`), 코어의 ADS-B 비행(같은 호출부호, 주소에서 만든 id) 순서로, 고정점 이름은 코어 운영의 공역(0-6c5o부터 코어가 다시 만든 계획의 공역)으로 찾는다. 예전에는 시뮬레이터 World의 항공기를 먼저 보고 시나리오 계획의 공역을 썼다. 교관의 활주로·바람은 예전처럼 시뮬레이터 길(0-6c4c). 한 프로세스의 `ReplaySession.before_tick`은 교관 입력, 그다음 피드 순서로 부른다(순서 같음).
* **남은 것**: 코어가 자기 프로세스로 돌 때 그 프로세스가 로그를 받아 피드를 돌린다(코어 프로세스 진입점과 함께).
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e83). 새 시험: 피드가 코어 엔진의 World·근무 배치·결정·명령 제출만 쓰고 세션이 그대로 재현됨, 실측 ADS-B 비행에 내린 명령이 리플레이에서 같은 비행(주소 id)에 같은 결과로 들어감(이 시험은 ADS-B 찾기를 빼면 실패). 전체 시험 749건, DDS 버스 시험 180건 통과(에이전트 포함).

#### 0-6c5o: 코어는 시뮬레이터가 알린 세션 정보로 계획을 다시 만든다 (구현과 검증, 2026-12-17, 클라우드 VM)

* **결정**: 따로 도는 코어는 세션 계획(공역·출격·민항 비행계획·바람·하루 계획)을 객체로 받지 않는다. 시뮬레이터가 세션을 열고 `SessionInfo`로 알리면, 코어가 그 설정으로 같은 자료 파일과 같은 난수로 계획을 다시 만든다(사용자 결정 2026-12-17 "코어가 설정으로 다시 만듦"). 리플레이가 녹화된 설정으로 세션을 다시 만드는 길과 같다. 재설정은 새 `SessionInfo`, 세션 끝은 그 회수로 안다(세션 수명의 나머지는 진입점과 함께).
* **메시지**: `SessionInfo` 끝에 두 필드를 더했다(appendable, 생성 코드는 손으로 고침). `setup`은 세션 설정의 시나리오 이름(WAO1·2·3·5·6, WAO1-SCRIPT, DRILL-TRANSIT, DRILL-CONFLICT; 예전 `scenario`는 클래스 이름이라 다시 만들 수 없음), `live_civil`은 민항 교통이 실측(ADS-B)이라 계획에 모의 민항 비행이 없다는 것. 실측 여부는 계획의 난수 순서도 바꾼다(모의 민항을 만들 때 난수를 먼저 씀). 코어는 `setup`·`seed`·`trainee_position`·`config_json`·`live_civil`로 다시 만든다(스크립트는 설정에 시드·직위가 없어 앞의 두 필드를 씀). 시드는 `SessionInfo.seed`(uint32)에 담겨야 하므로 그 밖의 시드로 세션을 열면 거부한다(예전에는 0을 보냄). 보내는 쪽은 시뮬레이터뿐이다(`interfaces/README.md` 토픽 표).
* **다시 만들기**(`scenario/session_rebuild.py`): 리플레이의 `build_scenario`를 옮겨(스크립트의 시드 0이 7로 바뀌던 것과 훈련 과제가 설정의 시드를 쓰지 않던 것을 고침) `scenario_for(setup, seed, position, session, live_traffic, live_civil)`로 함께 쓴다. `session_plan(info)`는 그 시나리오를 초기화해 계획을 꺼내고, 계획의 설정은 받은 그대로 두며 하루 계획의 출처(`source`)도 받은 값으로 둔다(기록에서 읽은 하루 계획은 FILE이 되므로). 시나리오에는 `live_civil`(이 쪽에 피드가 없어도 민항이 실측)과 `setup` 이름을 더했다.
* **엔진**: 조정자는 시나리오 계획(시뮬레이터 몫)에서 `SessionInfo`를 만들고(예전에는 코어 운영에서), 코어 운영은 그 정보로 다시 만든 계획에서 만든다. 코어 엔진은 시나리오 코드를 가져오지 않으므로 다시 만드는 일은 코어를 돌리는 쪽(지금은 조정자, 나중에는 코어 프로세스 진입점)이 한다. 버스에 내는 순서는 그대로다. 한 프로세스의 조정자는 다시 만든 계획이 시뮬레이터의 계획과 같은지(직위·시드·시각·출격·민항·바람) 확인하고 다르면 거부한다(다시 만들기가 모르는 시나리오, 예를 들어 다르게 계획하는 하위 클래스).
* **같지 않은 것**: 다시 만든 계획의 경로 고정점은 만들 때마다 새 id를 갖고(예전에도 계획마다 새로 만듦), 기록을 거친 하루 계획의 이륙 시각은 정수 대신 실수다. 녹화와 골든에는 차이가 없다.
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e85). 새 시험: 여러 WAO 훈련 설정(조우, 오후, 실측 민항), 스크립트(실측, 시드 0 포함), 훈련 과제에서 버스로 받은 `SessionInfo`만으로 같은 계획이 나오고 코어 운영이 시뮬레이터의 계획 객체를 쓰지 않음(시드 0 경우는 예전 `seed or 7`로는 실패), 실측 표지만으로도 피드가 있을 때와 같은 계획, 하루 계획의 출처가 AUTO로 남음, 다르게 계획하는 하위 클래스와 uint32 밖의 시드는 거부. 확정 하루 계획 시험은 코어가 그 객체가 아니라 다시 만든 사본을 갖는지 보게 고쳤다. 전체 시험 760건, DDS 버스 시험 191건 통과(에이전트 포함).

#### 0-6c5p: 틱 사이 왕복 (구현과 검증, 2026-12-17, 클라우드 VM)

* **결정**: 시뮬레이터가 틱 밖에서 보낸 것(세션 시작의 배치, 교관의 활주로·바람; 정지 중에도)은 그때마다 왕복한다(사용자 결정 2026-12-17 "틱 사이 왕복"). 교관 입력은 지금처럼 바로 반영되고, 리플레이 결과도 그대로다. 다른 안이었던 "다음 틱에 함께"(정지 중에는 코어에 닿지 않고 바꾼 틱은 옛 값)와 "시뮬레이터가 먼저 반영"(두 쪽 값이 잠깐 다름)은 고르지 않았다.
* **표시**: `TickPhase` 끝에 `PHASE_BETWEEN_TICKS`(sim: 틱 사이에 보낸 것을 닫음)와 `PHASE_BETWEEN_TAKEN`(core: 받고 답한 뒤)을 더했다. 두 표시의 stamp는 마지막으로 끝난 틱(세션 시작은 0)이고, 다른 표시처럼 보낸 쪽의 수를 싣는다. 시뮬레이터는 `PHASE_BETWEEN_TAKEN`을 받은 뒤 다음 틱으로 간다. 코어는 받은 것이 있을 때만 상태(`CSP_OPERATIONS`)로 답하고(0-6c5d), 받은 것이 없으면 표시만 보낸다.
* **세션 시작**: 시뮬레이터가 `SessionInfo`를 먼저 내고 `PHASE_BETWEEN_TICKS`로 닫는다. 코어가 그 정보로 계획을 다시 만들어 열고(0-6c5o) `CSP_START`와 `PHASE_BETWEEN_TAKEN`으로 답한다. 시뮬레이터가 이미 임무 중인 출격을 놓은 협조 메시지가 두 번째 왕복이다. 예전에는 `SessionInfo`가 세션 시작의 마지막 메시지였다(`_publish_session`). 이제 첫 메시지라서, 콘솔은 그 뒤의 메시지를 모두 이 세션의 것으로 받는다. 그 대신 코어가 열린 뒤의 시작 단계(관측 모델 확인, 시뮬레이터 배치, 에이전트 준비)가 실패하면 콘솔과 버스 에이전트는 열리지 못한 세션의 `SessionInfo`를 받고 이어서 그 dispose를 받는다(`close`). 호스트는 그 뒤 앞의 설정으로 다시 열므로 화면은 다시 만들어진다.
* **틱 안**: 틱의 운영 단계 앞에서 코어가 틱 사이 메시지를 한 번 더 받는 곳은 표시 없이 남았다(`_update_operations`, 0-6c5q부터 `_core_operations`, 0-6c5r부터 `CoreTick.commands`). 틱 사이에 보내는 곳(호스트의 교관 입력, 리플레이의 교관 기록, 세션 시작)은 모두 왕복으로 닫으므로 세션에서는 받을 것이 없다. 골든 10개 경우에서도 틱 사이 메시지는 세션 시작에만 있었다.
* **남은 예외**: 리플레이의 검사점 비교가 부르는 `refresh_relationships`는 틱 사이에 코어 상태(`CSP_TICK_END`)를 표시 없이 다시 보낸다. 코어가 먼저 보내는 것이고 리플레이 비교에서만 쓴다. 두 프로세스 리플레이에서 다시 본다.
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e86). 전체 시험 763건 통과, DDS 버스 시험 194건 통과. 새 시험은 세션 시작과 재설정의 순서(`SessionInfo`, 두 번의 왕복과 그 수), 교관 바람의 왕복, 받은 것 없는 왕복은 표시만 오가는지, 세션 없는 엔진은 아무것도 보내지 않는지 본다.

#### 0-6c5q: 한 프로세스의 틱을 두 프로세스의 순서로 (구현과 검증, 2026-12-17, 클라우드 VM)

* **문제**: 한 프로세스 조정자는 코어가 틱을 시작하고 틱 사이 메시지를 받은 뒤에 시뮬레이터의 운영 단계를 불렀고, 플롯은 코어 운영 단계 뒤에 냈다. `PHASE_INPUT_COMPLETE`는 에이전트 결정 뒤에, 시뮬레이터의 틱 끝(실제값 관계·점수)은 `PHASE_TICK_DONE` 앞에 있었다. 두 프로세스에서는 코어가 시뮬레이터의 `PHASE_INPUT_COMPLETE` 전에 틱을 시작할 수 없고, 시뮬레이터는 코어의 `PHASE_TICK_DONE` 전에 틱을 끝낼 수 없다.
* **새 순서**: 시뮬레이터가 시나리오 갱신, 운영 단계, 플롯을 내고(`_simulator_inputs`) `PHASE_INPUT_COMPLETE`. 코어가 틱을 시작하고 틱 사이 메시지를 받고 운영 단계(`_core_operations`, 0-6c5r부터 `CoreTick.commands` 안), 권한·근무·콘솔 입력, 추적기·에이전트, 명령, `PHASE_COMMANDS_DONE`. 시뮬레이터 비행 단계와 `PHASE_FLIGHT_DONE`. 코어의 비행 단계 접수·STCA·틱 끝·이벤트와 코어 몫의 틱 결과, `PHASE_TICK_DONE`. 그 뒤 시뮬레이터의 틱 끝과 몫, 두 몫을 합친다.
* **왜 같은가**: 세션에서는 두 쪽 World가 따로라서, 이제 플롯 뒤에 오는 코어 단계가 시뮬레이터 항공기에 닿지 않는다. 비행계획 없는 실행은 코어 운영이 없고 권한·근무·입력은 항공기 상태를 바꾸지 않는다. 시뮬레이터 이벤트는 코어가 운영 단계에서 받을 때 번호를 매기므로 번호 순서는 같다. 표시 사이로 옮겨 간 메시지도 없다.
* **틱 사이 받기**: 코어가 틱 앞에서 틱 사이 메시지를 받은 뒤 시뮬레이터가 바로 상태를 받던 곳은 없앴다. 보내는 곳이 모두 왕복으로 닫으므로(0-6c5p) 받을 것이 없고, 혹시 있어도 시뮬레이터는 명령 뒤 상태와 함께 차례로 받는다(그 틱의 시뮬레이터 운영 단계는 답 없이 돈 뒤다).
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e87, 검토 반영 뒤 e88). 전체 시험 764건 통과, DDS 버스 시험 195건 통과. 새 시험은 틱 안에서 시뮬레이터 운영 단계와 플롯, `PHASE_INPUT_COMPLETE`, 코어 운영 단계, 네 표시, 시뮬레이터 틱 끝의 순서를 본다.

#### 0-6c5r: 코어의 틱 두 몫을 따로 뗀다 (구현과 검증, 2026-12-17, 클라우드 VM)

* **문제**: 코어 쪽 틱 진행(운영 단계, 근무·입력, 관측과 에이전트, 명령, `PHASE_COMMANDS_DONE`; 비행 접수, STCA, 틱 끝, 이벤트, 코어 몫의 결과, `PHASE_TICK_DONE`)이 한 프로세스 조정자(`SimulationEngine.tick`) 안에 있었다. 코어 프로세스는 `SimulationEngine` 없이 이 진행을 돌려야 한다.
* **구현**: `runtime/core_tick.py`의 `CoreTick`이 코어의 두 몫을 맡는다. `commands(picture, model, truth, scenario)`는 `PHASE_INPUT_COMPLETE` 뒤의 몫, `end(losses, checkpoint, record)`는 `PHASE_FLIGHT_DONE` 뒤의 몫이다. 코어 안 에이전트(`RuleBasedWAO`, 사용자 결정 "코어 프로세스 안")와 그 실행기, 지난 틱의 관측도 `CoreTick`이 가진다. 조정자는 두 몫을 시뮬레이터의 몫 사이에서 부르고, `last_observation`과 `controller_runner`는 `CoreTick`의 것을 그대로 보여 준다.
* **분리 규칙**: `core_tick.py`도 `core_engine.py`처럼 시뮬레이터, 시나리오, 물리, 항법, 점수를 가져오지 않는다(시험이 본다). 관측 모델의 코어 쪽 반쪽(`RadarPicture`)과 실제값·시나리오는 아직 조정자가 넘긴다. 실제값과 시나리오는 비행계획 없는 실행(한 프로세스)에서만 읽는다. 0-6c5t의 코어 쪽(`split_core`)은 자기 그림을 스스로 만들고 실제값·시나리오를 받지 않는다.
* **검증**: 골든 10개 경우가 기준(e44)과 모두 같다(e89, 검토 반영 뒤 e90). 전체 시험 764건 통과, DDS 버스 시험 195건 통과. `core_tick.py`가 시뮬레이터 쪽을 가져오지 않는지는 `test_each_side_imports_nothing_of_the_other`가 본다.

#### 0-6c5s: 표시가 센 만큼만 코어에 내주는 문 (구현과 검증, 2026-12-17, 클라우드 VM)

* **문제**: 코어의 부품(시뮬레이터 연결, 추적기, ADS-B 수신)은 버스에서 저마다 읽는다. DDS는 한 토픽 안의 순서만 지키므로, 다른 프로세스의 코어는 표시보다 먼저 온 다음 표시의 메시지나, 표시보다 늦게 온 이번 표시의 메시지를 읽을 수 있다. 잠금 걸음의 `_Side`는 메시지를 스스로 받아 건네지만 코어의 부품은 그렇게 받지 않는다.
* **구현**: `bus/gate.py`의 `GatedBus`는 받는 쪽의 버스 보기다. 문을 건 토픽(`topics.FROM_SIMULATOR`: 플롯, ADS-B, 협조, 비행계획, 시뮬레이터 이벤트, 지시 진행)의 읽개는 지금까지 표시가 들여보낸 메시지만 내준다. 받는 쪽이 상대 표시를 받아 `admit(sent)`를 부르면, 문은 각 읽개가 그 수만큼 더 받을 때까지 기다린 뒤 내준다. 먼저 온 메시지는 다음 표시까지 붙잡는다. 다른 토픽(콘솔의 제어 입력 등)과 보내기는 그대로 공유 버스로 간다. 세션이 끝나면 붙잡은 것도 버린다(`drop_held`). 문의 읽개는 상대가 다음 표시로 셀 메시지를 보내기 전에 있어야 하므로, 코어는 표시 바로 뒤에 읽개를 만든다. 재설정하면 지난 세션 코어의 ADS-B 읽개를 닫아, 문이 그 읽개를 기다리지 않는다(전에는 닫지 않아 읽개가 재설정마다 하나씩 남았다).
* **한 프로세스에서 켜기**: `SimulationEngine(gate_core=True)` 또는 `ATC_GATE_CORE=1`이면 코어가 문을 거쳐 읽고, 조정자는 시뮬레이터의 세 표시(`PHASE_INPUT_COMPLETE`, `PHASE_FLIGHT_DONE`, `PHASE_BETWEEN_TICKS`)마다 그 수로 문을 연다. 표시의 수가 코어가 읽는 메시지를 하나라도 빼먹으면 결과가 달라지므로, 이 모드가 수 세기 전체를 시험한다. 기본은 끔이다. 엔진 시험 몇 개가 시뮬레이터 토픽을 버스에 직접 보내기 때문이다.
* **검증**: 문을 켠 골든 10개 경우가 기준(e44)과 모두 같다(e91). 문을 켠 전체 시험은 751건 통과, 13건 실패였다. 13건은 모두 시험이 시뮬레이터 토픽(ADS-B, 비행계획)을 표시 없이 버스에 직접 보내거나 코어 버스가 공유 버스 바로 위라고 보는 시험이다. 문을 끈 골든도 같다(e92, 검토 반영 뒤 e93). 문을 끈 전체 시험 771건 통과, DDS 버스 시험 202건 통과. 새 시험은 문을 켠 세션과 끈 세션의 600틱 결과가 같은지, 재설정 뒤 문에 지난 세션의 읽개가 남지 않는지, 문의 읽개가 들여보낸 것만 내주는지를 본다.

#### 0-6c5t: 버스의 표시로 도는 코어 쪽 (구현과 검증, 2026-12-17, 클라우드 VM)

* **문제**: 0-6c5r의 `CoreTick`과 0-6c5s의 문은 따로 도는 코어가 쓸 부품이지만, 그것을 부르는 것은 여전히 조정자였다. 조정자가 코어에게 세션 계획을 건네고(다시 만든 계획), 관측 모델의 코어 쪽 반쪽을 건네고, 시뮬레이터 표시 뒤에 코어의 몫을 직접 불렀다. 따로 도는 코어는 이 모두를 버스에서 알아야 한다.
* **구현**: `runtime/core_side.py`의 `CoreSide`가 공유 버스에서 시뮬레이터의 표시(`atc_v1_time`, 보낸 쪽 `sim`)와 `SessionInfo`를 읽는다. 표시를 받으면 그 수만큼 문을 열고(`admit`), 시계를 표시의 틱·시각으로 맞춘 뒤 답한다.
  * `PHASE_BETWEEN_TICKS`: 그 사이 알린 `SessionInfo`가 있으면 세션을 연다. 계획은 넘겨받은 `rebuild`(`scenario.session_rebuild.session_plan`)로 다시 만들고(사용자 결정 "코어가 설정으로 다시 만듦"), 레이더 그림(`RadarPicture`)은 세션 설정의 레이더 사이트 기록(`config_json`의 `radar_sites`, 없으면 기본 사이트)으로 스스로 만들어 코어 버스에 붙이고 비행 자료를 준다. 그리고 `CSP_START`로 답한다. 알린 세션이 없으면 틱 사이 메시지를 받는다. 어느 쪽이든 `PHASE_BETWEEN_TAKEN`을 낸다(사용자 결정 "틱 사이 왕복").
  * `PHASE_INPUT_COMPLETE`: `CoreTick.commands`(끝에 `PHASE_COMMANDS_DONE`).
  * `PHASE_FLIGHT_DONE`: `CoreTick.end`(끝에 `PHASE_TICK_DONE`).
  * 답하다 실패한 표시 뒤의 표시는 버리지 않고 다음에 먼저 답한다. 기다리는 표시가 시간 안에 오지 않으면 `TimeoutError`를 낸다(조정자가 다른 틱의 코어 결과를 합치지 않도록).
* **분리 규칙**: `core_side.py`도 시뮬레이터, 시나리오, 물리, 항법, 점수를 가져오지 않는다(시험이 본다). 다시 만들기는 코어를 돌리는 쪽이 넘긴다.
* **한 프로세스에서 켜기**: `SimulationEngine(split_core=True)` 또는 `ATC_SPLIT_CORE=1`. 세션 계획을 만드는 시나리오에서만 켜지고, 문(0-6c5s)도 함께 켠다. 조정자는 시뮬레이터 표시마다 코어 쪽을 한 번 돌리고(`pump`), 세션을 열거나 `CSP_START`·`PHASE_BETWEEN_TAKEN`을 내지 않으며, 레이더 그림은 코어 쪽 것을 보여 준다(`observation_picture`; 시나리오 관측 모델의 그림은 쓰지 않음). 기본은 끔이다. 관측 모델의 그림이나 문이 없음을 보는 시험이 있기 때문이다.
* **아직 조정자가 직접 넘기는 것**: 코어 안 에이전트(`set_controllers`; AI WAO는 **0-6c6a에서** 코어가 세션 알림으로 스스로 만든다), 콘솔의 명령, 리플레이의 코어 입력(0-6c5n), 기록기의 검사점 여부와 기록 여부(**0-6c6b에서** 녹화한다고 알린 세션은 코어가 세션 알림으로 정한다), STCA 실제값 비교(TRUTH)의 분리 상실(한 프로세스 전용, 브리지 T16), 비행장 상태 발행(**0-6c6d에서** 코어 쪽이 세션을 열 때 직접 낸다)과 리플레이의 관계 갱신. 이것들은 코어 프로세스 진입점과 함께 버스로 옮기거나 한 프로세스에 남긴다.
* **알려진 한계**: `SessionInfo`는 키 있는 토픽이라 세지 않았다. DDS는 한 토픽의 순서만 지키므로, 두 프로세스에서는 그것을 닫는 `PHASE_BETWEEN_TICKS`보다 늦게 올 수 있다. **0-6c5w에서** 그 표시가 세션 수를 싣고 코어 쪽이 세션을 기다리게 했다. 한 프로세스의 DDS는 보낼 때 바로 전하므로 문제없다.
* **검증**: 코어 쪽을 켠 골든 10개 경우가 기준(e44)과 모두 같다(e94, 검토 반영 뒤 e96). 끈 골든도 같다(e95, e97). 끈 전체 시험 775건 통과(2건 건너뜀), DDS 버스 시험 206건 통과. 켠 전체 시험은 745건 통과, 30건 실패였다. 30건은 모두 켠 모드에서 예상되는 것이다: 시험이 시뮬레이터 토픽을 표시 없이 버스에 직접 보냄(13건, 0-6c5s의 문과 같음), 시험이 엔진의 관측 모델을 바꿔 끼우거나 그 추적기를 읽음(14건, 코어 쪽은 자기 그림을 씀), 문이 없음·모델의 그림을 보는 엔진 분리 시험(3건). 새 시험은 코어 쪽을 켠 세션과 끈 세션의 600틱 결과가 재설정을 끼고도 같은지, 코어 쪽이 시뮬레이터 표시마다 한 번씩 차례로 답하는지, STCA 실제값 비교에서만 분리 상실을 받는지, 오지 않는 표시가 틱을 멈추는지를 본다.

#### 0-6c5u: 코어를 조정자 밖에서 조립한다 (구현과 검증, 2026-12-17, 클라우드 VM)

* **문제**: 0-6c5t의 코어 쪽은 조정자가 부품을 모아 만들었고, 조정자의 시계를 함께 썼다. 따로 도는 코어는 버스와 계획 다시 만들기만 가지고 스스로 서야 한다.
* **구현**: `runtime/core_process.py`의 `CoreProcess(bus, rebuild)`가 코어의 World, 자기 시계, 시뮬레이터 토픽의 문(`GatedBus`)과 그 위의 세는 창(`CountingBus`), `CoreEngine`, 이벤트 흐름, `CoreTick`, `CoreSide`를 만든다. `run(stop)`은 시뮬레이터 표시에 답하며 도는 고리이고(한 단계가 실패하면 그 오류로 끝나며 닫는 것은 부른 쪽 몫), `close()`는 코어가 읽기를 멈추게 한다. 코어의 시계는 시뮬레이터 표시마다 그 틱과 시각을 받는다. 세션 재설정 뒤의 `PHASE_BETWEEN_TICKS`가 시계를 0으로 돌린다.
* **엔진**: `split_core`의 조정자는 코어를 `CoreProcess`로 만든다. 자기 World와 경로 조회, 같은 `tick_rate`의 새 시계(**0-6c6c부터** 기본 시계를 넘기고 틱 빈도는 세션 알림이 맞춘다)를 넘기고, 한 프로세스에 남는 것으로는 STCA 실제값 비교용 시뮬레이터 World만 넘긴다. 조정자의 시계는 이제 시뮬레이터의 것이다(틱 1단계). 닫을 때는 `CoreProcess.close`를 부른다.
* **분리 규칙**: `core_process.py`도 시뮬레이터, 시나리오, 물리, 항법, 점수를 가져오지 않는다(시험이 본다).
* **남은 것**: 표시는 틱과 시각만 싣고 틱 길이는 싣지 않으므로, 따로 도는 코어의 시계 `tick_rate`는 시뮬레이터와 같아야 한다(지금은 모두 1 Hz; **0-6c6c에서** 세션 알림이 `tick_rate_hz`를 싣고 코어 쪽이 세션을 열 때 시계에 맞춘다). `close()`는 읽기만 멈추고, 코어가 버스에 낸 세션 상태(스트립, MOA 현황, 비행장, 끝난 비행)는 한 프로세스에서는 조정자의 `_end_session`이 거둔다. 진입점에서 세션 끝과 함께 다룬다. **0-6c6d에서** 코어 쪽이 자기 세션의 끝(새 세션을 알리는 표시, 세션 알림의 철회, `close()`)에 그것을 스스로 거두게 했다.
* **검증**: 코어 쪽을 켠 골든 10개 경우가 기준(e44)과 모두 같다(e98, 검토 반영 뒤 e100). 끈 골든도 같다(e99, e101). 끈 전체 시험 776건 통과(2건 건너뜀), DDS 버스 시험 207건 통과. 새 시험은 버스와 다시 만들기만으로 만든 코어가 시뮬레이터가 알린 세션을 열고 그 표시에 `CSP_START`와 `PHASE_BETWEEN_TAKEN`으로 답하는지, 실제값이 없는지, 닫으면 읽기를 멈추는지, 켠 세션에서 코어 시계가 조정자의 것이 아니면서 같은 틱에 있는지를 본다.

#### 0-6c5v: 코어 표시가 센 만큼만 시뮬레이터에 내주는 문 (구현과 검증, 2026-12-17, 클라우드 VM)

* **문제**: 0-6c5s의 문은 코어 쪽만 지켰다. 시뮬레이터도 코어가 보낸 허가(`atc_v1_clearance`), 코어 상태(`atc_v1_core_state`), 번호 매긴 이벤트(`atc_v1_events`)를 버스에서 저마다 읽으므로, 다른 프로세스의 코어와는 표시보다 먼저 오거나 늦게 온 메시지를 읽을 수 있다.
* **구현**: `topics.FROM_CORE`(허가, 코어 상태, 이벤트)를 두고, `split_core`의 시뮬레이터는 그 토픽을 자기 문(`GatedBus`) 너머로 읽는다(`sim_bus`가 문 위의 세는 창). `runtime/sim_side.py`의 `SimSide`는 공유 버스에서 코어의 표시(`atc_v1_time`, 보낸 쪽 `core`)를 차례로 받아 그 수만큼 문을 연다. 코어 쪽(`CoreSide`)의 짝이다. 조정자는 시뮬레이터 표시마다 코어 쪽을 돌린 뒤, 코어 표시를 차례로 받아 열면서 같은 틱의 답(`PHASE_COMMANDS_DONE`, `PHASE_TICK_DONE`, `PHASE_BETWEEN_TAKEN`)이 올 때까지 기다린다. 늦게 온 앞 표시의 답은 먼저 열 뿐 이번 답으로 치지 않으므로 두 쪽 표시의 짝이 어긋나지 않는다. 틱 사이에 코어가 메시지를 거부하면 상태와 표시를 낸 뒤 오류를 내는데, 그때 시뮬레이터는 이미 온 표시만 열어(기다리지 않으므로 코어의 오류가 그대로 올라간다) 상태를 읽는다. 세션이 끝나면 시뮬레이터 문이 붙잡은 것과 아직 열지 못한 코어 표시도 버린다. 리플레이 검사점 비교(`refresh_relationships`)가 틱 밖에서 다시 보내는 코어 상태는 틱 사이 왕복으로 보내, 코어 표시가 센 뒤에 시뮬레이터가 읽는다.
* **분리 규칙**: `sim_side.py`는 코어 쪽(`commands`, `core`, `runtime.core*`)을 가져오지 않는다(시험이 본다).
* **알려진 한계**: 시뮬레이터는 세션마다 이벤트 읽개를 새로 만든다. DDS에서 이벤트 토픽은 지난 기록을 남기므로(transient-local), 늦게 만든 읽개에 세지 않은 지난 이벤트가 온다(`bus/lockstep.py`의 전제 조건). 문의 읽개는 `take`가 연 것만 내주므로, 만든 직후 문 아래 읽개까지 비운다(`clear`; 고치기 전에는 지난 세션의 이벤트가 다음 표시의 몫으로 나가 점수에 들어갔다). 비운 뒤에 오는 기록은 여전히 막지 못하므로, 시뮬레이터가 따로 돌 때는 이벤트 읽개를 하나만 만들어 계속 쓴다.
* **검증**: 코어 쪽을 켠 골든 10개 경우가 기준(e44)과 모두 같다(e102, 검토 반영 뒤 e104). 끈 골든도 같다(e103, e105). 끈 전체 시험 781건 통과(2건 건너뜀), DDS 버스 시험 212건 통과. 새 시험은 코어가 보낸 상태가 코어의 다음 표시와 함께 시뮬레이터에 닿는지, 틱 사이에 거부한 메시지 뒤에도 시뮬레이터가 상태를 받고 표시의 짝이 맞는지, 늦게 온 앞 답을 이번 답으로 치지 않는지, 검사점 비교의 코어 상태가 왕복으로 가는지, DDS에서 새 세션이 지난 세션의 이벤트를 점수에 넣지 않는지(문을 켠 경우 포함), 켠 세션의 600틱 결과가 끈 세션과 같은지(시뮬레이터 문 포함)를 본다.

#### 0-6c5w: 세션을 닫는 표시가 세션 알림을 함께 싣는다 (구현과 검증, 2026-12-17, 클라우드 VM)

* **문제**: 시뮬레이터는 `SessionInfo`를 알린 뒤 `PHASE_BETWEEN_TICKS`로 닫고, 코어 쪽은 그 표시를 받을 때 알린 세션이 있으면 연다(0-6c5t). `SessionInfo`는 키 있는 토픽이라 세지 않았다. DDS는 한 토픽 안의 순서만 지키므로, 두 프로세스에서는 표시가 먼저 오고 세션이 늦게 올 수 있다. 그러면 코어는 세션을 열지 않고 틱 사이 메시지를 받는 것으로 답한다.
* **구현**: `topics.ANNOUNCED`(지금은 세션 하나)는 키가 있어도 세는 창(`CountingBus`)이 센다. 시뮬레이터는 세션을 자기 세는 창으로 알리므로, 세션을 닫는 표시의 `sent`에 세션 1이 실린다. 코어 쪽은 그런 표시를 받으면 새 `SessionInfo`가 올 때까지 기다리고(`pump`의 제한 시간 안에, `expected` 없이 도는 진입점 고리에서도; 오지 않으면 `TimeoutError`, 표시의 답은 그래도 낸다), 온 세션을 연다. 세션을 싣지 않은 표시는 늦게 온 세션이 있어도 열지 않고 틱 사이 메시지를 받는다. 키마다 마지막 표본만 남으므로 이 수는 "그만큼"이 아니라 "하나 이상"이라는 뜻이다. 문(`GatedBus`)은 키 있는 토픽을 걸지 않으므로 이 수를 건너뛴다. 녹화와 골든은 표시를 남기지 않으므로 바뀌지 않는다.
* **검증**: 코어 쪽을 켠 골든 10개 경우가 기준(e44)과 모두 같다(e106, 검토 반영 뒤 e108). 끈 골든도 같다(e107, e109). 끈 전체 시험 782건 통과(2건 건너뜀), DDS 버스 시험 213건 통과. 새 시험은 표시가 세션보다 먼저 온 코어 쪽이 세션을 기다려 여는지, 끝내 오지 않으면 멈추되 표시의 답은 내는지, 세션을 싣지 않은 표시는 늦게 온 세션을 열지 않는지를 본다. 세션 시작 왕복 시험은 첫 표시가 세션 1을 싣는지, 세는 창 시험은 세션을 세되 dispose는 세지 않는지 본다.

#### 0-6c5x: 코어가 DDS에 자기 참가자로 붙는다 (구현과 검증, 2026-12-17, 클라우드 VM)

* **문제**: 0-6c5t부터 코어 쪽은 버스의 표시로 돌지만, 시뮬레이터와 같은 버스 객체(DDS에서는 같은 참가자)를 썼다. 그래서 한쪽이 상대의 참가자로 보내거나 읽어도 드러나지 않았다. 실제로 시뮬레이터의 틱 표시는 코어의 이벤트 흐름(`events`)으로 나가고 있었고, 세션이 끝날 때 코어의 스트립과 MOA 현황은 조정자가 공유 버스로 거두었다.
* **구현**: `SimulationEngine(core_participant=True)` 또는 `ATC_CORE_PARTICIPANT=1`이면 `split_core`의 코어가 엔진 버스와 같은 파티션의 새 DDS 참가자(`core_shared_bus`)에 붙는다. `CoreProcess`는 그 참가자 위에 서므로, 두 쪽이 서로 보내는 것은 모두 DDS의 쓰개와 읽개를 거친다. 함께 바꾼 것은 다음과 같다.
  * 시뮬레이터의 틱 표시는 시뮬레이터 자기 창(`sim_markers`, `sim_bus` 위)으로 낸다. 코어 쪽을 끈 엔진도 같다. 표시는 세지 않는 토픽이라 세는 수는 그대로다.
  * 세션이 끝날 때 코어의 비행 자료(스트립, MOA 현황, 비행장, 끝난 비행)는 코어의 참가자로 거두고, 코어 참가자의 읽개에서도 지난 세션의 남은 메시지를 버린다. 거두는 때는 여전히 조정자가 정한다(`_end_session`). **0-6c6d부터** 코어 쪽이 자기 세션이 끝날 때 스스로 거둔다.
  * 엔진이 닫힐 때 코어의 참가자도 닫는다. 닫는 중 한 단계가 실패하거나 엔진을 만들다 실패해도 닫는다. `DdsBus`는 자기 도메인 번호(`domain_id`)를 기억해 같은 도메인에 참가자를 만든다.
  * 코어의 참가자는 엔진 버스의 `retain`(읽개가 없어도 내는 토픽, `python -m sim`이 정함)을 이어받는다. 늦게 붙은 콘솔도 코어의 스트립, MOA 현황, 추적 그림을 받는다.
  * 한 프로세스 버스(`InProcessBus`)에는 참가자가 없으므로 `ValueError`로 거절한다. 버스에 읽개를 하나도 만들기 전에 거절한다. 코어 쪽을 끈 엔진에서는 이 설정을 쓰지 않는다.
* **알려진 한계**: 두 참가자가 한 프로세스에 있으므로, 조정자가 코어에 직접 넘기는 것(코어 안 에이전트(AI WAO는 **0-6c6a에서** 코어가 세션 알림으로 만든다), 콘솔 명령, 리플레이 입력, 기록기의 검사점(**0-6c6b에서** 녹화한다고 알린 세션은 코어가 세션 알림으로 정한다), STCA 실제값 비교의 분리 상실, 리플레이의 관계 갱신)은 그대로다. 코어를 다른 프로세스로 옮기려면 이것들을 버스로 옮기거나 코어 진입점에서 다뤄야 한다.
* **검증**: 코어 쪽과 자기 참가자를 켠 DDS 골든 10개 경우가 기준(e44)과 모두 같다(e110, 검토 반영 뒤 e113). 코어 쪽을 켠 골든과 끈 골든도 같다(e111, e112, 검토 반영 뒤 e114, e115). 끈 전체 시험 785건 통과(2건 건너뜀), DDS 버스 시험 216건 통과. 새 시험은 DDS에서 자기 참가자를 쓴 세션과 같은 참가자를 쓴 세션의 300틱 결과가 재설정을 끼고도 같은지, 코어의 상태·이벤트·스트립과 그 거둠은 코어 참가자로만, 시뮬레이터의 플롯·세션·표시는 엔진 버스로만 나가는지, 표시마다 답이 하나씩인지, 따로 붙은 콘솔이 코어가 거둔 스트립을 받는지, 엔진이 코어 참가자를 닫는지, 한 프로세스 버스에서는 읽개를 만들기 전에 거절하는지, 코어 참가자가 `retain`을 이어받아 읽개 없이도 스트립과 MOA 현황을 내는지를 본다.

#### 0-6c5y: 교관의 AI 켜기·끄기를 틱 사이 왕복으로 코어에 전한다 (구현과 검증, 2026-12-17, 클라우드 VM)

* **문제**: AI WAO(`RuleBasedWAO`)는 코어 프로세스 안에서 돈다(사용자 결정 "코어 프로세스 안"). 그런데 교관이 AI를 켜고 끄면 시뮬레이터 호스트(`sim/host.py`)가 그 에이전트 객체의 `enabled`를 직접 바꿨다. 코어가 다른 프로세스로 가면 호스트는 그 객체를 볼 수 없다.
* **결정**: 교관의 요청(`SimControl SC_SET_AI`)은 시뮬레이터가 받아 검사하고 기록한 뒤, 틱 사이 왕복으로 코어에 보낸다(사용자 결정 2026-12-17 "시뮬레이터가 틱 사이에 전달").
* **구현**:
  * 새 메시지 `AiSetting`(stamp, enabled)과 토픽 `atc_v1_ai_setting`(RELIABLE, VOLATILE, KEEP_ALL, 키 없음)을 두었다. 시뮬레이터 → 코어 토픽(`topics.FROM_SIMULATOR`)에 넣었으므로 시뮬레이터의 세는 창이 세고, 문을 건 코어는 `PHASE_BETWEEN_TICKS`가 센 뒤에 읽는다.
  * 시뮬레이터 쪽 `SimulatorEngine.send_ai_setting`이 보내고, 조정자의 `SimulationEngine.set_ai`가 보낸 뒤 틱 사이 왕복으로 닫는다. 정지 중에도 바로 반영된다.
  * 코어의 `CoreTick`이 이 토픽을 읽고(`take_ai_setting`), 마지막 값으로 안의 에이전트를 켜거나 끈다. 코어 쪽(`CoreSide`)은 `PHASE_BETWEEN_TICKS`에 답할 때, 한 프로세스 조정자는 틱 사이 왕복에서 부른다. 받은 값은 기억해 나중에 받은 에이전트(`set_controllers`)에도 적용한다.
  * 코어가 보내는 상태는 바뀌지 않으므로 `CoreSnapshot`(`CSP_OPERATIONS`) 없이 `PHASE_BETWEEN_TAKEN`만으로 답한다. 0-6c5p의 "받은 것이 있을 때만 상태로 답한다"는 운영이 받은 것을 말한다.
  * 호스트는 세션을 시작할 때(에이전트를 넘긴 뒤; **0-6c6a부터** 코어가 에이전트를 만든 뒤) 처음 값을 보내고, 요청 때 왕복이 끝난 뒤에 설정(`setup.ai`)을 바꾼다. 교관 화면의 AI 판단 이유는 에이전트의 `enabled` 대신 이 설정을 보고 고른다.
* **남은 것**: 에이전트 객체를 만들어 넘기는 것(`set_controllers`)과 교관 화면의 판단 이유(`agent.rationale`)는 아직 같은 프로세스의 객체를 쓴다. **0-6c6a에서** 코어가 세션 알림(`ai_wao`·`ai_resolve_conflicts`)으로 에이전트를 스스로 만들게 했다. 판단 이유는 **0-6c5z에서** 코어가 `AiNotes`로 따로 보내게 했다(처음 생각한 결정 기록이 아니라, 사용자 결정 "코어가 따로 보냄").
* **검증**: 코어 쪽을 켠 골든 10개 경우(e116), 끈 골든(e117), 코어 쪽과 자기 참가자를 켠 DDS 골든(e118)이 모두 기준(e44)과 같다. 골든은 AI 설정을 보내지 않으므로 바뀌지 않는 것이 맞다. 끈 전체 시험 787건 통과(2건 건너뜀), DDS 버스 시험 218건 통과. 새 시험은 코어 쪽을 켠 경우와 끈 경우 모두, 설정이 `PHASE_BETWEEN_TICKS`의 수(`atc_v1_ai_setting`: 1)로 실려 코어의 에이전트를 끄고 켜는지, 코어가 표시만으로 답하는지, 설정 뒤에 받은 에이전트도 그 값을 따르는지를 본다. 호스트 시험은 교관이 AI를 끄면 코어의 에이전트가 꺼지는지 본다.
* **검토 반영**: 에이전트보다 먼저 온 설정이 사라지지 않게 코어가 값을 기억하게 했다. 왕복이 실패하면 설정이 바뀐 것으로 보이지 않게 호스트가 왕복 뒤에 설정을 바꾸게 했다. 틱 사이 왕복을 설명하는 docstring과 인터페이스 문서에 AI 설정을 더했다.

#### 0-6c5z: 코어가 AI 판단 이유를 따로 보낸다 (구현과 검증, 2026-12-18, 클라우드 VM)

* **문제**: 교관 화면(`InstructorPicture.ai_notes`)은 호출부호마다 AI WAO의 마지막 판단 이유를 보인다. 시뮬레이터 호스트가 코어 안 에이전트 객체의 `rationale`을 직접 읽었으므로, 코어가 다른 프로세스로 가면 읽을 수 없다.
* **결정**: 코어가 판단 이유를 따로 보낸다(사용자 결정 2026-12-18 "코어가 따로 보냄"). 결정 기록(`DECISION_MADE`)에는 지시를 낸 판단만 남지만, `RuleBasedWAO.rationale`은 지시 없이 지켜보는 판단에서도 바뀐다. 결정 기록에서 고르면 그런 이유가 화면에서 빠진다.
* **구현**:
  * 새 메시지 `AiNotes`(stamp, 호출부호마다 `AiNote`)와 토픽 `atc_v1_ai_notes`(RELIABLE, VOLATILE, KEEP_ALL, 키 없음)를 두었다. 코어 → 시뮬레이터 토픽(`topics.FROM_CORE`)에 넣었으므로 코어의 세는 창이 세고, 문을 건 시뮬레이터는 코어 표시가 센 뒤에 읽는다.
  * 코어의 `CoreTick.send_ai_notes`가 에이전트가 판단한 바로 뒤(`run_controller`)에 모든 에이전트의 이유를 한꺼번에 보낸다. 지난번 보낸 것과 같으면 보내지 않는다. 그 틱의 `PHASE_COMMANDS_DONE`이 센다. 에이전트가 없으면 보내지 않으므로 리플레이와 에이전트 없는 세션은 그대로다.
  * 시뮬레이터(`SimulatorEngine`)는 코어 상태를 받을 때 마지막 `AiNotes`를 `ai_notes`로 둔다. 재설정하면 버리고, 코어도 보낸 것을 잊어 다음 판단부터 다시 보낸다.
  * 호스트는 교관 화면의 이유를 `ai_notes`에서 고른다. AI를 끈 동안 보이지 않는 것은 그대로다(0-6c5y의 `setup.ai`). 틱 N 뒤의 교관 화면은 예전처럼 틱 N의 이유를 싣는다.
* **남은 것**: 에이전트 객체를 만들어 넘기는 것(`set_controllers`)은 아직 같은 프로세스의 객체다. **0-6c6a에서** 코어가 세션 알림(`ai_wao`·`ai_resolve_conflicts`)으로 에이전트를 스스로 만들게 했다.
* **검증**: 코어 쪽을 켠 골든 10개 경우(e119), 끈 골든(e120), 코어 쪽과 자기 참가자를 켠 DDS 골든(e121)이 모두 기준(e44)과 같다. 끈 전체 시험 788건 통과, 1건 실패(2건 건너뜀): 실패는 화면 표시 설정 시험의 글꼴 크기 확인으로, 이 변경과 관계없고 혼자 다시 돌리면 통과한다(화면 시험 전체도 다시 통과). DDS 버스 시험 220건 통과. 새 시험은 코어 쪽을 켠 경우와 끈 경우 모두 600틱 동안, 이유가 바뀐 틱에만 `AiNotes`가 하나 나가고 `PHASE_COMMANDS_DONE`이 그것을 세는지, 시뮬레이터가 받은 이유가 에이전트의 것과 같은지, 재설정하면 시뮬레이터가 버리는지를 본다.
* **검토 반영**: 인터페이스 문서의 그림에 `AiNotes`를 넣고, 엔진·코어 틱·시뮬레이터 쪽·호스트의 설명과 이 문서의 0-4b·0-6c5y 줄을 고쳤다.


#### 0-6c6a: 코어가 세션 알림으로 AI 에이전트를 만든다 (구현과 검증, 2026-12-18, 클라우드 VM)

* **사용자 결정** "세션 알림에 실음"(2026-12-18): 세션의 코어가 AI WAO를 돌릴지와 그 설정을 세션 알림(`SessionInfo`)에 싣고, 코어가 그것을 보고 에이전트를 스스로 만든다. 지금까지는 호스트(`sim/host.py`)와 `tools/run_headless.py`가 에이전트 객체를 만들어 `set_controllers`로 넘겼다.
  * `SessionInfo`에 `ai_wao`(코어 안에 AI WAO를 둘지)와 `ai_resolve_conflicts`(분리 해결을 할지; `run_headless --no-separation`이면 거짓)를 끝에 더했다. 엔진(`SimulationEngine`)의 같은 이름 설정이 알림에 실린다. 기본은 둘 다 없음·참이다.
  * 코어의 `CoreTick.open_agents`가 세션을 열 때 자기 운영(`operations`)의 공역과 훈련생 위치로 `RuleBasedWAO`를 만든다. 코어 쪽(`CoreSide`)은 세션을 열 때, 한 프로세스 조정자는 코어 세션을 열 때 부른다. 세션을 시작할 때마다 새로 만들고, 기억한 AI 켜기·끄기(0-6c5y)를 그대로 적용한다.
  * `ai_wao`인 엔진은 넘겨받는 에이전트(`controllers`, `set_controllers`)를 `ValueError`로 거절한다. 넘긴 에이전트는 첫 재설정까지만 돌기 때문이다. `ai_wao`가 아닌 세션(시험, 리플레이, 별도 에이전트 프로세스 `agent/runner.py`)은 그대로다.
  * 호스트는 에이전트를 들고 있지 않고, 세션의 코어에 AI WAO가 있는지(`ai_available`: 세션 계획을 만드는 시나리오이고 리플레이가 아님)만 안다. AI 켜기·끄기 요청, `SimStatus`의 `ai_available`·`ai_enabled`, 교관 화면의 판단 이유는 이것을 본다.
* **남은 것**: 시험과 예전 시나리오는 아직 에이전트를 넘긴다(`set_controllers`, 한 프로세스 전용). 콘솔의 명령, 리플레이의 코어 입력, 기록기의 검사점(**0-6c6b에서** 녹화한다고 알린 세션은 코어가 세션 알림으로 정한다), STCA 실제값 비교의 분리 상실, 리플레이의 관계 갱신도 아직 조정자가 직접 넘긴다.
* **검증**: 코어 쪽을 켠 골든 10개 경우(e122), 끈 골든(e123), 코어 쪽과 자기 참가자를 켠 DDS 골든(e124)이 모두 기준(e44)과 같다. 골든 도구(`run_headless`)는 이제 에이전트를 넘기지 않고 `ai_wao`로 돌린다. 끈 전체 시험 791건 통과(2건 건너뜀), DDS 버스 시험 222건 통과. 검토 반영 뒤 엔진 분리·호스트·인터페이스·도구 시험 72건이 한 프로세스와 DDS 버스에서 다시 통과했다. 새 시험은 코어 쪽을 켠 경우와 끈 경우 모두, 알림에 `ai_wao`·`ai_resolve_conflicts`가 실리는지, 코어가 자기 운영으로 에이전트를 만드는지, 재설정하면 새 에이전트가 기억한 설정을 따르는지, `ai_wao` 엔진이 넘기는 에이전트를 거절하는지, 알림이 없는 세션에는 에이전트가 없는지를 본다. 호스트 시험은 코어가 만든 에이전트를 본다.
* **검토 반영**: 넘긴 에이전트가 재설정 때 말없이 바뀌던 것을 거절로 바꿨다. 호스트·코어 쪽 설명, 인터페이스 문서, 이 문서의 0-6c5t·0-6c5x·0-6c5y·0-6c5z 줄을 고쳤다.

#### 0-6c6b: 코어가 세션 알림으로 녹화 여부와 검사점 틱을 정한다 (구현과 검증, 2026-12-18, 클라우드 VM)

* **사용자 결정** "세션 알림에 실음"(2026-12-18): 세션을 녹화하는지와 검사점 주기를 세션 알림(`SessionInfo`)에 싣고, 코어가 시뮬레이터의 기록기와 같은 규칙으로 검사점 틱을 정한다. 지금까지는 한 프로세스 조정자가 기록기의 `checkpoint_due`와 기록 여부를 코어 쪽에 틱마다 넘겼다.
  * `SessionInfo`에 `recorded`와 `checkpoint_interval_s`(`Seconds`)를 끝에 더했다. 엔진(`SimulationEngine`)의 같은 이름 설정이 알림에 실린다. 기본은 녹화 안 함, 300초(기록기의 기본)다.
  * 녹화한다고 알린 세션이면 코어 쪽(`CoreSide`)이 기록 여부를 켜고, 검사점 틱을 스스로 정한다. 규칙은 기록기(`recording/parts.py`)와 같다: 세션의 첫 틱, 그 뒤 주기마다.
  * 이때 엔진은 틱을 시작하기 전에 알린 주기의 기록기가 붙어 있는지 보고, 코어가 틱을 끝낸 뒤 코어의 검사점이 기록기의 것과 같은지 본다. 다르면 `ValueError`다.
  * 녹화한다고 알리지 않은 세션은 예전처럼 조정자가 기록기의 검사점과 기록 여부를 넘긴다(한 프로세스 전용). 엔진을 만든 뒤 기록기를 붙이는 시험과 도구가 많기 때문이다.
  * 녹화하는 쪽은 엔진을 만들 때 알린다: 호스트(`recorded=self.record`, 리플레이는 `ReplaySession.build_engine(recorded=...)`), `run_headless`, 골든 도구의 리플레이 경우, `tools/replay_session.py`.
* **알려진 한계**: 기록기를 붙인 엔진을 재설정하면 코어는 검사점 주기를 새로 시작하지만 기록기는 그렇지 않아 검사점 비교가 실패한다. 지금은 시험만 재설정하고, 그 시험들은 녹화한다고 알리지 않는다.
* **남은 것**: 녹화하지 않는다고 알린 세션의 기록기, 콘솔의 명령, 리플레이의 코어 입력, STCA 실제값 비교의 분리 상실, 리플레이의 관계 갱신은 아직 조정자가 직접 넘긴다.
* **검증**: 코어 쪽을 켠 골든 10개 경우(e125, 검토 반영 뒤 e128), 끈 골든(e126), 코어 쪽과 자기 참가자를 켠 DDS 골든(e127)이 모두 기준(e44)과 같다. 끈 전체 시험 793건 통과(2건 건너뜀), DDS 버스 시험 224건 통과. 검토 반영 뒤 엔진 분리·호스트·인터페이스·도구·리플레이·녹화 시험 106건이 한 프로세스와 DDS 버스에서, 호스트·리플레이·녹화 시험 50건이 코어 쪽을 켜고 다시 통과했다. 새 시험은 코어 쪽을 켠 경우와 끈 경우 모두, 알림에 녹화 여부와 주기가 실리는지, 코어 쪽이 기록기와 같은 틱에 검사점을 잡는지, 알린 녹화와 기록기가 다르면 거절하는지, 알리지 않은 세션은 예전처럼 조정자가 넘기는지를 본다.
* **검토 반영**: 알린 녹화를 틱 중간이 아니라 틱 시작 전에 확인하게 했다(실패하면 틱이 반쯤 진행된 채 남지 않게). 검사점을 셀 수 없는 기록기도 거절한다. 주기는 IDL의 `Seconds`로 썼다. 코어 쪽 설명, 인터페이스 문서, 이 문서의 0-6c5t·0-6c5x·0-6c6a 줄을 고쳤다.

#### 0-6c6c: 코어가 세션 알림으로 시계의 틱 빈도를 맞춘다 (구현과 검증, 2026-12-18, 클라우드 VM)

* **사용자 결정** "세션 알림에 실음"(2026-12-18): 표시(`TimeSync`)는 틱과 시각만 싣고 틱 길이는 싣지 않는다. 그래서 세션의 틱 빈도를 세션 알림에 싣고, 따로 도는 코어가 그것으로 자기 시계의 틱 길이를 맞춘다. 지금까지는 한 프로세스 조정자가 같은 빈도의 시계를 만들어 넘겼다.
  * `SessionInfo`에 `tick_rate_hz`(uint16)를 끝에 더했다. 엔진은 자기 시계의 빈도를 싣는다. 1 이상 65535 이하의 정수 Hz가 아니면 알리기 전에 `ValueError`다.
  * 코어 쪽(`CoreSide`)은 세션을 열 때 코어 시계의 `tick_rate`를 그 값으로 맞춘다. 0이면(빈도를 싣지 않은 예전 알림) 세션을 거부한다.
  * 한 프로세스의 `split_core` 조정자는 이제 코어에 기본 시계(1 Hz)를 넘기고, 빈도는 세션 알림이 맞춘다. 코어는 세션을 열기 전에는 틱 길이를 읽지 않는다.
  * 콘솔의 명령은 이미 버스(`atc_v1_control_input`)로 간다. `SimulationEngine.submit_command`는 시험만 부른다.
* **남은 것**: 리플레이의 코어 입력, STCA 실제값 비교의 분리 상실, 리플레이의 관계 갱신, 녹화한다고 알리지 않은 세션의 기록기는 아직 조정자가 직접 넘긴다. 코어를 따로 띄우는 실행 모듈도 아직 없다.
* **검증**: 코어 쪽을 켠 골든 10개 경우(e129), 끈 골든(e130), 코어 쪽과 자기 참가자를 켠 DDS 골든(e131)이 모두 기준(e44)과 같다. 끈 전체 시험 793건 통과, 1건 실패(2건 건너뜀): 실패는 화면 표시 설정 시험의 글꼴 크기 확인으로, 이 변경과 관계없고 혼자 다시 돌리면 통과한다. DDS 버스 시험 225건 통과. 검토 반영 뒤 엔진 분리·호스트·인터페이스·도구 시험 75건이 한 프로세스와 DDS 버스에서 다시 통과했다. 새 시험은 2 Hz 세션을 코어 쪽을 켜고 끄고 400틱 돌려 결과가 같은지, 코어 시계가 알림의 빈도를 따르는지, 빈도 없는 알림과 정수가 아닌 빈도를 거부하는지를 본다.
* **검토 반영**: 엔진이 틱 빈도를 알리기 전에 범위와 정수인지 확인하게 했다(0.5 Hz가 0으로, 2.5 Hz가 2로 바뀌어 실리지 않게). 엔진과 코어 프로세스의 시계 설명, 인터페이스 문서, 이 문서의 0-6c5u 줄을 고쳤다.

#### 0-6c6d: 코어가 자기 세션의 끝을 스스로 처리한다 (구현과 검증, 2026-12-18, 클라우드 VM)

* **사용자 결정** "따로 띄움"(2026-12-18): 코어는 `python -m agent`처럼 다른 터미널에서 `python -m core`로 띄우고, 시뮬레이터는 그 코어를 기다린다(시뮬레이터가 코어를 직접 띄우는 것은 나중에 더할 수 있음). 그 전에 따로 도는 코어가 스스로 할 수 있어야 하는 것 하나를 먼저 옮겼다. 진입점과 기다리는 시뮬레이터는 0-6c6e에서 다룬다.
* **문제**: 한 프로세스의 `split_core` 조정자는 세션을 바꾸거나 엔진을 닫을 때 코어의 몫도 대신 했다. 코어 엔진과 틱 몫을 재설정하고, 코어가 낸 스트립·MOA 현황·비행장·끝난 비행을 거두고, 코어 운영의 읽개를 닫고, 코어 World를 비웠다. 세션 시작 때 비행장 상태도 조정자가 코어의 버스로 냈다. 따로 도는 코어에서는 조정자가 이것을 할 수 없다.
* **구현**(`runtime/core_side.py`, `runtime/core_process.py`):
  * 세션을 여는 표시(`PHASE_BETWEEN_TICKS`가 세션 수를 실음)를 받으면, 코어 쪽은 그 표시가 센 메시지를 들이기 전에 열린 세션을 끝낸다(`end_session`). 보낸 비행 자료를 거두고, 운영의 읽개를 닫고, 코어 엔진과 틱 몫을 재설정하고, World와 레이더 그림을 놓는다. 들이기 전에 끝내므로 새 세션의 메시지는 버려지지 않는다. 새 세션의 메시지를 들이기 전이라는 점에서 조정자의 재설정과 같다(조정자는 새 `SessionInfo`와 버스 비우기보다도 먼저 했다).
  * 시뮬레이터가 세션 알림을 거두고(`SessionInfo` dispose) 다른 세션을 알리지 않으면, 코어 쪽은 기다리는 표시가 없을 때 그 세션을 끝낸다. 거둔 뒤에 같은 세션이 다시 알려지면(재설정) 끝내지 않고, 그것을 알리는 표시가 끝낸다. 표시보다 먼저 받은 세션은 그 표시를 위해 남겨 둔다.
  * 세션을 열 때 코어 쪽이 비행장 상태를 직접 낸다. 조정자는 코어 쪽이 없을 때만 낸다.
  * `CoreProcess.close()`는 읽기를 멈추기 전에 자기 세션의 비행 자료를 거둔다(`CoreSide.withdraw`). 가진 것은 놓지 않아 닫은 뒤에도 읽을 수 있다.
  * 조정자는 코어 쪽이 있으면 코어의 재설정, 비행 자료 거둠, 코어 World 비우기, 코어 운영 읽개 닫기, 코어의 세는 창 비우기를 하지 않는다. 버스 비우기와 문이 붙잡은 것 버리기(한 프로세스 전용)는 그대로 한다.
* **차례의 변화**: 한 프로세스에서 코어의 거둠이 조금 늦어졌다. 재설정에서는 새 `SessionInfo`와 버스 비우기 뒤, 엔진을 닫을 때는 `SessionInfo` dispose 뒤에 간다. 코어 재설정이 거두는 STCA 경보도 이제 버스 비우기 뒤에 가므로 콘솔에 닿는다. 콘솔은 `SessionInfo`가 올 때마다 새 세션으로 보므로, 그 뒤에 오는 지난 세션의 dispose도 그대로 받는다.
* **남은 것**: `python -m core` 진입점, 코어를 기다리는 시뮬레이터(0-6c6e; 진입점 이름은 `python -m corehost`가 됐다). 따로 도는 코어는 세션 끝에 문이 붙잡은 것을 버릴 수 없다(그때 문은 새 세션의 메시지도 붙잡고 있다). 시뮬레이터가 마지막 표시 뒤에 보낸 메시지가 있으면 새 세션의 첫 표시 몫으로 나가므로, 0-6c6e에서 다룬다. 콘솔 입력(문 밖)은 이제 새 세션을 여는 표시에서 버려지므로, 따로 도는 코어에서는 새 `SessionInfo` 직후의 입력이 버려질 수 있다. 리플레이의 코어 입력, STCA 실제값 비교의 분리 상실, 리플레이의 관계 갱신, 녹화한다고 알리지 않은 세션의 기록기는 아직 조정자가 직접 넘긴다.
* **검증**: 코어 쪽을 끈 골든 10개 경우(e132), 켠 골든(e133), 코어 쪽과 자기 참가자를 켠 DDS 골든(e134, 검토 반영 뒤 e135)이 모두 기준(e44)과 같다. 끈 전체 시험 795건 통과(2건 건너뜀), DDS 버스 시험 226건 통과. 검토 반영 뒤 엔진 분리 시험 58건, DDS 버스의 엔진 분리·호스트·콘솔 시험 124건이 다시 통과했다. 새 시험은 코어 프로세스가 세션을 열 때 비행장 상태를 내는지, 같은 세션을 다시 알리면 지난 세션을 거두고 새로 여는지, 세션 알림을 거두면 코어가 스스로 끝내는지, 거둔 뒤 바로 다시 알린 세션은 그 표시가 올 때까지 열어 두는지, 세션을 끝내다 실패해도 표시에 답하는지, 세션이 열린 채 닫으면 보낸 것을 거두는지를 본다.
* **검토 반영**: 세션을 끝내다 실패하면 그 표시도 들이고 답하게 했다(두 쪽 표시의 짝이 어긋나지 않게). 위의 시험 두 경우(다시 알린 세션, 열린 채 닫기)를 더했다. 진행 목록의 문장 끝, 0-6c5t의 비행장 상태 줄, 이 절의 차례 설명과 남은 것, 엔진의 세션 발행 설명을 고쳤다.

#### 0-6c6e: 코어를 자기 프로세스로 띄우고 시뮬레이터가 기다린다 (구현과 검증, 2026-12-18, 클라우드 VM)

* **사용자 결정** "따로 띄움"(2026-12-18)의 나머지: 코어는 다른 터미널에서 띄우고, 시뮬레이터는 그 코어를 기다린다.

  ```bash
  python -m corehost                              # 운영 코어
  python -m sim --separate-core --no-record       # 코어를 기다리는 시뮬레이터
  ```

* **진입점 이름**: `python -m core`로 하려 했으나 `core/` 패키지는 시뮬레이터 쪽과 옛 엔진 패키지를 가져오지 않는다는 경계 규칙(`core/test/test_boundary.py`, 1단계에 C++로 옮길 모듈)이 있다. 진입점은 세션 계획의 재구성(`scenario.session_rebuild`)과 경로 조회(`traffic.routes`)를 코어에 넘겨야 하므로, 규칙을 고치지 않고 따로 `corehost/` 패키지를 두었다.
* **구현**:
  * `corehost/__main__.py`: DDS 버스(`use_dds`, 파티션은 `ATC_BUS_PARTITION`)에 `CoreProcess`를 `separate=True`로 만들고, 표시에 답하며 돈다. 세션이 열리고 끝날 때 한 줄씩 알린다. 한 단계가 실패하면 알리고 계속 돈다(시뮬레이터는 그 답을 기다리다 그만둔다). 시뮬레이터보다 먼저 떠도 되고, 시뮬레이터가 끝난 뒤 다시 뜬 시뮬레이터도 받는다. 경로 조회는 늘 켜 두되 라이브 비행이 없으면 묻지 않는다(`--no-routes`로 끔). 콘솔이 나중에 붙어도 코어의 그림을 받도록 `RETAINED`를 둔다.
  * 다른 프로세스에서는 표시 뒤에 만든 읽개를 상대의 쓰개가 아직 찾지 못했을 수 있다(DDS 발견). 그래서 문에 미리 읽는 방식(`GatedBus(early=True)`, `bus/gate.py`)을 더했다. 문을 만들 때 셈하는 토픽마다 읽개를 하나 두고, 문의 읽개는 그 읽개가 자기를 만든 뒤에 받은 것을 나눠 받는다. 코어 프로세스와 시뮬레이터의 문이 이 방식을 쓴다. `close_sources()`가 그 읽개를 닫는다.
  * `DdsBus.open_writers`, `remote_readers`, `wait_for_readers`(`bus/dds.py`): 쓰개를 미리 만들고, 다른 참가자의 읽개를 찾았는지 본다(같은 참가자의 읽개는 빼고 센다).
  * 코어 프로세스(`runtime/core_process.py`, `separate`): 자기가 시뮬레이터에 쓰는 토픽(`FROM_CORE`와 TIME)의 쓰개를 미리 만들고, 세션을 열기 전에 시뮬레이터가 그것을 읽는지 기다린다(`CoreSide.before_open`).
  * 시뮬레이터 엔진(`runtime/simulation_engine.py`, `separate_core`): 코어를 만들지 않는다(`core`, `core_tick`, `events`가 없음). 세션 시나리오와 DDS 버스만 받는다. 코어가 읽는 토픽(`FROM_SIMULATOR`, TIME, SESSION)의 쓰개를 미리 만들고, 세션을 알리기 전에 코어가 그것을 읽는지, 자기 문이 코어의 쓰개를 찾았는지 기다린다(`core_wait_s`, `GatedBus.wait_for_writers`). 다른 참가자의 읽개와 쓰개면 코어의 것으로 보므로, 한 파티션의 두 번째 시뮬레이터나 코어는 가려내지 못한다. 그다음 잠시(0.2초) 기다렸다가 문에 온 것을 버린다. 지난 세션을 돌린 코어의 사건 이력(EVENTS는 TRANSIENT_LOCAL)이 셈 밖으로 오기 때문이다. 표시마다 코어의 답을 `core_timeout_s`(120초, 코어가 세션을 열 때 시뮬레이터를 기다리는 60초보다 길게)까지 기다린다. 틱 결과의 코어 몫은 비어 있고, 사건은 코어가 번호를 매긴 시뮬레이터의 사건이다. 코어의 물건이 필요한 것(`submit_command`, `set_controllers`, `refresh_relationships` 등)은 분명한 오류로 거절한다. 코어의 속성을 옛 이름으로 넘겨주는 것(`stca`, `scheduler` 등)은 코어가 없다는 일반 오류(`None`의 속성 없음)로 끝난다. 조정자가 코어를 직접 돌리는지는 `_core_local` 하나로 본다.
  * 시뮬레이터 호스트와 CLI(`sim/host.py`, `sim/cli.py`, `sim/__main__.py`): `--separate-core`, `--core-wait`. 코어 쪽 경로 조회는 코어 프로세스가 한다.
* **남은 것**: 따로 띄운 세션의 기록(어디서 쓸지 사용자에게 물음). 그때까지 `--separate-core`는 `--no-record`가 있어야 하고 리플레이는 받지 않는다. 0-6c6d에서 남긴 것 가운데, 세션 끝에 문이 붙잡은 것은 이제 새 세션의 읽개가 생길 때 버려진다(문의 읽개는 자기를 만든 뒤에 온 것만 받는다). 세션마다 새로 만들지 않는 읽개는 예외다. 코어 틱의 AI 설정 읽개(`CoreTick._ai_settings`)는 붙잡았다가 들이지 못한 설정을 다음 세션으로 가져갈 수 있다. 다만 마지막 표시 뒤에 보낸 셈하는 메시지가 새 세션의 읽개가 생긴 뒤에 닿으면 첫 표시 몫으로 들어간다. 그런 메시지는 단계가 실패했을 때만 생긴다. 새 `SessionInfo` 직후의 콘솔 입력이 버려질 수 있는 것, 거둔 세션을 `session_id`로만 맞추는 것도 그대로다. 시뮬레이터가 코어를 직접 띄우기, 콘솔(`ui.app`)에서 따로 띄운 코어 쓰기는 나중 일이다.
* **검증**: 코어 쪽을 끈 골든 10개 경우(e136), 코어 쪽과 자기 참가자를 켠 DDS 골든(e137)이 모두 기준(e44)과 같다. 전체 시험 801건 통과(2건 건너뜀), DDS 버스 시험 232건 통과. 새 시험은 `python -m corehost`를 하위 프로세스로 띄워, 따로 띄운 코어와 도는 시뮬레이터 쪽의 틱마다 사건과 실제 위치가 한 프로세스의 코어와 같은지(재설정 포함), 콘솔이 코어의 스트립과 그 거둠을 받는지, 코어가 없으면 시뮬레이터가 기다림을 그만두는지, 세션 시나리오와 DDS 버스가 없거나 기록·에이전트를 넘기면 버스에 읽개를 만들기 전에 거절하는지, 미리 읽는 문의 읽개가 자기를 만든 뒤에 온 것만 받는지, 쓰개가 다른 참가자의 읽개를 찾았는지 알려 주는지를 본다. 손으로도 두 터미널에서 `python -m corehost`와 `python -m sim --separate-core --no-record`를 띄워 세션이 열리고 끝나는 것을 확인했다.
* **검토 반영**: 따로 띄운 엔진이 세션을 열 때 레이더 관측 검사와 세션 메타데이터(자리, 시드)를 시뮬레이터 운영이 묶이기 전에 읽어 건너뛰던 것을 시나리오의 계획에서 읽게 고쳤다. 시뮬레이터가 코어의 쓰개도 찾은 뒤 기다렸다 버리게 했다(지난 세션 사건 이력이 늦게 오는 경우). 엔진을 만들다 실패하거나 닫다 실패해도 시뮬레이터의 코어 읽개를 닫게 했다. `corehost`가 재설정 때 지난 세션의 끝도 알리게 했다. 시뮬레이터가 코어의 답을 기다리는 시간을 코어의 기다림보다 길게 했다. 진입점 이름(`python -m core`로 남아 있던 곳), 문과 시뮬레이터 쪽의 버리기 설명, `CoreProcess.run`과 틱 결과 합치기의 설명, 엔진 속성 주석, 위의 남은 것을 고쳤다.

#### 0-6c6f: 따로 띄운 코어가 세션 기록의 자기 부분을 쓴다 (구현과 검증, 2026-12-20, 클라우드 VM)

* **사용자 결정** "코어가 자기 부분을 씀"(2026-12-20): 코어를 따로 띄운 세션의 기록은 코어와 시뮬레이터가 각자 자기 부분을 쓰고, `recording.merge`로 합친다. 같은 날 사용자는 이후 설계 질문은 추천안으로 정해 진행하라고 했다(아래 이름·머리말을 싣는 방식과 메모를 두는 곳은 그렇게 정했다).

  ```bash
  python -m corehost                              # 운영 코어 (--log-dir, 기본 logs/)
  python -m sim --separate-core                   # 코어를 기다리는 시뮬레이터
  python -m recording.merge logs/NAME.core.ndjson logs/NAME.truth.ndjson -o logs/NAME.jsonl
  ```

* **이름과 머리말은 세션 알림에**: `SessionInfo`에 `record_json`(문자열, `{"name", "header"}`)을 더했다. 녹화하는 세션이면 시뮬레이터가 로그 이름(확장자 없는 파일 이름)과 로그 머리말을 싣고, 아니면 빈 문자열이다. 두 부분이 같은 머리말을 가져야 `recording.merge`가 짝을 맞추고(`truth_header`의 시나리오·시드·만든 시각), 합친 로그의 머리말은 코어 부분의 것이기 때문이다. 녹화 여부·검사점 주기·틱 빈도를 세션 알림에 실었던 앞의 결정(0-6c6b, 0-6c6c)과 같은 방식이다.
* **구현**:
  * `recording.session_recorder.session_header`: 로그 머리말을 따로 만든다. `SessionRecorder(path, header=...)`는 미리 만든 머리말을 쓸 수 있다.
  * `recording.session_recorder.TruthPartRecorder`: 시뮬레이터 쪽 기록기. 로그 경로 옆 `NAME.truth.ndjson`에 실제 상태 부분만 쓰고, 콘솔 메모(AI 켜기·끄기, 교관 메모)도 이 부분에 쓴다. 따로 띄운 코어는 콘솔 메모를 보지 않기 때문이다. `recording.merge`는 한 틱의 메모를 두 부분에서 모두 받으므로 합친 로그는 같다. 메모 쓰기(`note`)는 두 부분 기록기의 공통 부분으로 옮겼다.
  * `recording.parts.core_part_recorder(directory)`: 따로 띄운 코어가 녹화하는 세션마다 `<directory>/NAME.core.ndjson`에 코어 부분을 쓰는 기록기를 만든다. 이름은 버스에서 오므로 평범한 파일 이름만 받는다(디렉터리, `..`, 점으로 시작하는 이름, Windows 장치 이름은 거절). `record_json`과 `announced_record`가 같은 규칙을 쓴다.
  * 코어 쪽(`runtime/core_side.py`, `recorder_for`): 녹화한다고 알린 세션을 열 때 기록기를 만들고, 틱 끝(`PHASE_FLIGHT_DONE`)마다 코어 몫을, 검사점 틱이면 코어 검사점을 쓴다. 세션이 끝나거나(`end_session`) 닫힐 때 기록기를 닫는다. `CoreProcess`와 `corehost`가 넘긴다(`--log-dir`, `--no-record`). 한 프로세스에서는 넘기지 않으며 조정자의 기록기가 두 부분을 쓴다.
  * 시뮬레이터 엔진(`separate_core`): 녹화하는 세션이면 로그 이름(`record_name`)과 머리말(`record_header`, 또는 계획으로 머리말을 만드는 `make_record_header`)이 있어야 한다. 머리말은 시나리오가 계획을 만든 뒤, 세션을 알리기 전에 계획으로 만든다(훈련 자리와 세션 설정이 머리말에 들어가야 리플레이가 된다). 첫 틱 전에 기록기가 실제 상태 부분만 쓰는지와 알린 머리말·검사점 주기를 쓰는지 본다.
  * 시뮬레이터 호스트와 CLI: `--separate-core`가 `--no-record`를 요구하지 않는다. 호스트는 로그 경로를 정하고 머리말을 계획으로 만들게 엔진에 넘긴다. 따로 띄운 코어면 `TruthPartRecorder`, 아니면 같은 머리말로 `SessionRecorder`를 연다. 따로 띄운 코어로 세션 리플레이는 아직 하지 않는다.
* **남은 것**: 두 부분은 각 프로세스의 로그 디렉터리에 남고, 합치기는 손으로 한다(`python -m recording.merge`). 코어를 `--no-record`로 띄우면 시뮬레이터의 실제 상태 부분만 남아 합칠 수 없다. 코어 쪽 기록이 실패하면 그 틱의 답이 늦어지고 `corehost`가 오류를 알린다. 0-6c6e의 남은 것(AI 설정 읽개, 실패한 단계 뒤의 셈, 새 `SessionInfo` 직후의 콘솔 입력, `session_id`로만 맞추는 거둠, 같은 파티션의 두 번째 시뮬레이터나 코어, 시뮬레이터가 코어를 띄우기, 콘솔에서 따로 띄운 코어 쓰기)은 그대로다.
* **검증**: 코어 쪽을 끈 골든 10개 경우(e139는 검토 반영 전, e140은 반영 뒤), 코어 쪽과 자기 참가자를 켠 DDS 골든(e141)이 모두 기준(e44)과 같다. 전체 시험 803건 통과(2건 건너뜀), DDS 버스 시험 234건 통과. 새 시험은 `python -m corehost --log-dir`를 하위 프로세스로 띄워 녹화하는 세션을 200틱 돌리고(검사점 4개, 중간에 메모 하나), 코어 부분과 시뮬레이터 부분을 합친 로그가 한 프로세스의 `SessionRecorder` 로그와 기록마다 같은지 본다. 버스에서 온 로그 이름이 경로나 장치 이름이면 거절하는지, 녹화하는 세션이 이름과 머리말 없이 따로 띄운 코어를 쓰면 버스에 읽개를 만들기 전에 거절하는지, 호스트가 계획으로 만든 머리말(훈련 자리, 세션 설정)을 세션 알림에 싣고 같은 머리말로 기록하는지도 본다.
* **검토 반영**: 호스트가 로그 머리말을 엔진을 만들기 전에 만들어, 아직 계획이 없는 시나리오에서 훈련 자리와 세션 설정이 머리말에서 빠지던 것(그런 로그는 리플레이가 안 됨)을 엔진이 계획을 만든 뒤 세션을 알리기 전에 만들게 고쳤다(`make_record_header`). 로그 이름에서 Windows 장치 이름도 거절하게 했다. README의 따로 띄우기 설명을 고쳤다.
