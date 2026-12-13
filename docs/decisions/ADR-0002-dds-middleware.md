# ADR-0002 프로세스 간 통신: DDS(Eclipse Cyclone DDS) + OMG IDL

* 상태: **채택** (2026-12-13, 사용자 승인)
* 날짜: 2026-12-13
* 근거: [미들웨어 비교 시험](../../spikes/middleware/README.md), [메시지 계약](../../interfaces/README.md)
* 관련: [20. 시스템 구조 개편 계획](../architecture/20_system_reform.md) 미결 O1·O2

## 배경

개편 후에는 운용 코어(C++), 관제 화면(Qt), 시뮬레이터·AI 에이전트(Python)가 별도 프로세스로 돈다. 이들이 주고받는 메시지의 전송 수단과 정의 방식을 정해야 한다. 필요한 성질은 다음과 같다.

* C++와 Python이 같은 정의에서 생성한 타입을 쓴다.
* 화면이 늦게 접속하거나 재시작해도 현재 상태를 바로 받는다 (0단계 완료 기준).
* 프로세스가 죽은 것을 빠르게 안다.
* 주·대기 코어 자동 전환이 된다 (3단계).
* 결정적 lockstep 리플레이가 빠르다.

## 결정

1. 전송은 **DDS, 구현은 Eclipse Cyclone DDS**(라이선스 EPL-2.0 또는 BSD-3-Clause)를 쓴다.
2. 메시지는 **OMG IDL**(`interfaces/atc.idl`, 모듈 `atc::v1`)에 정의하고 C++·Python 코드를 생성한다.
3. 메시지 설계 규칙:
   * 대량 메시지(플롯·ADS-B·시스템 항적)는 틱마다 한 메시지, 필드별 배열(structure of arrays)
   * 상태(스트립·MOA·STCA·명령)는 키 인스턴스 + TRANSIENT_LOCAL
   * 모든 타입 `@appendable`, 필드는 끝에만 추가
   * 실제값(GroundTruth)·항공기 UUID는 싣지 않음
4. 생존 감시는 LIVELINESS, 이중화는 OWNERSHIP EXCLUSIVE + 강도로 구현한다.

## 검토한 대안

| 대안 | 장점 | 채택하지 않은 이유 |
|---|---|---|
| ZeroMQ + FlatBuffers/Protobuf | 가볍고 빠름, 모든 플랫폼 휠, 단순 | 상태 복구(스냅샷)·생존 감시·주대기 전환을 직접 구현해야 함. 비교 시험에서 그냥 구독한 늦은 화면은 MOA 40개 중 0개를 받음 |
| gRPC | 요청·응답에 강함, 타입 생성 | 발행·구독(여러 화면에 같은 항적 배포)과 상태 유지가 기본 모델이 아님 |
| Fast DDS | 같은 OMG 표준, Python 바인딩 있음 | 시험하지 않음. 필요하면 IDL·QoS 설계를 그대로 옮길 수 있음 |

## 결과

* 좋은 점: 화면 복구·생존 감시·이중화를 QoS 설정으로 얻는다(시험: 상태 40개 24 ms 복구, 종료 감지 약 0.75 s, 주대기 전환 약 0.5 s). C++·Python이 같은 IDL에서 생성한 타입을 쓴다.
* 부담:
  * Python 바인딩은 구조체 단위 직렬화가 느리다(500건 약 6 ms). 대량 메시지를 배열 묶음으로 설계해 해결한다(약 0.3 ms).
  * Linux ARM64용 Python 휠이 없다. pip 휠에 든 `idlc`는 Linux에서 실행되지 않아 소스 빌드가 필요하다(`interfaces/generate.sh` 참고).
  * 폐쇄망에서는 탐색(discovery) 설정이 필요하다(멀티캐스트 허용 여부, 유니캐스트 피어). 0-2에서 설정 파일을 만든다.
  * DDS 순서 보장은 같은 송신자·같은 토픽 안에서만이므로, lockstep에서는 틱 번호로 입력 완결을 확인한다.
