# Mac App Store 배포 — 데스크톱 앱 (훈련판)

* 상태: 앱 묶음·서명·제출 자료 준비 완료, Mac에서 빌드 확인과 계정 단계 남음
* 날짜: 2026-12-20
* 브랜치: `app/macos-store` (기준 `refactor/phase0-split` f71cc00)

## 1. 목표와 결정

지금 Python/pygame 관제 화면을 **Mac App Store에 올릴 수 있는 앱**으로 묶는다. ADR-0001의 C++/Qt 이식(1·2단계)과는 별개인 *훈련판*이다. Qt 화면이 나오면 같은 번들 ID로 그 앱을 다음 버전으로 올릴 수 있다.

| 결정 | 고른 것 | 이유 |
|---|---|---|
| 첫 플랫폼 | Mac App Store | 지금 화면이 Mac에서 도는 pygame. iPhone·iPad는 화면을 새로 만들어야 함 |
| 앱 묶기 | Briefcase (`pyproject.toml`) + 직접 쓴 App Store 서명 스크립트 | Briefcase가 서명 가능한 Python 프레임워크와 universal(arm64+x86_64) 묶음을 만듦. App Store 전용 단계(프로비저닝 프로파일, 팀 식별자, `productbuild --component`)는 Briefcase 문서에 없어 `tools/macos/appstore.py`로 따로 함 |
| 프로세스 | 한 프로세스, 프로세스 내 버스 | 샌드박스 앱이 다른 프로세스를 띄우거나 DDS 소켓을 열면 심사 설명이 필요한 권한이 늘어남. 훈련 세션에는 필요 없음. `--remote`, `--spawn-sim`은 앱에서 거부 |
| 쓰는 곳 | 앱 데이터 폴더 하나 (`ATC_SIM_DATA_DIR`) | 앱의 작업 폴더는 `/`이고 샌드박스는 컨테이너 밖에 못 씀. 소스 트리 실행은 그대로 `logs/`, `plans/` |
| 실시간 ADS-B | 선택 기능으로 유지 (기본 SIM), 권한은 나가는 연결만 | adsb.lol API 저장소가 2026-11-19 보관(archived)됐고 앞으로 API 키를 요구한다고 적혀 있음. 앱은 네트워크 없이 완전히 동작해야 함 |
| 번들 ID | `io.github.zoyhanee.atcsimulator` | 저장소 주인의 GitHub Pages 도메인을 뒤집은 것. 계정 이름이 다르면 `pyproject.toml`의 `bundle` 한 줄만 바꿈 |
| 분류 | 게임 > 시뮬레이션 (`public.app-category.simulation-games`) | README가 시뮬레이션 게임으로 소개함. 교육으로 바꾸려면 Info.plist 값 하나와 App Store Connect 선택 |
| 버전 | 1.0.0 (`atcsimulator.__version__` = `pyproject.toml`) | 도움말 화면이 같은 값을 보여 줌 |

## 2. 앱스토어 요건과 이번 변경

| 요건 | 이전 | 이번 변경 |
|---|---|---|
| App Sandbox 필수 | 작업 폴더의 `logs/`(세션 기록), `plans/`(비행계획)에 씀 | 앱은 `~/Library/Application Support/ATC Simulator`(샌드박스에선 컨테이너 안)에 `sessions/`, `plans/`, `display.json`, `app_state.json`, `crashes/`를 씀 (`userdata`, `atcsimulator.launch`) |
| 번들 밖 코드 실행·다른 프로세스 금지 | 콘솔이 `python -m sim`을 띄울 수 있음 | 앱은 한 프로세스만: 다른 프로세스를 띄우는 옵션(`--remote`, `--spawn-sim`)을 앱이 거부하고, 시험이 그 거부를 확인. 번들 안 다른 실행 파일은 샌드박스 상속으로 서명 |
| 서명 안의 파일을 바꾸지 않기 | 실행 중 `.pyc`를 코드 옆에 씀 | 앱은 `.pyc`를 쓰지 않음 (Briefcase 실행기 + `sys.dont_write_bytecode`) |
| 공개하지 않는 자료 | `operations/data/radar_sites.local.json`(실제 레이더 사이트), `operations/data/source/`는 git 밖에만 있음 | Briefcase가 앱에 넣지 않도록 `cleanup_paths`에 넣고, `appstore.py verify`가 남아 있으면 거부 |
| 개인정보 매니페스트 | 없음 | `tools/macos/PrivacyInfo.xcprivacy`: 추적 없음, 수집 없음, 사유 API는 파일 시각(C617.1)·부팅 시각(35F9.1)·사용자 기본값(CA92.1). 업로드 전 빌드 파일에서 `nm -u`로 확인 |
| 수출 규정(암호화) | — | `ITSAppUsesNonExemptEncryption = NO` (HTTPS만 씀) |
| 아이콘 | 없음 | `atcsimulator/resources/atcsimulator.icns` (`python -m tools.macos.make_icon`) |
| 첫 실행 안내 | 조작법은 소스 주석에만 있음 | F1 도움말(조작법, 자료 출처, 개인정보 안내). 앱은 처음 켤 때 한 번 보여 줌 |
| 오류 기록 | 터미널에만 나옴 | 앱이 멈춘 오류는 데이터 폴더 `crashes/`에 남김 |
| 테스트 코드 | — | 앱 묶음에서 뺌 |

