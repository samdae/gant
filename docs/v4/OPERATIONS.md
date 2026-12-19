# GANT v4 Windows 배포

[공개 리포트](https://lab.daehun.app/v4/#/reports)는 현재 발행된 연구와 모의매매 기록을 읽는 Liquid Glass UI다. 이 브랜치의 화면·설치·배포 방식을 바꾸면 이 문서와 [화면 설계](../../DESIGN.md)를 같은 변경에 갱신한다.

| 구성 | 위치 및 책임 |
|---|---|
| 소스 | Windows의 `C:\Users\samda\dev\TradingAgents-V4`, 브랜치 `codex/gant-v4` |
| 화면 서버 | Node.js 기본 HTTP, `127.0.0.1:8035/v4/`, 정적 화면·설치 파일 및 최근 판단 비교 조회 |
| 게시 디렉터리 | `%LOCALAPPDATA%\TradingAgentsV4\web`, 현재 릴리스는 `current` 한 줄 |
| 자동 기동 | Windows 작업 스케줄러의 `TradingAgents V4 Preview`, 현재 사용자 로그인 시 실행 |
| 공개 입구 | `lab.daehun.app`의 루트에서 `/v4/`로 이동하며 UI를 8035에서 제공한다. |
| 관리자 입구 | `check.daehun.app`은 Cloudflare Access 인증 후 8014로 연결된다. |
| 연구·매매 원본 | 같은 호스트의 `/api/`, `/workspace-api/`, `/public-api/` 조회는 기존 공개 서버 8025. 내부 8024가 v2 발행 기록과 v3 출처 보관소를 조회한다. v2의 8014가 예약·가상매매를 실행한다. |

## 빌드와 게시

Windows PowerShell에서 v4 체크아웃으로 이동한다. Git, Node.js 22 이상과 npm을 사용한다. 이 화면 배포에 Python 환경, DB 초기화 및 운영 계정 인증 정보는 필요하지 않다.

~~~powershell
Set-Location C:/Users/samda/dev/TradingAgents-V4
npm --prefix apps/web ci
npm --prefix apps/web run check
Push-Location apps/web
try {
    $specs = (Get-ChildItem tests -Filter '*.test.mjs').FullName
    node --test $specs
    if ($LASTEXITCODE -ne 0) { throw 'v4 tests failed' }
} finally { Pop-Location }
npm --prefix apps/web run build:v4
if ($LASTEXITCODE -ne 0) { throw 'v4 build failed' }

$current = Join-Path $env:LOCALAPPDATA 'TradingAgentsV4/web/current'
if (Test-Path -LiteralPath $current) { Get-Content -LiteralPath $current }
node scripts/v4-preview.mjs publish apps/web/dist
if ($LASTEXITCODE -ne 0) { throw 'v4 publish failed' }
.\scripts\start-v4-preview.ps1 -RegisterAtLogon
~~~

`build:v4`는 공개 전용 메타태그와 `/v4/` 경로를 넣고 API는 같은 도메인의 루트로 연결한다. 배포 명령은 정적 파일, 설치 앱 설정, 실제 번들의 존재를 확인한 뒤 릴리스 ID를 출력한다. 모든 파일을 준비한 후 현재 릴리스를 원자적으로 교체한다. 이미 열린 탭이 사용하는 이전 해시 자산도 유지한다. 다음 화면 배포부터는 게시만 해도 실행 중인 서버에 바로 반영된다.

최초 기동 시 현재 Windows 사용자에게 로그인 작업을 만든다. 충돌하는 8035 포트의 프로그램이나 다른 명령이 연결된 같은 이름의 작업은 중단하지 않는다. 정상 종료 뒤 수동 기동에는 `.\scripts\start-v4-preview.ps1`을 사용한다. 정적 서버 코드 자체가 바뀌면 등록된 작업의 실행 명령을 확인한 뒤 해당 작업만 재시작한다.

~~~powershell
(Get-ScheduledTask -TaskName 'TradingAgents V4 Preview').Actions | Select-Object Execute,Arguments
Stop-ScheduledTask -TaskName 'TradingAgents V4 Preview'
Get-NetTCPConnection -State Listen -LocalPort 8035 -ErrorAction SilentlyContinue
.\scripts\start-v4-preview.ps1
~~~

Windows가 예약 작업의 PowerShell만 종료하는 경우 이전 Node 프로세스가 8035에서 계속 응답할 수 있다. 이때는 위의 재기동 명령을 실행하기 전에 남은 리스너가 정확히 이 v4 체크아웃의 프로세스인지 확인한 뒤 해당 PID만 종료한다.

~~~powershell
$listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -State Listen -LocalPort 8035 -ErrorAction SilentlyContinue
if ($listener) {
    $owner = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $listener.OwningProcess)
    $scriptPath = (Resolve-Path .\scripts\v4-preview.mjs).Path
    if ($owner.Name -ne 'node.exe' -or $owner.CommandLine -notmatch ([regex]::Escape($scriptPath) + '"?\s+serve\s*$')) {
        throw 'Unexpected v4 listener'
    }
    Stop-Process -Id $owner.ProcessId -ErrorAction Stop
}
.\scripts\start-v4-preview.ps1
~~~

