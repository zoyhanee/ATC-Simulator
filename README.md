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
* `cyclonedds` : 프로세스 간 메시지 (DDS, `interfaces/atc.idl`). macOS·Windows·Linux x86_64는 pip 휠로 설치된다. Linux ARM64는 휠이 없어 Cyclone DDS 11.1.0을 소스로 빌드한 뒤 `CYCLONEDDS_HOME`을 지정해 설치한다 (`interfaces/generate.sh` 주석 참고)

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
python -m ui.main                 # 세션 설정 → 비행계획 편성 → 확정 후 시작
python -m ui.main --scenario WAO6 --difficulty HARD --start 13:30 --duration 120 --no-setup
python -m ui.main --scenario WAO3 --daily GUNSAN=45 --daily GWANGJU=35 --no-setup
python -m ui.main --scenario WAO1 --plan plans/my_plan.json --start 14:00 --no-setup   # 저장한 비행계획으로 바로 시작
python -m ui.main --scenario WAO1-SCRIPT  # 고정 WAO1 시나리오 (예전 기본값)
python -m ui.main --ai            # 규칙 기반 AI WAO를 켠 상태로 시작
python -m ui.main --scenario WAO1 --difficulty HARD --ai --encounters --no-setup   # 분리 훈련 항적 투입 + AI 분리 조치 보기
python -m ui.main --replay-session logs/demo/separation_WAO1_seed1.jsonl          # 기록된 AI 분리 조치 재생
python -m ui.main --scenario DRILL-TRANSIT    # 짧은 WAO1 훈련: 출격 하나를 받아 MOA로 보내고 무장통제로 인계
python -m ui.main --scenario DRILL-CONFLICT   # 같은 훈련 + 수렴하는 민항기(ENC01) 분리 지시
```

시뮬레이터와 콘솔을 별도 프로세스로 띄울 수도 있다(DDS 버스, 설계는 `docs/architecture/21_phase0_engine_split.md` 14.8).

```bash
python -m sim --scenario WAO1 --ai      # 화면 없는 시뮬레이터 (Ctrl-C로 멈춤)
python -m ui.main --remote              # 돌고 있는 시뮬레이터에 콘솔로 붙기 (여러 개 가능)
python -m ui.main --spawn-sim --scenario DRILL-CONFLICT   # 콘솔이 시뮬레이터를 자식 프로세스로 띄움
```

AI WAO도 따로 띄울 수 있다. 버스 메시지만 보고 `ControlInput`으로 명령하며, 시뮬레이터의 AI가 켜져 있으면 기다린다(15장).

```bash
python -m sim --scenario WAO1           # AI 없이 시뮬레이터
python -m agent                         # 세션의 훈련 자리를 맡는 AI WAO (다른 터미널)
```

운영 코어도 따로 띄울 수 있다(0-6c6e). 시뮬레이터는 코어가 버스에 붙을 때까지 기다린다.

```bash
python -m corehost                              # 운영 코어 (Ctrl-C로 멈춤)
python -m sim --separate-core                   # 코어를 기다리는 시뮬레이터 (다른 터미널)
```

이렇게 띄운 세션의 기록은 두 부분으로 나뉜다(0-6c6f). 시뮬레이터는 `logs/`에 실제 상태 부분(`NAME.truth.ndjson`)을,
코어는 같은 이름으로 `--log-dir`(기본 `logs/`)에 코어 부분(`NAME.core.ndjson`)을 쓴다. 둘을 합치면 한 프로세스로 돌린
세션 로그와 같은 로그가 된다. 코어를 `--no-record`로 띄우면 코어 부분은 쓰지 않는다.

```bash
python -m recording.merge logs/NAME.core.ndjson logs/NAME.truth.ndjson -o logs/NAME.jsonl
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

### 데스크톱 앱 (Mac App Store 훈련판)

같은 콘솔을 Mac 앱으로 묶는다 (Briefcase, `pyproject.toml`). 앱은 시뮬레이터를 한 프로세스 안에서 돌리고, 세션 기록·비행계획·설정을 앱 데이터 폴더(`~/Library/Application Support/ATC Simulator`, 샌드박스에선 컨테이너 안)에 쓴다. 처음 켜면 도움말(F1)을 보여 준다.

```bash
python -m atcsimulator                              # 앱이 실행하는 것 (소스 트리에서도 됨)
python -m tools.macos.appstore check-sandbox        # Mac: 샌드박스 앱으로 묶어 한 번 띄워 봄 (계정 불필요)
```

빌드·서명·제출 절차와 남은 일은 [Mac App Store 배포](docs/distribution/macos_app_store.md), 등록 문구는 [App Store 등록 자료](docs/distribution/app_store_listing.md).

### 세션 설정 (WAO 선택 · 난이도 · 시간당 쏘티)

시작 시 또는 상단 `SETUP` 버튼(`F2`)으로 설정 화면이 열린다(열려 있는 동안 시뮬레이션 정지, `Enter` 다음, `Esc` 닫기). WAO 세션은 `NEXT: FLIGHT PLAN`으로 **비행계획 편성 화면**에 넘어가 계획을 확정한 뒤 시작한다.

![Setup](docs/screenshots/console_setup.png)

* **WAO 1/2/3/5/6 선택** → 담당 기지, MOA 현황판(아래 표), 화면 중심·범위가 자동 설정된다 (`W` 키로 담당 구역 보기 복귀)
* **난이도**: 전국 일 쏘티(자동 생성 계획의 규모), 임무 연장(MOA 지연) 확률, 생성 민항기 수

| 난이도 | 전국 일 쏘티 | 대구·서산·중원 | 그 외 기지 | 임무 연장 | 민항기/h |
| --- | --- | --- | --- | --- | --- |
| TRAINING 교육 | 240 | 30 | 21 | 10 % | 6 |
| NORMAL 보통 | **475** (평시 450~500) | 59 | 42 | 20 % | 10 |
| HARD 어려움 | 600 | 75 | 54 | 30 % | 16 |
| SURGE 최대 | **720** (이 이상은 거의 없음) | 90 | 64 | 40 % | 22 |

* **비행단별 일 쏘티**: 전국 일 쏘티를 **사천을 뺀 10개 비행단**에 가중치로 나눈다. 주력기종 기지인 **대구·서산·중원은 1.4배**, 나머지는 1.0 (`korea_mcrc.BASE_SORTIE_WEIGHT`, 1.4는 가정값). 기지별 반올림이라 합계가 전국 값과 2~4쏘티 차이 날 수 있다
* **사천**: KT-1이 대부분 26공역 안에서만 비행하므로 일 쏘티와 관제 대상에서 제외. 관리 대상은 52전대(시험비행전대) 쏘티와 KT-1 VFR 복귀편뿐 (아래 "사천 비행단" 참고)

| WAO (기지) | 교육 | 보통 | 어려움 | 최대 |
| --- | --- | --- | --- | --- |
| WAO1 (수원 + 서산) | 51 | 101 | 129 | 154 |
| WAO2 (원주 + 강릉) | 42 | 84 | 108 | 128 |
| WAO3 (군산 + 광주) | 42 | 84 | 108 | 128 |
| WAO5 (청주 + 중원) | 51 | 101 | 129 | 154 |
| WAO6 (예천 + 대구) + 사천 관리 대상 | 51 | 101 | 129 | 154 |

* 비행 07:00~21:30, 점심(12시)·저녁(18시)에는 거의 뜨지 않고 오전·오후 파도에 몰린다. 하루 720 쏘티일 때의 시간대 분포(아래)를 기준으로, 다른 날은 같은 모양으로 비례 축소 (475 쏘티 → 피크 전국 66/h)

| 시각 | 07 | 08 | 09 | 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 19 | 20 | 21(~21:30) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 전국 쏘티/h (720 기준) | 25 | 65 | 95 | 100 | 65 | 5 | 55 | 95 | 100 | 60 | 20 | 5 | 15 | 10 | 10 |

