# 02. Relationships

## 1. Purpose

Relationship는 ATC World를 구성하는 Entity 간의 의미 있는 연결(Semantic Connection)을 정의한다.

Relationship는 단순한 참조(Reference)가 아니라,
관제 세계에서 실제로 존재하는 의미적 관계를 표현한다.

Relationship는 Simulator, AI Agent, Replay System,
Knowledge Graph, Dataset Generator가 동일한 의미 체계를
공유하기 위한 기반 모델이다.

---

## 2. Relationship Definition

Relationship는 다음 요소로 구성된다.

Subject
    ↓
Predicate
    ↓
Object

예)

Controller ---- controls ---- Flight

Flight ---- operates ---- Aircraft

Flight ---- follows ---- Route

Aircraft ---- locatedIn ---- Airspace

Route ---- contains ---- Waypoint

Relationship는 항상 방향성을 가진다.

Subject → Predicate → Object

---

## 3. Relationship Characteristics

모든 Relationship는 다음 특성을 가진다.

### Semantic

Relationship는 단순한 연결이 아니라
현실 세계에서 의미를 가지는 관계를 표현한다.

예)

Flight follows Route

는

Flight가 Route를 따라 비행한다는
운용 의미를 가진다.

---

### Directional

Relationship는 방향성을 가진다.

Controller controls Flight

≠

Flight controls Controller

---

### Time Dependent

Relationship는 시간에 따라 생성되거나
변경될 수 있다.

예)

Aircraft locatedIn Sector A

↓

Aircraft locatedIn Sector B

---

### Stateful

Relationship 역시 상태를 가진다.

예)

Assigned

Active

Suspended

Completed

---

## 4. Relationship Categories

Relationship는 성격에 따라 다음과 같이 구분한다.

### Structural Relationship

World의 정적 구조를 표현한다. 세션 동안 변하지 않는다.

| Subject | Predicate | Object | 의미 |
|---|---|---|---|
| Controller | responsibleFor | Sector / Airport / Airspace | 관제 책임 (WAO → 섹터, DEP·APP → 기지, 항공통제사 → MOA) |
| Sector | contains | Airport | WAO 책임 기지 (WAO1: 수원·서산 …) |
| Airport | hasRunway | Runway | |
| Airspace | hasEntryPoint | Waypoint | MOA 진입점 (항공통제사 이양 지점) |
| Airspace | hasHoldingFix | Waypoint | MOA 대기 지점 |
| Wind | affects | Airport | 지상풍 → 사용 활주로 |

### Control Relationship

누가 무엇을 통제하는지 표현한다.

| Subject | Predicate | Object | 상태 |
|---|---|---|---|
| Agent | staffs | Controller | Active (HUMAN 견습생 / AI / SIM 모의 관제) |
| Controller | controls | Flight | Active = 관제권 보유, Assigned = 이양 제의 받음(수락 전) |
| Pilot | flies | Flight | Active |

### Operational Relationship

비행의 운용 계획과 진행을 표현한다.

| Subject | Predicate | Object | 상태 |
|---|---|---|---|
| Flight | operates | Aircraft | Active |
| Flight | departsFrom | Airport | Planned (이륙 전) / Active |
| Flight | arrivesAt | Airport | Planned / Active (TRANSIT: 목적 기지) |
| Flight | assignedTo | Airspace | Assigned (MOA 배정) → Suspended (MOA 대기 체공) → Active (임무 중) → Completed, 재배정 시 Cancelled |
| Flight | follows | Route | Active (민항 항로) |
| Route | contains | Waypoint | |
| Flight | navigatesTo | Waypoint | Active (Direct 지점) |
| Flight | holdsAt | Waypoint | Active (대기 체공) |
| Flight | committedTo | Flight | Active (CDCM I 전력의 Commit) |

### Spatial Relationship

위치 관계를 표현한다.

| Subject | Predicate | Object | 비고 |
|---|---|---|---|
| Aircraft | locatedIn | Sector | WAO 섹터 (가정: 가장 가까운 기지의 섹터) |
| Aircraft | locatedIn | Airspace | MOA·시험공역(수평 경계 + 고도 블록), ADIZ |

### Safety Relationship

| Subject | Predicate | Object | 상태 |
|---|---|---|---|
| Flight | conflictsWith | Flight | Predicted (STCA 예측) / Active (분리 상실) |

---

## 5. Relationship State

Relationship는 다음 상태를 가진다.

```
Planned → Assigned → Active ⇄ Suspended
                       ↓
              Completed / Cancelled
```

* Planned : 계획상 존재 (이륙 전 비행의 출발 기지)
* Assigned : 지정되었으나 아직 효력 전 (MOA 배정, 이양 제의)
* Active : 효력 중
* Suspended : 일시 중지 (MOA 대기 체공)
* Predicted : 예측된 관계 (STCA 충돌 예측)
* Completed / Cancelled : 종료 (정상 종료 / 재배정·제의 철회)

종료된 Relationship는 삭제되지 않고 `since`·`until`과 함께 이력으로 남는다.

---

## 6. Relationship와 Event

Relationship는 Event에 의해 생성·변경·종료된다.

| Event | Relationship 변화 |
|---|---|
| CONTROLLER_STAFFED | Agent staffs Controller |
| AIRCRAFT_SPAWNED | Flight operates Aircraft, Pilot flies Flight, Controller controls Flight 생성 |
| HANDOFF_OFFERED | Controller(받는 쪽) controls Flight : Assigned |
| HANDOFF_ACCEPTED | 이전 Controller controls Flight 종료, 새 Controller : Active |
| MOA_REASSIGNED | Flight assignedTo Airspace : 기존 Cancelled, 새 MOA Assigned |
| HOLDING_STARTED | Flight assignedTo Airspace : Suspended, Flight holdsAt Waypoint |
| MISSION_STARTED | Flight assignedTo Airspace : Active |
| MISSION_COMPLETED / AIRCRAFT_REMOVED | Flight 관련 Relationship 종료 |
| COMMAND_EXECUTED (DirectTo) | Flight navigatesTo Waypoint |
| CONFLICT_PREDICTED / LOSS_OF_SEPARATION | Flight conflictsWith Flight |
| COMMIT_ASSIGNED / COMMIT_CANCELLED | Flight committedTo Flight |
| (위치 변화) | Aircraft locatedIn Sector / Airspace |

시뮬레이터는 Relationship를 레이더 갱신 주기(4초)마다 World에서 도출한다.
결정적 재시뮬레이션(Replay)으로 동일하게 재현되며,
세션 기록의 checkpoint에 Relationship 목록이 저장된다.

---

## 7. Implementation

* `runtime/relationships.py` : Relationship, RelationshipGraph (`world.relationships`)
  * 조회 : `find(subject, predicate, object, state)`, `objects()`, `subjects()`, `of(entity)`, `history(entity)`
* `runtime/entity_catalog.py` : Entity Identity (`<Kind>:<key>`)와 카탈로그 (`world.catalog`)
* 세션 기록 : `catalog` 레코드(정적 Entity·Structural Relationship, 1회), `checkpoint.relationships`(동적 Relationship), `checkpoint.flights`
