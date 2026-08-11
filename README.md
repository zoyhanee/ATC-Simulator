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

## 시뮬레이터 실행

가상환경이 활성화된 상태에서 다음 명령으로 시뮬레이터를 실행한다.

```bash
python -m ui.main
```

정상적으로 실행되면 Pygame 기반의 ATC Simulator 화면이 표시된다.

### 시나리오

현재 시뮬레이터에서는 다음 시나리오를 지원한다.

#### Arrival Scenario

단일 항공기의 도착 과정을 시뮬레이션한다.

* 항공기 생성
* 항로를 따라 이동
* Waypoint 도착
* 시나리오 완료 여부 확인

#### Conflict Scenario

두 항공기가 서로 접근하는 상황을 시뮬레이션한다.

* KAL123 / AAR456 생성
* 약 20 NM 간격에서 시작
* 서로 반대 방향으로 비행
* 항공기 간 수평거리가 5 NM 미만으로 감소하면 Conflict 발생
* Conflict 발생 시 두 항공기 사이에 거리선 표시
* 관제 명령을 통해 Heading 또는 Altitude 변경 가능
* 분리 기준을 만족하면 Conflict 해소 및 거리선 제거

### 기본 조작

| 조작            | 기능                        |
| ------------- | ------------------------- |
| `ARRIVAL`     | Arrival Scenario 선택       |
| `CONFLICT`    | Conflict Scenario 선택      |
| `STEP`        | 시뮬레이션을 1 tick 진행          |
| `RESET`       | 현재 시나리오 초기화               |
| 항공기 클릭        | 항공기 선택 및 Command Popup 표시 |
| Command Popup | Heading / Altitude 명령 입력  |
| `CLOSE`       | Command Popup 닫기          |

### 시뮬레이션 자동 진행

시뮬레이션이 Running 상태인 경우 시간 흐름에 따라 tick이 자동으로 증가한다.

하단 상태 표시를 통해 현재 상태를 확인할 수 있다.

```text
TICK: <current tick>
STATUS: RUNNING
```

시뮬레이션이 일시 정지된 경우 `PAUSED`, 시나리오가 완료된 경우 `COMPLETED`로 표시된다.

---

## 테스트 실행

전체 테스트를 실행하려면:

```bash
pytest
```

특정 영역의 테스트만 실행하려면:

```bash
pytest conflict/test
```

특정 테스트 파일을 실행하려면:

```bash
pytest scenario/test/test_conflict_scenario.py -v
```

모든 테스트가 정상적으로 통과하면 다음과 같이 표시된다.

```text
============================== test session starts ==============================
...
============================== ... passed ==============================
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

ui/
│
├── __init__.py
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

Current test suite:

```text
Total           : 304 Passing Tests
```

All current tests pass.

```text
270 passed
```

The project follows a test-driven development approach for the simulation core.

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
