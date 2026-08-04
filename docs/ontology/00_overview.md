# ATC Knowledge Model

## 1. Purpose

본 프로젝트는 항공교통관제(Air Traffic Control) 환경을 디지털로 모델링하여
실시간 시뮬레이션, 관제 교육, AI 학습 및 의사결정 연구를 지원하는 것을 목표로 한다.

ATC Knowledge Model은 현실의 관제 세계를 추상화한 공통 지식 모델(Common Knowledge Model)이며,
Simulator, AI Agent, Replay System, Dataset Generator가 동일한 의미 체계를 공유하도록 설계된다.

---

## 2. Scope

본 Ontology는 다음 시스템들의 공통 모델로 사용된다.

- Simulator
- Game Engine
- AI Controller
- Reinforcement Learning Environment
- Replay System
- Dataset Generator
- Decision Analysis

---

## 3. World View

ATC World는 동적으로 변화하는 시스템이며,
모든 변화는 Event를 통해 발생한다.

World는 다음 요소로 구성된다.

```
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

GroundTruthState는 실제 세계를 의미하며,
Agent는 GroundTruthState를 직접 관찰하지 않는다.

모든 Agent는 Observation을 기반으로 의사결정을 수행한다.

---

## 4. Core Concepts

ATC World는 다음 여덟 가지 핵심 개념으로 구성된다.

### Entity

세계를 구성하는 객체.

예)

- Flight
- Aircraft
- Controller
- Airport
- Airspace
- Route
- Weather

---

### Relationship

Entity 간의 의미 있는 관계.

예)

- Controller controls Flight
- Flight follows Route
- Flight operates Aircraft

---

### GroundTruthState

특정 시점에서 실제 세계의 상태.

GroundTruthState는 Simulator 내부에서 유지되는 절대적인 상태이다.

---

### Observation

Agent가 인식하는 세계.

Observation은 GroundTruthState와 동일하지 않을 수 있다.

예)

- Radar Update Delay
- Sensor Error
- Communication Delay

---

### Decision

Observation을 기반으로 Agent가 수행하는 의사결정 과정.

Decision은 하나 이상의 Command를 생성할 수 있다.

---

### Command

Agent가 World를 변경하기 위해 생성하는 실행 지시.

예)

- Turn Left
- Descend FL180
- Maintain Speed 250kt

Command는 의도(Intent)를 표현한다.

---

### Event

WorldState를 변화시키는 사실(Fact).

모든 상태 변화는 Event를 통해 발생한다.

예)

- CommandIssued
- HeadingChanged
- ConflictDetected
- ConflictResolved

---

### Constraint

World가 반드시 만족해야 하는 규칙.

예)

- Minimum Separation
- Airspace Restriction
- Speed Limitation
- Runway Availability

---

## 5. Design Principles

### Reality First

현실의 항공교통관제 절차를 우선적으로 모델링한다.

게임의 편의보다 실제 관제 개념을 우선한다.

---

### Event Driven

WorldState는 Event를 통해서만 변경된다.

직접적인 상태 변경은 허용하지 않는다.

```
State
    ↓
Event
    ↓
State
```

---

### State Separation

Entity와 State를 명확히 분리한다.

Entity는 Identity를 가지며,

State는 시간에 따라 변화한다.

---

### Observation Driven

모든 Agent는 GroundTruthState가 아닌
Observation을 기반으로 의사결정을 수행한다.

---

### Research Friendly

Replay, AI 학습, 강화학습, 데이터 분석을 고려하여
모든 상태 변화와 의사결정은 추적 가능해야 한다.

---

## 6. Persistence Model

Simulator는 현재 WorldState를 메모리에서 Snapshot 형태로 유지한다.

영속 저장은 Event 기반(Event Sourcing)으로 수행한다.

주기적으로 Checkpoint Snapshot을 생성하여
Replay와 복구 성능을 향상시킨다.

```
Memory

WorldState
     │
     ▼
Simulation Engine
     │
 ┌───┴─────────┐
 ▼             ▼
Event Log   Checkpoint
     │
     └────┬─────┘
          ▼
 Replay / Dataset
```

---

## 7. Future Extensions

ATC Knowledge Model은 다음 기능으로 확장 가능하도록 설계한다.

- Multi-Agent Simulation
- AI Controller
- Human-AI Collaboration
- Reinforcement Learning
- Offline Reinforcement Learning
- Knowledge Graph
- Explainable AI
- Digital Twin Airspace