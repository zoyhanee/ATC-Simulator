# 13. Scheduler

## 1. Purpose

Scheduler는
Simulation Runtime에서
미래에 실행될 Event를 관리하는 Runtime Component이다.

Simulation의 대부분의 Event는
즉시 실행되지 않는다.

Command는 Delay를 가지며,

Event는 특정 Tick 또는 특정 조건이 만족될 때
실행된다.

Scheduler는 다음 기능을 수행한다.

- Future Event Scheduling
- Delayed Command Execution
- Time-based Trigger
- Condition-based Trigger
- Event Dispatching
- Priority Management

Scheduler는
Simulation Runtime의 시간 기반 실행 관리자(Time-based Execution Manager)이다.

---

## 2. Design Principles

Scheduler는 다음 원칙을 따른다.

### Time Driven

모든 Scheduled Event는

Simulation Clock을 기준으로 실행된다.

Wall Clock은 사용하지 않는다.

---

### Event Driven

Scheduler는

GroundTruthState를 변경하지 않는다.

Scheduler는

실행 가능한 Event를

Execution Model에 전달한다.

---

### Deterministic

동일한

- Scenario
- Tick
- Event Queue

에서는

항상 동일한 Event 실행 순서를 가져야 한다.

---

### Decoupled

Scheduler는

Event를 생성하지 않는다.

Scheduler는

이미 생성된 Event의 실행 시점만 관리한다.

---

### Extensible

새로운 Trigger나

Scheduling Policy를

추가할 수 있어야 한다.

---

## 3. Scheduler Architecture

```
                  Clock
                    │
                    ▼
               Scheduler
                    │
     ┌──────────────┼──────────────┐
     ▼              ▼              ▼
 Time Queue   Condition Queue   Timer Queue
     │              │              │
     └──────────────┼──────────────┘
                    ▼
             Event Dispatcher
                    │
                    ▼
             Execution Model
```

Scheduler는

Clock을 기준으로

실행 가능한 Event를 선택한다.

---

## 4. Scheduler Components

```
Scheduler

├── Clock
├── Event Queue
├── Timer Queue
├── Condition Queue
├── Priority Manager
├── Delay Manager
├── Trigger Manager
└── Event Dispatcher
```

---

### Event Queue

미래에 실행될 Event를 저장한다.

예)

```
Tick 120

↓

Spawn Aircraft

Tick 150

↓

Issue Landing Clearance
```

---

### Timer Queue

일정 시간이 지난 후

실행되는 작업을 관리한다.

예)

```
Readback Timeout

↓

5 Seconds

↓

Generate Warning
```

---

### Condition Queue

조건이 만족될 때

실행되는 Event를 관리한다.

예)

```
Altitude > FL100

↓

Enable Speed Restriction
```

또는

```
Distance < 10 NM

↓

Approach Started
```

---

### Priority Manager

동일한 Tick에서

여러 Event가 존재하는 경우

실행 우선순위를 결정한다.

예)

```
Emergency

↓

Safety

↓

ATC Command

↓

Routine Event
```

---

### Delay Manager

Command의

실행 지연을 관리한다.

예)

```
Controller Command

↓

Pilot Readback

↓

Pilot Response

↓

Aircraft Motion
```

---

### Trigger Manager

Time Trigger

Condition Trigger

External Trigger

를 관리한다.

---

### Event Dispatcher

실행 가능한 Event를

Execution Model에 전달한다.

---

## 5. Scheduling Lifecycle

```
Event Created

↓

Scheduled

↓

Waiting

↓

Ready

↓

Dispatched

↓

Completed
```

Scheduler는

Completed Event를

Queue에서 제거한다.

---

## 6. Scheduling Policies

Scheduler는

다음 Policy를 지원한다.

### Immediate

현재 Tick에서 즉시 실행

---

### Delayed

지정된 Tick에서 실행

---

### Periodic

주기적으로 실행

예)

```
Radar Update

↓

Every Tick
```

---

### Conditional

조건이 만족되면 실행

예)

```
Altitude > FL180
```

---

### External

외부 시스템으로부터

Trigger를 받아 실행

예)

ADS-B

Weather Update

Emergency Signal

---

## 7. Event Queue

Scheduler는

Priority Queue를 사용한다.

```
Tick 100

├── Event A
├── Event B
└── Event C

Tick 101

├── Event D
└── Event E
```

Queue는

Tick 순으로 정렬된다.

동일 Tick에서는

Priority가 적용된다.

---

## 8. Delay Model

ATC Event는

일반적으로 Delay를 가진다.

예)

```
Controller

↓

Issue Command

↓

2 sec

↓

Pilot Receives

↓

3 sec

↓

Pilot Readback

↓

5 sec

↓

Aircraft Starts Turning

↓

20 sec

↓

Heading Reached
```

Scheduler는

각 Delay를 Event로 관리한다.

---

## 9. Trigger Model

Scheduler는

세 가지 Trigger를 지원한다.

### Time Trigger

```
Tick == 120
```

---

### Condition Trigger

```
Altitude > FL100
```

---

### External Trigger

```
Weather Changed

↓

Update Runway Configuration
```

---

## 10. Scheduler Ownership

```
Simulation Engine

↓

World

↓

Clock

↓

Scheduler

↓

Execution Model
```

Scheduler는

World를 직접 수정하지 않는다.

Scheduler는

실행할 Event를

Execution Model에 전달한다.

---

## 11. Failure Handling

실행 실패한 Event는

재시도하거나

취소될 수 있다.

```
Scheduled

↓

Execute

↓

Failed

↓

Retry

or

Cancelled
```

실패 정책은

Event 유형에 따라 결정된다.

---

## 12. Persistence Model

Scheduler Queue는

Checkpoint에 저장될 수 있다.

```
Scheduler

↓

Event Queue

↓

Checkpoint

↓

Replay Recovery
```

Simulation을 재개할 경우

Queue 상태를 복원한다.

---

## 13. Scheduler vs Execution Model

Execution Model과

Scheduler는 서로 다른 역할을 가진다.

```
Scheduler

↓

언제 실행할 것인가?

↓

Execution Model

↓

어떤 순서로 실행할 것인가?

↓

Runtime Component
```

Scheduler는

시간을 관리한다.

Execution Model은

실행 순서를 관리한다.

---

## 14. Scheduler vs Event

Scheduler는

Event를 생성하지 않는다.

```
Decision

↓

Command

↓

Event 생성

↓

Scheduler

↓

Event 실행

↓

GroundTruth Update
```

Event 생성은

Command Processor의 책임이다.

Scheduler는

실행 시점만 관리한다.

---

## 15. Future Extensions

Scheduler는

향후 다음 기능을 지원하도록 설계한다.

- Hierarchical Scheduler
- Distributed Scheduler
- Real-Time Scheduler
- Multi-Core Scheduling
- Adaptive Scheduling
- AI-based Scheduling
- Cloud Event Scheduler
- Digital Twin Synchronization
- Massive Multi-Agent Scheduling
- Event Dependency Scheduling