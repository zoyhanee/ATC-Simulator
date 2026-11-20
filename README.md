# ATC Simulator

> Ontology-driven Air Traffic Control Simulation Game and AI Research Platform

---

# Overview

ATC Simulator는 현실의 항공교통관제(Air Traffic Control)를 디지털 세계(Digital World)로 모델링하는 **Ontology-driven Event Simulation Framework**이다.

프로젝트의 첫 번째 목표는

**플레이어가 항공교통관제사(Air Traffic Controller)가 되어 여러 항공기를 안전하게 분리(Separation)하고, 효율적으로 공역을 운영하는 현실 기반 ATC Simulation Game을 개발하는 것**이다.

동일한 Simulation Engine 위에서

* Human Controller
* Rule-based Controller
* AI Controller

가 동일한 Command Interface를 사용하도록 설계하여,

* Replay Engine
* Offline Reinforcement Learning
* Human-AI Collaboration
* Digital Twin Airspace

연구를 위한 공통 플랫폼으로 확장하는 것을 목표로 한다.

---

## 초기 환경 설정

### 1. 저장소 클론

```bash
git clone <repository-url>
cd ATC-Simulator
```

### 2. Python 가상환경 생성

Python 3.12 환경을 기준으로 개발한다.

```bash
python3.12 -m venv .venv
```

가상환경을 활성화한다.

**macOS / Linux**

```bash
source .venv/bin/activate
```

**Windows**

```powershell
.venv\Scripts\activate
```

### 3. 의존성 설치

가상환경이 활성화된 상태에서 프로젝트에 필요한 패키지를 설치한다.

```bash
pip install -r requirements.txt
```

현재 주요 의존성은 다음과 같다.

* `pygame` : ATC Simulator UI
* `pytest` : 테스트 실행

### 4. 설치 확인

```bash
python --version
pygame
pytest --version
```

Python 및 주요 패키지가 정상적으로 설치되었는지 확인한다.

---

## 시뮬레이터 실행 (MCRC WAO 훈련 콘솔)

```bash
python -m ui.main                 # 세션 설정 화면으로 시작 (WAO·난이도·기지별 쏘티 선택)
python -m ui.main --scenario WAO6 --difficulty HARD --start 13:30 --duration 120 --no-setup
python -m ui.main --scenario WAO3 --daily GUNSAN=55 --daily GWANGJU=35 --no-setup
python -m ui.main --scenario WAO1-SCRIPT  # 고정 WAO1 시나리오 (예전 기본값)
python -m ui.main --ai            # 규칙 기반 AI WAO를 켠 상태로 시작
python -m ui.main --scenario CONFLICT   # 기존 데모 시나리오 (ARRIVAL / CONFLICT)
```

견습생은 **MCRC 무기배정장교(WAO)** 포지션을 맡는다.
기지 출발관제(Departure)로부터 전투기 편조를 이양받아, 비행계획에 배정된 MOA 진입점까지 유도한 뒤
해당 MOA의 항공통제사(Weapons Controller)에게 이양한다.

| 포지션 | 담당 기지 |
| --- | --- |
| WAO 1 서북부 | 서산, 수원 |
| WAO 2 동북부 | 원주, 강릉 |
| WAO 3 서남부 | 군산, 광주 |
| WAO 5 중북부 | 청주, 중원 |
| WAO 6 동남부 | 예천, 대구, 사천 |

![WAO6 HARD](docs/screenshots/console_wao6_hard.png)

### 세션 설정 (WAO 선택 · 난이도 · 시간당 쏘티)

시작 시 또는 상단 `SETUP` 버튼(`F2`)으로 설정 화면이 열린다(열려 있는 동안 시뮬레이션 정지, `Enter` 시작, `Esc` 닫기).

![Setup](docs/screenshots/console_setup.png)

* **WAO 1/2/3/5/6 선택** → 담당 기지, MOA 현황판(아래 표), 화면 중심·범위가 자동 설정된다 (`W` 키로 담당 구역 보기 복귀)
* **난이도**: 전국 일 쏘티, 임무 연장(MOA 지연) 확률, 타 부대 MOA 점유율, 생성 민항기 수

| 난이도 | 전국 일 쏘티 | 기지당 일 쏘티 | 기지당 피크 /h | 임무 연장 | 타 부대 점유 | 민항기/h |
| --- | --- | --- | --- | --- | --- | --- |
| TRAINING 교육 | 240 | 22 | 3 | 10 % | 25 % | 6 |
| NORMAL 보통 | **475** (평시 450~500) | 43 | 6 | 20 % | 40 % | 10 |
| HARD 어려움 | 600 | 55 | 7.6 | 30 % | 55 % | 16 |
| SURGE 최대 | **720** (이 이상은 거의 없음) | 65 | 9 | 40 % | 70 % | 22 |