* 10시·15시 피크(보통): 주력 기지 약 8.2, 그 외 약 5.8 쏘티/h → WAO1·5·6 약 14, WAO2·3 약 12 쏘티/h. 최대일 때 주력 12.5, 그 외 8.9 쏘티/h
* **기지별 일 쏘티**는 `-` `+`로 5 단위 조정(전국 환산 720 초과 시 경고 표시)하고, 시간대별 비율은 위 프로파일(`scenario/sortie_plan.HOURLY_PROFILE`)을 따른다. 설정 화면에 담당 WAO의 시간대별 쏘티 막대그래프와 세션 구간, 시작 시각/세션 피크 /h, 세션 예상 쏘티가 표시된다
* 쏘티는 항공기 대수 기준(4기 편조 = 4쏘티), 편조 구성 1기 10 % · 2기 60 % · 4기 30 % (평균 2.5기)
* 시작 시각(07:00~21:00, 화면 시계는 현지시각 `L`), 세션 길이 30~240분, seed, 민항기 SIM/LIVE, AI on/off
* 자동 생성 계획: 11개 비행단 모두, 기지별 이륙 슬롯이 시간대 프로파일 밀도를 따름(간격 ± 40 %, 같은 비행단 에어본 최소 2분) → 편조마다 소속 WAO 현황판 MOA 중 계획 시간대에 비어 있는 최인근 MOA를 전국 단위로 배정(빈 MOA가 없으면 이륙을 늦춤). 세션 중 계획 MOA 예약은 이륙 30분 전부터
* 계획 꼬임: 임무 연장(짧게 3~9분 → 대기, 길게 11~25분 → 10분 초과 대기로 재배정). 다른 WAO 비행단 편조는 계획대로 공유 MOA를 점유한다(타 부대)
* 설정값과 확정한 비행계획 전체는 세션 로그 header(`metadata.session`, `day_plan`)에 기록된다

| 포지션 | MOA 현황판 (가정: 기지에서 가까운 FL300 이상 MOA, `korea_mcrc.WAO_MOA_POOLS`에서 수정) |
| --- | --- |
| WAO1 | MOA 1, 88, 80, 16, 17, 18, 19H, 2H |
| WAO2 | MOA 5, 6, 7, 8, 30H, 31H, 107, 9W |
| WAO3 | MOA 17, 15, 20, 19H, 25H, 21, 3H, 2H |
| WAO5 | MOA 5, 11, 2H, 3H, 6, 30H, 10, 27N |
| WAO6 | MOA 14, 11, 27S, 10, 13W, 27N, 12W, 9W, 3H + 시험공역 MOA 26H (52전대) |

기지별 기종(`BASE_AIRCRAFT`)과 호출부호(`BASE_CALLSIGNS`)는 **가정값/가상값**이다. 단, **수원은 F-5E/F**(사용자 확인).

### 비행계획 편성 (입력 · 수정 · 삭제 · 확정)

설정 화면의 `NEXT: FLIGHT PLAN`으로 열리는 화면에서 **11개 비행단 전체의 하루 비행계획**을 편성하고, 확정한 다음 그날의 시뮬레이션을 시작한다.

![Flight plan editor](docs/screenshots/console_plan_editor.png)

* 처음에는 설정(난이도·seed·기지별 일 쏘티)으로 **자동 생성**된 계획이 들어 있고 입력·수정·삭제한다. `AUTO GEN`으로 다시 생성
* 왼쪽: WAO별 비행단 목록(편조 수 · 쏘티/자동 생성 목표, 오류 수 `!n`)과 오류·경고 목록(클릭하면 해당 편조로 이동)
* 가운데: 선택한 비행단의 편조 목록 `호출부호 / 기종 / 편대 / 이륙 / 계획 MOA / 임무 시간 / MOA 진입 예정 / 임무 종료 / 검사`
* 오른쪽: 편조 편집 — 호출부호(클릭 후 입력), 이륙 시각(±1분·±10분, `2-MIN`: 가장 가까운 유효 슬롯으로), 편대 1~4기, 기종, 계획 MOA(소속 WAO 현황판, 가까운 순), 임무 시간(±5분). `+ ADD`(다음 유효 이륙 슬롯에 추가), `COPY`, `DELETE`
* 아래: 비행단 이륙 타임라인(07:00~21:30, 막대 높이 = 편대 규모, 빨강 = 간격 위반, 초록 구간 = 세션 시간)
* **확정 조건(오류)**: 같은 비행단의 연속 이륙(에어본) **최소 2분 간격**(편대는 1회 에어본) · 이륙 07:00~21:30 · 호출부호 중복 금지 · 계획 MOA는 소속 WAO 현황판 · 편대 1~4기 · 임무 10~120분. 오류가 있으면 `CONFIRM & START`가 막히고 첫 오류로 이동. `FIX 2-MIN`은 간격 위반 편조를 뒤로 밀어 정리
* **경고**: 같은 MOA에 계획 시간이 겹치는 편조 (확정 가능 — 실제로 대기·재배정 상황이 된다)
* `SAVE`/`LOAD`: `plans/` 폴더에 JSON 저장·불러오기 (`python -m tools.make_day_plan --difficulty NORMAL --seed 3 --out plans/x.json`으로도 생성, `--plan`으로 콘솔·헤드리스 실행에 사용)
* 확정한 계획으로 세션 구간(시작 시각~길이)을 비행: 담당 WAO 비행단 편조는 실제 이륙 → 견습생에게 이양, 다른 비행단 편조와 세션 전에 이륙한 편조는 담당 현황판의 MOA를 계획 시간대에 점유
* 키: `↑` `↓` 선택, `Insert` 추가, `Delete` 삭제, `Enter` 확정 후 시작, `Esc` 설정 화면으로

### 사천 비행단 · 호출부호 규칙

* **사천 KT-1**: 대부분 26공역 안에서만 비행 → 일 쏘티·관제 대상 제외. 26공역(MOA 26H)은 전투기 현황판에서 빼고 사천 공역으로 둔다
* **52전대(시험비행전대)**: 하루 0~3쏘티(09:00~16:30, 주로 단기), 사천 이륙 → WAO6가 받아 **지정 시험공역(MOA 26H)**까지 유도 → 공역 진입 시 관제 종료(`AREA-MOA 26H`, 항공통제사 없음, `O` 키로 이양). 재배정 대상 아님
* **KT-1 타기지 전개**: 하루 약 10쏘티, 편대 없이 **단기**. 오후에 **중원·예천·광주**로만 IFR 전개(관제 대상 아님) → 터치앤고 후 즉시 **VFR로 사천 복귀**하며 MCRC를 컨택
  * 복귀 이양 순서: 전개지 출발관제 → **전개 기지 담당 WAO**(중원 WAO5, 광주 WAO3, 예천 WAO6) → **WAO6** → **사천 접근관제(APP-SACHEON)**
  * VFR 고도: 동쪽(000~179°) 7,500 ft, 서쪽 8,500 ft, KT-1 약 200 kt
  * WAO 간 경계는 공개 자료가 없어 **가장 가까운 전투비행기지의 WAO 구역**으로 근사 (WAO6는 구역에 들어오면 받음, 사천 APP는 30 NM 이내에서 받음)
  * 견습생이 WAO3·WAO5면 받아서 WAO6에 넘기고(`O` → `HO WAO6`), WAO6면 이어받아 사천 APP에 넘긴다(`O` → `HO APP`). `D`는 사천 직행. 담당이 아닌 구간은 시뮬레이터가 대신 처리
  * 데이터블록 `RTB RKPS`, 스트립 MOA 칸 `RTB RKPS`, 다른 WAO가 가진 동안 단계 `PREV`
* 비행계획 편성 화면에서 사천은 `+ TEST`(52전대) / `+ KT-1`(복귀편, 전개지 RKTI·RKTY·RKJJ 선택)로 추가. KT-1 터치앤고는 **전개 기지의 2분 에어본 간격**에 포함된다
* **호출부호**: 편조(2기 이상)는 **알파벳** (`FALCON A`, `FALCON B` …), 단기는 **숫자** (`FALCON11`, `FALCON12`, `FALCON21` …). 자동 생성은 이 규칙을 따르고, 편집 화면에서 편대 규모를 바꾸면 호출부호도 자동으로 바뀐다. 규칙에 맞지 않으면 경고

![Sacheon plan](docs/screenshots/console_plan_editor_sacheon.png)

### 비행계획 스트립 · MOA 타임라인

레이더 화면 아래에 담당 WAO의 비행계획 스트립(왼쪽)과 MOA 타임라인(오른쪽)이 붙는다. `B` 키 또는 상단 `STRIPS` 버튼으로 켜고 끈다.

![Strips](docs/screenshots/console_strips.png)

* **스트립**: 담당 기지(WAO1 수원·서산, WAO2 원주·강릉, WAO3 군산·광주, WAO5 청주·중원, WAO6 예천·대구·사천) 편조마다 한 줄
  `호출부호x편대 / 기종 / 기지 / 이륙 / MOA(재배정 시 계획>배정*) / ETA / 임무 종료 / 단계 / 대기`
