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