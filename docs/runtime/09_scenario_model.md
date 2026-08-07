# 09. Scenario Model

## 1. Purpose

Scenario는 Simulation이 시작될 때
초기 World를 생성하기 위한 정의(Initialization Specification)이다.

Scenario는 World의 현재 상태(State)가 아니라,
Simulation을 시작하기 위한 초기 조건(Initial Conditions)을 정의한다.

Simulation Engine은 Scenario를 기반으로
GroundTruthState를 생성하고
Simulation을 시작한다.

Scenario는 다음 정보를 정의한다.

- Airport
- Airspace
- Route
- Weather
- Aircraft
- Flight
- Controller
- Traffic Schedule
- Simulation Configuration

Scenario는 World를 생성하기 위한
유일한 입력(Initial Input)이다.

---

## 2. Design Principles

Scenario는 다음 원칙을 따른다.

### Initialization Only

Scenario는 초기 World를 정의한다.

Scenario는 Simulation 도중 변경되지 않는다.

Simulation 시작 이후의 World 변화는
Event를 통해 수행된다.

---

### State Independent

Scenario는 WorldState가 아니다.

Scenario는

- 어떤 Entity를 생성할 것인가
- 언제 생성할 것인가
- 어떻게 초기화할 것인가

를 정의한다.

State는
Simulation Engine이 생성한다.

---

### Deterministic

동일한

- Scenario
- Random Seed

에서는 항상 동일한 Initial World를 생성해야 한다.

---

### Reproducible

Scenario는
Replay와 Offline Reinforcement Learning에서
동일한 실험 환경을 재현할 수 있어야 한다.

---

### Extensible

Scenario는
새로운 Entity와 Environment가 추가되어도
기존 구조를 변경하지 않아야 한다.

---

## 3. Scenario Architecture

Scenario는 다음 구조를 가진다.

```
Scenario

        │

        ▼

Simulation Engine

        │

        ▼

World Initialization

        │

        ▼

GroundTruthState
```

Scenario는
Simulation Engine의 입력이다.

GroundTruthState는
Simulation Engine의 출력이다.

---

## 4. Scenario Components

Scenario는 다음 요소로 구성된다.

```
Scenario

├── Metadata
├── Airports
├── Airspaces
├── Routes
├── Procedures
├── Weather
├── Aircraft
├── Flights
├── Controllers
├── Traffic Schedule
├── Simulation Configuration
└── Random Seed
```

---

### Metadata

Scenario의 기본 정보

예)

- Name
- Description
- Version
- Author

---

### Airports

Scenario에서 사용하는 Airport

예)

- RKSI
- RKPK

---

### Airspaces

Scenario에서 사용하는 Airspace

예)

- Incheon TMA
- Seoul FIR

---

### Routes

Flight가 사용할 Route

예)

- SID
- STAR
- Airway

---

### Procedures

운항 절차

예)

- Departure Procedure
- Arrival Procedure
- Holding Procedure

---

### Weather

초기 Weather

예)

- Wind
- Visibility
- Cloud
- Pressure

---

### Aircraft

Simulation에 생성될 Aircraft

예)

- HL8231
- HL7428

---

### Flights

Simulation에 생성될 Flight

예)

- KAL123
- AAR761

---

### Controllers

Controller Agent

예)

- Ground Controller
- Tower Controller
- Approach Controller
- Area Controller

---

### Traffic Schedule

Aircraft와 Flight의 생성 시점을 정의한다.

예)

08:00

Spawn Flight KAL123

↓

08:05

Spawn Flight AAR761

↓

08:12

Spawn Flight JJA512

---

### Simulation Configuration

Simulation의 실행 설정

예)

- Tick Rate
- Simulation Speed
- Duration
- Difficulty

---

### Random Seed

Simulation의 난수 초기값

동일한 Seed는
동일한 Simulation을 생성해야 한다.

---

## 5. Scenario Initialization

Simulation 시작 시
Scenario는 다음 과정을 거쳐 World를 생성한다.

```
Scenario

↓

Load Metadata

↓

Load Environment

↓

Load Airports

↓

Load Airspaces

↓

Load Routes

↓

Load Aircraft

↓

Load Flights

↓

Assign Controllers

↓

Initialize Weather

↓

Generate GroundTruthState
```

Simulation Engine은
생성된 GroundTruthState를 이용하여
Simulation을 시작한다.

---

## 6. Spawn Model

Scenario는 Entity를 직접 생성하지 않는다.

Scenario는
Spawn Instruction을 정의한다.

```
Scenario

↓

Spawn Instruction

↓

Simulation Engine

↓

AircraftSpawned

↓

FlightStarted
```

Simulation Engine은
Spawn Instruction을 Event로 변환한다.

---

## 7. Traffic Schedule

Traffic Schedule은
Simulation 중 생성될 Traffic의 시간 계획이다.

```
08:00

Spawn Flight KAL123

↓

08:03

Spawn Flight AAR761

↓

08:06

Spawn Flight DHL421

↓

08:11

Spawn Flight JJA512
```

Traffic Schedule은
Scenario의 일부이며,

Simulation Engine은
Schedule에 따라 Spawn Event를 생성한다.

---

## 8. Scenario Lifecycle

Scenario는 다음 생명주기를 가진다.

```
Created

↓

Loaded

↓

Initialized

↓

Running

↓

Completed

↓

Archived
```

Scenario 자체는 변경되지 않는다.

Simulation 결과는
GroundTruthState와 Event Log에 저장된다.

---

## 9. Scenario Ownership

Scenario는
Simulation Engine이 소유한다.

```
Scenario

↓

Simulation Engine

↓

GroundTruthState

↓

Simulation
```

GroundTruthState는
Scenario가 아니라
World가 소유한다.

---

## 10. Scenario vs World

Scenario와 World는 서로 다른 개념이다.

```
Scenario

↓

World Initialization

↓

GroundTruthState

↓

Simulation

↓

GroundTruthState(t)

↓

GroundTruthState(t+1)

↓

GroundTruthState(t+2)
```

Scenario는
초기 조건을 정의한다.

World는
Simulation 중 계속 변화한다.

Scenario는 변경되지 않는다.

---

## 11. Persistence Model

Scenario는
JSON, YAML 또는 Database 형태로 저장될 수 있다.

Scenario는

- Version 관리
- Scenario 공유
- Replay 재현

을 지원해야 한다.

예)

```
scenario.yaml

↓

Scenario Loader

↓

Simulation Engine
```

---

## 12. Future Extensions

Scenario는 향후 다음 기능을 지원하도록 설계한다.

- Scenario Generator
- Random Scenario Generation
- Curriculum Learning
- Reinforcement Learning Episode Generator
- Monte Carlo Scenario Sampling
- Multi-Airport Scenario
- Emergency Scenario
- Human Training Scenario
- AI Benchmark Scenario
- Digital Twin Scenario