* 단계와 색: `SCHED` 이륙 전(회색) · `DEP` 출발관제 · `OFFER` 이양 제의 받음(노랑) · `WAO` 내 관제(초록) · `HOLD` 체공 · `>WC` 항공통제사에게 이양 제의(하늘) · `WC` MOA 임무 중(보라, `EXT` 임무 연장 통보)
* 정렬: 처리할 항적(이양 대기·관제 중) → 출발 → 이륙 예정 → MOA 임무 중, 같은 단계는 ETA 순. 휠로 스크롤, 클릭하면 해당 항적 선택(`F`로 화면 이동)
* **대기**: 배정 MOA의 해제 예정 시각(현황판) − ETA. 앞서 같은 MOA로 계획된 편조의 임무 시간까지 이어서 계산. 대기가 있으면 `HOLD`, 10분 초과면 `REASSIGN?` 표시 (현황판에서 계산한 참고값이며 결정은 견습생/AI)
* **MOA 타임라인**: MOA 현황판의 공역별로 10분 전 ~ 110분 후. 보라 = MOA 사용 중(어두운 보라: 타 부대), 노랑 = 통보된 임무 연장 구간, 초록 테두리 = 이륙 예정 편조의 계획 구간, 초록 채움 = 비행 중 편조의 예상 구간, 왼쪽 빨간 표시 = 해제 전 도착 예정(대기 발생), 빨간 세로선 = 현재
* 이륙 전 편조의 ETA는 이륙 + 5분(TCA 이탈) + 기지→MOA 진입점 거리 / 500 kt, 비행 중이면 현재 위치·속도 기준 (`operations/flight_plan.py`, 콘솔과 AI·데이터셋에서 공통 사용)

### WAO1 고정 시나리오 (`--scenario WAO1-SCRIPT`)

| 편조 | 상황 | 기대 조치 |
| --- | --- | --- |
| FALCON01 (수원) | 배정 MOA 1 사용 편조 임무 지연 → 대기 10분 초과 | 최인근 사용 가능 MOA로 재배정 |
| EAGLE11 (서산) | 배정 MOA 88 짧은 지연 | holding 후 진입·이양 |
| SABER21 (서산) | 정상 (MOA 80) | 직행 후 이양 |
| TIGER31 (수원) | 늦게 이륙, MOA 1 해제 대기 | holding 후 진입·이양 |
| 민항기 (ACC) | Y711 / Y722 / B576 / G597 실제 항로 교통 | STCA 경보 시 고도 분리 |

WAO1 MOA 현황판: MOA 1, 2H, 16, 17, 18, 19H, 80, 88 (eAIP ENR 5.2).
출발기는 기지의 **active runway 방향으로 이륙 → 5 NM 직진 → 장주이탈 후 첫 선회는 기본 좌선회(left turn)**(350 kt·60° 뱅크 반경 약 1 NM으로 배정 MOA 방향이 될 때까지 왼쪽으로 선회, 기지별 예외는 `korea_mcrc.FIRST_TURN_OVERRIDES`) → 배정 MOA 방향으로 직진하여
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

### 명령 창 (항적 상태 확인 + Heading · Altitude · Speed 입력)

항적을 선택하고 **`C`**를 누르면 항적 옆에 **명령 창**이 뜬다. 상태 확인과 명령 입력을 한 창에서 한다. WAO는 전투기에 heading, altitude, speed를 지시한다.

![Command window](docs/screenshots/console_command_window.png)

* **상태**: 소유·이양, 연료, 임무시간, 상승/강하, 항법 모드, 배정 MOA(거리·ETA) 또는 RTB 목적지, CDCM·Commit, 레이더 플롯 경과 시간, AI 판단 근거
* **표**: 항목별 `NOW`(레이더 항적) · `CLR`(현재 허가값, 비행자료) · `NEW`(입력)
  * **HDG**: `270`, `270L`, `R090` (L/R 선회 방향, 없으면 가까운 쪽) — `PICK` = 스코프의 점을 클릭해 그 방향
  * **ALT**: `250`(FL250) 또는 `14000`(ft)
  * **SPD**: `M.85`·`85`(마하), `450`(kt), `CRZ` = 정상 순항속도 복귀
* **입력**: 숫자를 바로 치면 포커스 칸에 들어간다. `Tab`/`↑↓` 또는 `H`·`A`·`S`로 칸 이동, 칸 위 **마우스 휠**로 증감(HDG 5° · ALT 1,000 ft · SPD 0.01 M / 10 kt)
* **송신**: **`Enter` 한 번으로 입력한 칸 전부를 한 송신**으로 보낸다(R/T 문구 미리보기, 이벤트 로그 `ME ...`, 세션 로그 note `CLEARANCE`). 범위를 벗어난 값(heading 1~360, 고도 1,000 ft~상승한도, 기종 속도 범위)은 빨간 테두리로 표시되고 송신되지 않는다
  * 예: `VIPER E, TURN LEFT HEADING 270, DESCEND AND MAINTAIN FL200, MAINTAIN MACH .85`
* `Esc`: 입력 지우기 → 한 번 더 누르면 창 닫기. 제목줄을 끌어 옮길 수 있다
* **권한**: 내가 관제 중인 항적만 H·A·S 입력 가능(`COMMAND`), 그 외 항적은 상태만 보는 `VIEW` 창. 이양 제의를 받은 항적은 창의 `ACCEPT`(또는 `K`)로 수락하면 바로 입력 가능
* 창 아래 버튼: `INTENT`(결정 목표 AUTO/SEP/TRANSIT/HOLD/OTHER), `ACCEPT` `DCT MOA` `HOLD` `REASGN` `HO` `RESUME`, `CDCM I` `CDCM A` `COMMIT`
* 오른쪽 패널의 SELECTED TRACK은 요약과 버튼, `C: COMMAND WINDOW` 버튼만 남겼다
* **선회**: 전투기는 **60° 뱅크**로 선회 → 선회율 = g·tan(뱅크)/속도 (450 kt 약 4.2°/s, 600 kt 약 3.2°/s). KT-1은 30° 뱅크(200 kt 약 3.2°/s), 민항기는 기존 3°/s
* **속도**: 별도 지시가 없으면 전투기는 **순항 마하(KF-16 M0.87, F-15K M0.88, FA-50 M0.85, F-35A M0.87, F-5E/F M0.85)**를 유지 → 고도에 따라 약 500~560 kt (ISA 음속 기준, 바람 없음). 마하 지시는 고도가 바뀌어도 마하를 유지, 노트 지시는 노트를 유지
* 패널에 현재 속도(kt·마하, CRUISE/ASSIGNED), 뱅크·현재 선회율 표시. 이륙 전 편조의 ETA 계산도 500 kt 기준

### CDCM · Commit (임무 심볼)

기지에서 에어본한 쏘티의 심볼을 바꾸는 것을 **CDCM**(Create/Delete Command Mission)이라고 한다. divert 가능 전력을 빠르게 파악하기 위함이다.

* 이륙 직후 군용기 심볼은 `F`. 출발 기지 담당 WAO가 CDCM으로 바꾼다 (견습생 포지션의 쏘티는 견습생이, AI 모드면 AI가, 다른 WAO의 쏘티는 모의 WAO가 60초 후)
  * `I` : 실상황 divert 가능 전력 — Commit을 걸 수 있다
  * `A` : 체공시간상 임무 후 RTB하는 전력
* 판단 기준 (가정, `operations/cdcm.py`에서 조정): 잔여 체공시간 − (MOA 진입까지 + 임무시간 + MOA→기지 복귀 + 예비 15분) = 여유. 여유 ≥ 15분이면 `I`, 아니면 `A`. KT-1 VFR 복귀(RTB)와 시험비행은 `A`
* 조작: 선택 항적 패널의 `CDCM I` / `CDCM A` (또는 심볼 우클릭 ID 팝업). 패널에 `CDCM PENDING`, 연료·임무시간(`FUEL`, `MSN`) 표시. 스트립 맨 앞에 `I`/`A`, 미실시는 `?`
* **Commit**: `I` 전력만 가능. `COMMIT` → 대상 항적 클릭(Esc 취소), `CNX CMT`로 해제. 데이터블록 `CMT>대상`, 자산→대상 녹색 점선. 심볼을 `I`가 아닌 것으로 바꾸거나 항적이 사라지면 자동 해제. 현재는 표시·기록까지 (요격 유도는 다음 단계)
* 기록: `CDCM`(코드·정답 여부·여유·이륙 후 경과 시간), `CDCM_OVERDUE`(이륙 후 180초 내 미실시), `COMMIT_ASSIGNED` / `COMMIT_CANCELLED` 이벤트, 결정 목표 `CDCM` / `COMMIT`, 관계 `Flight committedTo Flight`
* 점수: 올바른 CDCM +10, 틀린 CDCM −30, 이륙 후 90초 초과분 초당 −0.1, 미실시(180초) −20

![CDCM / Commit](docs/screenshots/console_cdcm.png)

### 레이더 콘솔 조작