## 판단 변화 조회

리포트 첫 화면의 `GET /v4/data/report-pulse`는 8035에서 처리한다. 같은 종목의 이번 회차와 바로 앞 회차를 읽고 발행 시각, 회차 ID, 저장된 판단과 이번 최종 판단의 짧은 발췌문을 제공한다. 가상 체결 내역과 확률 예측은 각자의 상세 화면에서 조회한다.

Windows 뷰어는 고정된 주소 `127.0.0.1:8025`의 공개 리포트 목록과 종목별 최근 두 회차만 조회한다. 일반 상태에서는 5분간 한 번 만든 응답을 재사용하고, 변경이 없는 종목의 비교 결과도 재사용한다. 회차 자료가 일치하지 않거나 일부 읽기에 실패하면 해당 종목을 다시 조회할 수 있도록 비교 불가 상태로 반환한다. 시간이나 결정값이 비어 있는 자료는 방향이 바뀐 것으로 계산하지 않는다.

릴리스에서 `scripts/v4-preview.mjs` 또는 `scripts/v4-report-pulse.mjs`가 바뀌면 8035의 실행 파일·작업 소유자를 먼저 확인하고 위 절차로 v4 작업을 다시 기동한다. 연동 확인은 새 자료를 먼저 제공한 뒤 번들을 게시하는 순서로 진행한다. `/v4/data/report-pulse`의 티커·두 리포트 ID를 `/workspace-api/reports?ticker=WMT&limit=2` 등으로 대조하고, 화면에서 최신 회차의 링크를 눌러 같은 ID인지 확인한다. 8025는 조회에 사용하며 예약 실행과 DB 권한은 v2의 기존 설정을 따른다.

## 소급 분석 조회

운영자 실행과 결과 내보내기는 Windows `TradingAgents-ForecastLab`의 `docs/forecast-lab/REPLAY.md`를 따른다. 8035의 v4 뷰어는 같은 Windows 계정의 `%LOCALAPPDATA%\TradingAgentsForecastLab\replays\public.json`만 읽는다. 파일이 바뀌면 다음 조회에 반영된다. 뷰어에서 재분석이나 매매를 실행할 수 없다.

