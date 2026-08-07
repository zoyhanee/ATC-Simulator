# 08. Simulation Engine

## 1. Purpose

Simulation Engine은 ATC World를 시간에 따라
지속적으로 실행(Runtime Execution)하는 핵심 시스템이다.

Knowledge Model이 World를 정의한다면,
Simulation Engine은 정의된 World를 실제로 동작시키는 Runtime Engine이다.

Simulation Engine은 Simulator 전체를 제어하는
중앙 실행기(Central Orchestrator)이며,
모든 World의 변화는 Simulation Engine을 통해 수행된다.

Simulation Engine은 다음 기능을 수행한다.

- World Initialization
- Tick Management
- Physics Update
- Observation Generation
- Agent Execution
- Command Processing
- Event Scheduling
- Event Application
- Replay Recording

Simulation Engine은 GroundTruthState를 직접 수정하지 않는다.

모든 World의 변화는 Event를 통해 수행된다.

---

## 2. Design Principles

Simulation Engine은 다음 원칙을 따른다.

### World Driven

Simulation Engine은 World 전체를 실행한다.

Aircraft 하나가 아니라
ATC World 전체를 대상으로 Tick을 수행한다.

---

### Event Driven

Simulation Engine은
GroundTruthState를 직접 변경하지 않는다.

모든 상태 변화는 Event를 통해 발생한다.

```
WorldState(t)

↓

Event

↓

WorldState(t+1)
```

---

### Tick Synchronous

모든 Agent는 동일한 Tick에서
Observation을 생성하고
Decision을 수행한다.

Tick은 World 전체의 동기화 단위이다.

---

### Deterministic

동일한

- Scenario
- Random Seed
- Initial State

에서는 항상 동일한 Replay를 생성해야 한다.

---

### Modular

Simulation Engine은
여러 Runtime Component로 구성되며,
각 Component는 독립적으로 교체 가능해야 한다.

예)

- Physics Engine
- Observation Engine
- Replay Engine

---

## 3. Responsibilities

Simulation Engine은 다음 작업을 수행한다.

### World Initialization

Scenario를 기반으로
초기 GroundTruthState를 생성한다.

↓

### Tick Management

Simulation Time을 관리한다.

↓

### Physics Update

Aircraft와 Environment의 상태를 갱신한다.

↓

### Observation Generation

각 Agent의 Observation을 생성한다.

↓

### Agent Execution

Controller

Pilot

AI Controller

Autopilot

의 Decision을 수행한다.

↓

### Command Processing

생성된 Command를 검증하고
실행 가능한 Command를 선택한다.

↓

### Event Scheduling

Command를 Event로 변환하고
실행 시점을 예약한다.

↓

### Event Application

Scheduled Event를
GroundTruthState에 적용한다.

↓

### Replay Recording

모든 Event와 Tick을 기록한다.

↓

### Rendering

UI와 Replay에 최신 WorldState를 제공한다.

---

## 4. Engine Architecture

Simulation Engine은 다음 구조를 가진다.

```
                     Scenario
                        │
                        ▼
               World Initialization
                        │
                        ▼
                GroundTruthState
                        │
                        ▼
                Simulation Engine
                        │
      ┌─────────────────┼──────────────────┐
      ▼                 ▼                  ▼
Physics Engine   Observation Engine   Event Scheduler
      │                 │                  │
      ▼                 ▼                  ▼
 Aircraft Update    Agent Observation   Pending Events
      │                 │                  │
      └──────────────┬─────────────────────┘
                     ▼
               Agent Execution
                     │
                     ▼
               Decision Engine
                     │
                     ▼
                Command Queue
                     │
                     ▼
             Command Validation
                     │
                     ▼
               Event Generation
                     │
                     ▼
             GroundTruth Update
                     │
                     ▼
                 Next Tick
```

Simulation Engine은
각 Runtime Component를 조정하지만,
각 Component의 내부 동작은 별도의 문서에서 정의한다.

---

## 5. Runtime Components

Simulation Engine은 다음 Runtime Component로 구성된다.

```
Simulation Engine

├── Time Manager
├── World Manager
├── Physics Engine
├── Environment Engine
├── Observation Engine
├── Agent Manager
├── Decision Engine
├── Command Processor
├── Event Scheduler
├── Event Processor
├── Replay Recorder
└── Renderer
```

각 Component는 독립적인 책임을 가지며,
Simulation Engine은 전체 실행 순서를 조정한다.

---

## 6. Simulation Loop

Simulation Engine은 다음 순서로 World를 실행한다.

```
Initialize()

while simulation_running:

    Tick()

    ExecuteScheduledEvents()

    UpdatePhysics()

    UpdateEnvironment()

    GenerateObservations()

    ExecuteAgents()

    ValidateCommands()

    GenerateEvents()

    ApplyEvents()

    RecordReplay()

    Render()
```

Simulation은 종료 조건이 만족될 때까지
반복적으로 Tick을 수행한다.

---

## 7. Tick Lifecycle

Tick은 World의 최소 실행 단위이다.

각 Tick에서는 다음 순서로 작업이 수행된다.

```
Tick N

↓

Execute Scheduled Events

↓

Physics Update

↓

Environment Update

↓

Observation Update

↓

Decision

↓

Command

↓

Validation

↓

Event Generation

↓

GroundTruth Update

↓

Replay Recording

↓

Tick N+1
```

Tick 순서는
Simulation의 재현성과
Replay의 일관성을 보장하기 위해
항상 동일해야 한다.

---

## 8. Engine State

Simulation Engine은 다음 상태를 유지한다.

```
SimulationEngine

current_tick

current_time

simulation_speed

status

random_seed

world

scenario

event_queue

active_agents

scheduler

metadata
```

Simulation Engine은
현재 실행 중인 Runtime 정보를 관리한다.

GroundTruthState는
World 객체가 소유한다.

---

## 9. Execution Order

각 Tick에서
Runtime Component는 다음 순서로 실행된다.

```
Tick()

│

├── Execute Scheduled Events

├── Update Aircraft

├── Update Weather

├── Update Airspace

├── Generate Observation

├── Execute Controller

├── Execute Pilot

├── Execute AI Controller

├── Validate Commands

├── Generate Events

├── Apply Events

├── Record Replay

└── Render
```

각 단계는
이전 단계의 결과를 기반으로 수행된다.

---

## 10. Runtime Ownership

Simulation Engine은
Runtime의 실행을 관리한다.

```
Scenario

↓

Simulation Engine

↓

GroundTruthState

↓

Observation

↓

Decision

↓

Command

↓

Event

↓

GroundTruthState
```

Knowledge Model은
World를 정의한다.

Simulation Engine은
Knowledge Model을 실행한다.

---

## 11. Persistence Model

Simulation Engine은
현재 WorldState를 메모리에서 유지한다.

영속 저장은
Event Log 기반(Event Sourcing)으로 수행한다.

주기적으로 Checkpoint Snapshot을 생성하여
Replay와 복구 성능을 향상시킨다.

```
Memory

GroundTruthState
        │
        ▼
Simulation Engine
        │
 ┌──────┴─────────┐
 ▼                ▼
Event Log    Checkpoint
        │
        ▼
Replay / Dataset
```

---

## 12. Future Extensions

Simulation Engine은
향후 다음 기능을 지원하도록 설계한다.

- Distributed Simulation
- Parallel Agent Execution
- Multi-Agent Synchronization
- Real-Time Simulation
- Variable Tick Rate
- Fast Forward
- Pause / Resume
- Cloud Simulation
- Human-in-the-loop
- Digital Twin Runtime