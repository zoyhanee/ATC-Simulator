# 20. Dataset Generation Engine

## 1. Purpose

Dataset Generation Engine은
Simulation Runtime에서
Replay 데이터를 AI 학습 및 평가를 위한 Dataset으로 변환하는 Runtime Component이다.

Dataset Generation Engine은
Replay Engine이 생성한 Event와 GroundTruthState를 이용하여
학습 가능한 Dataset을 생성한다.

Dataset Generation Engine은 다음 기능을 수행한다.

- Observation Extraction
- Action Extraction
- State Labeling
- Reward Generation
- Episode Generation
- Dataset Export

Dataset Generation Engine은
Simulation과 AI 학습을 연결하는 브리지(Bridge)이다.

---

## 2. Design Principles

Dataset Generation Engine은 다음 원칙을 따른다.

### Replay Based

Dataset는

Simulation Runtime가 아니라

Replay 결과를 기반으로 생성한다.

---

### Deterministic

동일한

Scenario

Replay

Export Configuration

에서는

항상 동일한 Dataset을 생성해야 한다.

---

### Task Independent

Dataset 생성은

특정 AI Task에 종속되지 않는다.

동일한 Replay에서

여러 종류의 Dataset을 생성할 수 있다.

---

### Extensible

새로운 Dataset Format을

쉽게 추가할 수 있어야 한다.

---

### Reproducible

Dataset은

Replay와 Scenario를 통해

항상 재생성 가능해야 한다.

---

## 3. Architecture

```
Scenario

+

Replay Engine

↓

Dataset Generation Engine

↓

Dataset
```

Dataset Generator는

Replay를 소비한다.

Simulation Runtime에는 영향을 주지 않는다.

---

## 4. Dataset Components

```
Dataset Generator

├── Episode Builder
├── Observation Extractor
├── Action Extractor
├── State Labeler
├── Reward Generator
├── Dataset Formatter
└── Dataset Exporter
```

---

### Episode Builder

Replay를

Episode 단위로 분할한다.

---

### Observation Extractor

Observation을 추출한다.

---

### Action Extractor

Decision과 Command를

Action으로 변환한다.

---

### State Labeler

GroundTruthState를

정답(Label)으로 저장한다.

---

### Reward Generator

강화학습을 위한

Reward를 계산한다.

Reward Function은

Task에 따라 달라질 수 있다.

---

### Dataset Formatter

Dataset 구조를 생성한다.

예)

- JSON
- Parquet
- HDF5
- TFRecord

---

### Dataset Exporter

Dataset를 파일 또는 Database에 저장한다.

---

## 5. Dataset Pipeline

```
Replay

↓

Observation

↓

Action

↓

GroundTruth

↓

Reward

↓

Episode

↓

Dataset
```

---

## 6. Dataset Types

지원 가능한 Dataset

```
Dataset

├── Supervised Learning
├── Offline Reinforcement Learning
├── Imitation Learning
├── Behavior Cloning
├── Sequence Prediction
├── Trajectory Prediction
└── Evaluation Dataset
```

---

## 7. Episode Model

Replay는

Episode로 분할된다.

```
Episode

↓

Step

↓

Observation

↓

Action

↓

Reward

↓

Next Observation
```

---

## 8. Reward Generation

Reward는

Task별 정책에 따라 생성된다.

예)

- Separation 유지
- Conflict 해결
- Delay 최소화
- Fuel 효율
- Controller Workload

Reward Generator는

플러그인 형태로 확장 가능해야 한다.

---

## 9. Dataset Annotation

Dataset에는

추가 Annotation을 저장할 수 있다.

예)

- Conflict
- Loss of Separation
- Go Around
- Emergency
- Weather
- Human Intervention

---

## 10. Dataset Ownership

```
Replay Engine

↓

Dataset Generation Engine

↓

Dataset
```

Dataset Generator는

Replay를 변경하지 않는다.

---

## 11. Export Formats

지원 가능한 Export

- JSON
- CSV
- Parquet
- HDF5
- TFRecord
- RLDS
- Arrow

---

## 12. AI Applications

생성된 Dataset은

다음 연구에 활용된다.

- Offline Reinforcement Learning
- Behavior Cloning
- Imitation Learning
- World Model Learning
- Trajectory Prediction
- Conflict Detection
- Controller Assistance
- Decision Support

---

## 13. Dataset vs Replay

Replay는

Simulation을 재현한다.

Dataset은

Replay를 AI 학습 데이터로 변환한다.

```
Replay

↓

Dataset Generator

↓

Dataset
```

---

## 14. Future Extensions

Dataset Generation Engine은

향후 다음 기능을 지원하도록 설계한다.

- Online Dataset Streaming
- Incremental Dataset Update
- Distributed Dataset Generation
- Synthetic Scenario Augmentation
- Curriculum Dataset Generation
- Active Learning Dataset
- Multi-Agent Dataset
- Counterfactual Dataset
- Digital Twin Dataset
- Benchmark Dataset Suite

---

## 15. Implementation (ml/dataset)

현재 구현은 `ml/dataset` 패키지와 `tools/export_dataset.py`이다.
Replay를 소비하고 Simulation Runtime에는 영향을 주지 않는다.

```
Session Log (JSONL, schema >= 1.3)

↓

SessionLog (read only)

↓

Extractors ── track_points   (Replay로 비행자료 보강 + 재현 오차 검사)
           ├─ adsb_reports   (LIVE_TRAFFIC_SNAPSHOT / collector 원본)
           ├─ decisions      (DECISION_MADE + 명령 결과 + 분리 상실 여부)
           └─ events         (온톨로지 이름·분류)

↓

Dataset Writer (Parquet zstd, 없으면 JSONL.gz) + manifest.json
```

Ground truth quality:

- `SIM_PLACEHOLDER` : 시뮬 동역학(임시 성능값, 무풍). 관제 정책 학습용
- `ADSB_DEAD_RECKONED` : 실측 민항의 보고 사이 추측항법. 라벨은 `adsb_reports`

미구현: Episode Builder, Reward Generator(`ScorePolicy` 분해), 항적예측 윈도 샘플(`tp_samples`), RL 전이(`transitions`).