## 3. 앱의 구성

* `python -m atcsimulator`: 앱이 실행하는 것. 데이터 폴더를 정하고 작업 폴더로 삼은 뒤, 프로세스 내 버스로 `ui.app.main(first_run_help=True)`를 부른다.
* `userdata`: `ATC_SIM_DATA_DIR`가 있으면 모든 사용자 파일이 그 아래로 간다. 없으면 이전과 같다(골든 비교 영향 없음).
* `ui/help_screen.py`: F1 도움말. 상단 바 오른쪽 `F1 HELP` 버튼.
* `ui.app --size WxH`: 창 크기 (스토어 스크린샷용).

## 4. Mac에서 빌드하기

준비 (한 번):

```bash
xcode-select --install                      # 명령줄 도구 (codesign, productbuild, lipo)
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt briefcase pillow
```

계정 없이 샌드박스 확인 (임시 서명, 앱을 한 번 띄워 화면 저장과 세션 기록이 컨테이너 안에 생기는지 봄):

```bash
python -m tools.macos.appstore check-sandbox
open "build/atcsimulator/macos/app/ATC Simulator.app"     # 직접 써 보기
```

App Store 제출 패키지 (계정 준비 후):

```bash
python -m tools.macos.appstore build \
    --team-id ABCDE12345 \
    --app-identity "Apple Distribution: 이름 (ABCDE12345)" \
    --installer-identity "3rd Party Mac Developer Installer: 이름 (ABCDE12345)" \
    --profile ~/Downloads/ATC_Simulator_Mac_App_Store.provisionprofile
# -> dist/ATC-Simulator-1.0.0.pkg (Transporter로 올림)
```

스토어 스크린샷 (Mac 글꼴로 찍어야 함): `python -m tools.macos.store_screenshots` → `dist/screenshots/`.

## 5. 계정 보유자가 할 일

1. Apple Developer Program 가입 (연회비 있음).
2. Certificates, Identifiers & Profiles에서: App ID `io.github.zoyhanee.atcsimulator`(macOS), 인증서 *Apple Distribution*과 *Mac Installer Distribution*, *Mac App Store* 프로비저닝 프로파일.
3. App Store Connect에서 새 macOS 앱 등록 (이름, 번들 ID, SKU), 개인정보 처리방침 URL과 지원 URL 입력, 연령 등급·개인정보 설문(`app_store_listing.md`).
4. `appstore.py build`로 만든 패키지를 Transporter로 업로드, 빌드 선택 후 심사 제출.

## 6. 남은 위험과 확인할 것

* **공개해도 되는 자료인지**: 기지, 비행단, MOA 이름, WAO 절차가 앱에 들어간다. 저장소는 이미 공개지만, 앱스토어 게시 전에 공개 자료만 쓰였는지 한 번 더 확인할 것. 실제 레이더 사이트 자료는 앱에서 빠진다.
* **adsb.lol**: API가 바뀌거나 키를 요구하면 LIVE ADS-B만 안 된다 (SIM은 그대로). ODbL 출처 표시는 화면과 도움말에 있다.
* **Mac에서만 볼 수 있는 것**: Briefcase 묶음 생성, universal 병합, 서명, 샌드박스 실행(`check-sandbox`), 글꼴. 클라우드(Linux)에서는 같은 폴더 구성으로 앱을 돌리는 시험과 서명 순서·명령 시험만 했다.
* **한 아키텍처만 있는 라이브러리**: pygame 2.6.1의 `libmodplug.1.dylib`은 Apple 칩(arm64)용만 있다. arm64 `libSDL2_mixer`만 이것을 링크하고, Intel(x86_64) 쪽은 링크하지 않고 실행 중에 열어 보기만 한다(없으면 MOD 음악만 못 틂, 이 앱은 소리를 쓰지 않음). 그래서 `verify`는 어떤 슬라이스가 링크하는데 그 아키텍처가 빠진 경우만 문제로 본다 (2026-12-24 Mac 확인에서 나온 유일한 지적). App Store가 x86_64가 빠진 중첩 라이브러리를 거절한다는 규정이나 사례는 찾지 못했다 (거절 사례는 i386 같은 허용되지 않는 아키텍처). 업로드에서 거절되면 x86_64 슬라이스를 만들거나 그 파일과 mixer를 빼는 쪽으로 간다.
* **Retina 화면**: pygame 창은 고해상도 모드를 쓰지 않아 Retina에서 약간 흐리다. 심사 거절 사유는 아니지만 품질 개선 거리.
* **세션 기록 크기**: 60분 세션 하나가 약 8 MB. 자동으로 지우지 않는다 (AI 학습 자료). 앱 안에서 기록을 내보내거나 지우는 기능은 다음 버전 후보 (샌드박스에선 파일 선택 창 권한이 추가로 필요).
* **라이선스**: `pyproject.toml`에 `LicenseRef-Proprietary`로 두었다. 저장소에 LICENSE가 없으니 정하면 맞춘다.
* **앱 이름**: "ATC Simulator"가 App Store에서 이미 쓰이면 등록할 때 다른 이름이 필요하다 (`app_store_listing.md`의 대안).