| 조작 | 기능 |
| --- | --- |
| 마우스 휠 / `+` `-` | 줌 (10 NM ~ 1 500 NM, 커서 기준) |
| 빈 화면 좌클릭 드래그 / 휠 버튼 드래그 / 방향키 | 화면 이동 |
| `Home` / `W` | KADIZ 전역 보기 / 담당 WAO 구역 보기 |
| `F2` / `SETUP` | 세션 설정 화면 |
| `B` / `STRIPS` | 비행계획 스트립 · MOA 타임라인 켜기/끄기 (스트립 클릭: 항적 선택) |
| 심볼 좌클릭 / `F` | 항적 선택 / 선택 항적으로 화면 중심 이동 |
| **심볼 우클릭** | 항적 상세정보 팝업 + 식별(ID) 지정 버튼 |
| **데이터블록 우클릭 드래그** | 데이터블록 위치 이동 (우클릭만 하면 자동 배치로 복귀) |
| 기지 클릭 | 기지 패널 (활주로·바람, 강사용 active runway 변경) |
| `T` | 공역·항로·고정점 이름과 지정고도 라벨 켜기/끄기 (기본 숨김) |
| `1`~`0` | 공역도 레이어 토글 |
| `Space` / `N` | 일시정지·재개 / 정지 중 1초 진행 |
| `,` `.` | 배속 (x1 ~ x32, 실시간 교통 모드에서는 x1 고정) |
| `I` | AI WAO 켜기/끄기 |
| `V` | 속도 벡터 길이 순환: 끔 / 15초 / 30초 / 1 / 2 / 4분 |
| `F3` / `F3 DISPLAY` | 표시 설정 패널 (속도 벡터 · 항적 이력 · 심볼 크기) |
| **`Shift` + 이력 점 좌클릭** | 그 점을 탐지한 레이더 사이트·탐지 시각·사이트 기준 거리/방위·Mode C 고도 (`Esc`·일반 클릭으로 닫기) |
| 레이더 사이트 클릭 | 그 사이트의 탐지 범위(계기 거리, 10 000 ft·3 000 ft 전파수평선) 켜기/끄기 (`RADAR SITE` 레이어) |
| `C` | 명령 창 열기 (`H`/`A`/`S`: 해당 칸에서 열기) |
| `Enter` / `Esc` | 명령 창: 입력 전부 한 번에 송신 / 입력 지우기 → 창 닫기 |
| `Tab` `↑` `↓` | 명령 창 칸 이동 |
| `K` | 이양 수락 (Accept hand-off) |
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
* **속도**: 심볼 앞 속도 벡터의 길이 = 지정한 시간(기본 30초) 동안 비행할 거리
* **항적 이력(track history)**: 지나온 레이더 위치를 심볼 색의 점으로 표시, 오래된 점일수록 흐려진다 (기본 8초 간격 6개 = 최근 48초)
* **데이터블록**: `호출부호 x편대수` / `현재FL 상승^강하v 허가FL 대지속도(10 kt 단위)` / 목적지 (전투기 배정 MOA, `*` 재배정, `HLD` 체공, `>WC` 이양 제의 중 · 민항기 도착 공항, `?` 추정 불확실)
* 블록 색 = 관제 상태: 초록 내 관제, 노랑 점멸 이양 대기, 하늘색 통제사에게 이양 제의 중, 보라 항공통제사, 흰색 출발관제, 회색 ACC
* 데이터블록은 다른 블록·심볼·라벨과 **겹치지 않도록 자동 배치**된다. 빈 자리 가운데 **자기 속도 벡터와 항적 이력을 가리지 않는 쪽**을 먼저 고른다. 자리가 없으면 호출부호만, 그래도 없으면 숨기고(선택한 항적은 항상 표시), 수동으로 옮긴 블록은 그 위치를 유지한다
* 링: 주황 = 충돌 예측(STCA), 빨강 = 분리 상실
* 민항기 목적지는 adsb.lol 경로 DB(`/api/0/routeset`)의 추정값이며, 경유지가 있는 노선은 현재 비행 중인 구간의 도착 공항을 표시한다

#### 표시 설정 (시인성)

`F3` 또는 레이어 버튼 아래 `F3 DISPLAY`로 패널을 열고 `-` `+`로 바꾼다. 바꾸는 즉시 적용되고 사용자별로 저장되어 다음 실행에도 유지된다 (`~/.atc_simulator/display.json`, 환경변수 `ATC_SIM_DISPLAY`로 경로 변경). `DEFAULT`는 기본값으로 되돌린다.

| 설정 | 선택지 | 기본 |
| --- | --- | --- |
| SPEED VECTOR | 끔 / 15초 / 30초 / 1 / 2 / 4분 | 30초 |
| HISTORY (이력 표시 시간) | 끔 / 12 / 24 / 40 / 60 / 90 / 120초 | 40초 |
| SYMBOL SIZE (심볼 글자 크기) | S 12 px / M 15 px / L 18 px / XL 22 px | M |

* 이력 점 = 지정 시간 안의 **레이더 탐지점(plot) 하나하나**. 여러 사이트가 겹쳐 보는 곳에서는 점이 촘촘하고, 한 사이트만 보는 곳은 12초 간격, 전파수평선 아래로 내려가면 끊긴다. `Shift`+클릭으로 탐지 사이트 확인
* 이력 점 크기는 심볼 크기를 따른다 (S 2 px 사각점, M·L 반지름 2 px, XL 3 px)
* 심볼에는 어두운 테두리가 있어 공역선·라벨 위에서도 보인다
* 화면 오른쪽 아래에 현재 값이 표시된다 (`VECTOR 30 s   HIST 40 s`)
* 예전 설정 파일의 점 개수·점 간격 값은 무시되고 이력은 기본 40초로 시작한다
* 표시 설정은 화면에만 적용되며 시뮬레이션·세션 기록·리플레이 결과에는 영향이 없다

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
* 수신한 원본 스냅샷은 세션 로그에 `LIVE_TRAFFIC_SNAPSHOT` 이벤트로 저장되어, 같은 교통을 `--replay`로 그대로 재현할 수 있다(학습 데이터 결정성). 보고 한 줄은 `traffic.reports.REPORT_FIELDS` 순서이며 스키마 1.4부터 군용 표시(`military`)를 포함한다
* 스냅샷 사이 민항 항적의 "실제값"은 실측이 아니라 추측항법이다. 항적예측 라벨은 원본 스냅샷(데이터셋 `adsb_reports`)을 쓴다
* 회사망 프록시나 SSL 인증서 문제로 실패하면 상단에 오류가 표시된다. macOS python.org 빌드는 `pip install certifi` 또는 `Install Certificates.command` 실행

### 분리 훈련 항적 투입 (`--encounters`)

내 쏘티가 MOA로 이동하는 동안 마주 오는 민항기를 넣어 분리가 필요한 상황을 만든다(`sim/encounters.py`).

* 조건: 쏘티가 훈련생 포지션 소유, MOA 진입점으로 Direct 비행 중이고 그 방향을 향함, 만나기 40초 전까지 허가 고도에 도달 가능, 만남이 무기통제관 인계(진입점 16 NM 전)보다 앞섬
* 투입: 90초 뒤 허가 고도에서 만나는 정면·사선·교차(상대 각 180°/150°/210°/90°/270°) 민항기 1대(`ENC01`, `ENC02` …, ACC 소유, A320, 450 kt). 쏘티가 순항 속도로 가속하는 것을 반영해 만남 지점을 잡는다. 쏘티당 한 번
* 분리 조치가 없으면 분리 상실로 이어지고(헤드리스 HARD 5개 포지션 60분: 9건 중 8건), STCA는 투입 직후 경보한다. 규칙 기반 AI는 2,000 ft 상승·강하로 9건 모두 분리했다
* 기하 선택은 세션 seed로 정해지고 투입 파라미터가 세션 설정에 기록되어(`encounter_params`) 리플레이가 같은 항적을 넣는다
* 헤드리스: `python -m tools.run_headless --position WAO1 --encounters` (`--no-separation`과 함께 쓰면 충돌 예측 평가용 라벨 세션)

### 점수

점수·감점은 기본으로 꺼져 있다(점수 규칙 정리 전). 콘솔·헤드리스 모두 `--scoring`으로 켠다. 꺼져 있으면 레이더 기록의 `score`와 footer의 `final_score`가 `null`이고 헤더 `metadata.scoring`이 `false`다. 리플레이는 기록된 설정을 따른다(이전 로그는 점수 있음).

### 세션 기록 (학습 데이터)

콘솔은 기본으로 `logs/session_<시나리오>_<시각>.jsonl` 에 세션을 기록한다 (`--no-record` 로 끔).

