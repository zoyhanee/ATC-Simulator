# 03. State Model

## 1. Purpose

State는 특정 시점(Time)에서의 ATC World의 상태를 표현한다.

State는 Simulator, Replay System, AI Agent,
Reinforcement Learning Environment가 공유하는
공통 표현(Common Representation)이다.

State는 Event에 의해 변경되며,
Event 이전과 이후의 State를 비교함으로써
World의 변화를 표현한다.

---

## 2. Definition

State는 특정 시점에서 World를 구성하는 모든 Entity와
Relationship의 현재 상태를 의미한다.

즉,

WorldState는

- EntityState
- RelationshipState

의 집합이다.

```
WorldState

├── Entity States
└── Relationship States
```

---

## 3. Design Principles

### World-Centric

State는 하나의 Entity가 아니라
World 전체를 표현한다.

관제사는 Aircraft 하나가 아니라
현재 공역 전체를 기반으로 의사결정을 수행한다.

---

### Snapshot Representation

State는 특정 시점의 World를 그대로 표현하는 Snapshot이다.

```
Tick 100

↓

WorldState
```

---

### Event Driven

State는 직접 변경되지 않는다.

모든 State Transition은 Event를 통해서만 발생한다.

```
State(t)

↓

Event

↓

State(t+1)
```

---

### Immutable History

과거의 State는 변경되지 않는다.

새로운 State는 항상 이전 State와 Event를 기반으로 생성된다.

Replay와 Offline RL은 이 원칙을 따른다.

---

## 4. State Hierarchy

State는 다음과 같이 계층적으로 구성된다.

```
WorldState

├── GroundTruthState
│
└── Observations
```

GroundTruthState는
Simulator가 유지하는 실제 세계이다.

Observation은
각 Agent가 인식하는 세계이다.

---

## 5. GroundTruthState

GroundTruthState는
시뮬레이터 내부의 절대적인 World 상태이다.

GroundTruthState는

- 모든 Entity
- 모든 Relationship
- 모든 Environment

를 포함한다.

Agent는 GroundTruthState를 직접 접근하지 않는다.

---

## 6. Observation

Observation은
Agent가 인식하는 WorldState이다.

Observation은 GroundTruthState와 동일하지 않을 수 있다.

예)

- Radar Delay
- Sensor Noise
- Communication Delay

Controller와 AI Controller는
Observation만을 기반으로 의사결정을 수행한다.

---

## 7. State Components

WorldState는 다음 요소를 포함한다.

```
WorldState

├── Tick
├── Time
├── Entity States
├── Relationship States
├── Active Events
└── Metadata
```

### Tick

Simulator 내부 시간

### Time

Scenario 기준 실제 시간

### Entity States

모든 Entity의 현재 상태

### Relationship States

현재 활성화된 Relationship

### Active Events

현재 진행 중인 Event

### Metadata

Scenario, Seed, Difficulty 등

---

## 8. State Transition

모든 State 변화는 Event를 통해 발생한다.

```
WorldState(t)

↓

Event

↓

WorldState(t+1)
```

Event는 State를 생성하지 않는다.

Event는 State를 변화시킨다.

---

## 9. State Persistence

Simulator는 현재 WorldState를
메모리에서 Snapshot 형태로 유지한다.

영속 저장은 Event 기반(Event Sourcing)으로 수행한다.

주기적으로 Checkpoint Snapshot을 생성하여
Replay와 복구 성능을 향상시킨다.

```
Memory

WorldState

↓

Simulation Engine

↓

Event Log

↓

Checkpoint
```

---

## 10. State Ownership

State는 Entity가 소유하지 않는다.

Entity는 Identity를 가진다.

State는 World가 소유한다.

```
Entity

↓

Identity
```

```
World

↓

WorldState

↓

EntityState
```

즉,

Aircraft가 State를 가지고 있는 것이 아니라

WorldState 안에 AircraftState가 존재한다.

---

## 11. Future Extensions

향후 다음 기능을 지원하도록 설계한다.

- Partial Observation
- Multi-Agent Observation
- Belief State
- Digital Twin
- Event Replay
- Offline Reinforcement Learning
- Explainable AI