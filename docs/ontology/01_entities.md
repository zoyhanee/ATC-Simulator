# 01. Entities

## 1. Definition

Entity는 ATC World에서 고유하게 식별 가능한 모든 객체(Object)를 의미한다.

모든 Entity는 고유한 Identity를 가지며,
시간에 따라 State가 변화할 수 있다.

Entity는 물리적인 객체뿐 아니라,
관제 시스템에서 의미를 가지는 논리적 객체와
의사결정을 수행하는 Agent도 포함한다.

Entity는 World를 구성하는 가장 기본적인 단위이다.

---

## 2. Design Principles

모든 Entity는 다음 원칙을 따른다.

### Identity

Entity는 프로젝트 전체에서 유일하게 식별된다.

Identity는 시간에 따라 변경되지 않는다.

예)

- Flight : KAL123
- Aircraft : HL8231
- Airport : RKSI

---

### State Separation

Entity와 State는 서로 다른 개념이다.

Entity는 "무엇인가"를 의미하며,

State는 "현재 어떤 상태인가"를 의미한다.

예)

Aircraft

↓

AircraftState

Heading

Altitude

Speed

Position

은 State이며,

Aircraft 자체는 동일한 Entity이다.

---

### Event Driven

Entity의 State는 직접 변경되지 않는다.

모든 상태 변화는 Event를 통해 발생한다.

```
State

↓

Event

↓

State
```

---

### Relationship Based

Entity는 독립적으로 존재하지 않는다.

모든 Entity는 하나 이상의 Relationship을 가진다.

예)

Controller controls Flight

Flight operates Aircraft

Flight follows Route

---

## 3. Entity Classification

ATC World의 Entity는 다음 네 가지 유형으로 구분한다.

### Physical Entity

실제 공간에 존재하는 객체.

예)

- Aircraft
- Airport
- Runway
- Waypoint
- Navigation Aid

특징

- 위치를 가진다.
- 물리적인 속성을 가진다.
- 이동하거나 고정될 수 있다.

---

### Agent

관찰(Observation)하고
의사결정(Decision)을 수행하는 객체.

예)

- Controller
- Pilot
- AI Controller
- Autopilot

특징

- Goal을 가진다.
- Observation을 가진다.
- Decision을 수행한다.
- Command를 생성하거나 실행한다.

---

### Logical Entity

물리적으로 존재하지 않지만
관제 시스템에서 의미를 가지는 객체.

예)

- Flight
- Flight Plan
- Route
- Procedure
- Sector
- Airspace

특징

- 관제 절차를 표현한다.
- World의 논리적 구조를 정의한다.

---

### Environmental Entity

World의 환경을 구성하는 객체.

예)

- Weather
- Wind
- Terrain
- Cloud

특징

- Agent가 직접 제어하지 않는다.
- 다른 Entity의 State에 영향을 준다.

---

## 4. Entity Hierarchy

```
Entity
│
├── Physical Entity
│   ├── Aircraft
│   ├── Airport
│   ├── Runway
│   ├── Waypoint
│   └── Navigation Aid
│
├── Agent
│   ├── Controller
│   ├── Pilot
│   ├── AI Controller
│   └── Autopilot
│
├── Logical Entity
│   ├── Flight
│   ├── Flight Plan
│   ├── Route
│   ├── Procedure
│   ├── Airspace
│   └── Sector
│
├── Operational Entity
│   ├── Command
│   ├── Clearance
│   ├── Conflict
│   └── Alert
│
└── Environmental Entity
    ├── Weather
    ├── Wind
    ├── Cloud
    └── Terrain
```

---
## 5. Entity Persistence

Persistent
- Aircraft
- Flight
- Controller
- Airport
- Route
- Airspace
- Weather

Transient
- Command
- Clearance
- Conflict
- Alert

## 6. Entity Lifecycle

모든 Entity는 Lifecycle을 가진다.

```
Created

↓

Active

↓

Inactive

↓

Removed
```

Entity의 종류에 따라
세부 Lifecycle은 달라질 수 있다.

예)

Flight

```
Scheduled

↓

Taxi

↓

Takeoff

↓

Enroute

↓

Approach

↓

Landing

↓

Completed
```

---

## 7. Future Entity Specifications

각 Entity는 별도의 Specification 문서에서 상세히 정의한다.

```
entities/

flight.md

aircraft.md

controller.md

command.md

route.md

waypoint.md

airport.md

airspace.md

weather.md
```