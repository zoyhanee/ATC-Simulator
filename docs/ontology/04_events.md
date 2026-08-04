# 04. Event Model

## 1. Purpose

Event는 WorldState를 변화시키는 유일한 메커니즘이다.

모든 State Transition은 하나 이상의 Event에 의해 발생한다.

Event는 Simulator, Replay System, Dataset Generator,
AI Agent가 공유하는 공통 이벤트 모델이다.

---

## 2. Definition

Event는 특정 시점에 실제로 발생한 사실(Fact)을 표현한다.

Event는 명령(Command)이나 의도(Intent)가 아니라,
이미 발생한 결과를 기록한다.

예)

- AircraftSpawned
- HeadingChanged
- ConflictDetected
- CommandIssued

---

## 3. Design Principles

### Fact Based

Event는 "무엇을 할 것인가"가 아니라
"무엇이 발생했는가"를 표현한다.

좋은 예

- AircraftSpawned
- HeadingChanged
- ConflictDetected

나쁜 예

- SpawnAircraft
- TurnAircraft
- DetectConflict

---

### Event Driven

모든 WorldState 변화는 Event를 통해 발생한다.

```
State(t)

↓

Event

↓

State(t+1)
```

State는 직접 수정되지 않는다.

---

### Immutable

Event는 생성된 이후 변경되지 않는다.

Replay와 Event Sourcing은
Immutable Event를 전제로 한다.

---

### Timestamped

모든 Event는 발생 시점을 가진다.

Simulator는 Tick과 Timestamp를 이용하여
Event의 순서를 보장한다.

---

## 4. Event Structure

모든 Event는 공통 구조를 가진다.

```
Event

├── event_id
├── event_type
├── tick
├── timestamp
├── source
├── target
├── payload
└── metadata
```

### event_id

Event의 고유 식별자

### event_type

Event의 종류

### tick

Simulator Tick

### timestamp

Scenario Time

### source

Event를 발생시킨 Entity

### target

영향을 받는 Entity

### payload

Event 세부 정보

### metadata

추가 정보

---

## 5. Event Categories

### Lifecycle Event

Entity의 생성과 제거

예)

- AircraftSpawned
- FlightStarted
- FlightCompleted
- AircraftRemoved

---

### Command Event

Command의 실행 과정

예)

- CommandCreated
- CommandIssued
- CommandAcknowledged
- CommandCompleted

---

### State Change Event

Entity의 상태 변화

예)

- HeadingChanged
- AltitudeChanged
- SpeedChanged
- PositionUpdated

---

### Operational Event

운항 절차

예)

- TaxiStarted
- TakeoffStarted
- HoldingEntered
- ApproachStarted
- LandingCompleted

---

### Safety Event

안전 관련 이벤트

예)

- ConflictDetected
- ConflictResolved
- LossOfSeparation
- EmergencyDeclared

---

### Environment Event

환경 변화

예)

- WeatherUpdated
- WindChanged
- VisibilityReduced
- RunwayClosed

---

## 6. Event Lifecycle

Event는 생성 이후 변경되지 않는다.

```
Created

↓

Recorded

↓

Persisted

↓

Replayed
```

---

## 7. Event Causality

Event는 서로 인과관계를 가진다.

```
ConflictDetected

↓

CommandIssued

↓

AircraftTurnStarted

↓

HeadingChanged

↓

ConflictResolved
```

Replay에서는 Event Chain을 통해
의사결정 과정을 복원할 수 있다.

---

## 8. Event Persistence

모든 Event는 Event Log에 저장된다.

```
Simulation Engine

↓

Event

↓

Event Log

↓

Replay
```

Checkpoint Snapshot과 함께 사용하여
빠른 복구와 Replay를 지원한다.

---

## 9. Event Naming Convention

모든 Event는 과거형(Past Tense)을 사용한다.

좋은 예

- AircraftSpawned
- HeadingChanged
- ConflictResolved

나쁜 예

- SpawnAircraft
- ChangeHeading
- ResolveConflict

Event는 사실(Fact)을 표현하기 때문이다.

---

## 10. Event vs Command

Command와 Event는 서로 다른 개념이다.

```
Observation

↓

Decision

↓

Command

↓

Event

↓

WorldState
```

### Command

Agent의 의도(Intent)

예)

- Turn Left 30°
- Descend FL180

### Event

실제로 발생한 사실(Fact)

예)

- CommandIssued
- HeadingChanged
- AltitudeChanged

Command 하나가 여러 Event를 발생시킬 수 있다.

---

## 11. Future Extensions

향후 다음 기능을 지원하도록 설계한다.

- Event Sourcing
- Distributed Event Bus
- Replay Engine
- Explainable AI
- Offline Reinforcement Learning
- Multi-Agent Simulation