* 비행 07:00~21:30, 점심(12시)·저녁(18시)에는 거의 뜨지 않고 오전·오후 파도에 몰린다. 하루 720 쏘티일 때의 시간대 분포(아래)를 기준으로, 다른 날은 같은 모양으로 비례 축소 (475 쏘티 → 피크 전국 66/h)

| 시각 | 07 | 08 | 09 | 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 19 | 20 | 21(~21:30) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 전국 쏘티/h (720 기준) | 25 | 65 | 95 | 100 | 65 | 5 | 55 | 95 | 100 | 60 | 20 | 5 | 15 | 10 | 10 |

* 전투비행기지 11곳 분담. 보통일 때 피크 WAO1·2·3·5 약 12 쏘티/h(≈5 편조/h), WAO6 약 18 쏘티/h(≈7 편조/h). 최대일 때 각각 18 / 27 쏘티/h
* **기지별 일 쏘티**는 `-` `+`로 5 단위 조정(전국 환산 720 초과 시 경고 표시)하고, 시간대별 비율은 위 프로파일(`scenario/sortie_plan.HOURLY_PROFILE`)을 따른다. 설정 화면에 담당 WAO의 시간대별 쏘티 막대그래프와 세션 구간, 시작 시각/세션 피크 /h, 세션 예상 쏘티가 표시된다
* 쏘티는 항공기 대수 기준(4기 편조 = 4쏘티), 편조 구성 1기 10 % · 2기 60 % · 4기 30 % (평균 2.5기)
* 시작 시각(07:00~21:00, 화면 시계는 현지시각 `L`), 세션 길이 30~240분, seed, 민항기 SIM/LIVE, AI on/off
* 비행계획 생성: 기지별 이륙 슬롯이 시간대 프로파일 밀도를 따름(간격 ± 40 %) → 편조마다 담당 MOA 중 계획 시간대에 비어 있는 최인근 MOA 배정. 이륙은 비행시간대 안에서만. 계획 MOA 예약은 이륙 30분 전부터
* 계획 꼬임: 임무 연장(짧게 3~9분 → 대기, 길게 11~25분 → 10분 초과 대기로 재배정), 타 부대 편조가 공유 MOA를 먼저 점유
* 설정값은 세션 로그 header(`metadata.session`)에 기록된다

| 포지션 | MOA 현황판 (가정: 기지에서 가까운 FL300 이상 MOA, `korea_mcrc.WAO_MOA_POOLS`에서 수정) |
| --- | --- |
| WAO1 | MOA 1, 88, 80, 16, 17, 18, 19H, 2H |
| WAO2 | MOA 5, 6, 7, 8, 30H, 31H, 107, 9W |
| WAO3 | MOA 17, 15, 20, 19H, 25H, 21, 26H, 2H |
| WAO5 | MOA 5, 11, 2H, 3H, 6, 30H, 10, 27N |
| WAO6 | MOA 14, 11, 27S, 26H, 10, 13W, 27N, 12W, 9W, 3H |

기지별 기종(`BASE_AIRCRAFT`)과 호출부호(`BASE_CALLSIGNS`)는 **가정값/가상값**이다.

### WAO1 고정 시나리오 (`--scenario WAO1-SCRIPT`)

| 편조 | 상황 | 기대 조치 |
| --- | --- | --- |
| FALCON01 (수원) | 배정 MOA 1 사용 편조 임무 지연 → 대기 10분 초과 | 최인근 사용 가능 MOA로 재배정 |
| EAGLE11 (서산) | 배정 MOA 88 짧은 지연 | holding 후 진입·이양 |
| SABER21 (서산) | 정상 (MOA 80) | 직행 후 이양 |
| TIGER31 (수원) | 늦게 이륙, MOA 1 해제 대기 | holding 후 진입·이양 |
| 민항기 (ACC) | Y711 / Y722 / B576 / G597 실제 항로 교통 | STCA 경보 시 고도 분리 |

WAO1 MOA 현황판: MOA 1, 2H, 16, 17, 18, 19H, 80, 88 (eAIP ENR 5.2).
출발기는 기지의 **active runway 방향으로 이륙 → 5 NM 직진 → 배정 MOA 방향으로 선회**하여
기지 TCA(eAIP ENR 2.1)를 벗어나는 지점에서 MCRC로 이양된다. 이양 고도 제한은 TCA 상한 기준.

### 활주로 / Active runway

* 활주로: OurAirports 데이터의 실제 활주로 좌표·방향 (11개 공군기지 + 주요 민간공항)
* Active runway: 시나리오의 기지별 지상풍으로 **정풍 성분이 가장 큰 방향을 자동 선택**
* 강사 변경: 레이더에서 **기지 클릭** → 오른쪽 BASE 패널에서 `RWY xx` 선택(수동, `*` 표시), `AUTO` 로 자동 복귀,
  `WIND± / KT±` 로 바람 변경. 변경 내역은 `ACTIVE_RUNWAY_CHANGED` 이벤트로 기록된다