* `header` : 스키마 버전(1.5), 시나리오, seed, 포지션, 관제 주체, 세션 설정·확정 비행계획 전체, `event_catalog`(이벤트 종류 → 온톨로지 이름·분류), `models`(시뮬 실제값의 충실도: 항공기 성능 `PLACEHOLDER`, 바람 `NONE`, 조종사 반응 `IMMEDIATE`, 민항 실제값 `ADSB_DEAD_RECKONED`)
* `event`  : 이양, 명령(누가·무엇·결과), MOA 지연·재배정, 임무 시작, STCA, 분리 상실, 상태 변화 …
  * 모든 이벤트는 결정적 `id`(`<tick>.<n>`), `target`(호출부호 등), 다른 이벤트가 원인이면 `cause`(원인 이벤트 id)를 가진다
  * **명령 생명주기**: `COMMAND_EXECUTED`(발령·적용) → `COMMAND_COMPLETED`(목표 heading·고도·속도 도달, Direct 지점 도달, 체공 진입) 또는 `COMMAND_SUPERSEDED`(같은 축의 새 명령으로 대체). 이양·재배정·식별 명령은 즉시 효과라 같은 틱에 `COMMAND_COMPLETED`. 명령 이벤트는 모두 `command_id`를 가진다
  * **상태 변화 이벤트**: `TURN_STARTED`/`HEADING_CHANGED`(10° 이상 선회, 체공 중 제외), `CLIMB_STARTED`/`DESCENT_STARTED`/`ALTITUDE_CHANGED`(수평 진입), `SPEED_CHANGED`(10 kt 이상), `HOLDING_STARTED`, `WIND_CHANGED`
  * 인과 예: `COMMAND_EXECUTED(Heading 270)` → `TURN_STARTED` → `HEADING_CHANGED` → `COMMAND_COMPLETED` (모두 cause = 명령 이벤트 id)
* `radar`  : 4초(레이더 갱신 주기)마다 전 항적 상태, MOA 현황판, 경보
  * 항적마다 고정 키 `id`(항공기 UUID: 시나리오 항공기는 seed·호출부호, 민항은 ADS-B hex로 결정)와 실제값 출처 `src`(`SIM` 시뮬 동역학 / `ADSB` 실측 민항). `ADSB` 항적은 `hex`와 마지막 실측 이후 추측항법 시간 `rpt_age_s`도 기록
  * 경보(`alerts`)는 호출부호 쌍과 함께 `ids` 쌍을 기록
  * `RADAR_NET` 세션의 `seen`에는 마지막 플롯의 레이더 사이트 `site`(스키마 1.5). 세션 설정(`metadata.session.radar_sites`)에 사이트 목록(위치·고도·거리·회전·위상)을 기록해, 사이트 파일이 바뀌어도 리플레이는 같은 레이더로 재현된다
* `catalog` : 정적 Entity(기지·활주로·공역·섹터·관제 포지션·지점)와 구조 관계 (첫 checkpoint 전 1회)
* `checkpoint` : 5분마다 전체 상태 스냅샷(항적의 목표값·항법 모드·순항 여부, 이양 상태, 쏘티 상태, MOA 현황판, 식별, 활주로·바람, Flight 목록·단계, 동적 Relationship)
* `note`   : AI on/off, 관제 지시 R/T 문구 등 콘솔 조작
* `footer` : 최종 점수·결과

시뮬레이션 시간 기준으로 기록되며 같은 seed·같은 명령이면 같은 결과가 나온다(결정성).

### 리플레이 (이벤트 소싱)

세션 로그만으로 세션을 다시 만든다. header(시나리오·seed·세션 설정·비행계획)로 시나리오를 재구성하고, 외부 입력 이벤트(사람·AI 명령, 강사의 활주로·바람 변경, 실시간 민항 스냅샷)를 기록된 tick에 다시 넣어 결정적으로 재시뮬레이션한다. 나머지 이벤트·레이더·체크포인트는 그대로 재현된다.

```bash
python -m tools.replay_session logs/session_WAO1_<시각>.jsonl --verify    # 레이더·체크포인트와 비교
python -m tools.replay_session logs/x.jsonl --until 1800 --out logs/x_replay.jsonl
python -m ui.main --replay-session logs/x.jsonl                           # 콘솔에서 재생(명령 입력 불가)
```

실제값(`IDEAL`)이나 이전 단일 레이더(`RADAR`) 관측으로 녹화한 로그(0-4 전 훈련 로그, 0-6b4b 전 `WAO1-SCRIPT` 로그)는 재생하지 않는다(관측 모델 은퇴).

`--verify` 예: `radar sweeps 900, tracks 9034, missing 0, max position error 0.0004 NM, checkpoints 12 (mismatches 0), events 217/217 → REPLAY OK`

규칙 기반 WAO로 데이터셋을 대량 생성:

```bash
python -m tools.run_headless --position WAO6 --difficulty HARD --duration 120 --seeds 1-50 --out-dir logs/batch
python -m tools.run_headless --position WAO1 --plan plans/x.json --start 13:00   # 저장한 비행계획
python -m tools.run_headless --script --seeds 1-50     # 고정 WAO1 시나리오
```

`--parts`를 주면 로그 옆에 코어 기록(`.core.ndjson`, 실제값 없음)과 시뮬레이터 실제값 기록(`.truth.ndjson`)도 쓴다. 둘을 합치면 같은 세션 로그가 된다:

```bash
python -m recording.merge s.core.ndjson s.truth.ndjson -o s_merged.jsonl   # --check s.jsonl: 로그와 비교
```

### 데이터셋 내보내기 (ML)

세션 로그를 학습용 테이블로 바꾼다(`ml/dataset`, 설계: `docs/runtime/20_dataset_generation_engine.md`). 테이블마다 세션당 파일 하나와 `manifest.json`을 만든다.

```bash
pip install -r requirements-ml.txt                     # Parquet 출력(pyarrow). 없으면 .jsonl.gz
python -m tools.export_dataset logs/batch logs --out-dir data/dataset
python -m tools.export_dataset logs/x.jsonl --tables track_points,decisions --no-replay
```

| 테이블 | 한 행 | 내용 |
| --- | --- | --- |
| `track_points` | 항적 × 레이더 스윕 | 실제값, 관측값(`seen_*`), 비행자료(허가 고도·지정 heading·목표 속도·선회 방향·다음 fix·체공 fix·비행 단계), 소유·MOA, `src`·`truth_quality` |
| `adsb_reports` | 실측 ADS-B 보고 | 원본 스냅샷의 민항 보고(같은 보고 중복 제거), 보고 시각(epoch·sim) |
| `decisions` | `DECISION_MADE` 1건 | 목표, 근거, 후보, 선택, 신뢰도, 결정이 낸 명령과 최종 상태, 300초 내 분리 상실 여부 |
| `events` | 이벤트 1건 | 종류, 온톨로지 이름·분류, 원인(`cause`), 데이터(JSON) |

* `track_points`는 기본으로 세션을 리플레이해 로그에는 5분 checkpoint에만 있는 비행자료를 매 스윕 채우고, 리플레이가 로그의 실제값을 재현하는지 오차를 manifest에 남긴다(`replay_max_error_nm`). 스키마 1.3 미만 로그는 건너뛴다(`--min-schema`)
* `truth_quality`: `SIM_PLACEHOLDER`(임시 성능값·무풍 시뮬 항적: 관제 정책 학습용, 실제 항적예측 라벨로 쓰지 말 것), `ADSB_DEAD_RECKONED`(실측 민항의 보고 사이 구간: 라벨은 `adsb_reports`)

### ADS-B 상시 수집

콘솔은 세션이 열려 있을 때만 실시간 교통을 기록한다. 항적예측 학습용 실측 데이터는 수집기로 계속 모은다.

```bash
python -m tools.collect_adsb --once                    # 접속 확인(1회 수신)
python -m tools.collect_adsb --out-dir data/adsb       # Ctrl+C까지 10초 간격 수집
python -m tools.export_dataset data/adsb --out-dir data/dataset   # adsb_reports 테이블
```

* KADIZ 두 원을 콘솔과 같은 방식으로 조회하고, 민항만 UTC 일자별 파일(`data/adsb/adsb_YYYYMMDD.jsonl`)에 원본 그대로 덧붙인다. 수신 실패 시 간격을 늘려 재시도한다
* 보고 나이(`age_s`)는 서버 데이터 시각(`now`) 기준으로 다시 계산해 캐시된 응답의 지연을 반영한다(`server_lag_s` 기록). 로컬 시계와 30초 넘게 차이 나면 시계 차이로 보고 보정하지 않는다
* 데이터 출처 adsb.lol(ODbL 1.0): 파생 데이터셋에도 출처 표기를 유지한다
* `data/`는 git에서 제외된다

