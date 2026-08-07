# 10. World Model

## 1. Purpose

World는 Simulation Runtime에서
ATC World 전체를 표현하는 최상위 Runtime 객체이다.

World는 Simulation 중 존재하는 모든 Runtime 정보를 관리한다.

Knowledge Model이 World를 정의하기 위한 개념을 제공한다면,

World는 Knowledge Model을 실제 Runtime 객체로 구성한다.

World는 다음 요소를 포함한다.

- GroundTruthState
- Entity Registry
- Relationship Registry
- Environment
- Active Events
- Runtime Metadata

World는 Simulation Runtime의
단일 진실 공급원(Single Source of Truth)이다.

---

## 2. Design Principles

World는 다음 원칙을 따른다.

### Runtime Container

World는 Runtime 객체이다.

World 자체가 State는 아니다.

World는 State를 포함한다.

---

### World-Centric

모든 Runtime Component는
World를 기준으로 동작한다.

Physics

Observation

Decision

Scheduler

Replay

모두 동일한 World를 참조한다.

---

### Single Source of Truth

GroundTruthState는

World 내부에 단 하나만 존재한다.

모든 Runtime Component는

GroundTruthState를 공유한다.

---

### Event Driven

World는 직접 수정되지 않는다.

모든 변경은 Event를 통해 수행된다.

```
World

↓

Event

↓

World
```

---

### Deterministic

동일한

- Scenario
- Random Seed
- Event Sequence

에서는 항상 동일한 World를 생성해야 한다.

---

## 3. World Architecture

World는 다음 구조를 가진다.

```
                    World
                      │
 ┌─────────────┬──────┼──────────────┐
 ▼             ▼      ▼              ▼
Entity     Relationship   Environment   Metadata
Registry     Registry
                     │
                     ▼
             GroundTruthState
                     │
                     ▼
              Active Events
```

GroundTruthState는

World가 관리하는 Runtime State이다.

---

## 4. World Components

World는 다음 Component를 포함한다.

```
World

├── Entity Registry
├── Relationship Registry
├── GroundTruthState
├── Environment
├── Active Events
├── Clock
├── Scheduler
├── Metadata
└── Runtime Cache
```

---

### Entity Registry

Simulation에 존재하는
모든 Entity를 관리한다.

예)

- Aircraft
- Flight
- Controller
- Airport

Entity Registry는

Entity의 Identity를 관리한다.

---

### Relationship Registry

Entity 간의 Relationship을 관리한다.

예)

Controller

↓

controls

↓

Flight

Relationship는
시간에 따라 변경될 수 있다.

---

### GroundTruthState

현재 World의 실제 상태이다.

GroundTruthState는

- Entity State
- Relationship State
- Environment State

를 포함한다.

GroundTruthState는

Simulation의 유일한 실제 상태이다.

---

### Environment

Environment 정보를 관리한다.

예)

- Weather
- Wind
- Visibility
- Runway Status

Environment는
GroundTruthState의 일부이다.

---

### Active Events

현재 진행 중인 Event를 관리한다.

예)

- Aircraft Turning
- Climbing
- Descending
- Taxiing

완료된 Event는
Event Log로 이동한다.

---

### Clock

Simulation Time을 관리한다.

Clock은

- Tick
- Simulation Time

을 유지한다.

---

### Scheduler

미래에 실행될 Event를 관리한다.

예)

Tick 120

↓

Spawn Aircraft

↓

Tick 140

↓

Landing Clearance

---

### Metadata

World의 Runtime 정보를 저장한다.

예)

- Scenario ID
- Random Seed
- Version

---

### Runtime Cache

Runtime 계산을 위한 임시 데이터를 저장한다.

예)

- Conflict Cache
- Route Cache
- Visibility Cache

Runtime Cache는
Replay 대상이 아니다.

---

## 5. World Lifecycle

World는 다음 생명주기를 가진다.

```
Created

↓

Initialized

↓

Running

↓

Paused

↓

Completed

↓

Destroyed
```

World는

Simulation 종료 시 제거된다.

---

## 6. World Initialization

Simulation 시작 시

World는 다음 순서로 생성된다.

```
Scenario

↓

Simulation Engine

↓

Create World

↓

Register Entities

↓

Register Relationships

↓

Initialize Environment

↓

Create GroundTruthState

↓

Simulation Ready
```

---

## 7. World Update

Simulation 중

World는 다음 과정을 통해 변경된다.

```
GroundTruthState(t)

↓

Event

↓

GroundTruthState(t+1)
```

World는

직접 수정되지 않는다.

GroundTruthState만 변경된다.

---

## 8. World Ownership

World는

Simulation Engine이 소유한다.

```
Simulation Engine

↓

World

↓

GroundTruthState

↓

Simulation Runtime
```

GroundTruthState는

World가 소유한다.

Entity는

GroundTruthState가 아니라

Entity Registry가 소유한다.

---

## 9. Runtime Access

모든 Runtime Component는

동일한 World를 참조한다.

```
                World
                  │
 ┌────────────────┼────────────────┐
 ▼                ▼                ▼
Physics      Observation      Scheduler
Engine          Engine
                  │
 └────────────────┼────────────────┘
                  ▼
          GroundTruthState
```

World는

Runtime Component 간의

공유 메모리 역할을 수행한다.

---

## 10. Persistence Model

World는 메모리에서만 유지된다.

영속 저장은

Event Log 기반(Event Sourcing)으로 수행한다.

주기적으로

Checkpoint Snapshot을 생성한다.

```
Memory

World

↓

Simulation Engine

↓

Event Log

↓

Checkpoint

↓

Replay
```

World 자체는

Database에 저장되지 않는다.

---

## 11. World vs GroundTruthState

World와 GroundTruthState는
서로 다른 개념이다.

```
World

├── Entity Registry

├── Relationship Registry

├── Environment

├── Clock

├── Scheduler

├── Metadata

└── GroundTruthState
```

GroundTruthState는

World 내부의 실제 상태이다.

World는

GroundTruthState를 포함하는

Runtime Container이다.

---

## 12. Future Extensions

World는

향후 다음 기능을 지원하도록 설계한다.

- Distributed World
- Region-based World Partition
- Multi-Agent Shared World
- Multi-Airport World
- Digital Twin Runtime
- Cloud Distributed Simulation
- Incremental Snapshot
- Runtime Synchronization
- Massive Traffic Simulation
- Real-Time World Streaming