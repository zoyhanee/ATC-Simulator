# 미들웨어 비교 시험: ZeroMQ vs DDS (Cyclone DDS)

[20. 시스템 구조 개편 계획](../../docs/architecture/20_system_reform.md)의 0-1 작업(미결 O1·O2)을 위한 시험이다. 결정은 [ADR-0002](../../docs/decisions/ADR-0002-dds-middleware.md)에 있다.

## 실행

```bash
python -m venv .venv-spike && . .venv-spike/bin/activate
pip install pyzmq cyclonedds
cd spikes/middleware && python run_all.py          # 약 1분, results.json 생성
python run_all.py --quick                           # 짧게
```

모든 프로세스를 한 호스트에서 띄운다(ZeroMQ는 TCP loopback, DDS는 기본 설정). 시각은 `time.monotonic_ns()`로 프로세스 간에 비교한다.

## 시험 항목

| 시험 | 내용 | 관련 요구 |
|---|---|---|
| stream | 플롯을 1건씩 초당 2,000건, 5초 송신. 손실·단방향 지연 | 실시간 감시자료 |
| lockstep | 시뮬레이터가 틱마다 플롯 500건을 보내고 코어가 처리 완료를 응답. 틱/초, 왕복 시간 | 결정적 리플레이·차등 시험 속도 |
| late | 코어가 MOA 40개를 한 번 보낸 2초 뒤 화면이 접속. 현재 상태를 받는가 | 0단계 완료 기준: 화면 재시작 후 복구 |
| liveness | 송신 프로세스를 SIGKILL. 수신 측이 감지하는 시간 | 상태 감시 |
| failover (DDS) | 주(강도 10)·대기(강도 5) 두 송신자 중 주를 SIGKILL. 대기로 넘어가는 시간 | 3단계 주·대기 이중화 |
| codec | 전송 없이 500 플롯 한 틱의 인코딩·디코딩 시간 | Python 바인딩 비용 분리 |

## 결과 (2026-12-13)

환경: Linux x86_64 컨테이너, CPU 2개, Python 3.13, pyzmq 27.3.0(libzmq 4.3.5), cyclonedds 11.1.0. 원자료는 `results.json`이다. 2코어 환경이라 p99는 실행마다 흔들린다.

| 시험 | ZeroMQ | DDS (Cyclone) |
|---|---|---|
| stream 2,000건/s × 5 s | 10,000/10,000 수신, p50 174 µs, p99 977 µs | 10,000/10,000 수신, p50 193 µs, p99 712 µs |
| lockstep, 구조체 배열 | 2,111 틱/s (왕복 p50 0.44 ms) | 153 틱/s (6.36 ms) |
| lockstep, **배열 묶음(SoA)** | — (struct 패킹이 이미 같은 형태) | **1,567 틱/s (0.60 ms)** |
| lockstep, 플롯 500건 개별 전송 | 1,106 틱/s (0.86 ms) | 83 틱/s (11.9 ms) |
| late: 늦게 접속한 화면 | 그냥 구독하면 **0/40**. 스냅샷 서비스를 직접 구현해야 40/40 (8 ms) | TRANSIENT_LOCAL로 **40/40 (24 ms), 추가 코드 없음** |
| liveness | 앱 하트비트 직접 구현(0.25 s 간격, 1 s 제한): 754 ms | LIVELINESS lease 1 s: 753 ms |
| failover | 기본 기능 없음 (Binary Star 패턴 직접 구현) | OWNERSHIP EXCLUSIVE, lease 0.5 s: **종료 후 488 ms에 대기로 전환** |
| codec 500건 인코딩/디코딩 | struct 192 / 55 µs | 구조체 배열 3,051 / 3,038 µs, 배열 묶음 251 / 61 µs |
| Python 패키지 설치 | 모든 플랫폼 휠 | macOS(arm64·x86_64)·Windows·Linux x86_64 휠. **Linux ARM64는 소스 빌드 필요**. 휠의 `idlc`는 Linux에서 실행 즉시 종료 → 소스 빌드(23 s)로 해결 |

비교 기준값: 현재 Python 엔진은 WAO1 SURGE 60분을 헤드리스로 6.5 s에 돈다(3,600틱, 틱당 약 1.8 ms, 항적 최대 18개; Linux ARM64 VM 4코어, Python 3.10).

## 해석

* 두 미들웨어 모두 실시간 요구(1초에 1틱)를 세 자릿수 이상 여유로 만족한다.
* DDS의 lockstep이 느렸던 원인은 전송이 아니라 **Python 바인딩의 구조체 단위 직렬화**다(codec: 500건에 약 6 ms). 플롯을 필드별 배열로 묶으면 struct 패킹과 같은 수준이 된다. 코어(C++)에서는 직렬화가 C로 돈다.
* 결정적인 차이는 기능이다. 늦게 접속한 화면의 상태 복구, 프로세스 생존 감시, 주·대기 자동 전환이 DDS에는 QoS로 들어 있고 ZeroMQ에서는 직접 만들어야 한다. 셋 다 개편 계획의 완료 기준(0단계 화면 복구, 3단계 이중화)에 해당한다.
* DDS의 비용: 라이브러리가 무겁고, Linux ARM64용 Python 휠이 없고, 폐쇄망에서는 탐색(discovery) 설정(유니캐스트 피어 지정 등)이 필요하다.

## 한계

* 한 호스트 안에서만 쟀다. 여러 호스트·실제 네트워크에서는 0-2 이후 다시 잰다.
* Python 바인딩만 쟀다. C++ 측정은 1단계에서 한다.
* Fast DDS 등 다른 DDS 구현은 시험하지 않았다. 같은 OMG 표준이라 IDL·QoS 설계는 그대로 옮길 수 있다.