### 항적예측 샘플 · 기준선 (로드맵 2단계)

실측 ADS-B 보고를 항적예측 학습 샘플로 자르고, 학습 모델이 이겨야 할 기준선 예측기의 오차를 잰다(`ml/trajectory`).

```bash
python -m tools.export_dataset logs data/adsb --tables adsb_reports --out-dir data/dataset
python -m tools.build_tp_samples                 # data/dataset/adsb_reports -> data/tp/tp_samples.parquet
python -m tools.eval_tp_baselines                # 표 출력 + data/tp/baseline_all.json
python -m tools.eval_tp_baselines --split test
```

* 항적 정리: 여러 파일의 같은 보고는 한 번만, 불가능한 이동(900 kt 초과, 보고된 대지속도와 0.5 NM·30 % 넘게 어긋남)은 버리고, 보고가 30초 넘게 끊기면 항적을 나눈 뒤 10초 격자로 보간한다(외삽 없음)
* 샘플: 과거 2분(12스텝, t0 포함) → 미래 10분(60스텝), t0 간격 30초. 좌표는 t0 위치 중심 방위등거리 투영(NM, 동·북). 미래가 끊긴 부분은 `future_mask` False(값 NaN). 분할은 t0의 UTC 시(hour) 단위 8:1:1
* 기준선: `cv` 등속 직선 외삽(STCA와 같은 방식), `turn60` 현재 선회율을 60초 유지 후 직진, `stationary` 정지(검증용)
* 지표: 지평 60·120·300·600초의 FDE(그 시점 수평 오차), ADE(그때까지 평균), 고도 오차. 상황별(수평·상승·강하, 선회 중·직진, 앞으로 선회 있음·없음)로도 나눈다

### 실제 민항 교통으로 헤드리스 실행 · 내 항적 충돌 예측 평가

플레이하며 기록된 실제 민항 교통을 규칙 기반 WAO 세션에 다시 넣어, 훈련생이 맡는 군용기와 민항기가 만나는 상황을 대량으로 만든다.

```bash
python -m tools.run_headless --position WAO1 --difficulty SURGE --civil logs/session_WAO1_<시각>.jsonl --no-separation --seeds 1-5 --out-dir logs/encounters
python -m tools.run_headless --position WAO6 --civil data/adsb/adsb_20261212.jsonl --civil-start 10 --no-separation
python -m tools.eval_conflicts logs/encounters
```

* `--civil`: 세션 로그(`--live`로 플레이한 기록) 또는 수집기 파일의 실제 민항 교통으로 생성 민항을 대체한다. 스냅샷을 새 로그에 다시 기록하므로 새 로그만으로 리플레이된다. `--civil-start`(분)는 기록 앞부분을 건너뛰어 다른 교통 구간을 쓴다
* `--no-separation`: 규칙 기반 WAO가 분리 조치를 하지 않는다(open-loop). 조치를 하면 맞는 경보도 오경보처럼 보이므로, 충돌 예측 평가는 이 세션으로 한다
* `eval_conflicts`: 레이더 스윕마다 훈련생 포지션이 소유한 군용기(내 항적)와 40 NM·10,000 ft 안의 다른 항적 쌍을 관측값으로 120초 앞까지 예측(STCA와 같은 등속 외삽, 허가 고도에서 정지)해 분리 기준(5 NM / 1,000 ft, FL410 초과 2,000 ft) 침범을 실제값과 비교한다. 정밀도·재현율(침입기 민항/군용별), 분리 상실 시작 전 경보 여부와 경보 지속 시간, 인수 순간 이미 충돌 상태였던 쌍(예측 불가)을 낸다
* 콘솔 `--replay` 모드도 재생한 스냅샷을 세션 로그에 기록해, 그 로그만으로 리플레이된다
* 플레이할 때만 실측 교통이 필요하면 수집기 없이 `python -m ui.main --live`로 충분하다(세션 로그에 같은 ADS-B가 기록된다)

### 공역 데이터 갱신 (AIRAC)

공역·항로 데이터는 공개 eAIP(현재 AIP AMDT 12/26, 2026-11-12 발효)에서 만든 `operations/data/kr_airspace.json` 을 사용한다.

1. eAIP 페이지(ENR 2.1, 3.1, 3.3, 5.1, 5.2 …) 원문을 `operations/data/source/eaip_kr_<날짜>_enr.json` 으로 저장 (git 제외)
2. `pip install -r requirements-dev.txt`
3. `python -m tools.build_airspace_data` → 좌표 파싱, 개정 삭제분(AmdtDeleted) 제거, 호(arc) 보간, 결과 요약·경고 출력

### 레이더 사이트

`RADAR SITE` 레이어(기본 켬)는 장거리 레이더 사이트를 ◇와 코드로 표시한다. 사이트를 클릭하면 탐지 범위 링(계기 거리 점선, 10 000 ft·3 000 ft 전파수평선)이 켜진다.

기본 목록 `operations/data/radar_sites.json`은 **공개 자료에 이름이 나온 사이트만** 담고, 위치는 그 산 정상(공개 지도 자료)으로 둔다. 코드는 산·섬 이름 기준이라 실제 부호와 다를 수 있다.

| 코드 | 사이트 | 표고 | 위치 근거 |
| --- | --- | --- | --- |
| YMS | 용문산 | 1 157 m | 위키백과 정상 좌표 |
| PPS | 파평산 | 496 m | 근사(수 km) |
| HAS | 화악산 | 1 468 m | 위키백과 정상 좌표 |
| HBS | 황병산 | 1 407 m | 근사 |
| IWS | 일월산 | 1 219 m | 근사 |
| PGS | 팔공산 | 1 193 m | 위키백과 정상 좌표 |
| MSB | 모슬봉(제주) | 181 m | 근사 |
| ULD | 울릉도 | 약 900 m(가정) | 근사(섬 고지대) |
| BRD | 백령도 | 약 150 m(가정) | 근사 |

* 공개 자료: 아시아경제(2020, 팔공산·용문산·화악산·의성·제주·일월 장거리 레이더), 주간경향(2008, 황병산 제314방공관제대대), 경향신문(2023, 일월산 레이더기지), 위키백과(화악산 레이더 사이트), 2010년 공개 분석(백령도·울릉도·제주 조기경보 사이트), 서울신문(1996, 전국 약 20개소). 의성은 공개 자료에 이름만 있고 위치를 찾지 못해 넣지 않았다
* **가정값**: 계기 거리 250 NM(실제 250~350 NM), 회전 12초, 안테나 높이 지상 20 m, 사이트별 회전 위상(코드로 정한 고정값)
* **실제 사이트 자료는 이 공개 모듈에 넣지 않는다**: `operations/data/radar_sites.local.json`(git 제외) 또는 환경변수 `ATC_SIM_RADAR_SITES`가 가리키는 파일이 있으면 기본 목록 대신 쓴다. 형식은 기본 파일과 같고(`sites`: `code`, `name`, `lat`, `lon`, `elevation_m`, 선택 `antenna_m`·`range_nm`·`rotation_s`·`phase_s`·`max_elevation_deg`, `defaults`), 사이트를 더하거나 빼면 된다

### 데이터 관련 주의

* 공개 데이터: MOA·P/R/D·TCA·항로·KADIZ(eAIP), 활주로(OurAirports), 해안선(Natural Earth). 운용 목적 사용 금지
* **가상 값**: MOA 진입점·holding fix(MOA 경계에서 계산), 항공통제사 포지션(WC-MOA x), 항공기 성능값, 시나리오 지상풍
* 여러 원으로 정의된 구역(P73 등)은 볼록 껍질로 근사(`approx`)
* 레이더 사이트: 공개 자료에 이름이 나온 곳을 산 정상 좌표로 근사, 거리·회전 주기는 가정값 (실제 자료는 `radar_sites.local.json`)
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

### 의사결정 기록 (온톨로지 06)

AI와 견습생의 모든 명령은 **의사결정(Decision)**에서 나오고, 결정은 `DECISION_MADE` 이벤트로 기록된다. 결정에서 나온 명령의 `COMMAND_EXECUTED`는 `cause` = 결정 이벤트 id, `data.decision` = 결정 id를 가진다.