* 화면: 활주로 실제 형상(확대 시) / 방향 막대(축소 시), active runway는 초록색 + 이륙 방향 화살표, 라벨에 `RWY 33L/33R 311/09`

### 공역도 레이어 (켜기/끄기)

레이더 오른쪽 위 버튼 또는 숫자 키로 토글한다.

| 키 | 레이어 | 출처 |
| --- | --- | --- |
| `1` | ROUTES 항로 (ENR 3.1 재래식 + 3.3 RNAV, 54개) | eAIP |
| `2` | FIXES 항로 고정점 이름 | eAIP |
| `3` | MOA (60개) | eAIP ENR 5.2 |
| `4` | ACMI / 공중급유(AAR) 구역 | eAIP ENR 5.2 |
| `5` | 금지·제한·위험구역 P/R/D (118개) | eAIP ENR 5.1 |
| `6` | Alert area / HTA | eAIP ENR 5.2 |
| `7` | TCA (14개 TCA, 54개 sector) | eAIP ENR 2.1 |
| `8` | CTR / Class B·C·D 반경 구역 | eAIP ENR 2.1 |
| `9` | 활주로 / active runway | OurAirports |
| `0` | KADIZ (공식 좌표) / JADIZ (근사) / CADIZ / Incheon FIR | eAIP ENR 5.2 / 2.1, 중국 국방부 2013 |
| - | COAST 해안선, GRID 경위도 | Natural Earth |

**재배정 기준 (규칙 기반 WAO / 평가 기준)**
* 예상 대기 = MOA 사용 가능 시각 − (현재 + ETA). 이미 holding한 시간도 포함한다.
* 예상 대기 > 10분(설정값) → 최인근 사용 가능 MOA로 재배정 (별도 승인 없음)
* 사용 가능 = 활성 상태 + 다른 편조 예약 없음 + 도착 시점에 비어 있음

### 레이더 콘솔 조작

| 조작 | 기능 |
| --- | --- |
| 마우스 휠 / `+` `-` | 줌 (10 NM ~ 1 500 NM, 커서 기준) |
| 빈 화면 좌클릭 드래그 / 휠 버튼 드래그 / 방향키 | 화면 이동 |
| `Home` / `W` | KADIZ 전역 보기 / 담당 WAO 구역 보기 |
| `F2` / `SETUP` | 세션 설정 화면 |
| 심볼 좌클릭 / `F` | 항적 선택 / 선택 항적으로 화면 중심 이동 |
| **심볼 우클릭** | 항적 상세정보 팝업 + 식별(ID) 지정 버튼 |
| **데이터블록 우클릭 드래그** | 데이터블록 위치 이동 (우클릭만 하면 자동 배치로 복귀) |
| 기지 클릭 | 기지 패널 (활주로·바람, 강사용 active runway 변경) |
| `T` | 공역·항로·고정점 이름과 지정고도 라벨 켜기/끄기 (기본 숨김) |
| `1`~`0` | 공역도 레이어 토글 |
| `Space` / `N` | 일시정지·재개 / 정지 중 1초 진행 |
| `,` `.` | 배속 (x1 ~ x32, 실시간 교통 모드에서는 x1 고정) |
| `I` | AI WAO 켜기/끄기 |
| `V` | 속도 벡터 1/2/4분 |
| `C` | 이양 수락 (Accept hand-off) |
| `H` | Heading (예: `270`, `L270`, `090R`) |
| `A` | 고도 FL (예: `190`) |
| `S` | 속도 kt |
| `D` | 배정 MOA 진입점 Direct |
| `L` | MOA holding fix에서 Holding |
| `M` | MOA 재배정 메뉴 (가까운 순, 사용 가능 여부 표시) |
| `O` | 항공통제사에게 이양 제의 |
| `R` | 자체 항법 복귀 |

**항적 심볼 = 식별(ID) 문자**, 색은 식별별로 다르다.

| ID | 의미 | ID | 의미 | ID | 의미 |
| --- | --- | --- | --- | --- | --- |
| F | 우군기 | I | Divert 가능 전투기 | A | Divert 불가 전투기 |
| J | 일본 | C | 중국 | R | 러시아 |
| N | 북한 | H | 적기 | S | 의심 |
| K | 가상적기 | P | 미식별 | U | 알수없음 |
| T | 중립 | | | | |