- `GET /v4/data/replays`는 티커, 작업 ID, 회차, 거래일만 담은 배열을 최근 거래일 순으로 반환한다. `GET /v4/data/replays?ticker=WMT`는 해당 종목의 공개 분석과 시각, 인용된 HTTPS 기사, 소급 모의계좌의 결과도 반환한다. 두 응답 모두 `Cache-Control: no-store`를 사용한다.
- 빈 배열은 공개된 결과가 없는 상태다. 503이면 내보낸 파일의 경로와 형식, 현재 사용자의 읽기 권한을 확인한다. 원본 모델 입력이나 내부 오류를 브라우저로 전달하지 않는다.
- `scripts/v4-replays.mjs` 또는 `scripts/v4-preview.mjs`가 바뀌면 위 절차로 8035 작업을 다시 기동한다. 두 조회가 정상인지 확인한 뒤 번들을 게시한다. [월마트 14회차 소급 분석](https://lab.daehun.app/v4/#/reports/wmt?replay=1753)에서 거래일과 원래 작업 시각, 재분석 시각을 대조하고, 정규 리포트의 최신 판단과 회차 수에는 소급 기록이 포함되지 않는지 점검한다. 종목과 작업 ID가 어긋난 링크에서는 다른 회차나 정규 리포트를 대신 열지 않는다.

## 예측 성과 해설 배포

해설을 작성하고 보관하는 곳은 Windows `TradingAgents-ForecastLab`의 연구 워커와 `forecast_lab_research` DB다. v4 화면 서버는 `GET /v4/data/performance-commentary?market=all`에서 8014의 `GET /api/performance-commentary?market=all`을 읽는다. `kr`와 `us`도 같은 방식으로 조회한다. 원본 자료와 직전 해설을 담은 모델 입력은 운영 워커에 둔다.

백엔드 변경 시 먼저 8014의 연구·모의매매 워커가 유휴인지 확인하고 해당 체크아웃의 운영 절차로 재기동한다. 이어서 8035의 새 조회 경로를 기동하고 검증한 v4 번들을 게시한다. 처음에는 기존 채점 결과의 해설을 작성하는 시간이 필요하다. 공개 화면에서 세 시장의 반영 건수와 기준 시각을 원본과 대조하고, 기간을 지정했을 때 해당 조건의 세부 통계를 확인한다. 같은 시장을 다시 열었을 때 생성 시각은 새 채점에 따른 발행이 있을 때만 달라진다.

## 연구 탐색과 기본 사례 확인

모바일과 데스크톱에서 ‘연구’ 탭을 눌러 ‘예측 성과’(`#/results`)가 열리는지 확인한다. 전체 메뉴에서 ‘연구 사례’(`#/research`)를 열면 같은 이름의 화면 제목과 기본 사례를 볼 수 있다. 회차 링크(`#/research/<id>`)를 열면 지정한 사례가 표시되며 ‘연구’ 탭은 계속 선택된 상태다.

‘연구 사례’는 `GET /v4/data/research-pick`으로 기본 사례를 조회한다. 8035가 8025의 공개 사례 목록과 채점된 상세를 읽는다. `market`, `from_date`, `to_date`는 선택창과 같은 시장·관측일 조건이다. 선정 모듈을 변경한 배포에서는 위의 8035 재기동 절차를 거친 뒤 정적 번들을 게시한다. 배포 검증 시 전체와 `?market=kr` 각각에서 선택된 ID의 `/api/cases/<id>`를 열어 두 방법의 발행 확률, 만기 시각, 실제 결과를 대조한다.

사례 요약 목록은 뷰어가 페이지 단위로 조회해 5분간 공유한다. 같은 검증일에 확률 차이가 같으면 단일·기억 비교를 먼저 고르고, 그다음에는 큰 사례 ID를 고른다. 기억 비교에는 같은 모델로 발행했고 제공한 과거 사례가 기록된 회차를 사용한다. 상세 조회가 일시적으로 실패하면 503을 반환하고 화면에 재시도를 제공한다.

## 터널 라우팅

Windows 터널 구성은 `%LOCALAPPDATA%\TradingAgentsDeploy\tunnel.yml`에 있다. 첫 규칙은 관리자 전용 `check.daehun.app`을 8014로 연결한다. Cloudflare Access 앱과 일치하는 팀·audience 값으로 `originRequest.access.required: true`를 적용한다. 그 뒤 공개 호스트의 두 규칙을 아래 순서로 적용하고, 마지막에 `http_status:404`를 둔다.

~~~yaml
  - hostname: lab.daehun.app
    path: '^/((api|public-api|workspace-api)/.*|(healthz|ready)/?)$'
    service: http://127.0.0.1:8025
  - hostname: lab.daehun.app
    service: http://127.0.0.1:8035
~~~

원본 데이터·계좌·개인용 콘솔의 기동과 백업은 [v3 운영 문서](../v3/OPERATIONS.md)에 연결된 절차를 사용한다. v4 화면 업데이트는 이 서비스들을 재기동하지 않는다.

재부팅 후 Windows 사용자 로그인으로 `TradingAgents Forecast Lab`, `TradingAgents V3 Preview`, `TradingAgents V4 Preview`, `TradingAgents Public Tunnel`이 자동 기동한다. 복구할 때는 8014와 8025의 `/ready`, 8035의 `/v4/`를 먼저 확인하고 응답이 없는 서비스의 등록 작업부터 실행한다. 외부에서는 메인 주소의 307 응답과 최종 리포트·연구 사례 상세 조회를 확인한다.

터널 규칙을 바꿀 때는 같은 디렉터리에 설정 사본을 만들고 `cloudflared tunnel --config <후보파일> ingress validate`와 `ingress rule <URL>`로 공개·관리자 경로를 대조한다. 적용은 이 설정 파일로 실행 중인 커넥터만 교체하고 등록 작업 `TradingAgents Public Tunnel`을 실행한다. 복구 시 현재 Cloudflare DNS·Access 앱 호스트·원본 audience가 설정 사본과 일치하는지 먼저 대조한다. 2026-11-28의 `tunnel-before-v4-only-20261128-234039.yml`은 도메인 개편 전의 역사적 사본이다.

## 화면과 설치 확인

공개 호스트의 `/favicon.svg`와 `/icon.svg`는 활성 v4 파비콘을, `/favicon.ico`는 같은 릴리스의 192px PNG를 제공한다. `/apple-touch-icon.png`와 `/apple-touch-icon-precomposed.png`는 활성 Apple touch 아이콘을 제공한다.

공개 v4 로고 원본은 `apps/web/v4-pwa/favicon.svg`다. 설치 아이콘을 바꿀 때는 같은 폴더의 일반·마스크형 PNG와 Apple touch PNG를 다시 내고 `gant.webmanifest`의 네 아이콘 주소에 새 버전을 붙인다. 흑요석 G의 아이콘 버전은 `?v=obsidian02`다. 헤더, 파비콘, Apple touch, 시황 공유 카드도 이 버전을 사용한다. 매니페스트 주소와 앱 ID는 유지해야 기존 설치 앱이 아이콘 변경을 감지할 수 있다.

분석이 돌고 있을 때 대시보드의 대기 건수를 공개 `/workspace-api/queue?scope=schedules`의 `pending` 목록 길이와 대조한다. 화면의 총계는 완료·실행 중·대기·건너뜀·실패의 합이다. 예약 보기의 대기열도 같은 분석 목록을 사용한다. 작업이 다음 종목으로 넘어가는 시각에는 두 조회 사이에 수치가 바뀔 수 있다.

순차 배포에서는 먼저 8024·8025의 조회 서버를 갱신한 뒤 v4 화면을 게시한다. 8014가 이전 버전이면 화면은 일정별 회차, 같은 다음 실행 시각의 종목 목록, 현재 대기열이 서로 일치하는 배치에서 대기 수를 보완한다. 자료가 어긋나면 집계 확인이 필요하다고 표시한다. 8014 교체 후 `schedules/summary`에 `"pending_source":"queue"`가 오면 화면은 해당 집계를 그대로 쓴다.

1. 로컬 정적 서버의 `/v4/`와 `/v4/gant.webmanifest`가 200인지 확인한다. 공개 주소에서는 리포트 목록과 회사별 회차·뉴스 출처를 열고, 개발자 도구에서 조회 요청이 같은 출처의 루트 API로 가는지 확인한다. 8035만 단독 열면 원본 API는 제공되지 않는다.
2. 공개 v4의 매니페스트 `id`, `scope`는 `/v4/`, 시작 URL은 `/v4/#/dashboard`다. 기본 주소와 설치 시작 URL에서 대시보드 제목 아래에 인사이트와 컬럼인사이트 카드가 차례로 표시되는지 확인한다. 매니페스트의 `name`, `short_name`은 모두 `GANT`다. 명시적으로 연 `#/reports`와 개별 글 링크는 각각 지정된 화면을 연다. 네 가지 일반·마스크형 아이콘과 Apple touch 아이콘을 열 수 있어야 한다. `/v4/gant-sw.js`의 `Service-Worker-Allowed`는 `/v4/`이며 루트에서 설치한 v3와 별도의 앱이다.
   HTML의 `theme-color`, 매니페스트의 `theme_color`와 `background_color`는 모두 `#000000`이다. 스크롤한 리포트에서 전체 메뉴를 열고, 연구 사례의 시장 목록과 날짜 달력도 열어 글래스 표면을 확인한다. 투명도 줄이기 환경에서는 같은 창들이 불투명한 검정 표면으로 표시된다.
3. 인증 없이 `https://lab.daehun.app/`에서 v4를 읽을 수 있고 `https://check.daehun.app/`은 비로그인 요청을 Cloudflare Access 로그인으로 보내는지 확인한다. 공개 호스트의 `/#/research`와 `/research/?case=<사례 ID>`가 해당 화면으로 이동하는지 확인한다. 원본 준비 상태는 `http://127.0.0.1:8025/ready`를 조회한다. 로컬 개발 서버는 `npm --prefix apps/web run dev:v4 -- --host 127.0.0.1`로 열고 표시된 주소의 `/v4/`에 접속한다.

## 이전 화면 복구

게시 전 기록해 둔 이전 릴리스 ID 또는 `%LOCALAPPDATA%\TradingAgentsV4\web\releases`의 보관된 ID를 사용한다.

~~~powershell
node scripts/v4-preview.mjs activate <이전-64자리-릴리스-ID>
~~~

복구 명령은 해당 릴리스가 참조하는 JS·CSS를 확인한 뒤 활성 포인터를 교체한다. 공개 주소에서 기존 회차·탭과 설치 앱의 시작 화면을 다시 확인한다.

## 최초 배포 검증

2026년 11월 27일 배포한 버전은 `gant-v4-preview.1`이다. 빌드의 정적 릴리스 ID는 `ff3b1176488dabe391e7cd1dd7892ec35e0c572740814e7bb347113dc3fbac69`다. 공개 주소에서 JS·CSS와 설치 파일 8개의 바이트를 로컬 배포본과 대조했고, v2 메인과 v3 루트의 기존 JS·CSS도 확인했다.

Chromium에서 320·393·768·1440px로 실제 공개 데이터가 있는 화면 16개를 검사했다. 외부 URL에서는 393·1440px에서 같은 16개 화면을 다시 열었고, WebKit에서도 393px로 리포트·상세·연구·대시보드·포트폴리오의 표시를 확인했다. 월마트 검색 및 회차 열람, 출처 펼침, 엔비디아 차트 전환과 가격 표, 사례 선택, 설치 범위, 키보드와 메뉴 터치도 확인했다. Python 회귀 167개와 Node 테스트 10개가 통과했고 Svelte 진단의 오류·경고는 0개였다.

## 두 번째 배포 검증

2026년 11월 27일 `gant-v4-preview.2`의 정적 릴리스 `cd775e4c0d4efb78ad37431eb942dd831a6eb07cffe0b6659e32aaaf3d9358df`를 게시했다. 8035의 v4 작업을 다시 기동해 새 읽기 경로를 확인한 뒤 정적 릴리스를 전환했다. 공개 JS·CSS·설치 파일을 로컬 빌드와 바이트 단위로 대조했다. v2 메인과 v3 루트의 JS·CSS 참조도 이전 배포와 일치했다.

공개 비교 결과 24종목의 회차 ID와 판단을 각각 원본에서 확인했다. 직전 대비 변경은 8종목, 유지는 16종목이었다. 월마트의 직전 1276번과 최신 1300번, SK이노베이션의 직전 1284번과 최신 1308번을 확인했다. 이 수치는 배포 시점 기록이며 이후 회차 발행에 따라 달라진다.

공개 주소의 16개 화면을 393·1440px에서 열었고, 리포트는 Chromium 320·393·768·1440px 및 WebKit 393px에서 두 회차 조회를 점검했다. 종목 검색, 회차 변경, 출처, 예측·가격 차트, 기간 선택, 탐색, PWA 설치 범위를 확인했다. 비교 조회 장애는 별도 후보 환경에서 재현해 기존 디렉터리와 재시도 동작을 검증했다. Python 회귀 167개와 Node 테스트 16개가 통과했으며 Svelte 진단은 오류·경고 0개였다.

## 검정·비취 테마 배포

2026년 11월 27일 승인된 08번 검정·비취 테마를 `gant-v4-preview.3`으로 게시했다. 정적 릴리스 ID는 `e1db3a39e6d59b17f3557fb0470f5a197412ed5391fb0efd357790a2211decb2`다. 8035에서 실행 중인 뷰어의 정적 릴리스 포인터를 교체했다.

후보에서 320·393·768·1440px로 16개 화면을 확인했다. 공개 주소에서는 393·1440px의 같은 화면을 다시 열고 종목 검색, 발행 회차 전환, 출처 펼침, 차트·달력·설치 범위를 점검했다. Chromium과 WebKit에서 실제 메뉴와 선택창의 배경 흐림을 확인했고, Chromium에서 투명도 줄이기와 강제 색상도 확인했다. 공개 JS·CSS·설치 파일 8개가 후보 빌드와 일치했고, v2 메인과 v3 루트의 기존 번들 참조도 대조했다.

## 선택 영역 정렬

2026년 11월 27일 `gant-v4-preview.4`의 정적 릴리스 `b669aacbd4c94c5bce10f1614b11b1d7594237b0feb993b917b09fa925a05423`를 게시했다. 공개 v4의 18개 경로를 320·393·768·1440px에서 열어 화면 폭을 벗어나는 요소를 확인했다. 리포트의 양쪽 탭 전환, 포지션 상태 선택과 연구 상세 탭·차트는 Chromium 및 모바일 크기의 WebKit에서 확인했다.

다음 배포에서도 Chrome이 설치된 PC에서 아래 검사를 실행한다. 리포트와 포지션 화면에서 선택을 양 끝으로 바꿔 실제 칠해지는 면의 반경, 상하좌우 여백, 키보드 포커스를 측정한다. 마지막 인수에 후보 또는 공개 뷰어 주소를 넣는다.

~~~powershell
uv run --no-project --with playwright scripts/check-v4-segment-layout.py https://lab.daehun.app/v4/
~~~

## 공개 진입점 통합

2026년 11월 28일 서버 버전 `gant-v4-preview.5`로 세 공개 호스트의 진입점을 통합했다. 정적 화면은 직전 배포본을 사용한다. 로그인 후 터널과 단일 운영 스케줄러가 자동 기동한 것을 확인했고, 공개 브라우저에서 월마트 리포트 1334번과 연구 사례 92번을 열어 검증했다.

2026년 12월 3일 공개 주소를 `lab.daehun.app`, 관리자 주소를 `check.daehun.app`으로 정리했다. 관리자 Access 앱의 허용 정책과 audience를 유지했다. 공개 리포트 GET 200, 쓰기 요청 405, 관리자 화면·API의 비로그인 요청 302를 외부에서 확인했다. 시황 지면과 다섯 주제의 카카오 공유용 메타데이터는 공개 주소를 가리킨다. 이전 GANT 주소 `daehun.app`, `research.daehun.app`, `v3.daehun.app`의 터널 규칙과 CNAME을 제거했다.

## 인사이트 발행

인사이트는 일일 컬럼 수집과 별도로 편집·발행한다. 첫 호는 2026년 12월 3일 기준으로 확정한 다섯 편이다. 뷰어는 [공개 문안과 인용 목록](../../apps/web/src/lib/marketInsights.ts)을 빌드에 포함한다. 발행 절차는 위의 v4 정적 빌드와 게시를 따른다. 원문별 독해 기록, 후보·검증 파일은 로컬 연구 자료로 보관한다.

배포 확인 시 공개 대시보드 첫 카드에서 대표 표제를 눌러 인사이트로 진입한다. 휴대폰에서 발행호 아래의 주제 선택기가 본문 한 줄 전체를 차지하고, 펼친 목록에서 다른 주제를 열 수 있는지 확인한다. 글별 소제목과 인용 자료를 그 호의 교정 원고와 대조한다. 휴대폰의 하단 ‘인사이트’와 전체 메뉴의 두 지면, 주제 선택, 출처의 컬럼 상세 및 리포트 링크도 확인한다. 카카오톡 등 외부 공유에는 아래 일반 경로를 쓴다. 첫 HTTP 응답의 HTML에서 해당 지면의 `og:title`, `og:url`, `og:image`를 확인한다. 주제 공유 주소를 새 창에 붙이거나 새로고침해도 그 날짜의 글을 열어야 한다. [지면 공유 주소](https://lab.daehun.app/v4/market-insights) · [검색·AI 주제 공유 주소](https://lab.daehun.app/v4/market-insights/2026-12-03/alphabet)

## 컬럼인사이트 수집

Windows 작업 스케줄러의 `TradingAgents Column Insight Daily`가 매일 08:30(이 PC의 한국시간)에 네이버 블로그 `ranto28`의 전체 공개 목록을 확인한다. Forecast Lab의 Python 환경에서 `pythonw.exe`로 실행한다. 글과 코멘트는 파일로 보관하고, 태그와 글 사이의 검증 결과는 기존 PostgreSQL 연구 DB에 저장한다. 종목 분석과 가상매매는 별도 작업에서 실행한다.

- 등록 계정은 `samda`이며 Windows 로그인 세션에서 동작한다. PC를 꺼 두어 놓친 일정은 로그인 후 작업 스케줄러가 보충한다. 화면을 잠근 동안에도 실행할 수 있다.
- 연관 글 검색 서버가 색인 갱신 중이거나 요청이 몰려 HTTP 503을 반환하면 5초, 10초, 15초, 30초 간격으로 같은 글 버전을 다시 조회한다. 마지막 시도까지 실패하면 해당 작업을 실패로 기록한다.
- 저장소는 `C:\Users\samda\dev\TradingAgents-research-data\mer-blog\archive`다. `index.json`은 마지막으로 전체 대조를 마친 공개 글 목록이고, `posts\<글 ID>.json`은 개별 글이다. `published_at`은 원문 발행 시각, `first_collected_at`과 `checked_at`은 이 PC의 수집·재확인 시각이다.
- 공개 목록 전체에서 새 ID와 제목·분류 변경을 찾는다. 최근 50편의 본문은 매일 다시 확인하고 이전 글은 30일에 걸쳐 나누어 재확인한다. 새로 비공개가 된 글은 다음 완성 목록에서 빠지며 이전에 받은 파일은 로컬에 남는다.
- 각 파일에 출처, 작성자, 개별 이용허락과 본문 안의 같은 블로그 링크 ID를 기록한다. 이용허락을 확인한 글은 텍스트 문단을 보관한다. 그 밖의 글은 파일의 `content_status`, `summary_ko`, `preview`로 수록 범위를 확인할 수 있다. 이미지·첨부파일은 내려받지 않는다.
- 데이터 폴더의 `editorial-notes.json`에는 글 ID별 편집 요약과 작성 당시 원문 텍스트 해시를 기록할 수 있다. 원문이 바뀌면 이전 버전에 붙인 요약은 다음 본문 확인 때 빠진다.
- `status.json`에서 현재 진행량과 오류를 보고 `runs\`에서 실행별 결과를 확인한다. 일부 글이 실패하면 기존 완성 목록을 유지하고 재시도에서 성공한 파일을 재사용한다. 동시 실행은 잠금으로 막고, 서버의 요청 제한과 재시도 대기 시간을 따른다.

### 글별 에이전트 코멘트

[데일리](https://lab.daehun.app/v4/#/columns)는 최신 원문 발행일의 모든 글을 보여준다. [보관함](https://lab.daehun.app/v4/#/columns?view=archive)에서 과거 글을 열 수 있다. 공개 조회는 v4 서버의 `GET /v4/data/columns?daily=1` 및 `GET /v4/data/columns/<글 ID>`로 확인한다. 검색용 임베딩의 설치와 점검은 [의미 검색 운영 문서](COLUMN_SEMANTIC_SEARCH.md)를 따른다.

같은 일일 작업이 수집 결과를 게시한 다음 공개 글 ID와 버전별로 저장된 코멘트를 대조한다. 새 글 두 편을 받으면 글마다 별도 Codex 호출로 요약, GANT 해석, 다음에 확인할 점을 작성한다. 최대 두 글을 동시에 처리한다. 코멘트가 없는 글이나 내용이 달라진 글도 같은 실행에서 처리한다. 생성에는 이 Windows 사용자로 로그인한 Codex를 사용한다.

- 현재 코멘트는 `archive\comments\<글 ID>.json`에 있다. `source_version`이 글 파일의 `content_sha256`과 일치해야 화면에 표시할 수 있다. `generated_at`은 코멘트 작성 시각이고 원문 발행일은 글 파일에 있다.
- `basis`는 에이전트가 실제로 읽은 범위다. 본문, 요약, 미리보기, 제목을 구별한다. 이용허락 표기가 없는 글의 본문을 일시 조회한 경우에는 저장한 원문 해시와 대조한 뒤 해석에 사용한다.
- 내용이 바뀌면 옛 코멘트를 `archive\comment-history\<글 ID>\<이전 버전>.json`에 보관하고, 새 코멘트를 검증한 뒤 현재 파일을 원자적으로 교체한다.
- 원문 링크와 검토된 관계 중 이 글보다 앞서 발행된 최대 두 편의 발췌를 모델에 제공한다. 함께 제공한 글의 ID와 당시 보관본 해시는 `consulted_versions`에 남는다. 공개 화면에서는 이후 발행된 글의 연결을 따로 표시한다.
- `archive\comment-status.json`의 `ready`와 `remaining`이 현재 공개 글 중 완료·미완료 건수다. `phase`가 `failed`이면 `errors`에서 실패한 글 ID와 오류 종류를 확인한다. 다음 실행은 수집한 새 글이 없어도 누락 코멘트를 재시도한다. 아래와 같이 같은 일일 작업을 즉시 실행할 수 있다.

v4 체크아웃에서 등록을 복구하거나 즉시 한 번 실행하려면 아래 명령을 사용한다. 재등록은 같은 이름의 작업을 갱신한다.

```powershell
.\scripts\register-column-insight.ps1
Start-ScheduledTask -TaskName 'TradingAgents Column Insight Daily'
Get-ScheduledTaskInfo -TaskName 'TradingAgents Column Insight Daily'
Get-Content "$env:USERPROFILE\dev\TradingAgents-research-data\mer-blog\archive\status.json" -Encoding utf8
```

### 연재 목차

`GET /v4/data/columns/<글 ID>`의 `series`에 해당 글이 속한 연재의 이름과 회차별 공개 글 ID·원제·발행일이 담긴다. 목차는 공개 글 목록의 현재 버전에서 계산한다. 도입부가 이전 글을 직접 지목해 이어 쓰는 경우 일일 수집기가 로컬 보관 자료에서 확인한 연결도 사용한다. 근거 파일을 다시 만들 때는 아래 명령을 실행한다.

```powershell
$py = (Resolve-Path ..\TradingAgents-ForecastLab\.venv\Scripts\python.exe).Path
& $py .\scripts\column_series_evidence.py --archive ..\TradingAgents-research-data\mer-blog\archive
```

공개 후에는 ‘아파트 이야기’ 6편(`224501339118`)과 1편(`223605189641`) 양쪽 상세가 같은 일곱 글을 순서대로 반환하는지 확인한다. 6편의 모바일 화면에서 책갈피 카드의 ‘현재 6편’과 ‘전체 7편 보기’를 확인하고, 목차를 펼쳐 1편으로 이동하면 ‘현재 1편’으로 바뀌어야 한다. 회차 이동 시 검색·데일리 조건과 읽기 탭을 유지한다. 관계 분석의 `related`와 `later_related`는 저자 인용 및 검증된 함께 읽기에 계속 사용한다.

2026년 12월 3일 공개 상세 2,775건을 모두 대조했다. 547편이 235개 연재에 속했고, 한 편은 두 연재에 속했다. 로컬 보관 본문의 도입부에서 확인한 후속 연결은 81건이었다. 같은 원문 버전으로 다시 실행했을 때 추가로 읽은 본문은 0건이었다.

### 핵심 태그와 질문을 통한 함께 읽기

승인된 글 쌍에는 양쪽 글의 버전과 근거, 검증 질문, 독자가 바로 읽을 수 있는 분석(`reason`)을 저장한다. 새 검증에서는 같은 에이전트 호출로 결론 한 문장(`insight`)도 작성한다. 조건과 관측 결과를 구별하고, 근거 안에서 확인할 수 있는 수치·단위만 쓴다. 두 방향의 카드에서 같은 결론과 분석을 표시한다. 한 줄 결론이 없으면 검증한 설명을 제공한다.

기존 승인 쌍도 일일 수집의 관계 게시가 끝난 뒤 한국시간 하루 최대 24쌍씩 최근 글부터 보강한다. 에이전트는 저장된 질문·이유와 양쪽 원문의 해당 대목만 읽는다. 진행 상황은 `archive/relation-insights-status.json`에서 확인한다. `examined`는 살펴본 쌍, `written`은 새 결론을 저장한 쌍, `insufficient`는 근거가 부족해 기존 설명을 유지한 쌍이다. `phase=failed`이면 다음 날짜의 실행에서 저장되지 않은 건을 이어서 처리한다. 원하는 글의 양방향 관계만 먼저 보강할 때는 같은 Windows Python으로 다음 명령을 실행한다.

```powershell
$py = (Resolve-Path ..\TradingAgents-ForecastLab\.venv\Scripts\python.exe).Path
& $py .\scripts\column_relation_insights.py --post-id 224500694625 --limit 8
```

일일 수집기가 완성 목록을 게시하면 코멘트와 관계 분석을 각각 실행한다. 관계 분석은 변경된 글을 우선 처리한다. 글마다 핵심 태그를 최대 3개, 근거를 더 찾아볼 질문을 최대 2개 추출한다. 글 내용이 충분하지 않으면 태그나 질문이 없을 수 있다. 질문마다 BM25와 다국어 E5에서 당시 이미 발행된 글을 찾고, 전체 후보를 최대 5편으로 제한한다. 별도 Codex 호출이 질문에 답하는 구체적인 근거를 심사한다. 양쪽 인용이 실제 제공 문단에서 확인되어야 승인할 수 있다.

기존 v3 연구 PostgreSQL의 `gant_column` 스키마에 글 버전별 추출 결과, 핵심 태그, 글 쌍별 승인·거절을 보관한다. 연결에는 Windows 사용자 설정 `%LOCALAPPDATA%\TradingAgentsV3\lab.env`의 `FORECAST_LAB_DSN`을 사용한다. 별도 환경에서는 `GANT_COLUMN_RELATIONS_DSN`으로 대상 연구 DB를 지정할 수 있다. 공개 뷰어는 작성자가 원자적으로 게시한 `archive\relations-public.json`을 읽는다. 이 파일에는 추출·판정 기준의 버전, 글 ID·버전, 태그, 승인한 질문·유형·연결 이유가 들어간다. 보관함의 `?tag=<key>`는 같은 태그의 글을 조회한다. 태그 공유만으로 검색 그래프에 간선을 만들지 않는다.

최초 과거 글 처리와 중단 후 재개는 아래와 같이 실행한다. `--post-id <글 ID>`를 반복해서 특정 글만 확인할 수 있다. 동일 글 버전·후보 버전에 대한 저장된 거절도 재사용한다. 의미 검색은 발행 시점 이전 후보를 고르므로, 해당 버전의 전체 색인이 준비돼 있어야 한다.

```powershell
$py = (Resolve-Path ..\TradingAgents-ForecastLab\.venv\Scripts\python.exe).Path
$archive = (Resolve-Path ..\TradingAgents-research-data\mer-blog\archive).Path
Invoke-RestMethod http://127.0.0.1:18743/ready
& $py .\scripts\column_relations.py --archive $archive --workers 4 --batch-size 3
Get-Content "$archive\relations-status.json" -Encoding utf8
```

`total`, `ready`, `remaining`은 현재 보관함의 전체·검토 완료·미완료 글 수다. `processed`는 이번 실행에서 마친 글 수다. 검토 결과 추천이 0건인 글도 완료에 포함된다. 실패 시 `errors`의 글 ID와 오류를 확인한 뒤 위 명령으로 이어서 실행한다. 한 시점에 한 작성자만 실행되도록 DB에서 잠근다. 태그·질문 추출 기준을 변경하면 `profile_policy`를 바꾸고, 같은 질문에 대한 판정 기준만 변경하면 `review_policy`를 바꿔 기존 추출 결과를 재사용한다. 이전 판정은 DB에 남지만 현재 추천에는 섞이지 않는다. 복구 시 원문 보관함과 연구 DB의 같은 시점 백업을 사용하고 원문 목록과 버전이 맞는 공개 파일을 다시 게시한다.

2026년 12월 3일 질문 작성 기준을 비교할 때는 후보에 대한 기대 판정을 모델에 제공하지 않았다. 노후 아파트 수선비와 국내 증안펀드 출자 사례에서는 두 방식 모두 같은 과거 글을 상위 5편에 포함했다. 한 편의 글이 설명할 수 있는 조건을 물었을 때 두 사례 모두 양쪽 근거를 찾았다. 주제만 비슷한 대조 글 3편은 모두 제외했다. 일본 쌀값 표본에서는 기존에 편집자가 연결한 글도 새 질문에 답하지 못해 추천에서 제외했다. 이 결과는 후보 검색과 근거 판정을 각각 점검한 소규모 사례 기록이다.

같은 날 09:02~10:42 KST에 첫 전체 검토를 실행했다. 공개 글 2,775편의 후보 11,774쌍을 판정해 2,741쌍을 게시했다. 이 중 2,519쌍에는 양쪽 원문 사이에 저자 링크가 없었다. 게시된 모든 관계에서 글 버전·발행 순서·질문·양쪽 근거 구절을 대조했다. 현재 버전을 그대로 다시 실행했을 때 추가 처리 건수는 0이었다. 태그를 확인한 글은 2,470편이고 1,106개 태그가 둘 이상의 글에 쓰였다.
