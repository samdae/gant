# Windows PostgreSQL 장애 감시와 복구

## 목표와 범위

Windows 사용자의 기존 3시간 서비스 점검은 유지한다. 로그인 중 예기치 않게 DB 프로세스가 내려갔을 때 다음 점검까지 웹과 분석이 불능 상태로 남지 않도록 한다. 자격 증명·DB 내용·활성 작업과 정상 DB에는 손대지 않는다. 설계 변경 시 이 문서와 운영 문서를 함께 수정한다.

## 장애 기록

2026-12-20 KST 02:26:32에 Windows Installer가 Visual C++ x64 Minimum Runtime 설치를 시작했다. 02:26:33에 Restart Manager가 두 postgres.exe(11540, 17296)를 다시 시작할 수 없다고 기록했다. 02:26:51과 02:27:17에 각 클러스터에서 서버 프로세스의 DLL 로드 실패(0xC0000135)와 복구 프로세스 시작 실패가 이어졌다. V3 로그의 UTC를 KST로 환산했다. 실행 중인 서버가 사용하는 VCRUNTIME140, VCRUNTIME140_1, MSVCP140은 System32의 파일이다. 런타임 교체가 가장 유력하며 누락된 DLL의 개별 이름은 확정할 수 없다. 시스템 런타임 업데이트를 막거나 시스템 DLL을 임의로 복사하지 않는다.

기존 두 Windows 작업으로 02:47:10에 기동을 시작했고 02:47:24에 두 클러스터 모두 복구 체크포인트를 완료했다. 8014와 8025 준비 상태, lab.daehun.app의 준비 상태 및 종목 리포트가 HTTP 200으로 복구됐다.

## 설계

- 로그인한 현재 사용자 권한으로만 실행하는 숨김 작업 TradingAgents Database Guard를 둔다. 기존 ForecastLab의 pythonw.exe를 사용한다. 정상 상태에서는 별도 콘솔 또는 주기적인 셸 실행 없이 Windows 프로세스 상태만 관찰한다.
- 대상은 기존 로컬 PostgreSQL 17의 TradingAgentsForecastLab/pgdata(55434)와 TradingAgentsV3/pgdata(55436)다. 기존 3시간 기동기와 같은 명명된 뮤텍스를 사용하고 장애가 지속될 때만 고정된 pg_ctl로 해당 DB를 재기동한다. 살아 있는 프로세스를 죽이거나 PID 파일을 삭제하거나 새 DB를 초기화하지 않는다. 복구 중·포트 충돌·경로 이상일 때 무리하게 시작하지 않는다.
- 시작 직후에는 복구 시간을 허용한다. 반복 실패는 재시도 간격을 늘린다. 작업을 중지해 유지보수할 수 있어야 한다. 감시기의 기록은 크기를 제한하고 비밀값을 남기지 않는다.
- 동작 검증에는 격리된 임시 클러스터와 모의 장애를 사용한다. 운영 DB를 고의로 중단하지 않는다.

## 설치와 운영

Windows의 `C:\Users\samda\dev\TradingAgents-ForecastLab`에서 같은 계정으로 실행한다. 감시기는 기존 클러스터를 기동할 수 있다. 조회만 하려면 설치 스크립트의 `-CheckOnly`를 사용한다.

```powershell
.\scripts\register-database-guard.ps1 -CheckOnly
.\scripts\register-database-guard.ps1
Get-ScheduledTask -TaskName 'TradingAgents Database Guard'
Get-Content "$env:LOCALAPPDATA\TradingAgentsForecastLab\logs\database-guard.log" -Tail 10
```

작업은 사용자 로그인 시 `.venv\Scripts\pythonw.exe -I -S scripts\database-guard.py`를 절대 경로로 실행한다. 배터리에서도 유지되며 중복 실행을 무시한다. 작업 자체가 비정상 종료되면 스케줄러가 1분 간격으로 최대 999회 재시도한다. 사용자 로그아웃 중에는 동작하지 않는다. 시작 후 정상이면 두 포트의 healthy 기록이 한 줄씩 남는다. 상태 변화에만 로그를 남긴다. 로그 크기는 파일당 512KiB로 제한하고 두 개까지 이전 파일을 유지한다.

30초마다 PostgreSQL 버전, 파일 경로, postmaster.pid와 해당 프로세스 이미지를 확인한다. 프로세스가 있으면 연결을 새로 만들거나 강제 재기동하지 않는다. 사라졌다면 2초 후 해당 기동기와 같은 잠금을 확보하여 다시 확인한다. 빈 포트에만 기존 pg_ctl로 시작하고 최대 90초간 복구를 기다린다. 실패 후 대기 시간은 30초에서 최대 5분까지 늘어난다. 한 클러스터의 복구 대기가 다른 쪽을 막지 않는다. 라이브러리 교체 도중 프로세스가 갑자기 종료되는 상황 자체는 보장할 수 없고, 감시기가 정상 프로세스의 SQL 지연·오류를 판단해 종료하지도 않는다.

### 유지보수

1. 계획한 DB 정지 전에 `Stop-ScheduledTask -TaskName 'TradingAgents Database Guard'`로 감시를 멈추고 상태를 확인한다. 기존 3시간 기동 작업도 해당 정비 시간에 맞춰 관리한다. 로그온을 포함한 장기 정비는 필요한 작업의 기존 활성 상태를 기록하고 비활성화한 뒤 원상 복구한다.
2. 정비 후 정상 기동을 확인하고 `Start-ScheduledTask -TaskName 'TradingAgents Database Guard'`로 재개한다. 스크립트를 바꿨을 때도 이 작업을 다시 시작한다. 즉시 점검·복구는 `.\.venv\Scripts\python.exe -I -S scripts\database-guard.py --once`로 실행한다.
3. 잘못된 PID·포트·경로, DB 자체 장애는 자동 파괴적 조치 없이 보류한다. 각 런타임의 logs/postgres.log와 감시 로그를 대조하고, 8014와 8025의 /ready, 공개 리포트 조회와 DB 읽기를 검증한다. PID 파일을 임의 삭제하거나 DB를 재초기화하지 않는다.

### 적용 검증

임시 PostgreSQL 17 클러스터에서 중단 후 재기동, 살아 있는 서버 중복 기동 방지, 포트 충돌, 기동 대기, 재시도 제한과 설치 충돌 등을 확인했다. 운영 DB는 복구 후 4개 논리 DB를 각각 pg_dump로 백업하고 pg_restore로 전체를 읽었다. 정규 리포트 416건, 소급 분석 26건, 기존 19일 재시도 9건의 발행을 확인했다. 실제 감시 작업이 사용자 로그인·일반 권한·숨김 상태로 실행되고 두 DB를 정상으로 판정했다. Windows 재부팅이나 런타임 업데이트 재현은 수행하지 않았다.

[Windows 오류 코드 정의](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-erref/596a1078-e883-4972-9bbc-49e60bebca55)와 [Microsoft C++ 런타임 배포](https://learn.microsoft.com/en-us/cpp/windows/deployment-in-visual-cpp?view=msvc-170)를 참고한다.
