# ATC Knowledge Model

> Ontology-driven Air Traffic Control Simulation Platform for AI Research

---

## Overview

ATC Knowledge Model은 항공교통관제(Air Traffic Control) 환경을
디지털 세계(Digital World)로 모델링하기 위한 연구 프로젝트이다.

본 프로젝트는 현실의 관제 절차를 기반으로
시뮬레이션, AI Agent, 강화학습(Reinforcement Learning),
Replay System, Dataset Generation을 하나의 공통 World Model 위에서
구현하는 것을 목표로 한다.

---

## Goals

본 프로젝트의 목표는 다음과 같다.

- 현실 기반 ATC World Ontology 구축
- AI 학습 가능한 시뮬레이션 환경 개발
- Replay 가능한 Event Sourcing Architecture 구현
- Human Controller와 AI Controller의 공통 Decision Model 정의
- Offline RL을 위한 Dataset 자동 생성

---

## Core Philosophy

프로젝트는 다음 원칙을 따른다.

- Reality First
- Ontology Driven
- Event Driven
- Observation Driven
- AI Native
- Replay First

---

## Cognitive Loop

모든 Agent는 동일한 인지 구조를 따른다.

```text
GroundTruthState
        │
        ▼
Observation Model
        │
        ▼
Observation
        │
        ▼
Decision
        │
        ▼
Command
        │
        ▼
Event
        │
        ▼
GroundTruthState
```

---

## Ontology

현재 정의된 Ontology는 다음과 같다.

```
docs/ontology/

00_overview.md
01_entities.md
02_relationships.md
03_state_model.md
04_event_model.md
05_observation_model.md
06_decision_model.md
07_command_model.md
```

---

## Planned Entity Specifications

```
docs/ontology/entities/

infrastructure/
    waypoint.md
    route.md
    airport.md
    runway.md
    airspace.md

vehicles/
    aircraft.md
    aircraft_type.md

operations/
    flight.md
    flight_plan.md
    command.md

agents/
    controller.md
    pilot.md
    ai_controller.md

environment/
    weather.md
```

---

## Planned Architecture

```
Simulator

├── World
├── Simulation Engine
├── Physics Engine
├── Event Engine
├── Observation Engine
├── Decision Engine
├── AI Engine
├── Replay Engine
└── Dataset Generator
```

---

## Dataset Pipeline

Simulator에서 생성되는 데이터는 다음과 같은 구조를 가진다.

```text
GroundTruthState

↓

Observation

↓

Decision

↓

Command

↓

Event

↓

Next GroundTruthState
```

이 데이터는

- Supervised Learning
- Reinforcement Learning
- Offline Reinforcement Learning
- Decision Analysis

에 활용될 수 있다.

---

## Future Roadmap

### Phase 1

- Ontology 설계
- Core Entity 정의
- World Model 구현

### Phase 2

- Simulation Engine
- Physics Engine
- Event System

### Phase 3

- AI Controller
- Rule-based Controller
- Scenario Generator

### Phase 4

- Replay
- Dataset Builder
- Offline RL

### Phase 5

- Multi-Agent Simulation
- Human-AI Collaboration
- Digital Twin Airspace

---

## Repository Structure

```
docs/
    ontology/
    architecture/
    ai/

simulator/

world/

agents/

physics/

events/

datasets/

tests/
```

---

## Long-term Vision

본 프로젝트는 단순한 관제 시뮬레이터 개발이 아니라,

현실의 항공교통관제 환경을 디지털 세계로 모델링하여

- AI 연구
- 관제 교육
- Human-AI Collaboration
- Digital Twin
- Autonomous ATC

를 위한 공통 플랫폼(Common Research Platform)을 구축하는 것을 목표로 한다.