* 기록 항목: `decision_id`, `decision_maker`(`RuleBasedWAO@WAO1` / `HUMAN@WAO1`), 대상 호출부호, `objective`, `rationale`, `observation_id`(판단에 쓴 관측), `candidates`(검토한 대안: 가능 여부·점수·메모), `selected`(선택한 명령들), `confidence`, `situation`(대기 시간·거리·STCA 상대 등)
* 목표(objective): `ACCEPT_HANDOFF` `TRANSIT` `SEPARATION` `HOLD_FOR_MOA` `MOA_REASSIGNMENT` `HANDOFF` `IDENTIFICATION` `VECTOR`
* AI 예: `MOA_REASSIGNMENT` — "MOA 1: expected wait 25 min > 10 min -> nearest available MOA 19H", 후보 `HOLD for MOA 1`(대기 1,500 s) / `REASSIGN MOA 19H`(도착까지 410 s), 신뢰도 = 대기 초과 정도
* 견습생: 콘솔에서 보낸 명령마다 결정이 기록된다. 관제 지시(CLEARANCE)는 한 번의 송신이 한 결정(근거 = R/T 문구), 명령 창의 `INTENT`(AUTO/SEP/TRANSIT/HOLD/OTHER)로 목표를 지정하고 AUTO면 STCA 대상이면 SEPARATION, 아니면 VECTOR로 추론. 버튼 명령(수락·이양·재배정·Direct·Hold·식별)은 목표가 정해져 있다
* 이벤트 로그에 AI 결정이 `AI > 호출부호 목표: 근거`로 표시된다
* 리플레이는 결정 이벤트도 다시 기록해 그대로 재현한다

### 명령 구조 · 생명주기 (온톨로지 07)

처리된 모든 명령은 `engine.command_log`(runtime/command_registry.py)에 `CommandRecord`로 남는다.

* 항목: `command_id`(`<tick>.c<n>`, 결정적), 명령 종류, `issuer`(발령자), `receiver`(수신자), `target`(호출부호), `objective`(결정의 목표), `priority`, 파라미터, 생성 틱·시각, `decision_id`, 상태 이력
* 수신자: 비행 명령 → 조종사(호출부호), 이양 제의 → 받는 포지션, 이양 수락 → 넘겨주는 포지션(DEP-·WAO·APP), 식별 → `MCRC`
* 우선순위: 결정 목표가 `SEPARATION`이면 `HIGH`, 그 외 `NORMAL`
* 상태: `VALIDATED` → `ISSUED` → `ACKNOWLEDGED` → `EXECUTING`(명령이 일으킨 첫 기동: 선회·상승·강하·가감속) → `COMPLETED` / 검증 실패 `REJECTED` / 같은 축 새 명령으로 대체되거나 항공기가 사라지면 `CANCELLED`
  * 조종사 복창(readback)은 모델링하지 않아 발령과 같은 틱에 `ACKNOWLEDGED`. 작성 중(Draft) 단계는 콘솔의 명령 창 입력
* 명령 이벤트(`COMMAND_EXECUTED`/`REJECTED`/`COMPLETED`/`SUPERSEDED`)의 `data`에 `command_id`, `receiver`, `objective`, `priority`, `status`가 기록된다

### Entity · Relationship (온톨로지 01 · 02)

* **Entity Identity** `<Kind>:<key>` — `Flight:FALCON A`, `Aircraft:<uuid>`, `Airport:RKTN`, `Airspace:MOA 10`, `Sector:WAO6`, `Controller:WAO6`, `Agent:RuleBasedWAO@WAO6`, `Pilot:FALCON A`, `Wind:DAEGU` … (`world.catalog`, runtime/entity_catalog.py)
* **Flight ≠ Aircraft** (knowledge/flight.py): Flight는 관제 대상 운용 단위(호출부호·비행계획·출발/도착 기지·임무 공역·단계), Aircraft는 물리 항적. 단계 `SCHEDULED → DEPARTURE → ENROUTE [→ HOLDING] → MISSION | RECOVERY → COMPLETED`
* **Controller ≠ Agent**: 포지션(Controller)을 견습생(`HUMAN`)·AI(`RuleBasedWAO`)·모의 관제(`SIM`)가 맡는다. 견습생 포지션의 담당이 바뀌면(AI on/off) `CONTROLLER_STAFFED` 이벤트
* **Relationship** (`world.relationships`, runtime/relationships.py): `주어 —술어→ 목적어` + 상태(Planned/Assigned/Active/Suspended/Predicted, 종료 시 Completed/Cancelled) + since/until. 4초마다 World에서 도출, 리플레이로 동일 재현
  * 예: `Controller:WAO6 controls Flight:FALCON A`(Active, 이양 제의 중이면 Assigned), `Flight:FALCON A assignedTo Airspace:MOA 10`(대기 체공 중 Suspended, 임무 중 Active, 재배정 시 Cancelled), `Aircraft:… locatedIn Airspace:KADIZ`, `Flight:A conflictsWith Flight:B`(Predicted/Active)
  * 술어 전체와 이벤트 대응표: docs/ontology/02_relationships.md

### 이벤트 분류 (온톨로지 04)

로그의 이벤트 종류는 데이터셋 호환을 위해 기존 값(`COMMAND_EXECUTED` 등)을 유지하고, `runtime/event_catalog.py`가 온톨로지 이름(PascalCase)과 분류를 매핑한다 (세션 로그 헤더 `event_catalog`에도 기록).

| 분류 | 이벤트 (로그 값 → 온톨로지 이름) |
|---|---|
| Lifecycle | `AIRCRAFT_SPAWNED`→AircraftSpawned, `AIRCRAFT_REMOVED`→AircraftRemoved, `MISSION_STARTED`→MissionStarted, `MISSION_COMPLETED`→MissionCompleted |
| Decision | `DECISION_MADE`→DecisionMade |
| Command | `COMMAND_EXECUTED`→CommandIssued, `COMMAND_REJECTED`→CommandRejected, `COMMAND_COMPLETED`→CommandCompleted, `COMMAND_SUPERSEDED`→CommandCancelled |
| Operational | `CDCM`→CommandMissionChanged, `CDCM_OVERDUE`→CommandMissionOverdue, `COMMIT_ASSIGNED`→CommitAssigned, `COMMIT_CANCELLED`→CommitCancelled, `CONTROLLER_STAFFED`→ControllerStaffed, `HANDOFF_OFFERED`→HandoffOffered, `HANDOFF_ACCEPTED`→HandoffAccepted, `MOA_DELAY_REPORTED`→MoaDelayReported, `MOA_RELEASED`→MoaReleased, `MOA_REASSIGNED`→MoaReassigned, `HOLDING_STARTED`→HoldingEntered, `TRACK_IDENTITY_CHANGED`→TrackIdentified |
| StateChange | `TURN_STARTED`→AircraftTurnStarted, `HEADING_CHANGED`, `CLIMB_STARTED`, `DESCENT_STARTED`, `ALTITUDE_CHANGED`, `SPEED_CHANGED` |
| Safety | `CONFLICT_PREDICTED`→ConflictDetected, `LOSS_OF_SEPARATION`→SeparationLost, `SEPARATION_RESTORED`→SeparationRestored |
| Environment | `ACTIVE_RUNWAY_CHANGED`→ActiveRunwayChanged, `WIND_CHANGED`→WindChanged |
| Observation | `LIVE_TRAFFIC_SNAPSHOT`→LiveTrafficReceived |

### 관측 모델 (온톨로지 05)

견습생 콘솔과 AI WAO는 **실제 상태(GroundTruth)가 아니라 관측(Observation)**을 보고 판단한다. 모든 세션(`WAO1-SCRIPT`·훈련 포함)은 `RADAR_NET`(장거리 레이더 사이트망)으로 본다. 실제값(`IDEAL`)과 이전 단일 레이더(`RADAR`) 관측은 0-6b4b에서 은퇴했고, 그 관측으로 녹화한 로그는 재생하지 않는다.

#### 장거리 레이더 사이트망 (`RADAR_NET`, 기본)


