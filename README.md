# ATC Simulator

> Ontology-driven Air Traffic Control Simulation Game and AI Research Platform

---

# Overview

ATC Simulator는 현실의 항공교통관제(Air Traffic Control)를
디지털 세계(Digital World)로 모델링하는
Ontology-driven Event Simulation Framework이다.

프로젝트의 첫 번째 목표는

**플레이어가 항공교통관제사(Air Traffic Controller)가 되어
여러 항공기를 안전하게 분리(Separation)하고,
효율적으로 공역을 운영하는 현실 기반 ATC Simulation Game을 개발하는 것**이다.

동일한 Simulation Engine 위에서

- Human Controller
- Rule-based Controller
- AI Controller

가 동일한 Command Interface를 사용하도록 설계하여,

- Replay Engine
- Offline Reinforcement Learning
- Human-AI Collaboration
- Digital Twin Airspace

연구를 위한 공통 플랫폼으로 확장하는 것을 목표로 한다.

---

# Gameplay

플레이어는 **항공교통관제사(Air Traffic Controller)** 역할을 수행한다.

게임의 목표는

- 항공기를 안전하게 분리(Separation)하고
- 충돌을 방지하며
- 효율적으로 공역을 운영하는 것이다.

플레이어는 다음과 같은 관제 명령을 사용할 수 있다.

- Heading Vector
- Direct-To
- Altitude Assignment
- Speed Assignment
- Holding
- Approach Clearance

항공기는 Flight Plan과 Navigation System을 기반으로 비행하며,
플레이어의 명령에 따라 실시간으로 비행 경로를 변경한다.

---

# Gameplay Flow

```text
Aircraft Spawn
        │
        ▼
 Radar Display
        │
        ▼
Controller Observation
        │
        ▼
Controller Decision
        │
        ▼
 ATC Command
        │
        ▼
Navigation Update
        │
        ▼
Aircraft Dynamics
        │
        ▼
 Updated World
        │
        ▼
Conflict Detection
        │
        ▼
 Score Update
        │
        ▼
Scenario Complete
```

---

# Goals

본 프로젝트의 목표는 다음과 같다.

- 현실 기반 ATC World Ontology 구축
- 플레이 가능한 ATC Simulation Game 개발
- Event-Driven Simulation Engine 개발
- Physics 기반 Aircraft Dynamics 구현
- Controller Command System 구현
- Conflict Detection System 구현
- AI Controller Framework 구축
- Replay Engine 구축
- Offline RL Dataset 자동 생성

---

# Core Philosophy

프로젝트는 다음 원칙을 따른다.

- Reality First
- Ontology Driven
- Event Driven
- State Driven
- Observation Driven
- AI Native
- Replay First

---

# Cognitive Loop

모든 Agent(Human 또는 AI)는 동일한 인지 구조를 따른다.

```text
Ground Truth State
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
Ground Truth State
```

---

# Runtime Architecture

```text
                     Scenario
                         │
                         ▼
                Simulation Engine
                         │
                         ▼
                      World
                         │
                         ▼
                    Scheduler
                         │
                         ▼
                 Event Processor
                         │
                         ▼
                  Scenario Update
                         │
                         ▼
                 Controller Command
                         │
                         ▼
                    Navigation
                         │
                         ▼
                Aircraft Dynamics
                         │
                         ▼
                Ground Truth State
                         │
                         ▼
                Conflict Detection
                         │
                         ▼
                      Scoring
                         │
                         ▼
                      Replay
                         │
                         ▼
                      Dataset
```

---

# Repository Architecture

```text
ATC-Simulator/

knowledge/
│
├── aircraft.py
├── airport.py
├── waypoint.py
├── flight_plan.py
├── aircraft_state.py
├── route.py
├── route_navigation.py
└── ...

runtime/
│
├── simulation_engine.py
├── world.py
├── scheduler.py
├── event_processor.py
└── ...

navigation/
│
├── navigation_math.py
├── navigation_follower.py
├── waypoint_arrival.py
└── route_tracker.py

physics/
│
├── aircraft_dynamics.py
└── kinematics.py

scenario/
│
├── base_scenario.py
└── ...

controller/
│
├── command_processor.py
└── ...

commands/

rules/

ui/

replay/

dataset/
```

---

# Current Implementation Status

## Phase 1 · Runtime Foundation

- ✅ Simulation Clock
- ✅ Event Queue
- ✅ Scheduler

---

## Phase 2 · Runtime Core

- ✅ Base Event
- ✅ World
- ✅ Event Processor
- ✅ Simulation Engine

---

## Phase 3 · Knowledge Model

### Core

- ✅ BaseEntity
- ✅ SpatialEntity
- ✅ Location
- ✅ AircraftState

### Flight

- ✅ FlightRules
- ✅ FlightPlan

### Navigation

- ✅ BaseNavigation
- ✅ NavigationTarget
- ✅ Route
- ✅ RouteLeg
- ✅ RouteNavigation

### Entities

- ✅ Aircraft
- ✅ Airport
- ✅ Waypoint

---

## Phase 4 · Navigation & Physics

### Navigation

- ✅ Navigation Math
- ✅ Navigation Follower
- ✅ Waypoint Arrival
- ✅ Route Tracker

### Physics

- ✅ Kinematics
- ✅ Aircraft Dynamics

### Runtime Integration

- ✅ Navigation Update Loop
- ✅ Physics Update Loop
- ✅ End-to-End Simulation Test

---

## Current Test Status

```text
Knowledge      : 37 tests
Runtime        : 38 tests
Navigation     : 9 tests
Physics        : 7 tests

--------------------------------

Total          : 91 Passing Tests
```

---

# Technology Stack

## Current

- Python 3.12
- Dataclasses
- Pytest
- Event-Driven Architecture
- Domain Driven Design (DDD)

## Planned

- NumPy
- Shapely
- NetworkX
- Pygame
- FastAPI

---

# Development Roadmap

## Phase 1 · Runtime Foundation

- ✅ Complete

## Phase 2 · Runtime Core

- ✅ Complete

## Phase 3 · Knowledge Model

- ✅ Complete

## Phase 4 · Navigation & Physics

- ✅ Complete

---

## Phase 5 · Scenario System

- Scenario Framework
- Aircraft Spawn
- Spawn Schedule
- Mission System
- Scenario Completion

---

## Phase 6 · ATC Gameplay

- Controller Commands
- Heading Vector
- Altitude Assignment
- Speed Assignment
- Direct-To
- Holding
- Approach Clearance
- Conflict Detection
- Separation Rules
- Scoring

---

## Phase 7 · Visualization

- Radar Display
- Flight Strip
- Timeline
- Controller UI

---

## Phase 8 · AI Platform

- Rule-based Controller
- AI Controller
- Replay Engine
- Dataset Generator

---

## Phase 9 · Research Platform

- Offline Reinforcement Learning
- Human-AI Collaboration
- Digital Twin Airspace

---

# Long-term Vision

ATC Simulator는 현실의 항공교통관제 절차를 충실히 재현하는
Air Traffic Control Simulation Game을 목표로 한다.

플레이어는 관제사가 되어

- 항공기를 안전하게 분리하고
- 충돌을 방지하며
- 효율적으로 공역을 운영한다.

동일한 Simulation Engine 위에서

- Human Controller
- Rule-based Controller
- AI Controller

가 동일한 Command Interface를 사용하도록 설계하여,

- Controller Training
- AI Research
- Human-AI Collaboration
- Digital Twin Airspace

를 위한 공통 연구 플랫폼(Common Research Platform)을 구축하는 것을 목표로 한다.