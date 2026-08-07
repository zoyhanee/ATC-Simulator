# 17. Environment Model

## 1. Purpose

Environment Model은
Simulation Runtime에서
Aircraft를 제외한 외부 환경(Environment)의 상태와 변화를 관리하는 Runtime Component이다.

Environment는
Aircraft가 직접 제어할 수 없는
외부 세계를 표현한다.

Environment Model은 다음 요소를 관리한다.

- Atmosphere
- Airport
- Airspace
- Navigation Infrastructure
- Operational Status

Environment는
GroundTruthState의 일부이며,

시간과 Event에 따라 변화한다.

---

## 2. Design Principles

Environment Model은 다음 원칙을 따른다.

### External World

Environment는

Aircraft 외부의

모든 Runtime 정보를 포함한다.

---

### Shared Context

모든 Aircraft는

동일한 Environment를 공유한다.

---

### Event Driven

Environment는

Environment Event를 통해서만 변경된다.

직접 수정되지 않는다.

---

### Deterministic

동일한

Scenario

Event Sequence

에서는

항상 동일한 Environment를 생성한다.

---

### Modular

각 Environment Component는

독립적으로 확장될 수 있다.

---

## 3. Architecture

```
Environment

├── Atmosphere
├── Airport
├── Airspace
├── Navigation
└── Operational Status
```

Environment는

World 내부에서

공유된다.

---

## 4. Environment Components

```
Environment

├── Weather
├── Wind
├── Temperature
├── Pressure
├── Visibility
├── Airport
├── Airspace
├── Navigation Aid
├── Terrain
└── Operational Status
```

---

### Weather

기상 정보를 관리한다.

예)

- Clear
- Rain
- Snow
- Thunderstorm

---

### Wind

Wind는

Direction

Speed

Gust

를 가진다.

---

### Visibility

Visibility는

Observation 품질에 영향을 준다.

---

### Airport

Airport의 운영 상태를 관리한다.

예)

- Runway
- Taxiway
- Apron
- Gate

---

### Airspace

Airspace의 상태를 관리한다.

예)

- Sector
- Restricted Area
- Temporary Airspace

---

### Navigation

항법 시설을 관리한다.

예)

- Waypoint
- VOR
- DME
- ILS
- RNAV

---

### Operational Status

운영 상태를 관리한다.

예)

- Runway Closed
- NOTAM
- Flow Restriction
- Emergency Area

---

## 5. Environment State

Environment는

GroundTruthState의 일부이다.

```
World

↓

GroundTruthState

↓

Environment
```

Environment는

Aircraft와 독립적으로 존재한다.

---

## 6. Environment Update

Environment는

Environment Event를 통해

변경된다.

```
WeatherChanged

↓

Environment

↓

GroundTruthState
```

또는

```
RunwayClosed

↓

Airport State Updated
```

---

## 7. Environmental Effects

Environment는

Aircraft Motion과

Observation에 영향을 준다.

```
Environment

↓

Aircraft Dynamics

↓

Aircraft Motion
```

또는

```
Environment

↓

Observation Engine

↓

Observation
```

예)

- Strong Wind → Ground Track 변화
- Low Visibility → Radar/Visual Observation 제한
- Closed Runway → Taxi 및 Landing 불가

---

## 8. Environment Lifecycle

```
Initialized

↓

Active

↓

Updated

↓

Archived
```

Environment는

Simulation 종료 시

제거된다.

---

## 9. Ownership

```
World

↓

GroundTruthState

↓

Environment
```

Environment는

World가 소유한다.

Environment 변경은

Event Processor가 수행한다.

---

## 10. Environment vs Aircraft

Aircraft는

Environment의 영향을 받는다.

Environment는

Aircraft를 직접 제어하지 않는다.

```
Environment

↓

Aircraft Dynamics

↓

Aircraft State
```

---

## 11. Environment vs Observation

Observation은

Environment를 그대로 보지 않는다.

```
Environment

↓

Observation Engine

↓

Observation
```

Observation은

Environment를

Agent 관점으로 변환한 결과이다.

---

## 12. Future Extensions

Environment Model은 향후 다음 기능을 지원하도록 설계한다.

- Dynamic Weather
- Wake Turbulence
- Icing
- Bird Strike
- Terrain Avoidance
- Moving Restricted Area
- Temporary Flight Restriction
- UAM Corridor
- Space Weather
- Digital Twin Environment