* 기본값: 시나리오 전투기 F
* **민항기는 위치한 ADIZ로 자동 식별**: KADIZ 안이면 국적과 무관하게 **F**, JADIZ **J**, CADIZ(중국 동중국해 ADIZ) **C**. KADIZ가 우선(이어도 부근 KADIZ/CADIZ 중첩), JADIZ/CADIZ 중첩 구역은 등록 국가로 판단. 항적이 경계를 넘으면 4초 주기로 다시 판단하고 `TRACK_IDENTITY_CHANGED`(`automatic`, `adiz`)로 기록
* ADIZ 밖(러시아·북한은 선포한 ADIZ가 없음)은 ICAO 24-bit 주소의 국가 블록(한국 F, 일본 J, 중국 C, 러시아 R, 북한 N, 그 외 T), 주소가 없으면 항공사 코드로 판단
* 관제사가 ID를 지정하면 자동 식별이 멈추고, 팝업의 `AUTO` 버튼으로 자동 식별로 되돌린다
* ADIZ 좌표: KADIZ eAIP 공식, CADIZ 중국 국방부 2013 발표 6개 좌표(해안 쪽 영해 경계는 근사), **JADIZ는 공식 좌표 목록이 공개되어 있지 않아 지도 기반 근사값** (`operations/adiz.py`)
* 상세 팝업의 ID 버튼으로 변경하며, 변경은 `TRACK_IDENTITY_CHANGED` 이벤트로 세션 로그에 기록된다 (학습 데이터)
* **속도**: 심볼 앞 속도 벡터의 길이 = 지정한 분(1/2/4) 동안 비행할 거리
* **데이터블록**: `호출부호 x편대수` / `현재FL 상승^강하v 허가FL` / 목적지 (전투기 배정 MOA, `*` 재배정, `HLD` 체공, `>WC` 이양 제의 중 · 민항기 도착 공항, `?` 추정 불확실)
* 블록 색 = 관제 상태: 초록 내 관제, 노랑 점멸 이양 대기, 하늘색 통제사에게 이양 제의 중, 보라 항공통제사, 흰색 출발관제, 회색 ACC
* 데이터블록은 다른 블록·심볼·라벨과 **겹치지 않도록 자동 배치**된다. 자리가 없으면 호출부호만, 그래도 없으면 숨기고(선택한 항적은 항상 표시), 수동으로 옮긴 블록은 그 위치를 유지한다
* 링: 주황 = 충돌 예측(STCA), 빨강 = 분리 상실
* 민항기 목적지는 adsb.lol 경로 DB(`/api/0/routeset`)의 추정값이며, 경유지가 있는 노선은 현재 비행 중인 구간의 도착 공항을 표시한다

### 실시간 민항 교통 (ADS-B)

민항기는 실제 항적으로, 전투기 쏘티는 시나리오 생성으로 운용한다.

```bash
python -m tools.live_traffic_check        # 이 컴퓨터에서 adsb.lol 접속·수신 확인
python -m ui.main --live                  # 실시간 민항 교통으로 WAO1 시작 (콘솔의 TRAFFIC 버튼으로도 전환)
python -m ui.main --replay logs/session_WAO1_<시각>.jsonl   # 기록된 실시간 세션의 민항 교통 재생
```

