# 18. Observation Engine

## 1. Purpose

Observation Engine은
GroundTruthState를
Agent별 Observation으로 변환하는 Runtime Component이다.

GroundTruthState는
Simulation의 실제 상태(True State)이다.

Observation은
각 Agent가
실제로 인식할 수 있는 정보이다.

Observation Engine은

- Visibility Filtering
- Sensor Modeling
- Communication Modeling
- Delay Modeling
- Noise Modeling
- Observation Generation

을 수행한다.

Observation Engine은

GroundTruthState와

Observation 사이를 연결하는

Observation Function이다.

---

## 2. Design Principles

Observation Engine은 다음 원칙을 따른다.

### Partial Observability

Agent는

GroundTruth 전체를 볼 수 없다.

각 Agent는

자신에게 허용된 Observation만 가진다.

---

### Agent Specific

Observation은

Agent마다 다르다.

예)

Tower Controller

↓

Runway 중심 Observation

Approach Controller

↓

TMA Observation

Pilot

↓

Cockpit Observation

---

### Deterministic

동일한

GroundTruth

Sensor Configuration

에서는

항상 동일한 Observation을 생성한다.

(Noise가 없는 경우)

---

### Sensor Independent

Observation Engine은

Radar

ADS-B

Visual

Voice

등

여러 Sensor를 지원한다.

---

### Modular

새로운 Sensor를

쉽게 추가할 수 있어야 한다.

---

## 3. Architecture

```
GroundTruthState

↓

Observation Engine

↓

Observation

↓

Agent
```

GroundTruthState는

변경되지 않는다.

Observation만 생성된다.

---

## 4. Observation Pipeline

```
GroundTruth

↓

Visibility Filter

↓

Sensor Model

↓

Delay Model

↓

Noise Model

↓

Observation Builder

↓

Observation
```

Observation은

GroundTruth의 복사본이 아니다.

---

## 5. Observation Components

```
Observation Engine

├── Visibility Filter
├── Sensor Model
├── Delay Model
├── Noise Model
├── Communication Model
└── Observation Builder
```

---

### Visibility Filter

Agent가

볼 수 있는 Entity만 선택한다.

예)

Controller Sector

↓

Aircraft Filtering

---

### Sensor Model

Sensor 특성을 적용한다.

예)

Primary Radar

Secondary Radar

ADS-B

Visual

---

### Delay Model

Observation Delay를 적용한다.

예)

Radar Refresh

↓

5 Seconds

↓

Observation Update

---

### Noise Model

Sensor 오차를 적용한다.

예)

Heading Error

Altitude Error

Position Error

---

### Communication Model

무전 정보를 관리한다.

예)

Pilot Report

Controller Instruction

Readback

---

### Observation Builder

최종 Observation 객체를 생성한다.

---

## 6. Observation Generation

```
GroundTruthState

↓

Observation Engine

↓

Observation(Controller)

Observation(Pilot)

Observation(AI)
```

각 Agent는

서로 다른 Observation을 가진다.

---

## 7. Visibility Model

Observation은

Visibility 조건을 따른다.

예)

```
Aircraft

↓

Outside Sector

↓

Invisible
```

또는

```
Aircraft

↓

Inside Sector

↓

Visible
```

---

## 8. Sensor Model

Observation은

Sensor 특성을 가진다.

예)

```
GroundTruth

↓

Radar

↓

Position

Heading

Altitude
```

Visual Observation은

Radar와 다를 수 있다.

---

## 9. Delay Model

Observation은

Delay를 가진다.

예)

```
GroundTruth

↓

Radar Refresh

↓

Observation
```

Delay는

Simulation Time을 따른다.

---

## 10. Noise Model

Observation은

오차를 포함할 수 있다.

예)

```
Actual Heading

090°

↓

Observation

091°
```

Noise는

Scenario에서

설정 가능하다.

---

## 11. Communication Observation

Observation에는

Communication도 포함된다.

예)

```
Controller

↓

Voice Command

↓

Pilot Observation
```

또는

```
Pilot Report

↓

Controller Observation
```

---

## 12. Ownership

```
GroundTruthState

↓

Observation Engine

↓

Observation

↓

Decision Engine
```

Observation Engine은

GroundTruth를

변경하지 않는다.

---

## 13. Observation vs GroundTruth

GroundTruth와

Observation은

서로 다른 개념이다.

```
GroundTruth

↓

Observation Function

↓

Observation
```

Observation은

GroundTruth의

부분 집합이며,

오차와 Delay를 포함할 수 있다.

---

## 14. Observation vs Decision

Decision은

Observation만 사용한다.

```
Observation

↓

Decision

↓

Command
```

Decision은

GroundTruth를

직접 참조하지 않는다.

---

## 15. Observation Function

Observation Engine은

POMDP의

Observation Function을 구현한다.

```
GroundTruthState

↓

Observation Function

↓

Observation
```

Observation Function은

Agent가

World를 인식하는 방식을 정의한다.

---

## 16. Future Extensions

Observation Engine은

향후 다음 기능을 지원하도록 설계한다.

- Sensor Fusion
- Radar Failure
- ADS-B Outage
- Human Perception Model
- AI Sensor Model
- Probabilistic Observation
- Vision-based Observation
- Multi-Sensor Observation
- Digital Twin Observation
- Learned Observation Model