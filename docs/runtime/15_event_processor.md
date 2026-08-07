# 15. Event Processor

## 1. Purpose

Event Processor는
Simulation Runtime에서
Event를 GroundTruthState에 적용하는 Runtime Component이다.

Simulation의 모든 상태 변화는
Event Processor를 통해 수행된다.

Event Processor는 다음 기능을 수행한다.

- Event Validation
- Event Execution
- State Transition
- Relationship Update
- Environment Update
- Event Completion
- Event Logging

Event Processor는
GroundTruthState를 변경할 수 있는
유일한 Runtime Component이다.

---

## 2. Design Principles

Event Processor는 다음 원칙을 따른다.

### Event Driven

GroundTruthState는

직접 수정되지 않는다.

모든 상태 변화는

Event를 통해 수행된다.

---

### Atomic

하나의 Event는

하나의 원자적(Atomic) 상태 변경만 수행한다.

예)

Heading Changed

Altitude Changed

Aircraft Spawned

Runway Closed

---

### Deterministic

동일한

- Event
- World State

에서는

항상 동일한 결과를 생성해야 한다.

---

### Idempotent

동일한 Event가

중복 실행되어도

결과는 동일해야 한다.

Event는

한 번만 적용되어야 한다.

---

### Extensible

새로운 Event Type이 추가되어도

기존 Processor는 변경하지 않아야 한다.

---

## 3. Architecture

```
Scheduler

↓

Ready Event

↓

Event Processor

↓

GroundTruthState

↓

Event Log
```

Scheduler는

실행 가능한 Event를 전달한다.

Event Processor는

이를 World에 적용한다.

---

## 4. Processing Pipeline

```
Receive Event

↓

Validate Event

↓

Resolve Handler

↓

Execute Transition

↓

Update World

↓

Generate Follow-up Events

↓

Log Event

↓

Completed
```

모든 Event는

동일한 Pipeline을 따른다.

---

## 5. Event Handlers

Event Processor는

Event Type에 따라

적절한 Handler를 선택한다.

```
Event Processor

├── Aircraft Event Handler
├── Flight Event Handler
├── Controller Event Handler
├── Airspace Event Handler
├── Weather Event Handler
├── Airport Event Handler
└── System Event Handler
```

각 Handler는

자신의 Domain Event만 처리한다.

---

## 6. State Transition

Event는

GroundTruthState를 변경한다.

```
GroundTruthState(t)

↓

HeadingChanged

↓

GroundTruthState(t+1)
```

GroundTruthState는

항상 Event를 통해서만 변경된다.

---

## 7. Relationship Update

일부 Event는

Relationship도 변경한다.

예)

```
Controller Assigned

↓

Relationship Updated

↓

Controller

controls

Flight
```

Relationship 변경도

Event Processor가 수행한다.

---

## 8. Environment Update

Environment 관련 Event도

Event Processor가 처리한다.

예)

```
Weather Changed

↓

Visibility Updated

↓

GroundTruthState
```

또는

```
Runway Closed

↓

Airport State Updated
```

---

## 9. Event Chaining

하나의 Event는

추가 Event를 생성할 수 있다.

예)

```
Landing Completed

↓

Runway Vacated

↓

Gate Assigned

↓

Taxi Started
```

생성된 Event는

Scheduler에 등록된다.

---

## 10. Failure Handling

Event 처리 중 오류가 발생하면

다음 정책을 적용한다.

```
Event

↓

Validation Failed

↓

Reject
```

또는

```
Execution Failed

↓

Retry

↓

Abort
```

실패한 Event는

Runtime Log에 기록된다.

---

## 11. Event Logging

모든 Event는

Execution 이후

Event Log에 저장된다.

```
Event

↓

Processed

↓

Event Log

↓

Replay
```

Replay는

Event Log를 이용하여

GroundTruthState를 복원한다.

---

## 12. Ownership

```
Simulation Engine

↓

Execution Model

↓

Scheduler

↓

Event Processor

↓

GroundTruthState
```

Event Processor는

GroundTruthState의

상태 전이를 담당한다.

---

## 13. Event vs Aircraft Dynamics

Event Processor는

Aircraft 운동을 계산하지 않는다.

```
Heading Change Event

↓

Aircraft Dynamics

↓

New Heading

↓

GroundTruth Update
```

Aircraft Dynamics는

새로운 상태를 계산한다.

Event Processor는

계산 결과를

GroundTruthState에 적용한다.

---

## 14. Event vs Scheduler

Scheduler와

Event Processor는

서로 다른 책임을 가진다.

```
Scheduler

↓

언제 실행할 것인가?

↓

Event Processor

↓

어떻게 상태를 변경할 것인가?
```

Scheduler는

시간을 관리한다.

Event Processor는

상태 전이를 수행한다.

---

## 15. Event Processor Lifecycle

```
Idle

↓

Receive Event

↓

Validate

↓

Execute

↓

Update World

↓

Log

↓

Completed
```

모든 Event는

동일한 생명주기를 가진다.

---

## 16. Future Extensions

Event Processor는

향후 다음 기능을 지원하도록 설계한다.

- Distributed Event Processing
- Parallel Event Processing
- Event Rollback
- Transaction Support
- Event Versioning
- Incremental State Update
- Event Filtering
- Event Compression
- Digital Twin Synchronization
- High-throughput Event Processing