* **사이트마다 회전 탐지**: 각 사이트(기본 12초 회전, 계기 거리 250 NM)는 안테나가 표적 방위를 지날 때 한 번 플롯을 만든다. 사이트끼리 회전 위상이 달라, 여러 사이트가 겹치는 곳(내륙 중·고고도는 보통 5~9개소)은 플롯이 거의 매초 들어오고 한 사이트만 보는 곳은 12초마다 들어온다
* **탐지 조건**: 계기 거리 이내, **전파수평선**(4/3 지구 반경: `1.23 × (√레이더 높이 ft + √표적 고도 ft)` NM) 위, 사이트 바로 위 원뿔형 사각(앙각 40° 초과) 밖. 예: 용문산(1 157 m)에서 3 000 ft 표적은 약 144 NM, 10 000 ft는 약 199 NM까지. 산 그림자에 의한 음영(지형 차폐)은 아직 모델링하지 않는다
* **시스템 항적**: 어느 사이트든 가장 새 플롯으로 갱신(같은 순간 여러 개면 가까운 사이트). 위치 오차 σ = √(0.03² + (거리 × 0.03°)²) NM(가정: 100 NM에서 약 0.06 NM, 250 NM에서 약 0.14 NM), heading σ 1°, 대지속도 σ 3 kt, 고도 Mode C 100 ft 단위, 수직속도는 8초 이상 앞선 플롯과의 고도 차. 처음 잡힌 항적은 가장 가까운 사이트가 즉시 개시하고, 36초(3회전) 동안 플롯이 없으면 소실
* **항적 번호·SSR 상관**: 코어가 새 항적마다 시스템 항적 번호(1, 2, …)를 붙이고, 비행계획의 SSR 코드(Mode 3/A)로 상관한다. 코드는 비행계획마다 배정(가정: 군 4001~4777, 민항 2001~3777 8진, 특수 코드 제외)되고, 시뮬레이터 항공기의 트랜스폰더가 그 코드로 응답한다. 계획이 없는 항적은 미상관으로 남는다. 실측 ADS-B 항적은 Mode S 주소로 코어의 ADS-B 비행(호출부호·식별)과 이어지고, 운용 시나리오에서 계획도 ADS-B도 없는 항적은 화면에 나오지 않는다(예전 데모 시나리오 ARRIVAL·CONFLICT는 0-3e에서 은퇴). 선택 항적의 `TrackQuality`에 `track_number`·`mode3a`·`callsign`
* **허가값·연료는 코어 비행자료에서**: 관측의 허가 고도·heading·속도 지시·순항·연료는 실제 항공기에서 복사하지 않고, 코어가 낸 관제 지시·상대 포지션이 보고한 지시(출발 허가, MOA 체공, 다른 WAO·접근관제 유도)·비행계획·조종사 연료 보고로 코어가 가진 값이다. LNAV·체공 중인 비행의 selected heading은 시스템이 모르므로 비어 있다
* 노이즈는 (seed, 항공기, 사이트, 회전 번호)로 정해지는 난수라 리플레이에서 똑같이 재현된다
* 사이트 목록과 위치 근거는 아래 [레이더 사이트](#레이더-사이트) 참고

#### 공통

* **비행자료**(허가 고도·지정 heading·속도 지시·선회 방향·순항 여부, 소유·이양 정보)는 비행자료처리 정보라 정확
* Observation에는 `observer`(포지션), `observation_id`, 항적별 품질(`quality`: 출처, 플롯 경과 시간, 정확도, 신뢰도, 마지막 플롯 사이트), 모델명이 들어간다. 선택 항적 패널에 `RADAR YMS plot 2s ago ±0.06NM` 표시
* 콘솔의 항적 심볼·데이터블록·트레일·선택 패널·팝업·PICK·재배정 ETA는 모두 관측값으로 그린다. 레이더에 없는 항적은 `NO RADAR CONTACT`
* 세션 로그의 `radar` 항적에는 실제값과 함께 `seen`(견습생이 본 값·플롯 경과 시간)이 기록되어, 학습 데이터에서 "본 것"과 "실제"를 모두 쓸 수 있다
* **STCA(충돌 예측)도 관측 기준**: 실제 STCA처럼 시스템 항적(마지막 레이더 플롯을 플롯 경과 시간만큼 heading·대지속도·수직속도로 외삽, 허가 고도에서 정지)으로 예측한다. 레이더 항적이 없는 항공기는 경보 대상이 아니다. 레이더 잡음으로 경보가 깜빡이지 않게 마지막 예측 후 8초간 경보 유지(`engine.stca_hold_s`). `CONFLICT_PREDICTED`에 `source: OBSERVED` 기록 (`engine.stca_source = "TRUTH"`로 실제값 기준 비교 가능)
* **분리 상실(LOSS_OF_SEPARATION)은 실제값 기준**: 안전 결과(평가·점수)이므로 GroundTruth로 판정한다
* **스트립 ETA**: 비행 중인 쏘티의 MOA 진입·도착 ETA는 관측 항적의 위치·대지속도로 계산(레이더 항적이 없으면 `-`). 이륙 전 쏘티는 계획값
* **관제 지시 패널**: 현재 heading·고도·속도는 관측 항적, 허가값(지정 heading·허가 고도·속도 지시)은 비행자료
* 비교 (SURGE 90분, AI WAO, RADAR): 실제값 STCA 대비 경보 수 ±1, 분리 상실 전 경보 선행 시간 약 4초 짧음(레이더 지연)

### World / WorldState (온톨로지 03)

* **상태는 World가 소유**한다: `world.state`(WorldState) = tick, time, `entity_states`(항공기 ID → AircraftState), metadata. 항공기 엔티티는 식별자·정적 구성(호출부호, 기종, 편대 …)만 갖고, World에 추가되면 상태를 WorldState에 넘긴다. `aircraft.state`는 WorldState의 항목을 가리키는 접근자이며, World에서 빠지면 분리된 사본을 가진다
* **불변 이력**: 4초마다 `StateSnapshot`(변경 불가)을 `engine.history`에 쌓는다(최근 2시간). `engine.history.at(t)`로 과거 상태 조회. 전체 이력은 세션 로그 리플레이로 언제든 재현
* 관측(Observation)과 단계 결과는 WorldState의 사본을 받는다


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
├── wao_scenario.py
├── wao_training_scenario.py
└── drill_scenario.py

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
recording/parts.py, merge.py   # 코어 기록·실제값 기록과 병합 도구
tools/run_headless.py          # 헤드리스 실행·데이터셋 생성
tools/build_airspace_data.py   # eAIP → kr_airspace.json
tools/live_traffic_check.py    # 실시간 ADS-B 수신 점검
traffic/routes.py              # 민항기 출발/도착 공항 조회 (adsb.lol routeset)
knowledge/identity.py          # 식별(ID) 코드, 국가 블록 기본값
operations/adiz.py             # KADIZ / JADIZ(근사) / CADIZ, ADIZ 기반 민항기 식별
scenario/sortie_plan.py        # 일 쏘티(보통 475·최대 720)·시간대별 프로파일, 난이도 프리셋
scenario/sortie_generator.py   # 전 비행단 하루 계획 자동 생성, 세션 변환(담당/타 부대), 임무 연장
operations/day_plan.py         # 비행계획 모델·검사(2분 에어본 간격 등)·JSON 저장/불러오기
ui/plan_editor.py              # 비행계획 편성 화면
tools/make_day_plan.py         # 비행계획 JSON 생성
runtime/state_events.py        # 상태 변화·명령 생명주기 이벤트
runtime/world_state.py         # WorldState(상태 소유)·불변 스냅샷 이력
runtime/observation_model.py   # 관측 모델(장거리 레이더 사이트망; 실제값은 세션 없는 엔진 시험용)
operations/radar_sites.py      # 레이더 사이트(위치·높이·거리·회전·위상), 전파수평선·탐지 조건
operations/data/radar_sites.json # 공개 자료 기반 사이트 목록 (실제 자료: radar_sites.local.json, git 제외)
runtime/decision.py            # 의사결정 기록(목표·후보·선택·근거·신뢰도)
replay/replay_session.py       # 세션 로그 리플레이·검증 (이벤트 소싱)
tools/replay_session.py        # 리플레이 CLI
scenario/traffic_generator.py  # 담당 구역 항로 위 민항기 생성 (SIM)
scenario/wao_training_scenario.py # WAO 1/2/3/5/6 설정형 세션
ui/setup_screen.py             # 세션 설정 화면
operations/flight_plan.py      # 비행계획 스트립·ETA·예상 대기·MOA 타임라인
ui/strip_bay.py                # 스트립 / MOA 타임라인 패널
ui/clearance.py                # 관제 지시 입력(HDG/ALT/SPD)·R/T 문구
knowledge/atmosphere.py        # ISA 음속, 마하↔노트, 뱅크각 선회율
ui/tracks.py, ui/labels.py     # 항적 심볼·속도벡터·항적 이력·데이터블록 배치(겹침 방지)
ui/display_settings.py         # 표시 설정 (벡터 길이·이력 점·심볼 크기, 사용자별 저장)
traffic/                       # ADS-B 파서·제공자(adsb.lol, 재생)·피드(백그라운드 폴링)
sim/live_traffic.py            # 실 항적 → 시뮬레이터 민항기 생성·갱신·외삽·제거, 코어에 AdsbBatch
operations/adsb.py             # 코어의 ADS-B 비행 (AdsbBatch로만: ACC 이양·호출부호·식별·소실)
operations/flight_plans.py     # 늦게 접수되는 민항 비행계획 (DAY_PLAN의 PlannedFlight, 예: 조우 교통)
sim/encounters.py              # 분리 훈련 조우 교통: 이동 중 출격에 마주 오는 민항 계획을 코어에 접수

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
459 passed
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
