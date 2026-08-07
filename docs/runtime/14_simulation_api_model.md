# 14. Simulation API Model

## 1. Purpose

Simulation API는
외부 시스템이 Simulation Runtime과 상호작용하기 위한
표준 인터페이스(Standard Runtime Interface)를 정의한다.

Simulation Runtime은
내부적으로

- World
- Clock
- Scheduler
- Execution Model

등으로 구성되지만,

외부 시스템은
Simulation API만을 통해
Simulator를 제어한다.

Simulation API는 다음 기능을 제공한다.

- Simulation Control
- Runtime Query
- World Manipulation
- Event Injection
- Replay Control
- State Export

Simulation API는
Simulation Runtime의 공식 인터페이스(Public Interface)이다.

---

## 2. Design Principles

Simulation API는 다음 원칙을 따른다.

### Runtime Independent

외부 시스템은

Runtime 내부 구조를 알 필요가 없다.

Simulation API만을 사용하여
Simulation을 제어한다.

---

### Stateless Interface

API는

Simulation State를 저장하지 않는다.

State는

World가 관리한다.

---

### Deterministic

동일한 API 호출 순서는

항상 동일한 결과를 생성해야 한다.

---

### Language Independent

Simulation API는

Python

C++

REST API

RPC

등 다양한 구현을 지원해야 한다.

---

### AI Friendly

Simulation API는

Reinforcement Learning

Planning

Optimization

Dataset Generation

을 지원해야 한다.

---

## 3. API Architecture

```
Applications

├── Human Controller
├── AI Controller
├── RL Agent
├── Replay Player
├── Evaluation System

          │

          ▼

Simulation API

          │

          ▼

Simulation Runtime

          │

          ▼

World
```

Simulation API는

Runtime과 Application을 연결한다.

---

## 4. API Categories

Simulation API는 다음 기능으로 구성된다.

```
Simulation API

├── Lifecycle API
├── Execution API
├── World API
├── Observation API
├── Event API
├── Replay API
├── Configuration API
└── Debug API
```

---

## 5. Lifecycle API

Simulation의 생명주기를 제어한다.

예)

```
initialize()

reset()

start()

pause()

resume()

stop()

shutdown()
```

---

## 6. Execution API

Simulation을 실행한다.

예)

```
step()

step(n)

run()

run_until()

tick()
```

---

## 7. World API

World를 조회하거나 수정한다.

예)

```
get_world()

get_entity()

spawn_entity()

remove_entity()

find_entity()
```

World의 변경은

직접 수행되지 않는다.

필요한 경우

Event를 생성한다.

---

## 8. Observation API

Agent Observation을 제공한다.

예)

```
get_observation(agent)

get_ground_truth()

get_visible_entities(agent)
```

GroundTruth는

디버깅과 Replay를 위한 기능이며,

일반 Agent는

Observation만 사용한다.

---

## 9. Event API

Runtime Event를 관리한다.

예)

```
inject_event()

schedule_event()

cancel_event()

get_event_log()
```

Event Injection은

Scenario 변경이나

테스트에 사용된다.

---

## 10. Replay API

Replay를 제어한다.

예)

```
save_replay()

load_replay()

play()

seek()

export_dataset()
```

Replay는

Event Log를 기반으로 수행된다.

---

## 11. Configuration API

Simulation 설정을 변경한다.

예)

```
set_tick_rate()

set_time_scale()

set_random_seed()

load_scenario()

save_scenario()
```

Configuration 변경은

Simulation 시작 전에 수행하는 것이 원칙이다.

---

## 12. Debug API

Simulation 분석을 지원한다.

예)

```
get_runtime_status()

get_statistics()

dump_world()

dump_events()

validate_world()
```

Debug API는

AI 연구와

Simulator 개발을 지원한다.

---

## 13. API Ownership

Simulation API는

Simulation Engine이 제공한다.

```
Application

↓

Simulation API

↓

Simulation Engine

↓

World
```

Application은

World를 직접 접근하지 않는다.

---

## 14. RL Interface

Simulation API는

강화학습 인터페이스를 지원한다.

```
reset()

↓

Observation

↓

step(action)

↓

Observation

Reward

Done

Info
```

Simulation API는

Gymnasium과 유사한 인터페이스를 제공할 수 있다.

---

## 15. Human Interaction

Simulation API는

Human Controller를 지원한다.

예)

```
Issue Command

↓

Simulation API

↓

Command

↓

Scheduler

↓

Event

↓

GroundTruth
```

Human와 AI는

동일한 API를 사용한다.

---

## 16. Digital Twin Interface

Simulation API는

실시간 외부 데이터를 연결할 수 있다.

예)

```
ADS-B

Weather

Radar

Flight Plan

↓

Simulation API

↓

World Synchronization
```

Simulation Runtime은

Digital Twin 환경에서도

동일한 API를 사용한다.

---

## 17. Future Extensions

Simulation API는

향후 다음 기능을 지원하도록 설계한다.

- REST API
- gRPC API
- WebSocket Streaming
- Python SDK
- C++ SDK
- ROS2 Interface
- OpenAI Gym Wrapper
- Multi-Simulator Federation
- Cloud Simulation API
- Distributed Runtime API