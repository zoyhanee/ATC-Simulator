# 12. Execution Model

## 1. Purpose

Execution Model은
Simulation Runtime에서
각 Runtime Component의 실행 순서를 정의한다.

Simulation은
단순히 Tick이 증가하는 것이 아니라,

각 Tick에서
정해진 순서대로 Runtime Component가 실행된다.

Execution Model은

- Runtime Execution Order
- Component Dependency
- Execution Phase
- Synchronization
- Pipeline

을 정의한다.

Execution Model은
Simulation Runtime의 실행 규칙(Execution Rules)이다.

---

## 2. Design Principles

Execution Model은 다음 원칙을 따른다.

### Deterministic

동일한

- Scenario
- Tick
- Event Sequence

에서는

항상 동일한 실행 순서를 가진다.

---

### Sequential Phase

각 Tick은

여러 Execution Phase로 구성된다.

각 Phase는
순차적으로 실행된다.

---

### Dependency Aware

각 Component는

선행 Component의 결과를 이용한다.

예)

Observation은

Physics 이후에 수행된다.

Decision은

Observation 이후에 수행된다.

---

### World Consistency

모든 Runtime Component는

동일한 World를 참조한다.

Tick 중간에는

GroundTruthState를 직접 변경하지 않는다.

---

### Event Driven

GroundTruthState는

Execution 중 직접 변경되지 않는다.

Execution의 결과는

Event를 생성한다.

Event가

GroundTruthState를 변경한다.

---

## 3. Execution Pipeline

Simulation은 다음 Pipeline을 따른다.

```
Tick

↓

Execute Scheduled Events

↓

Physics Update

↓

Environment Update

↓

Observation Generation

↓

Agent Decision

↓

Command Validation

↓

Event Generation

↓

GroundTruth Update

↓

Replay Recording

↓

Rendering

↓

Next Tick
```

각 Tick은

항상 동일한 Pipeline을 수행한다.

---

## 4. Execution Phases

Execution은 다음 Phase로 구성된다.

```
Execution

├── Initialization Phase
├── Runtime Phase
├── Event Phase
├── Recording Phase
└── Rendering Phase
```

---

### Initialization Phase

Runtime 실행 준비

예)

- Clock
- Scheduler
- Runtime Cache

---

### Runtime Phase

Simulation 계산 수행

예)

- Physics
- Weather
- Observation
- Decision

---

### Event Phase

Command를 Event로 변환하고

GroundTruthState를 갱신한다.

---

### Recording Phase

Replay

Dataset

Log

를 기록한다.

---

### Rendering Phase

UI

Radar

Visualization

을 갱신한다.

---

## 5. Runtime Components

Execution Model은

다음 Runtime Component를 실행한다.

```
Execution

├── Scheduler
├── Physics Engine
├── Environment Engine
├── Observation Engine
├── Decision Engine
├── Command Processor
├── Event Processor
├── Replay Recorder
└── Renderer
```

Execution Model은

실행 순서만 정의한다.

각 Component의 내부 구현은

별도 문서에서 정의한다.

---

## 6. Component Dependency

Runtime Component는

다음 의존 관계를 가진다.

```
Physics

↓

Observation

↓

Decision

↓

Command

↓

Event

↓

GroundTruth
```

Observation은

Physics 이전에 수행될 수 없다.

Decision은

Observation 이전에 수행될 수 없다.

---

## 7. Synchronization

모든 Runtime Component는

동일한 Tick에서 실행된다.

```
Tick 100

Physics

↓

Observation

↓

Decision

↓

Event

↓

Tick 101
```

Execution 중에는

다른 Tick으로 이동하지 않는다.

---

## 8. World Update Rule

GroundTruthState는

Execution 마지막 단계에서만 변경된다.

```
Tick

↓

Execution

↓

Event

↓

GroundTruth Update
```

Execution 중에는

GroundTruthState가 변경되지 않는다.

이를 통해

모든 Agent는

동일한 World를 관찰한다.

---

## 9. Parallel Execution

동일한 Phase 내부에서는

병렬 실행이 가능하다.

예)

```
Observation

├── Controller A

├── Controller B

├── AI Controller

└── Pilot
```

단,

Phase 간 순서는 유지되어야 한다.

---

## 10. Execution Ownership

Execution Model은

Simulation Engine이 수행한다.

```
Simulation Engine

↓

Execution Model

↓

Runtime Components

↓

World
```

World는

Execution 결과를 저장한다.

---

## 11. Failure Handling

Runtime Component에서

오류가 발생하면

Execution은

현재 Tick을 종료하지 않는다.

오류는

Runtime Log에 기록된다.

필요 시

Simulation은

Pause 또는 Abort될 수 있다.

---

## 12. Future Extensions

Execution Model은

향후 다음 기능을 지원하도록 설계한다.

- Parallel Execution
- Multi-Core Scheduling
- GPU Execution
- Distributed Execution
- Lazy Evaluation
- Incremental Update
- Human-in-the-loop Execution
- Cloud Runtime
- Real-Time Synchronization
- Massive Multi-Agent Execution