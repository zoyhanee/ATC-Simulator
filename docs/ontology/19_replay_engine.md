# 19. Replay Engine

## 1. Purpose

Replay Engine은
Simulation Runtime에서
Simulation을 재생(Reconstruction)하는 Runtime Component이다.

Replay Engine은
Scenario와 Event Log를 이용하여
과거의 Simulation 상태를 복원한다.

Replay Engine은 다음 기능을 수행한다.

- Event Playback
- Timeline Navigation
- State Reconstruction
- Checkpoint Recovery
- Replay Export
- Replay Analysis

Replay Engine은
Simulation의 재현성과 분석을 위한 핵심 컴포넌트이다.

---

## 2. Design Principles

Replay Engine은 다음 원칙을 따른다.

### Event Sourcing

Replay는

State를 저장하지 않는다.

Scenario와 Event Log를 이용하여
GroundTruthState를 재구성한다.

---

### Deterministic

동일한

- Scenario
- Event Log

에서는

항상 동일한 Replay 결과를 생성해야 한다.

---

### Time Indexed

Replay는

Simulation Tick을 기준으로 수행된다.

---

### Read Only

Replay는

GroundTruthState를 변경하지 않는다.

Replay 전용 World를 생성하여
재생한다.

---

### Efficient

긴 Simulation은

Checkpoint를 이용하여
빠르게 복원할 수 있어야 한다.

---

## 3. Architecture

```
Scenario

+

Event Log

↓

Replay Engine

↓

Replay World

↓

GroundTruthState
```

Replay World는

실제 Runtime World와 독립적으로 존재한다.

---

## 4. Replay Components

```
Replay Engine

├── Event Player
├── Timeline Controller
├── State Reconstructor
├── Checkpoint Manager
├── Replay World
├── Replay Cache
└── Replay Exporter
```

---

### Event Player

Event를

Tick 순서대로 실행한다.

---

### Timeline Controller

Replay Timeline을 관리한다.

예)

Play

Pause

Seek

Step

Fast Forward

Rewind

---

### State Reconstructor

GroundTruthState를

Event Log를 이용하여 복원한다.

---

### Checkpoint Manager

Checkpoint를 이용하여

Replay 성능을 향상시킨다.

---

### Replay World

Replay 전용 World이다.

Runtime World와 분리된다.

---

### Replay Cache

Replay 성능 향상을 위한

임시 Cache이다.

---

### Replay Exporter

Replay를

Dataset 또는 Video로 저장한다.

---

## 5. Replay Pipeline

```
Load Scenario

↓

Load Event Log

↓

Restore Checkpoint

↓

Replay Events

↓

GroundTruthState

↓

Visualization
```

---

## 6. Timeline Model

Replay는

Timeline을 가진다.

```
Tick

0

↓

100

↓

200

↓

300

↓

...
```

Timeline은

Seek가 가능해야 한다.

---

## 7. Checkpoint Model

Replay 성능을 위해

Checkpoint를 생성할 수 있다.

```
Scenario

↓

Tick 0

↓

Checkpoint

↓

Tick 500

↓

Checkpoint

↓

Tick 1000
```

Replay는

가장 가까운 Checkpoint부터 시작한다.

---

## 8. Replay Controls

Replay는

다음 기능을 지원한다.

```
Play

Pause

Stop

Step

Seek

Forward

Backward

Restart
```

---

## 9. Replay World

Replay는

Runtime World와 분리된다.

```
Runtime World

↓

Read Event Log

↓

Replay World
```

Replay는

실제 Simulation에 영향을 주지 않는다.

---

## 10. Replay Ownership

```
Replay Engine

↓

Replay World

↓

GroundTruthState
```

Replay Engine은

Replay World만 관리한다.

---

## 11. Replay vs Simulation

Simulation과 Replay는

다른 개념이다.

```
Simulation

↓

Generate Event

↓

Event Log

↓

Replay

↓

Replay Event
```

Simulation은

Event를 생성한다.

Replay는

Event를 소비한다.

---

## 12. Replay Persistence

Replay는

다음 정보를 이용한다.

- Scenario
- Event Log
- Checkpoint

Replay 자체는

별도로 저장되지 않는다.

---

## 13. Replay Applications

Replay는

다음 용도로 사용된다.

- Human Training
- AI Evaluation
- Incident Analysis
- Debugging
- Dataset Generation
- Safety Investigation

---

## 14. Replay vs Dataset

Replay는

Simulation을 재현한다.

Dataset는

Replay 결과를

학습 데이터로 변환한다.

```
Replay

↓

Observation

↓

Action

↓

Reward

↓

Dataset
```

---

## 15. Future Extensions

Replay Engine은

향후 다음 기능을 지원하도록 설계한다.

- Branch Replay
- Reverse Replay
- Distributed Replay
- Multi-Agent Replay
- Live Replay
- Cloud Replay
- Timeline Annotation
- Event Filtering
- Interactive Replay
- AI-assisted Replay Analysis