* 출처: [adsb.lol](https://www.adsb.lol) API (ODbL 1.0, 상업적 이용 가능·출처 표기 필요). 화면에 출처를 표시한다
* KADIZ를 덮는 2개 원(반경 250/200 NM)을 10초마다 조회(`--live-interval`), 기체별 중복 제거
* 군용 표시(dbFlags) 및 익명(`@@@`) 항적, 지상 항공기는 제외
* 수신 위치는 데이터 나이만큼 외삽해 현재 위치로 표시하고, 다음 수신까지 보고된 항적·속도·상승률로 추측항법. 60초 갱신이 없으면 제거
* 민항기는 ACC 소유라 견습생이 명령할 수 없고, 분리·STCA 계산에는 포함된다
* 실시간 모드에서는 배속이 x1로 고정된다
* 수신한 원본 스냅샷은 세션 로그에 `LIVE_TRAFFIC_SNAPSHOT` 이벤트로 저장되어, 같은 교통을 `--replay`로 그대로 재현할 수 있다(학습 데이터 결정성)
* 회사망 프록시나 SSL 인증서 문제로 실패하면 상단에 오류가 표시된다. macOS python.org 빌드는 `pip install certifi` 또는 `Install Certificates.command` 실행

### 세션 기록 (학습 데이터)

콘솔은 기본으로 `logs/session_<시나리오>_<시각>.jsonl` 에 세션을 기록한다 (`--no-record` 로 끔).

* `header` : 스키마 버전, 시나리오, seed, 포지션, 관제 주체
* `event`  : 이양, 명령(누가·무엇·결과), MOA 지연·재배정, 임무 시작, STCA, 분리 상실 …
* `radar`  : 4초(레이더 갱신 주기)마다 전 항적 상태, MOA 현황판, 경보
* `note`   : AI on/off 등 콘솔 조작
* `footer` : 최종 점수·결과

시뮬레이션 시간 기준으로 기록되며 같은 seed·같은 명령이면 같은 결과가 나온다(결정성).

규칙 기반 WAO로 데이터셋을 대량 생성:

```bash
python -m tools.run_headless --position WAO6 --difficulty HARD --duration 120 --seeds 1-50 --out-dir logs/batch
python -m tools.run_headless --script --seeds 1-50     # 고정 WAO1 시나리오
```

### 공역 데이터 갱신 (AIRAC)

공역·항로 데이터는 공개 eAIP(현재 AIP AMDT 12/26, 2026-11-12 발효)에서 만든 `operations/data/kr_airspace.json` 을 사용한다.

1. eAIP 페이지(ENR 2.1, 3.1, 3.3, 5.1, 5.2 …) 원문을 `operations/data/source/eaip_kr_<날짜>_enr.json` 으로 저장 (git 제외)
2. `pip install -r requirements-dev.txt`
3. `python -m tools.build_airspace_data` → 좌표 파싱, 개정 삭제분(AmdtDeleted) 제거, 호(arc) 보간, 결과 요약·경고 출력

### 데이터 관련 주의

* 공개 데이터: MOA·P/R/D·TCA·항로·KADIZ(eAIP), 활주로(OurAirports), 해안선(Natural Earth). 운용 목적 사용 금지
* **가상 값**: MOA 진입점·holding fix(MOA 경계에서 계산), 항공통제사 포지션(WC-MOA x), 항공기 성능값, 시나리오 지상풍
* 여러 원으로 정의된 구역(P73 등)은 볼록 껍질로 근사(`approx`)
* 실제 부대 절차·내부 데이터(보안 대상일 수 있음)는 이 공개 데이터 모듈에 넣지 말 것

---

## 테스트 실행

```bash
pytest
```

## 개발 환경

* Python 3.12
* Pygame 2.6.1
* Pytest 9.1.1
* macOS / Linux 개발 환경 기준

---

# Gameplay

플레이어는 **항공교통관제사(Air Traffic Controller)** 역할을 수행한다.

게임의 목표는

* 항공기를 안전하게 분리(Separation)하고
* 충돌을 방지하며
* 효율적으로 공역을 운영하는 것이다.

플레이어는 다음과 같은 관제 명령을 사용할 수 있다.

* Heading Vector
* Direct-To
* Altitude Assignment
* Speed Assignment
* Vertical Speed Assignment
* Holding
* Approach Clearance

항공기는 Flight Plan과 Navigation System을 기반으로 비행하며, 플레이어의 명령에 따라 실시간으로 비행 경로를 변경한다.

---

# Gameplay Flow

```text
Aircraft Spawn
        │
        ▼
 Radar Display
        │
        ▼
 Controller Observation
        │
        ▼
 Controller Assignment
        │
        ▼
 Controller Decision
        │
        ▼
 ATC Command
        │
        ▼
 Command Queue
        │
        ▼
 Command Processor
        │
        ▼
 Navigation / Aircraft State
        │
        ▼
 Aircraft Dynamics
        │
        ▼
 Updated World
        │
        ▼
 Conflict Detection
        │
        ▼
 Score Update
        │
        ▼
 Scenario Complete
```

---

# Core Philosophy

프로젝트는 다음 원칙을 따른다.

* **Reality First**
* **Ontology Driven**
* **Event Driven**
* **State Driven**
* **Observation Driven**
* **AI Native**
* **Replay First**

---

# Cognitive Loop

모든 Agent(Human 또는 AI)는 동일한 인지 구조를 따른다.

```text
Ground Truth State
        │
        ▼
Observation
        │
        ▼
Controller Assignment
        │
        ▼
Decision
        │
        ▼
Command
        │
        ▼
Command Processor
        │
        ▼
Ground Truth State
```

Controller는 Observation을 직접 수정하지 않으며, Command를 생성하여 Command Queue를 통해 Simulation World에 반영한다.

---

# Runtime Architecture

```text
                       Scenario
                          │
                          ▼
                  Simulation Engine
                          │
          ┌───────────────┴────────────────┐
          │                                │
          ▼                                ▼
       Scheduler                         World
          │                                │
          ▼                                │
    Event Processor                       │
                                           │
          Observation ◀────────────────────┘
                │
                ▼
       Controller Runner
                │
        ┌───────┴────────┐
        │                │
        ▼                ▼
 Heading Controller   Altitude Controller
 Speed Controller     Vertical Speed Controller
        │                │
        └───────┬────────┘
                ▼
          Command Queue
                │
                ▼
        Command Processor
                │
        Control Authority
                │
                ▼
          Updated World
                │
       ┌────────┴────────┐
       ▼                 ▼
  Navigation          Physics
       │                 │
       └────────┬────────┘
                ▼
         Ground Truth State
                │
                ▼
       Conflict Detection
                │
                ▼
             Scoring
                │
                ▼
             Replay
                │
                ▼
            Dataset
```

---

# Units & Time Model

* 수평 거리 NM(nautical mile), 고도 ft, 속도 kt, 상승·강하율 ft/min, 방위 degrees true
* 1 tick = 1초 (`SimulationClock.delta_time`). 콘솔 배속은 실제 1초당 처리하는 tick 수
* 명령은 **목표값**(허가 고도·지정 heading·속도)을 설정하고, 항공기 동역학이 기종별 성능
  (선회율, 상승·강하율, 가감속) 한도 안에서 목표값을 따라간다
* 항법 모드: `LNAV`(경로/Direct 추종), `HEADING`(레이더 유도), `HOLD`(체공)
* 분리기준: 수평 5 NM / 수직 1 000 ft (FL410 초과 2 000 ft), `SeparationRules`로 설정 가능

Tick 순서: 시계 → 시나리오 → 운영(상대역할·MOA 현황) → 관측·AI 결정 → 명령 처리(실패는 기록 후 계속)
→ 항법 → 동역학 → 분리 상실 탐지·STCA → 점수·이벤트 → 기록

---

# Controller Architecture

Controller는 Simulation Engine과 독립적인 의사결정 계층으로 설계한다.

```text
BaseController
      │
      ├── HeadingController
      ├── AltitudeController
      ├── SpeedController
      └── VerticalSpeedController
```

각 Controller는 다음 구조를 가진다.

```text
Observation
     │
     ▼
Controller
     │
     ├── Enabled?
     │
     ├── Assigned Aircraft?
     │
     └── Target / Tolerance Check
     │
     ▼
BaseCommand
     │
     ▼
CommandQueue
```

현재 Controller가 지원하는 기능:

* Enable / Disable
* Multiple Controllers
* Multiple Aircraft
* Target-based control
* Tolerance-based command suppression
* Controller Assignment
* Observation 기반 의사결정

Controller가 생성한 Command는 직접 Aircraft State를 변경하지 않는다.

모든 Command는 다음 경로를 통해 실행된다.

```text
Controller
    ↓
CommandQueue
    ↓
CommandProcessor
    ↓
ControlAuthority
    ↓
Aircraft State
```

이를 통해 Human Controller와 Rule-based / AI Controller가 동일한 Command Interface를 사용할 수 있도록 설계한다.

---

# Repository Architecture

```text
ATC-Simulator/

knowledge/
│
├── aircraft.py
├── airport.py
├── waypoint.py
├── flight_plan.py
├── aircraft_state.py
├── location.py
├── route.py
├── route_leg.py
├── route_navigation.py
└── ...

runtime/
│
├── simulation_engine.py
├── simulation_step_result.py
├── world.py
├── observation.py
├── clock.py
├── event.py
├── event_processor.py
├── event_queue.py
└── scheduler.py

navigation/
│
├── heading_math.py
├── navigation_math.py
├── navigation_follower.py
├── waypoint_arrival.py
└── route_tracker.py

physics/
│
├── aircraft_dynamics.py
└── kinematics.py

scenario/
│
├── base_scenario.py
├── simple_arrival_scenario.py
├── aircraft_factory.py
├── spawn_manager.py
├── spawn_schedule.py
└── spawn_schedule_factory.py

commands/
│
├── base_command.py
├── heading_command.py
├── altitude_command.py
├── speed_command.py
├── vertical_speed_command.py
├── command_queue.py
├── command_processor.py
├── command_result.py
└── authority.py

controller/
│
├── base_controller.py
├── controller_runner.py
├── heading_controller.py
├── altitude_controller.py
├── speed_controller.py
└── vertical_speed_controller.py

operations/              # MCRC 운영 맥락
│
├── airspace.py          # AirBase, MOA, WAOPosition, Airspace
├── sortie.py            # 비행계획(편조)
├── moa_board.py         # MOA 점유 현황판 (점유·지연·예약)
├── handoff.py           # 관제권 이양 상태머신
├── operations.py        # 출발관제·항공통제사·ACC 상대역할, 지상풍·active runway, 이벤트
├── runway.py            # 활주로 방향, active runway 선택, TCA 이탈(이양) 지점
├── chart.py             # 공역도 데이터 로더 (MOA, P/R/D, TCA, 항로, 활주로)
└── data/
    ├── korea_mcrc.py    # 기지·WAO 포지션·배정 가능 MOA
    ├── kr_airspace.json # eAIP 파싱 결과
    └── kr_aerodromes.json # 활주로 (OurAirports)

controller/rule_based_wao.py   # 규칙 기반 WAO (기준선 에이전트)
conflict/prediction.py         # STCA (단기 충돌 예측)
recording/session_recorder.py  # JSONL 세션 기록
tools/run_headless.py          # 헤드리스 실행·데이터셋 생성
tools/build_airspace_data.py   # eAIP → kr_airspace.json
tools/live_traffic_check.py    # 실시간 ADS-B 수신 점검
traffic/routes.py              # 민항기 출발/도착 공항 조회 (adsb.lol routeset)
knowledge/identity.py          # 식별(ID) 코드, 국가 블록 기본값
operations/adiz.py             # KADIZ / JADIZ(근사) / CADIZ, ADIZ 기반 민항기 식별
scenario/sortie_plan.py        # 일 쏘티(보통 475·최대 720)·시간대별 프로파일, 난이도 프리셋
scenario/sortie_generator.py   # 기지별 이륙 슬롯·MOA 계획 배정·임무 연장·타 부대 점유
scenario/traffic_generator.py  # 담당 구역 항로 위 민항기 생성 (SIM)
scenario/wao_training_scenario.py # WAO 1/2/3/5/6 설정형 세션
ui/setup_screen.py             # 세션 설정 화면
ui/tracks.py, ui/labels.py     # 항적 심볼·속도벡터·데이터블록 배치(겹침 방지)
traffic/                       # ADS-B 파서·제공자(adsb.lol, 재생)·피드(백그라운드 폴링)
operations/live_traffic.py     # 실 항적 → 시뮬레이터 민항기 생성·갱신·외삽·제거

ui/
│
├── app.py               # 레이더 콘솔 (10–1500 NM 줌/팬, LIVE/REPLAY 교통)
├── chart_layers.py      # 공역도 레이어 렌더링·토글
├── radar_view.py        # 방위등거리 투영, 뷰포트
├── geodata.py           # 해안선/공역 도형
├── theme.py
├── data/coastline_ne10m.json
└── main.py

replay/
│
└── ...

dataset/
│
└── ...
```

---

# Current Implementation Status

## Phase 1 · Runtime Foundation

* ✅ Simulation Clock
* ✅ Event
* ✅ Event Queue
* ✅ Scheduler

---

## Phase 2 · Runtime Core

* ✅ World
* ✅ Event Processor
* ✅ Observation
* ✅ Simulation Step Result
* ✅ Simulation Engine

---

## Phase 3 · Knowledge Model

### Core

* ✅ BaseEntity
* ✅ SpatialEntity
* ✅ Location
* ✅ AircraftState

### Flight

* ✅ FlightRules
* ✅ FlightPlan

### Navigation

* ✅ BaseNavigation
* ✅ NavigationTarget
* ✅ Route
* ✅ RouteLeg
* ✅ RouteNavigation

### Entities

* ✅ Aircraft
* ✅ Airport
* ✅ Waypoint

---

## Phase 4 · Navigation & Physics

### Navigation

* ✅ Heading Math
* ✅ Navigation Math
* ✅ Navigation Follower
* ✅ Waypoint Arrival
* ✅ Route Tracker

### Physics

* ✅ Kinematics
* ✅ Aircraft Dynamics

### Runtime Integration

* ✅ Navigation Update Loop
* ✅ Physics Update Loop
* ✅ End-to-End Simulation Tests

---

## Phase 5 · Scenario System

* ✅ Base Scenario
* ✅ Aircraft Factory
* ✅ Spawn Manager
* ✅ Spawn Schedule
* ✅ Spawn Schedule Factory
* ✅ Simple Arrival Scenario
* ✅ Scenario Update Loop
* ⬜ Mission System
* ⬜ Scenario Completion / Evaluation

---

## Phase 6 · Conflict Detection

### Distance

* ✅ Horizontal Distance
* ✅ Vertical Distance

### Relative Motion

* ✅ Same Direction Classification
* ✅ Different Direction Classification

### Separation Standard

* ✅ IFR Separation Standard
* ✅ VFR Separation Standard
* ✅ Mixed IFR / VFR Separation Standard
* ✅ Separation Standard Immutability

### Conflict Detection

* ✅ Separation Checker
* ✅ Conflict Detector
* ✅ Conflict Result
* ✅ Multiple Aircraft Pair Detection
* ✅ Same Direction Vertical Separation Rule
* ✅ Conflict Detection Integration

---

## Phase 7 · Command System

* ✅ Base Command
* ✅ Heading Command
* ✅ Altitude Command
* ✅ Speed Command
* ✅ Vertical Speed Command
* ✅ Command Queue
* ✅ Command Processor
* ✅ Command Result
* ✅ Control Authority
* ✅ Command Validation
* ✅ Command Execution

---

## Phase 8 · Controller System

### Controller Foundation

* ✅ Base Controller
* ✅ Controller Runner
* ✅ Multiple Controller Support
* ✅ Multiple Aircraft Support
* ✅ Controller Enable / Disable
* ✅ Controller Assignment

### Controllers

* ✅ Heading Controller
* ✅ Altitude Controller
* ✅ Speed Controller
* ✅ Vertical Speed Controller

### Simulation Integration

* ✅ Controller → Observation
* ✅ Controller → Command Queue
* ✅ Command Queue → Command Processor
* ✅ Command Processor → World
* ✅ Controller Authority Validation
* ✅ Controller Integration Tests

---

## Current Demo UI

The current demonstration interface is implemented using Pygame.

The MVP visualization provides:

* Radar-style airspace display
* Aircraft position visualization
* Aircraft callsign labels
* Route and waypoint visualization
* Aircraft heading visualization
* Aircraft status panel
* Simulation tick display
* Step-by-step simulation control
* Simulation reset

The current UI is intentionally lightweight and focuses on demonstrating
the interaction between the Simulation Engine and the visualization layer.

### Demo Architecture

```text
Pygame UI
    │
    ▼
SimulationEngine
    │
    ▼
Simulation Tick
    │
    ├── Navigation
    ├── Physics
    ├── Conflict Detection
    ├── Scoring
    │
    ▼
Updated World
    │
    ▼
Pygame Rendering
```

---


# Current Test Status

```text
382 passed
```

---

# Development Roadmap

## Phase 1 · Runtime Foundation

* ✅ Complete

## Phase 2 · Runtime Core

* ✅ Complete

## Phase 3 · Knowledge Model

* ✅ Complete

## Phase 4 · Navigation & Physics

* ✅ Complete

## Phase 5 · Scenario System

* ✅ Base Scenario
* ✅ Aircraft Factory
* ✅ Spawn Manager
* ✅ Spawn Schedule
* ✅ Spawn Schedule Factory
* ✅ Simple Arrival Scenario
* ✅ Scenario Update Loop
* ✅ Scenario Completion / Evaluation
* ⬜ Mission System

## Phase 6 · Conflict Detection

* ✅ Complete
* Horizontal / Vertical Distance
* Relative Motion Classification
* IFR / VFR Separation Standards
* Separation Checker
* Conflict Detector
* Conflict Result
* Simulation Engine Integration

## Phase 7 · Command System

* ✅ Core command system complete
* ⬜ Additional ATC commands

Planned commands:

* Heading Vector
* Altitude Assignment
* Speed Assignment
* Vertical Speed Assignment
* Direct-To
* Holding
* Approach Clearance

## Phase 8 · Controller System

* 🔨 Controller lifecycle refinement
* ⬜ Scenario ↔ Controller integration
* ⬜ Advanced controller policies

## Phase 9 · ATC Gameplay

* 🔨 Radar Display
* ⬜ Aircraft Selection
* ⬜ Flight Strip
* ⬜ ATC Command Interface
* ⬜ Scoring
* ✅ Scenario Evaluation

## Phase 10 · Visualization

* 🔨 Radar Display
* ⬜ Flight Strip
* ⬜ Timeline
* 🔨 Aircraft Labels
* ⬜ Controller UI
* 🔨 Pygame-based Game Interface

## Phase 11 · AI Platform

* ⬜ Rule-based Controller
* ⬜ AI Controller
* ⬜ Replay Engine
* ⬜ Dataset Generator
* ⬜ Human-AI Collaboration

## Phase 12 · Research Platform

* ⬜ Offline Reinforcement Learning
* ⬜ Safe Decision Making
* ⬜ Robust Controller
* ⬜ Digital Twin Airspace
* ⬜ Human-AI Collaboration

---

# Development Strategy

The project separates the **Simulation Core** from the **Game / Visualization Layer**.

```text
                Simulation Core
                      │
        ┌─────────────┴─────────────┐
        │                           │
        ▼                           ▼
   Human Controller           AI Controller
        │                           │
        └─────────────┬─────────────┘
                      ▼
                Command Interface
                      │
                      ▼
                Simulation Engine
                      │
                      ▼
                    World
                      │
                      ▼
              Ground Truth State
```

The GUI must not directly manipulate internal simulation state.

Instead, the intended interaction model is:

```text
GUI Input
    ↓
Controller / Command
    ↓
Simulation Engine
    ↓
SimulationStepResult
    ↓
GUI Rendering
```

This separation allows the same Simulation Core to support:

* Game
* Automated Simulation
* Replay
* AI Training
* Offline RL Dataset Generation
* Human-AI Evaluation

---

# Long-term Vision

ATC Simulator는 현실의 항공교통관제 절차를 충실히 재현하는 Air Traffic Control Simulation Game을 목표로 한다.

플레이어는 관제사가 되어

* 항공기를 안전하게 분리하고
* 충돌을 방지하며
* 효율적으로 공역을 운영한다.

동일한 Simulation Engine 위에서

* Human Controller
* Rule-based Controller
* AI Controller

가 동일한 Command Interface를 사용하도록 설계하여,

* Controller Training
* AI Research
* Human-AI Collaboration
* Digital Twin Airspace

를 위한 **Common Research Platform**을 구축하는 것을 목표로 한다.
