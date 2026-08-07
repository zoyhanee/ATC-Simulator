# 16. Aircraft Dynamics

## 1. Purpose

Aircraft Dynamics는
Simulation Runtime에서
Aircraft의 운동(State Transition)을 계산하는 Runtime Component이다.

Aircraft Dynamics는

Command와

현재 AircraftState를 입력으로 받아

다음 AircraftState를 계산한다.

Aircraft Dynamics는

- Position Update
- Velocity Update
- Heading Update
- Altitude Update
- Flight Phase Transition

을 수행한다.

Aircraft Dynamics는

비행 제어 시스템(FCS)을 모델링하지 않는다.

ATC 관점에서 필요한 수준의
Operational Aircraft Motion만을 모델링한다.

---

## 2. Design Principles

Aircraft Dynamics는

다음 원칙을 따른다.

### Operational Level

Aircraft Dynamics는

항공기의

공력(Aerodynamics)을

직접 계산하지 않는다.

관제에서 필요한

Aircraft Motion만 계산한다.

---

### Deterministic

동일한

Aircraft State

Command

Delta Time

에서는

항상 동일한 결과를 생성한다.

---

### Time Continuous

Aircraft Motion은

Tick마다

연속적으로 계산된다.

---

### Event Driven

Aircraft Dynamics는

Command에 의해

상태를 변경한다.

직접 World를 수정하지 않는다.

---

### Modular

Aircraft Type마다

다른 Dynamics Model을

적용할 수 있다.

---

## 3. Architecture

```
Command

↓

Aircraft Dynamics

↓

Aircraft State'

↓

Event Processor

↓

GroundTruthState
```

Aircraft Dynamics는

새로운 State를 계산한다.

GroundTruthState의 갱신은

Event Processor가 수행한다.

---

## 4. Dynamics Components

```
Aircraft Dynamics

├── Position Model
├── Heading Model
├── Speed Model
├── Altitude Model
├── Flight Phase Model
├── Turn Model
├── Climb Model
└── Descent Model
```

---

## 5. State Transition

Aircraft State는

Tick마다 계산된다.

```
AircraftState(t)

↓

Dynamics

↓

AircraftState(t+1)
```

AircraftState는

연속적으로 변화한다.

---

## 6. Position Model

Aircraft Position은

현재

- Position

- Heading

- Ground Speed

를 이용하여

갱신된다.

```
Position

↓

Velocity

↓

New Position
```

---

## 7. Heading Model

Heading은

Turn Rate를 이용하여

점진적으로 변경된다.

예)

```
Current Heading

090°

↓

Turn Right

↓

093°

↓

096°

↓

099°

↓

...
```

Heading은

즉시 변경되지 않는다.

---

## 8. Speed Model

Speed는

Acceleration을 이용하여

변경된다.

예)

```
250 kt

↓

Accelerate

↓

252 kt

↓

255 kt

↓

258 kt
```

---

## 9. Altitude Model

Altitude는

Vertical Speed를 이용하여

변경된다.

예)

```
5000 ft

↓

Climb

↓

5100 ft

↓

5200 ft

↓

5300 ft
```

---

## 10. Flight Phase

Aircraft는

다음 Flight Phase를 가진다.

```
Parked

↓

Taxi

↓

Takeoff

↓

Departure

↓

Climb

↓

Cruise

↓

Descent

↓

Approach

↓

Landing

↓

Taxi In

↓

Parked
```

Flight Phase는

Aircraft Motion을 결정한다.

---

## 11. Motion Constraints

Aircraft Motion은

다음 제약을 가진다.

- Maximum Turn Rate
- Maximum Climb Rate
- Maximum Descent Rate
- Minimum Speed
- Maximum Speed
- Runway Restriction

Dynamics는

항상 제약을 만족해야 한다.

---

## 12. Aircraft Performance

Aircraft Type마다

Performance가 다르다.

예)

```
Aircraft Performance

├── Max Speed
├── Cruise Speed
├── Stall Speed
├── Climb Rate
├── Descent Rate
├── Turn Rate
└── Acceleration
```

Dynamics는

Aircraft Performance를 참조한다.

---

## 13. Flight Path Update

Aircraft는

Flight Plan과

ATC Command를 동시에 고려한다.

```
Flight Plan

+

ATC Command

↓

Aircraft Dynamics

↓

Updated Flight Path
```

---

## 14. Ownership

```
Event Processor

↓

Aircraft Dynamics

↓

Aircraft State

↓

GroundTruthState
```

Aircraft Dynamics는

Aircraft State만 계산한다.

GroundTruthState는

Event Processor가 갱신한다.

---

## 15. Aircraft Dynamics vs Autopilot

Aircraft Dynamics와

Autopilot은

다른 개념이다.

```
Autopilot

↓

Generate Control Inputs

↓

Aircraft Dynamics

↓

Aircraft Motion
```

Autopilot은

무엇을 할지 결정한다.

Dynamics는

어떻게 움직일지를 계산한다.

---

## 16. Future Extensions

Aircraft Dynamics는

향후 다음 기능을 지원하도록 설계한다.

- Wind Model
- Fuel Consumption
- Wake Turbulence
- Aircraft Weight
- Performance Degradation
- Engine Failure
- Weather Effects
- 3D Flight Dynamics
- UAV Dynamics
- Supersonic Aircraft