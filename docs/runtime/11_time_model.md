# 11. Time Model

## 1. Purpose

Time Model은
Simulation Runtime에서
시간(Time)의 표현과 진행 방식을 정의한다.

Simulation의 모든 변화는
시간에 따라 발생한다.

Event는 특정 시점에 발생하며,

GroundTruthState는
시간의 흐름에 따라 변화한다.

Time Model은 다음 요소를 정의한다.

- Simulation Time
- Tick
- Clock
- Time Progression
- Tick Rate
- Time Ownership

Time은
Simulation Runtime의 기준 축(Time Axis)이다.

---

## 2. Design Principles

Time Model은 다음 원칙을 따른다.

### Monotonic

Simulation Time은
항상 앞으로만 진행한다.

과거로 되돌아가지 않는다.

---

### Tick Based

Simulation은
Tick 단위로 실행된다.

Tick은
Simulation의 최소 실행 단위이다.

---

### Deterministic

동일한

- Scenario
- Tick Sequence

에서는

항상 동일한 Simulation Time을 생성해야 한다.

---

### Independent

Simulation Time은

Wall Clock Time과 독립적이다.

Simulation은

실시간보다 빠르게 또는 느리게 실행될 수 있다.

---

### Replayable

Replay는

Tick과 Simulation Time을 이용하여

동일한 Simulation을 재생한다.

---

## 3. Time Architecture

Simulation은 다음 구조를 가진다.

```
Wall Clock

        │

        ▼

Simulation Clock

        │

        ▼

Tick

        │

        ▼

Simulation Time

        │

        ▼

Event
```

Wall Clock은

컴퓨터의 실제 시간이다.

Simulation Clock은

Simulator 내부 시간이다.

---

## 4. Time Components

Time Model은 다음 요소로 구성된다.

```
Time

├── Tick
├── Simulation Time
├── Tick Rate
├── Clock
├── Delta Time
└── Time Scale
```

---

### Tick

Simulation의 최소 실행 단위

예)

Tick 100

↓

Tick 101

↓

Tick 102

---

### Simulation Time

Scenario 기준의

Simulation 시간

예)

08:00:00

↓

08:00:01

↓

08:00:02

---

### Tick Rate

초당 수행되는 Tick 수

예)

1 Tick = 1 Second

또는

10 Tick = 1 Second

Tick Rate는

Simulation Configuration에서 정의된다.

---

### Clock

Simulation Clock은

현재 Tick과

Simulation Time을 관리한다.

예)

Current Tick

Current Time

Elapsed Time

---

### Delta Time

현재 Tick과

다음 Tick 사이의 시간

예)

Δt = 1 second

---

### Time Scale

Simulation 실행 속도

예)

0.5x

1x

2x

8x

16x

---

## 5. Time Progression

Simulation Time은

다음 순서로 진행된다.

```
Tick N

↓

Execute Events

↓

Update World

↓

Advance Clock

↓

Tick N+1
```

Clock은

Tick 종료 시

다음 Tick으로 이동한다.

---

## 6. Clock Ownership

Clock은

World가 소유한다.

```
Simulation Engine

↓

World

↓

Clock

↓

Tick
```

Simulation Engine은

Clock을 변경하지 않는다.

Clock은

Tick 진행을 관리한다.

---

## 7. Tick Lifecycle

Tick은

다음 생명주기를 가진다.

```
Created

↓

Executing

↓

Completed

↓

Archived
```

Tick은

Replay의 기본 단위이다.

---

## 8. Time Synchronization

모든 Runtime Component는

동일한 Clock을 사용한다.

```
                    Clock

       ┌────────────┼────────────┐

       ▼            ▼            ▼

 Physics      Observation    Scheduler

       ▼            ▼            ▼

        동일한 Tick
```

Runtime Component는

서로 다른 시간을 사용할 수 없다.

---

## 9. Simulation Time vs Wall Clock

Simulation Time과

Wall Clock은

서로 다른 개념이다.

```
Wall Clock

12:01:15

↓

Simulation Speed = 8x

↓

Simulation Time

08:00:00

↓

08:00:08

↓

08:00:16
```

Simulation은

실시간보다

빠르게 또는 느리게 실행될 수 있다.

---

## 10. Time Persistence

Time은

Event Log와 함께 저장된다.

각 Event는

- Tick
- Simulation Time
- Timestamp

를 가진다.

Replay는

이를 이용하여

Simulation을 재현한다.

---

## 11. Time vs Event

Time은

World를 변경하지 않는다.

Event가

World를 변경한다.

```
Tick

↓

Clock

↓

Event

↓

GroundTruthState
```

Time은

Event의 순서를 정의한다.

---

## 12. Future Extensions

Time Model은

향후 다음 기능을 지원하도록 설계한다.

- Variable Tick Rate
- Adaptive Tick
- Parallel Clock
- Distributed Time Synchronization
- Continuous Time Simulation
- Hybrid Event Simulation
- Time Warp Replay
- Multi-Scenario Clock
- Real-Time Synchronization
- Digital Twin Time