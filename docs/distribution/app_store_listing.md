# App Store 등록 자료 (초안)

App Store Connect에 그대로 옮겨 쓸 수 있게 길이 제한에 맞춘 초안이다. 가격, 판매 국가, 최종 이름은 계정 보유자가 정한다.

## 기본 정보

| 항목 | 값 |
|---|---|
| 이름 (30자) | ATC Simulator — 이미 쓰이고 있으면: `WAO 관제 훈련`, `MCRC WAO Trainer` |
| 부제 (30자) | 무기배정통제 훈련 시뮬레이터 / Weapons assignment training |
| 번들 ID | io.github.zoyhanee.atcsimulator |
| SKU | atcsimulator-macos |
| 기본 언어 | 한국어 |
| 1차 분류 | 게임 > 시뮬레이션 |
| 2차 분류 | 교육 |
| 저작권 | 2026 (계정 보유자 이름) |
| 지원 URL | https://github.com/zoyhanee/atc-simulator (또는 별도 페이지) |
| 개인정보 처리방침 URL | `privacy_policy.md`를 게시한 주소 (예: GitHub Pages) |

## 홍보 문구 (170자)

전투기 쏘티를 MOA로 보내고, 민항기와 분리하고, 무장통제에 인계하세요. 실제 공역 위에서 돌아가는 MCRC 무기배정통제(WAO) 훈련 시뮬레이터입니다.

## 설명 (한국어)

ATC Simulator는 MCRC 무기배정통제관(WAO)의 일을 연습하는 훈련 시뮬레이터입니다.

• 실제 한반도 공역: KADIZ, 비행정보구역, 관제권, MOA와 항로가 지도에 그려집니다.
• 다섯 개 WAO 포지션과 난이도: 교육·보통·어려움·최대 난이도로 하루 비행 계획을 자동으로 만들고, 비행계획 편집기에서 편조와 이륙 시각을 고칠 수 있습니다.
• 관제 지시: 방위·고도·속도 지시, MOA 직행, 체공, 무장통제 인계와 MOA 재배정.
• 레이더처럼 보이는 화면: 레이더 갱신 주기, 위치 오차, 속도 벡터와 항적 이력.
• 규칙 기반 AI WAO: 같은 상황을 AI가 어떻게 처리하는지 켜고 끄며 비교할 수 있습니다.
• 민항기: 시나리오 민항기, 또는 실시간 ADS-B(adsb.lol, 인터넷 연결 시 선택).
• 세션 기록: 훈련 세션은 이 Mac에만 저장되고, 개인정보는 수집하지 않습니다.

훈련과 학습용입니다. 실제 관제나 비행에 쓰지 마세요.

## Description (English)

ATC Simulator is a training simulator for the MCRC weapons assignment officer (WAO).

• Real Korean airspace: KADIZ, FIR, control zones, MOAs and routes on the scope.
• Five WAO positions and four difficulty levels: a day flight plan is generated for you, and the plan editor lets you change formations and take-off times.
• Controller instructions: heading, altitude, speed, direct to MOA, hold, hand-off to weapons control and MOA reassignment.
• A radar-like picture: scan rates, position errors, speed vectors and track history.
• A rule-based AI WAO you can switch on to compare how it handles the same traffic.
• Civil traffic: scripted, or live ADS-B from adsb.lol when you choose it (internet needed).
• Session logs stay on your Mac. No personal data is collected.

For training and study only. Not for real air traffic control or flight.

## 키워드 (100자, 쉼표로)

관제,ATC,레이더,공군,MCRC,WAO,전투기,시뮬레이터,항공,훈련,air traffic control,radar,KADIZ

## 심사 메모 (App Review에 보내는 설명)

- No sign-in or account is needed.
- On first start a help screen explains the controls (F1 shows it again). Close it, then on the session setup screen press NEXT: FLIGHT PLAN, then CONFIRM & START. Space pauses and runs, the mouse wheel zooms, a click selects an aircraft.
- The app works fully offline. The only network use is optional: "LIVE ADS-B" on the setup screen (or the TRAFFIC button) fetches public aircraft positions and routes from api.adsb.lol over HTTPS. If that service is unreachable, the app shows the feed as stale and keeps running.
- Session logs, flight plans and settings are written only inside the app's container.

## 연령 등급 설문 (예상 답)

모든 항목 "없음": 폭력(만화·현실), 성적 내용, 욕설, 공포, 약물, 도박, 의료 정보, 무제한 웹 접근 없음. 전투기는 훈련 비행만 하고 교전 장면은 없다. 예상 등급 4+.

## 개인정보 (App Privacy)

* 데이터 수집: **수집하지 않음** (Data Not Collected).
* 추적: 하지 않음.
* 근거: 계정, 분석, 광고, 오류 전송이 없다. 세션 기록·비행계획·설정은 기기 안에만 있다. LIVE ADS-B를 고르면 adsb.lol에 지역 조회와 보이는 민항기의 호출부호·위치(항로 조회)만 보내고 사용자 정보는 보내지 않는다.

## 스크린샷

`python -m tools.macos.store_screenshots` (Mac에서, 1440x900): 세션 설정, WAO1 진행 중(AI WAO), 비행계획 편집기, WAO6 어려움, KADIZ 전체.
