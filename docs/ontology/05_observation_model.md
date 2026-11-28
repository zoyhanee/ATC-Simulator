# 05. Observation Model

## 1. Purpose

Observation은 Agent가 인식하는 World의 표현이다.

Observation은 GroundTruthState를 직접 복사한 것이 아니라,
Observation Model을 통해 생성된 부분적인 세계(Partial World Representation)이다.

모든 Agent는 Observation만을 기반으로
의사결정을 수행한다.

---

## 2. Definition

Observation은 특정 시점에서
Agent가 인식하는 WorldState이다.

Observation은

- GroundTruthState
- Sensor
- Communication
- Prior Knowledge

를 기반으로 생성된다.

```
GroundTruthState

↓

Observation Model

↓

Observation
```

---

## 3. Design Principles

### Partial Observation

Observation은 GroundTruthState의 일부만 포함한다.

Agent는 World 전체를 알 수 없다.

예)

Controller는 자신의 Sector 밖의 Flight를
관찰하지 못할 수 있다.

---

### Imperfect Observation

Observation은 실제 세계와 다를 수 있다.

예)

- Radar Delay
- ADS-B Delay
- Sensor Noise
- Communication Delay

Observation은 항상 불확실성을 가진다.

---

### Agent Specific

Observation은 Agent마다 다르다.

```
GroundTruth

↓

Controller A Observation

Controller B Observation

Pilot Observation

AI Observation
```

동일한 GroundTruth에서도
각 Agent는 서로 다른 정보를 가진다.

---

### Time Dependent

Observation은 시간에 따라 계속 변화한다.

Simulator Tick마다
Observation이 갱신된다.

---

## 4. Observation Pipeline

Observation은 다음 과정을 거쳐 생성된다.

```
GroundTruthState

↓

Observation Model

↓

Observation

↓

Decision
```

Observation Model은
GroundTruth를 Agent가 인식 가능한 형태로 변환한다.

---

## 5. Observation Structure

모든 Observation은 다음 구조를 가진다.

```
Observation

├── observation_id
├── observer
├── tick
├── timestamp
├── perceived_entities
├── perceived_relationships
├── alerts
├── confidence
└── metadata
```

### observation_id

Observation의 고유 식별자

### observer

Observation을 생성한 Agent

예)

- Controller
- Pilot
- AI Controller

### perceived_entities

Agent가 현재 인식하는 Entity

### perceived_relationships

Agent가 인식하는 Relationship

### alerts

현재 표시되는 Alert

예)

- Conflict Alert
- Weather Alert
- Terrain Warning

### confidence

Observation의 신뢰도

---

## 6. Observation Components

Observation은 다음 요소를 포함한다.

```
Observation

├── Entity Observation
├── Relationship Observation
├── Environment Observation
└── Alert Observation
```

---

### Entity Observation

Agent가 인식하는 Entity 상태

예)

- Flight
- Aircraft
- Runway

---

### Relationship Observation

Agent가 인식하는 관계

예)

Controller controls Flight

Flight locatedIn Sector

Flight follows Route

---

### Environment Observation

환경 정보

예)

- Wind
- Weather
- Visibility

---

### Alert Observation

시스템이 생성한 경고

예)

- Conflict Alert
- STCA
- Terrain Warning

시스템 경고는 GroundTruth가 아니라 시스템이 가진 Observation(시스템 항적)으로 계산된다.
구현: STCA는 마지막 레이더 플롯을 플롯 경과 시간만큼 외삽한 시스템 항적으로 예측하고,
레이더 항적이 없는 항공기는 경고 대상이 아니다.
반면 Loss of Separation 같은 안전 결과(평가 기준)는 GroundTruth로 판정한다.

---

## 7. Observation Sources

Observation은 다양한 Source에서 생성된다.

```
GroundTruthState

├── Radar
├── ADS-B
├── Voice Communication
├── Flight Plan
├── Weather System
└── Navigation Database
```

각 Source는 서로 다른 정확도와
갱신 주기를 가진다.

---

## 8. Observation Quality

Observation은 품질(Quality)을 가진다.

예)

```
Observation Quality

Accuracy

Completeness

Freshness

Reliability
```

Observation Quality는
Decision의 정확도에 영향을 준다.

---

## 9. Observation Ownership

Observation은 World가 아니라
Agent가 소유한다.

```
GroundTruthState

↓

Controller Observation

Pilot Observation

AI Observation
```

Agent마다 서로 다른 Observation을 가진다.

---

## 10. Observation Lifecycle

Observation은 Tick마다 생성된다.

```
Created

↓

Updated

↓

Expired

↓

Removed
```

Observation은 일시적인 데이터이며,
GroundTruth를 변경하지 않는다.

---

## 11. Observation vs GroundTruth

GroundTruthState는
Simulator 내부의 실제 세계이다.

Observation은
Agent가 인식하는 세계이다.

```
GroundTruthState

↓

Observation Model

↓

Observation

↓

Decision
```

Observation은 GroundTruth와
동일하지 않을 수 있다.

---

## 12. Future Extensions

향후 다음 기능을 지원하도록 설계한다.

- Multi-Sensor Fusion
- Radar Noise
- ADS-B Delay
- Voice Communication Delay
- Partial Observation
- Belief State
- Human-AI Shared Observation