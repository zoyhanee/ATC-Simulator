# 07. Command Model

## 1. Purpose

Command는 Agent가 World를 변화시키기 위해 생성하는 실행 지시(Execution Instruction)이다.

Command는 Decision의 결과이며,
Event를 발생시키는 직접적인 원인이 된다.

Command Model은 Human Controller,
AI Controller, Pilot, Autopilot 등
모든 Agent가 공유하는 실행 인터페이스를 정의한다.

---

## 2. Definition

Command는 Agent의 의도(Intent)를 표현하는 객체이다.

Command는 WorldState를 직접 변경하지 않는다.

Command가 실행되면 하나 이상의 Event가 발생하고,
Event를 통해 WorldState가 변경된다.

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

---

## 3. Design Principles

### Intent Based

Command는 "무엇을 하려는가"를 표현한다.

예)

- Turn Left
- Climb
- Descend
- Hold Position

Command는 결과가 아니라 의도이다.

---

### Executable

모든 Command는 실행 가능해야 한다.

실행 불가능한 Command는 Validation 단계에서 거부된다.

예)

- Closed Runway로 착륙 지시
- 성능 한계를 초과하는 상승률 지시

---

### Stateless

Command는 WorldState를 저장하지 않는다.

현재 상태는 GroundTruthState에서 참조한다.

---

### Traceable

모든 Command는 생성부터 완료까지 추적 가능해야 한다.

Replay에서는 모든 Command를 재생할 수 있어야 한다.

---

## 4. Command Structure

모든 Command는 다음 정보를 가진다.

```
Command

├── command_id
├── command_type
├── issuer
├── receiver
├── target
├── objective
├── parameters
├── priority
├── status
├── created_at
└── metadata
```

### command_id

Command의 고유 식별자

---

### command_type

명령의 종류

예)

- Heading Command
- Altitude Command
- Speed Command
- Route Command

---

### issuer

명령을 생성한 Agent

예)

- Controller
- AI Controller
- Autopilot

---

### receiver

명령을 수신하는 Agent

예)

- Pilot
- AI Pilot
- Autopilot

---

### target

명령이 적용되는 Entity

예)

- Flight
- Aircraft

---

### objective

명령의 목적

예)

- Maintain Separation
- Avoid Weather
- Reduce Delay
- Sequencing

---

### parameters

명령 수행에 필요한 값

예)

Heading = 240°

Altitude = FL180

Speed = 250kt

---

### priority

명령 우선순위

예)

- Emergency
- High
- Normal
- Low

---

### status

현재 Command 상태

---

## 5. Command Categories

### Heading Command

예)

- Turn Left
- Turn Right
- Fly Heading

---

### Altitude Command

예)

- Climb
- Descend
- Maintain Altitude

---

### Speed Command

예)

- Increase Speed
- Reduce Speed
- Maintain Speed

---

### Route Command

예)

- Direct To Waypoint
- Resume Route
- Hold

---

### Runway Command

예)

- Cleared Takeoff
- Cleared Landing
- Go Around

---

### Communication Command

예)

- Contact Next Sector
- Monitor Frequency
- Report Position

---

## 6. Command Lifecycle

모든 Command는 다음 생명주기를 가진다.

```
Draft

↓

Validated

↓

Issued

↓

Acknowledged

↓

Executing

↓

Completed
```

또는

```
Draft

↓

Rejected
```

또는

```
Issued

↓

Cancelled
```

---

## 7. Command Validation

Command는 실행 전에 검증된다.

검증 항목

- Aircraft Performance
- Airspace Restriction
- Runway Availability
- Weather
- Separation Rule

Validation에 실패하면 Command는 거부된다.

---

## 8. Command Execution

Command가 실행되면
하나 이상의 Event가 발생한다.

예)

```
Turn Left 20°

↓

CommandIssued

↓

AircraftTurnStarted

↓

HeadingChanged

↓

AircraftTurnCompleted

↓

CommandCompleted
```

Command는 직접 State를 변경하지 않는다.

---

## 9. Command Ownership

Command는 Agent가 생성하고,
World가 실행한다.

```
Controller

↓

Command

↓

Simulation Engine

↓

Event

↓

WorldState
```

---

## 10. Command vs Event

Command와 Event는 서로 다른 개념이다.

### Command

Agent의 의도(Intent)

예)

- Turn Left 20°
- Descend FL180

### Event

실제로 발생한 사실(Fact)

예)

- HeadingChanged
- AltitudeChanged
- ConflictResolved

```
Decision

↓

Command

↓

Event

↓

State
```

---

## 11. Command vs Decision

Decision은 내부 사고 과정이다.

Command는 외부로 전달되는 실행 지시이다.

```
Observation

↓

Decision

↓

Command
```

동일한 Decision에서도
여러 개의 Command를 생성할 수 있다.

---

## 12. Future Extensions

향후 다음 기능을 지원하도록 설계한다.

- Command Queue
- Command Scheduling
- Human-AI Shared Control
- Command Negotiation
- Voice Command Interface
- Autonomous Flight Control
- Explainable Decision Support