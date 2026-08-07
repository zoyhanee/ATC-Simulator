# ATC Simulator

> Ontology-driven Air Traffic Control Simulation Platform for AI Research

---

# Overview

ATC Simulator는 현실의 항공교통관제(Air Traffic Control)를
디지털 세계(Digital World)로 모델링하기 위한
Ontology-driven Event Simulation Framework이다.

본 프로젝트는 하나의 공통 World Model 위에서

- Knowledge Model
- Runtime Simulation
- Physics Engine
- AI Agent
- Replay Engine
- Dataset Generation

을 구현하는 것을 목표로 한다.

---

# Goals

본 프로젝트의 목표는 다음과 같다.

- 현실 기반 ATC World Ontology 구축
- Event-Driven Simulation Engine 개발
- Physics 기반 Aircraft Dynamics 구현
- AI 학습 가능한 Runtime 구축
- Replay 가능한 Event Sourcing Architecture 구현
- Human Controller와 AI Controller의 공통 Decision Model 정의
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

모든 Agent는 동일한 인지 구조를 따른다.

```text
GroundTruthState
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

# System Architecture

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
Knowledge Model
      │
      ▼
Aircraft Dynamics
      │
      ▼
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
Replay
      │
      ▼
Dataset
```

---

# Current Implementation Status

## Phase 1 · Runtime Foundation

- ✅ Simulation Clock
- ✅ Event Queue
- ✅ Scheduler

## Phase 2 · Runtime Core

- ✅ Base Event
- ✅ World
- ✅ Event Processor
- ✅ Simulation Engine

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

- ✅ NavigationTarget
- ✅ BaseNavigation
- ✅ Route
- ✅ RouteLeg
- ✅ RouteNavigation

### Entities

- ✅ Aircraft
- ✅ Airport
- ✅ Waypoint

### Current Test Status

- ✅ 37 Passing Tests

---

# Ontology

```text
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

# Runtime Documents

```text
docs/runtime/

08_simulation_engine.md
09_scenario_model.md
10_world_model.md
11_simulation_clock.md
12_aircraft_dynamics.md
13_scheduler.md
14_simulation_api_model.md
15_event_processor.md
16_observation_engine.md
17_environment_model.md
18_command_processor.md
19_replay_engine.md
20_dataset_generation_engine.md
```

---

# Repository Structure

```text
ATC-Simulator/

docs/
│
├── ontology/
├── runtime/
└── architecture/

runtime/
│
├── clock.py
├── event.py
├── event_processor.py
├── event_queue.py
├── scheduler.py
├── simulation_engine.py
└── world.py

knowledge/
│
├── aircraft.py
├── aircraft_state.py
├── airport.py
├── waypoint.py
├── flight_plan.py
├── flight_rules.py
├── navigation.py
├── navigation_target.py
├── route.py
├── route_leg.py
├── route_navigation.py
├── location.py
├── spatial_entity.py
└── base_entity.py

physics/          ← Phase 4

agents/

scenarios/

tests/
```

---

# Technology Stack

Current

- Python 3.12
- Dataclasses
- Pytest
- Event-Driven Architecture
- Domain Driven Design (DDD)

Planned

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

- ✅ Aircraft
- ✅ Airport
- ✅ Waypoint
- ✅ FlightPlan
- ✅ Navigation System

## Phase 4 · Physics Engine

- Aircraft Dynamics
- Navigation Follower
- Environment
- Weather

## Phase 5 · Visualization

- Radar Renderer
- Controller UI
- Scenario Loader

## Phase 6 · AI & Replay

- AI Controller
- Rule-based Controller
- Replay Engine
- Dataset Generator

## Phase 7 · Research Platform

- Offline Reinforcement Learning
- Human-AI Collaboration
- Digital Twin Airspace

---

# Long-term Vision

ATC Simulator는 단순한 관제 시뮬레이터가 아니라,

현실의 항공교통관제 환경을 디지털 세계로 모델링하여

- AI Research
- Controller Training
- Human-AI Collaboration
- Digital Twin
- Autonomous ATC

를 위한 공통 연구 플랫폼(Common Research Platform)을 구축하는 것을 목표로 한다.