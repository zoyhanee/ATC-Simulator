# 06. Decision Model

## 1. Purpose

Decision은 Agent가 Observation을 기반으로
World를 변화시키기 위한 판단(Judgement)을 수행하는 과정이다.

Decision은 Agent 내부에서 수행되는 인지 과정이며,
하나 이상의 Command를 생성할 수 있다.

Decision Model은 Human Controller,
AI Controller, Autopilot 등
모든 Agent가 공유하는 의사결정 모델이다.

---

## 2. Definition

Decision은

Observation을 분석하고

목표(Objective)를 고려하여

최적의 Command를 선택하는 과정이다.

```
Observation

↓

Decision

↓

Command
```

Decision은 WorldState를 직접 변경하지 않는다.

Decision의 결과는 Command이며,

Command가 실행되어 Event가 발생한 후

WorldState가 변경된다.

---

## 3. Decision Principles

### Observation Driven

Decision은 Observation만을 입력으로 사용한다.

GroundTruthState를 직접 참조하지 않는다.

```
GroundTruth

↓

Observation

↓

Decision
```

---

### Goal Oriented

모든 Decision은 목표를 가진다.

예)

- Maintain Separation
- Safe Flight
- Minimize Delay
- Maximize Throughput
- Emergency Handling

---

### Constraint Aware

Decision은 World의 Constraint를 반드시 만족해야 한다.

예)

- Separation Minimum
- Airspace Restriction
- Runway Availability
- Aircraft Performance

---

### Explainable

모든 Decision은
왜 그런 판단을 했는지 설명 가능해야 한다.

Decision은

- Observation
- Objective
- Selected Command

를 통해 재현 가능해야 한다.

---

## 4. Decision Pipeline

Decision은 다음 과정을 거쳐 수행된다.

```
Observation

↓

Situation Assessment

↓

Goal Selection

↓

Option Generation

↓

Option Evaluation

↓

Command Selection

↓

Command
```

---

### Situation Assessment

현재 상황을 이해한다.

예)

- Conflict Detection
- Weather Analysis
- Traffic Density
- Sector Workload

---

### Goal Selection

현재 우선 목표를 결정한다.

예)

- Conflict Resolution
- Arrival Sequencing
- Delay Reduction

---

### Option Generation

가능한 Command 후보를 생성한다.

예)

- Turn Left 20°
- Descend FL180
- Maintain Heading
- Hold Position

---

### Option Evaluation

각 후보를 평가한다.

평가 기준

- Safety
- Efficiency
- Fuel
- Delay
- Workload

---

### Command Selection

최적의 Command를 선택한다.

---

## 5. Decision Structure

모든 Decision은 다음 정보를 가진다.

```
Decision

├── decision_id
├── decision_maker
├── observation
├── objective
├── candidate_commands
├── selected_command
├── rationale
├── confidence
├── created_at
└── metadata
```

---

### decision_maker

Decision을 수행한 Agent

예)

- Controller
- AI Controller
- Pilot
- Autopilot

---

### objective

Decision의 목표

---

### rationale

선택 이유

예)

Conflict predicted within 60 seconds.

---

### confidence

Decision에 대한 신뢰도

---

## 6. Decision Lifecycle

Decision은 다음 생명주기를 가진다.

```
Created

↓

Evaluated

↓

Command Selected

↓

Completed
```

Decision은 내부 인지 과정이며,
Command가 생성되면 완료된다.

---

## 7. Decision Ownership

Decision은 Agent가 소유한다.

```
Controller

↓

Decision

↓

Command
```

동일한 Observation이라도

Agent마다 서로 다른 Decision을 내릴 수 있다.

---

## 8. Human vs AI Decision

Decision Model은
Human와 AI를 동일한 구조로 표현한다.

```
Observation

↓

Decision

↓

Command
```

차이점은 Decision을 수행하는 방법이다.

Human

- Experience
- Procedures
- Judgment

AI

- Policy
- Optimization
- Learned Model

---

## 9. Decision Evaluation

Decision은 사후 평가가 가능해야 한다.

평가 예시

- Separation 유지 여부
- Delay 감소 여부
- Fuel 효율
- Command 수
- Conflict 해결 시간

Replay에서는 Decision과 결과를 비교하여
품질을 분석할 수 있다.

---

## 10. Decision vs Command

Decision과 Command는 서로 다른 개념이다.

Decision은 내부 사고 과정이다.

Command는 외부로 전달되는 실행 지시이다.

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

Decision 하나가

여러 개의 Command를 생성할 수 있다.

---

## 11. Future Extensions

향후 다음 기능을 지원하도록 설계한다.

- Multi-Agent Decision
- Collaborative Decision Making
- Human-AI Teaming
- Reinforcement Learning
- Explainable AI
- Decision Logging
- Decision Replay