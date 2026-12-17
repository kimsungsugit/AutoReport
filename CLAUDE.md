# AutoReport - Claude Code 프로젝트 컨텍스트

## 프로젝트 개요
여러 Git 프로젝트의 활동을 자동 수집하여 일일/주간/월간 리포트 + Jira 상태 문서 + HTML 대시보드를 자동 생성하는 도구.

## Python 환경
- **MCP 서버 전용**: `C:/Users/kss11/AppData/Local/Programs/Python/Python312/python.exe` (Windows 네이티브, mcp 패키지 설치됨)
- **일반 스크립트 실행**: 시스템 Python (`python`) — MSYS2 환경, google-genai/pydantic 등 설치됨
- venv는 사용하지 않음 (MSYS2에서 Rust 기반 패키지 빌드 불가)

## 디렉토리 구조
```
AutoReport/
├── scripts/
│   ├── generate_periodic_reports.py  # 핵심 엔진 (137KB, 2600+줄)
│   ├── generate_multi_project_reports.py  # 멀티 프로젝트 오케스트레이터
│   ├── generate_morning_report.py    # git 기반 아침 리포트
│   ├── auto_commit_push.py           # 저녁 자동 커밋/푸시
│   ├── generate_history_dashboard.py # 히스토리 대시보드
│   ├── design_system.py              # 공유 CSS 디자인 시스템 (SSoT)
│   ├── startup_projects.json         # 모니터링 대상 프로젝트 설정
│   ├── hub_routes.py                 # 킴스 허브(/hub) 화면·API + Jira 변경 승인 큐
│   ├── refresh_schedule.py           # LLM 없는 Jira 일정 스냅샷(reports/schedule/tasks.json)
│   ├── portal_sync.py                # 폰·워치 승인 포털 ↔ PC 승인 큐 동기화 (jira_proxy 안 스레드)
│   ├── setup_portal.py / .cmd        # Cloudflare 포털 배포 도우미 (로그인·D1·시크릿·텔레그램)
│   ├── build_portal_assets.py        # design_system → cloudflare/portal/src/head.js 생성
│   ├── notify.py                     # ntfy 푸시 (NTFY_TOPIC 없으면 no-op)
│   └── mcp/
│       └── autoreport_mcp_server.py  # MCP 서버 (Claude Code 연동)
├── workflow/
│   └── llm_adapters.py               # LLM 어댑터 (Gemini/OpenAI/Anthropic)
├── config.py                          # OAI_CONFIG_LIST 로더
├── cloudflare/portal/                 # 폰 승인 포털 Worker (D1, 테스트: npm test)
├── reports/                           # 생성된 리포트 (gitignored)
├── .claude/
│   ├── agents/                        # 에이전트 역할 정의
│   │   ├── pm.md                      # PM — 작업 계획/조율
│   │   ├── design-reviewer.md         # 디자인 리뷰어 — HTML/CSS 분석
│   │   ├── frontend-dev.md            # 프런트엔드 개발 — 코드 수정
│   │   └── qa-engineer.md             # QA — 검증/회귀 테스트
│   └── commands/                      # 슬래시 커맨드 (스킬)
└── project_docs/                      # 프로젝트 문서
```

## 핵심 규칙

### 대형 파일 규칙
- `generate_periodic_reports.py`는 **137KB / 2600+줄** — 절대 전체를 읽지 말 것
- 필요한 함수만 offset/limit으로 읽기 (함수 맵은 아래 참조)

### CSS 규칙
- 인라인 CSS 추가 금지 — `design_system.py`가 CSS의 **Single Source of Truth**
- 하드코딩 색상 금지 — CSS 변수(`var(--ink)`, `var(--accent)`) 사용
- 새 스타일이 필요하면 `design_system.py`에 추가 후 HTML에서 클래스로 참조
- 킴스 허브·폰 포털은 `HUB_CSS`/`PORTAL_CSS`의 `--ops-*` 토큰과 `ops_head()`(IBM Plex Sans KR)를 쓴다. 포털 CSS를 바꾸면 `python scripts/build_portal_assets.py` 로 head.js 재생성
- jira_proxy 는 cp949 콘솔에서도 죽지 않게 시작 출력은 ASCII 로 둔다

### generate_periodic_reports.py 함수 맵
| 함수 | 라인 | 설명 |
|---|---|---|
| `render_detail_html()` | L1337 | 상세 리포트 HTML |
| `render_html_dashboard()` | L2171 | 대시보드 HTML |
| `html_task_board()` | L2102 | Jira 태스크 보드 |
| `svg_area_bars()` | L1908 | 바 차트 SVG |
| `svg_flow()` | L1932 | 플로우 다이어그램 |
| `svg_structure_map()` | L1962 | 구조 맵 |
| `svg_action_roadmap()` | L1989 | 로드맵 |
| `svg_architecture_delta()` | L2014 | 아키텍처 델타 |
| `svg_change_impact_map()` | L2060 | 변경 영향 맵 |
| `build_context_payload()` | L642 | AI 분석 컨텍스트 빌드 |
| `ask_gemini_for_sections()` | L903 | Gemini AI 호출 |
| `generate_document()` | L1305 | 문서 생성 오케스트레이터 |
| `main()` | L2424 | 엔트리포인트 |

### 킴스 허브 확장 (2026-12)
- **Gemini 모델 (사용자 결정, 2026-12-11 11시)**: 기본 일은 `gemini-3.5-flash-lite`, 추론이 필요하면서 꼭 API 를 써야 할 때(Claude 대기열이 기한 안에 못 한 일의 대체, `claude_jobs.run_fallback`)만 `gemini-4-hydrogen`. `scripts/llm_models.py` 의 `gemini_config(kind)`/`generate(kind, prompt)` 로만 부른다. `.env` `LLM_GEMINI_BASIC_MODEL`, `LLM_GEMINI_REASONING_MODEL`. gemini-3.8-flash-lite-tts 는 음성 출력 전용이라 쓰지 않는다
- **LLM 분담 (Release_claude 기준, 2026-12-11)**: Gemini 는 `gemini-3.5-flash-lite` 하나(OAI_CONFIG_LIST 중 `LLM_GEMINI_PREFERRED_SUBSTRING` 우선). 생각이 필요한 일(문서 초안 다듬기, 주간보고 요약, 애매한 메일 판단, 회신 초안)은 `scripts/claude_jobs.py` 대기열 → Claude 예약 작업(평일 08:40·12:40·17:40)이 처리, 6~24시간 안에 안 되면 Gemini 대체. 화면 조작은 Claude
- `scripts/daily_brief.py` 아침 브리핑(08시 이후 1회)·저녁 마무리(18시 이후 1회), ntfy, LLM 없음
- `scripts/leave_ledger.py` 근태 원장(reports/leave/records.json), `GET/POST /api/leave`, 허브 상태 줄 "연차" → 연간 달력 창
- `scripts/hub_command.py` 명령 칸 해석(규칙), `/api/command/parse`·`/api/command`(토큰) → reports/commands/queue.json → 메일 확장이 근태신청서 기입
- 근태 결재자(2026-12-14): `hub_command.parse_approvers` 가 "결재 이류환, 이영우 상무", "1차 이류환 2차 이영우", "결재자는 ○○ 책임, ○○ 상무로" 를 intent.approvers(최대 2명, 1차·2차 순서, 이름 뒤 직급·부서는 동명이인 구분용)로 뽑고, 사유·장소 해석 전에 그 부분을 뺀다. 세 글자 이름은 조사를 떼지 않음(지은·하은 보호). 허브 Gemini `fill_attendance` 에 approvers(쉼표 문자열). `queue_command` 가 approvers 를 넘기고, 메일 확장(v0.30.0~)이 신청서를 채운 뒤 결재라인 지정 창에서 넣는다.
- 기본 결재자(2026-12-15): 결재자를 말하지 않으면 `hub_command.default_approvers()` 가 1차 **남주영**을 넣는다(intent.approvers_default=True, 메시지 "결재 남주영 (기본)"). .env `LEAVE_DEFAULT_APPROVERS="이름, 이름"` 으로 바꾸고 빈 값이면 결재선을 비워 둔다. 확장 쪽 기본값은 팝업 "근태신청서 기본 결재자"(storage `leaveDefaultApprovers`).
- `scripts/task_progress.py` 일정 대비 커밋 근거(10분 캐시, reports/schedule/progress.json) → 오늘 할 일 목록에 표시
- `scripts/doc_drafts.py` 문서 산출물 작업의 초안(reports/drafts/<키>.md), `/hub/draft/<키>`
- `scripts/doc_registry.py` 문서 기록부(로컬 경로, Cloudflare 경로, 작성자 me/claude/together, 수정 히스토리와 판별 사본), `/api/docs`, `/hub/doc/<id>?v=<판>`
- `scripts/mcp/hub_tools.py` MCP 도구: hub_status, list_approvals, propose_jira_change(승인 큐만), get_activity, get_weekly_digest, generate_weekly_digest, refresh_schedule
- `.env`: `LEAVE_ANNUAL_DAYS`(총 연차), `LEAVE_SLOT_TIMES`(근무 시간 덮어쓰기)

### 리포트 화면·밝기 전환 (2026-12-11)
- 허브의 "리포트" 단추는 `/hub/report` (`scripts/report_view.py`). 열 때마다 git 에서 오늘·이번 주·이번 달 커밋, 바뀐 파일·줄, 많이 바뀐 폴더, 최근 커밋, 30일 커밋 흐름, 커밋 안 한 변경, 프로젝트별 열린 Jira 작업을 계산한다 (LLM 없음, 기간별 5분 캐시, git 은 `--no-optional-locks`)
- 옛 정적 대시보드(`/`, `/dashboard`, `/portfolio`)는 9월 이후 생성이 멈춰 허브(`/hub`)와 `/hub/report` 로 넘긴다. 옛 생성기의 "Jira 제안"은 허브 승인 대기와 폰 포털에서 뺐다 (`_portal_suggestions()` 는 빈 목록)
- 프로젝트 건너뛰기: 리포트 화면의 "리포트에 넣기" 스위치 → `startup_projects.json` 의 `"report": false`. 리포트·주간보고·브리핑·옛 생성기에서 빠지고, 저녁 자동 커밋과 Jira 연동은 `"enabled"` 를 그대로 따른다. 저녁 자동 커밋만 빼려면 `"auto_commit": false` (GreencoreMaster: 경로 C:/Project/GreencoreMaster 로 고치고 자동 커밋 제외, 2026-12-11 사용자 결정)
- 밝은/어두운 화면: `design_system.hub_head()` 가 저장된 선택(localStorage `opsTheme`, 없으면 OS 설정)을 첫 그림 전에 적용, `THEME_BUTTON` 으로 전환. 어두운 화면 토큰은 `OPS_DARK_TOKENS` 하나를 OS 설정·직접 선택 둘 다에 쓴다
- 허브 머리글의 LLM 경고등은 자동화 상태와 겹쳐 뺐다. 오늘 할 일의 진척은 키 커밋이 없으면 "같은 기간 프로젝트 커밋 N건"을 보여 준다 (지연 판단은 키 커밋 기준)

### 허브 챗 (2026-12-11)
- 머리글 입력칸과 "챗" 단추(단축키 `/`)로 오른쪽 챗 창을 연다. 옛 명령 확인 카드는 챗으로 합쳤다. `scripts/hub_chat.py`, `POST /api/chat`(토큰), `POST /api/chat/(confirm|cancel)/<id>`, `GET /api/chat/history`, 기록은 reports/chat/
- 순서: 규칙(근태, 할 일, 지연, 연차, 커밋 리포트, 승인 대기, 일정 새로고침, 주간보고, 폰 링크, 결재 문서) → 안 되면 Gemini(REST 함수 호출, gemini-3.5-flash-lite, temperature 1.0, 하루 토큰 예산·사용량 기록). Gemini 에는 제목·키·날짜·숫자만 보내고 메일 발췌는 보내지 않는다
- Jira 반영, 근태신청서 기입, 메일 요청 처리, 프로젝트 설정 변경은 확인 카드(2시간 유효)를 눌러야 실행. 결재 승인·메일 발송은 하지 않는다. 상신은 사용자가 "근태 상신" 승인 대기 항목을 승인한 것만(2026-12-16 사용자 요청), 확장이 채운 내용을 다시 확인한 뒤 한다
- 그룹웨어 일(메일함 요약, 메일 초안, 확장 일정 CRUD, 메일함 이동, 메일 전체 기록)은 명령 대기열 `gw_chat` → 메일 확장 v0.29.0 `runHubChat()`이 그룹웨어 탭에서 확장 챗 엔진으로 처리 → `result.text` 를 허브가 챗에 표시(`GET /api/commands/<id>` 4초 간격, 4분까지)
- 그룹웨어 결재 문서 목록: 메일 확장이 `POST /api/gw/docs`(홈 결재함 eap126A04, 시행문서 eap105A04) → reports/gw/
- "Claude에 맡기기"(`ask_claude`)는 Claude 대기열 `chat_request` 로 쌓여 예약 작업이 reports/claude_jobs/results/ 에 결과를 쓴다

### 마감 위험 경보·PC 생존 신호 (2026-12-11)
- `scripts/deadline_risk.py`: 마감 2근무일 안 + 최근 7일 이슈 키 커밋·메일·일정 활동 없음 → 근무일 09시 이후 하루 1회 ntfy, 허브 오늘 할 일 "마감 위험", 챗 "마감 위험". run_schedule_refresh.ps1 에서 `--auto`
- PC 생존 신호: 폰 포털 Worker `scheduled`(15분, wrangler.toml `[triggers]`)가 PC 동기화(`brief.at`)가 근무일 09:00~18:30 에 40분 넘게 없으면 ntfy(+텔레그램) 1회, 다시 연결되면 알림. 주말·공휴일·내 근태일은 PC 가 `brief.off_days` 로 보낸다. Worker 시크릿 `NTFY_TOPIC`(+`NTFY_SERVER`)은 `scripts/set_portal_ntfy.cmd` 가 .env 에서 넣는다(로그 reports/schedule/portal_secret.log)
- 폰 포털 배포: `scripts/deploy_portal.cmd`, 또는 허브 `POST /api/portal/deploy`(토큰, 두 스크립트만 실행) / `GET /api/portal/deploy`(로그). 배포는 사용자 승인 후에만
- 회사 정책 확인 5개 항목: 사용자 확인 완료(2026-12-11, 모두 OK)

### 통합 검색·인터랙티브 간트 (2026-12-11)
- `scripts/hub_search.py`: 계획서 F2 를 sqlite-vec·임베딩 대신 SQLite FTS5(trigram) 전문 검색으로. 커밋(1년)·메일 기록·Jira·문서 기록부 본문·활동 기록(180일). 색인 reports/search/index.sqlite, 10분 지나면 찾을 때 다시 만듦. `GET /api/search?q=&source=`, 챗 "검색 X" / "X 찾아줘"(메일·커밋·문서·지라 낱말로 범위 좁힘), Gemini 도구 `search_all`(메일 미리보기·문서 발췌는 보내지 않음)
- `scripts/annual_review.py`: 연말 성과 정리 초안. 올해 끝낸 Jira 작업(해결일 기준, 없으면 완료+갱신일 기준 읽기 조회), 리포트 대상 프로젝트별 월별 커밋, 연차·출장, 주간보고 수를 reports/review/<연도>-성과정리.md 로 쓰고 문서 기록부에 등록. 요약 문단 "(작성)"은 Claude 대기열 polish_draft(key review-<연도>, 24시간 뒤 Hydrogen 대체)가 채움. 챗 "연말 성과 정리 만들어줘" / Gemini 도구 `make_annual_review`
- `scripts/meeting_notes.py`: 계획서 F1 회의 녹음 → 회의록. 녹음을 `reports/meetings/inbox`(환경변수 MEETING_INBOX 로 바꿀 수 있음)에 넣으면 Windows 기본 Python(WIN_PYTHON, faster-whisper 설치됨, 모델 WHISPER_MODEL 기본 small·CPU int8)으로 PC 안에서 전사해 `reports/meetings/<날짜>-<이름>.md` 를 만들고 문서 기록부에 등록, 녹음은 inbox/done 으로(실패는 inbox/failed). 오디오는 PyAV 로 직접 디코딩(faster-whisper 내장 디코더는 새 PyAV 의 metadata_errors 제거로 깨짐). 요약·액션 아이템은 Claude 대기열 meeting_notes 가 채우고 `meeting_notes.py actions <파일>` 로 김성수 몫만 허브 승인 대기(mail_requests, source=meeting)에 올림 → 사람이 "작업 만들기"를 눌러야 Jira 생성. 전사는 Gemini 로 보내지 않음(14일 뒤 skipped). 실행: 매시 run_schedule_refresh.ps1 이 inbox 에 녹음이 있으면 백그라운드 시작, 허브 `POST /api/meetings/setup|run`(토큰), `GET /api/meetings`, 챗 "회의 녹음 정리해줘"(설치 안 됐으면 설치부터)
- 폰 포털 배포: 허브 `POST /api/portal/deploy` 는 set_portal_ntfy.cmd → deploy_portal.cmd 를 스레드에서 차례로 실행(cmd 따옴표 중첩 금지, 스크립트 끝 timeout 이 입력 없이 1 을 돌려주므로 종료 코드로 멈추지 않음). 결과는 reports/schedule/portal_secret.log·portal_deploy.log
- 폰에서 질문(계획서 C4): 포털 "질문" 칸 → Worker `POST /api/portal/ask`(세션 필요, 분당 5건, 최근 20건을 D1 state "questions"에 보관)가 올라온 요약본(KPI·오늘 할 일)으로 바로 짧게 답하고, PC portal_sync 가 2분마다 동기화 응답의 questions 를 받아 `hub_chat.phone_reply`(읽기 전용 규칙만, Gemini 안 부름, 실행·그룹웨어 메일·근태 기입은 막고 PC 허브로 안내)로 답해 `POST /api/pc/answers` 로 돌려줌. 프로젝트 이름이 들어간 질문은 그 프로젝트의 커밋·열린 Jira 요약. 기록 reports/portal/questions.jsonl, 미리보기 `GET /api/chat/phone?q=`. 포털 화면 CSS 는 design_system.PORTAL_CSS → build_portal_assets.py 로 head.js 재생성
- 위치 브리핑(계획서 D1~D4): Worker `POST /api/owntracks`(Basic 인증 OWNTRACKS_USER/PASS, .env 와 Worker 시크릿, set_portal_ntfy.cmd 가 함께 올림)가 OwnTracks transition(enter/leave)만 받고 좌표는 버림. 장소 이름 → `reports/portal/places.json`({"회사":"work","고객사":"프로젝트명"}, 회사·본사·사무실은 기본 work). 회사 도착=출근 브리핑+PC Jira 갱신 요청, 회사 떠남=퇴근 마무리(커밋 안 한 변경·다음 마감 3개), 고객사 도착=그 프로젝트 열린 Jira·최근 커밋. ntfy+텔레그램으로 보냄. PC portal_sync 가 동기화 응답의 places/inbox/requests 를 받아 활동 기록(type place/memo)·places.jsonl·mail_requests(source telegram)에 넣고 `POST /api/pc/taken` 으로 표시. 주간보고에 "현장·출장 기록", "퇴근 메모" 절
- 텔레그램 봇(@pride_hub_kss_bot): "할 일: …" → 허브 승인 대기(작업 만들기 눌러야 Jira), 그 밖의 글 → 메모. /link, /status. 토큰은 Cloudflare 시크릿(setup_telegram.cmd = setup_portal.py --telegram)
- 포털 `/metrics`: 30일 커밋·승인 처리·Gemini 토큰 막대(brief.metrics, PC 가 brief_extras 로 올림). E1(Sheets·Looker)·E2·E3·W5(Google Tasks)는 구글 계정 없이 포털·텔레그램으로 대체
- 출장·방문 이동 시간 알림: 텔레그램 "일정: 12/15 14:00 장소, 주소"(방문·출장도 됨) → Worker 가 지오코딩(KAKAO_REST_KEY 있으면 카카오 로컬, 없으면 OSM Nominatim)해 state "visits" 에 저장, 장소 이름→좌표는 "destinations" 에 기억. 크론 5분마다 checkVisits: 출발 1시간 전(출발 시각 = 시작 − 이동 − 10분)과 출발 시각에 텔레그램·ntfy. 이동 시간은 카카오모빌리티(실시간 교통) 또는 OSRM 공개 서버×러시아워 보정(교통 미반영 추정). 출발지는 OwnTracks 의 가장 최근 위치 한 점(state "last_location", 덮어쓰기, 3시간 넘으면 안 씀, 6시간 넘으면 지움). "/일정" 목록, "일정 취소 xxxx". 주소 확정(12/13 배포 4b8ac3df, 챗·카카오·음성은 59dd2bdb): 등록 시 후보 최대 5개(카카오 로컬 또는 Nominatim+Photon)를 "N번으로 확정"(callback v:id:rev:n)·"N번 지도"(map.kakao.com/link/map) 버튼으로 보여 주고, 목록에 없으면 "주소: …"/"주소 abcd: …" 재검색 또는 텔레그램 위치·장소 첨부(역지오코딩)로 확정. 확정한 장소만 "destinations" 에 기억해 다음엔 바로 확정. 확정 전엔 1번 후보로 계산하고 알림에 그 사실을 적음, 위치를 아예 모르면 3시간 전에 한 번 "방문 주소 필요" 알림. 출발 알림엔 카카오맵 길찾기 버튼(map.kakao.com/link/to). 시험 test/visits.test.mjs
- 허브 챗 하나로 (2026-12-13): 방문·약속 일정을 허브 챗·텔레그램·Gemini 어디서 넣어도 Worker "visits" 하나로. `hub_chat.canonical_visit` 가 "내일 오후 2시 그린코어 방문", "12/15 2시 반 화성 출장"(시각 있으면 방문 일정, 없으면 근태 출장), "약속: 12/20 19:00 친구, 강남역" 을 "일정: M/D HH:MM 장소, 주소" 로 바꿔 `visit_api` → Worker `POST /api/pc/visit`(PC 시크릿, action add/pick/address/list/cancel/kakao, add 에 notify=true 면 텔레그램으로 후보 버튼). 주소 후보는 확인 카드(visit_pick)로, "주소 abcd: …" 재검색, "방문 일정" 목록, "일정 취소 abcd", "카카오 연결". Gemini 도구 add_visit/list_visits/cancel_visit(카드)/kakao_calendar_status. 챗 글의 https 링크는 눌리게(카카오맵은 '카카오맵'). Worker 도 같은 자연어(naturalVisitText)를 텔레그램에서 받음. 폰 질문(phone_reply)은 일정을 만들지 않음
- 텔레그램 질문(2026-12-13): 끝에 ? 또는 "질문/검색 …" 또는 짧은 조회 말(오늘 할 일, 지연, 연차…)은 메모가 아니라 C4 질문(via telegram) → PC phone_reply 답이 2분 안에 텔레그램으로. /help 로 명령 목록
- 카카오 톡캘린더(2026-12-13): 확정한 방문 일정을 카카오톡 기본 캘린더에 장소·좌표와 함께 생성(주소 바꾸면 수정, 취소하면 삭제). 카카오는 앱이 만들지 않은 일정은 시간만 주므로 읽기는 안 함. 앱 키: Worker 시크릿 KAKAO_REST_KEY 또는 텔레그램 "/카카오키 키"(메시지 바로 지움, D1 "kakao_app"). 로그인: 텔레그램 /카카오 → 12시간 서명 링크 → /kakao/start → kauth(scope talk_calendar) → /kakao/callback → D1 "kakao_token"(접근 토큰 만료 5분 전 갱신, 리프레시 토큰은 25일 남으면 하루 한 번 미리 갱신, 끊기면 폰 알림 1회). 같은 키로 주소 검색·역지오코딩·카카오모빌리티 길찾기도 카카오로 바뀜. 시험 test/kakao.test.mjs
  - 연결 완료(2026-12-14, Worker eca487ee): 카카오 앱 'AutoReport'(ID 1693217, 개인), 리다이렉트 URI 는 Default Rest API Key 화면에 등록, 동의항목 talk_calendar = '이용 중 동의'(검수 불필요). 클라이언트 시크릿이 기본 ON 이라 "/카카오키 REST키 시크릿" 두 값으로 받음(D1 kakao_app.client_secret, env.KAKAO_CLIENT_SECRET 우선). 순서가 바뀌면 KOE101. 토큰 scope 에 talk_calendar 가 없으면 일정 생성이 insufficient scopes — 허브 챗 '카카오 연결 상태'가 이 경우를 따로 알려 줌
- 음성 메모(계획서 확장, 2026-12-13): 텔레그램 음성 → Worker inbox(kind voice, file_id) → PC portal_sync 가 `voice_memo.start` → Worker `POST /api/pc/telegram/file` 로 파일을 받아(PC 에 봇 토큰 불필요) Windows Python faster-whisper 로 받아 적고(`voice_memo.py transcribe`, 말로 한 '두 시', '십이월 십오일' 정리) 방문 일정(notify)·할 일(승인 대기)·메모로 나눔. 결과는 `POST /api/pc/telegram/send` 로 알림. 음성 파일은 받아 적은 뒤 지우고 글만 reports/voice/voice.jsonl. 시험 tests/test_voice_memo.py, test/voice.test.mjs
- 회의 정보·받아 적기(2026-12-17 밤): 회의 정보(제목·장소·참석자·목적)는 reports/meetings/meta.json(빈 값 = 사람이 생략, 회의록에서 그 줄을 뺌; 옛 titles.json 도 읽음). 회의 전: PC [지금 녹음]은 rec_start(info) → inbox 녹음 옆 `<파일>.json`, 폰은 Worker `/api/app/meeting {act:pre}` → dev_requests → `add_pending`(pending_info.json, 같은 날·같은 제목 녹음에 `take_info` 로 붙음). 회의 뒤: `{act:info,id,info}` → `set_info`(회의 개요 줄 바꾸기·넣기·빼기, 문서 기록부 제목). 회의록 틀: 회의 개요(일시 시작~끝·회의명·장소·참석자·목적·작성) / 요약 / 안건별 논의 / 결정 사항 / 액션 아이템 / 미결·확인 필요 / 다음 일정 / 전사. 받아 적기: `scripts/stt_bench.py`(합성 음성 3명 회의 + 울림·소음 + AAC, CER·용어 인식률·속도, 허브 `POST /api/meetings/bench*`, 결과 reports/meetings/bench/<시각>/) 로 고른 설정을 meeting_notes.DEFAULT_MODEL·TRANSCRIBE_OPTS 에 둔다. 큰 모델은 Windows 심볼릭 링크 문제로 허깅페이스 캐시 대신 %LOCALAPPDATA%/AutoReport/whisper/<모델> 에 받는다(`model_path`). 힌트 = `whisper_prompt`(회의명·참석자 + reports/meetings/glossary.txt 용어, 180자). 조용한 구간의 지어낸 말(시청해 주셔서 감사합니다 등)·3번 넘는 되풀이는 `clean_segments` 가 뺀다. 전사는 Windows '보통 이하' 우선순위. 전사 정리(Claude meeting_notes)는 용어집으로 잘못 들린 말을 바로잡고 불확실한 것은 '미결·확인 필요'에 [mm:ss] 로 남긴다.
- 간트(2026-12-17 밤): 기간 밖 막대의 `◀ 날짜`·`날짜 ▶`는 단추(data-gjump) → 그 큰틀 기간으로 옮기고 펼침(폰 크롬 '탭하여 검색'이 글자를 구글 검색하던 문제), 간트 영역 user-select:none. [큰틀 고르기] → localStorage khGanttPick(기기별), 고른 큰틀은 완료여도 보임. 앱 스냅샷이 메일마다 첨부 색인·AI 색인 JSON 을 다시 읽던 것을 한 번만 읽게(mail_attach.files_by_mail, annotate 한 번) → /api/app/snapshot 1.2초 → 0.1초.
- 회의 탭(2026-12-17): 앱 왼쪽(폰은 아래) '회의' = `meeting_notes.listing()`(회의명은 titles.json 덮어쓰기 > 회의 개요 회의명 > 파일 이름에서 '회의_'·'_yymmdd_HHMM' 뺀 이름, 녹음은 audio.json 으로 연결, 전사 본문은 넣지 않음). PC: `/hub/meeting/<id>`(회의록), `/hub/meeting/<id>/audio`(Range 재생). 제목 바꾸기 `POST /api/app/meeting {id,act:title,title}` → `set_title`(titles.json·첫 줄·회의명 줄·문서 기록부), 폰은 Worker 가 스냅샷을 바로 고치고 dev_requests type meeting 으로 PC 반영. [지금 녹음]: PC 는 브라우저 마이크(MediaRecorder webm/opus, 15초 조각 `POST /api/meetings/rec {act:start|chunk|finish}` → reports/meetings/recording/<id>.part → inbox/회의_<제목>_<yymmdd_HHMM>.webm → 바로 run, 15분 넘게 조각이 안 오면 rec_recover 가 넘김). 폰은 `intent://start?name=…#Intent;scheme=autoreport-rec;package=com.autoreport.recorder` 로 녹음 앱 LinkActivity 를 열어 한 번 더 묻고 녹음(아무 웹 페이지나 열 수 있는 링크라 시작·종료 모두 확인 창), 앱이 없으면 `/?norec=1` 로 돌아와 안내. 폰 '녹음을 텔레그램으로 받기'는 file_view act audio(20MB까지)
- 회의 녹음 흐름(2026-12-14): 허브 챗·텔레그램 "회의: 12/15 14:00 설계 리뷰 (90분)" 또는 "내일 오후 2시 주간 회의"(길이: (90분)·1시간·~15:30, 기본 60분) → Worker visits(kind meeting, 장소 없으면 주소 검색 안 함). 약속(kind appt)은 이동 알림만, 방문·출장·미팅(kind visit)과 회의는 녹음 대상. 폰 전용 앱 android/recorder(자바, Gradle 없이 `scripts/build_recorder.py check|build|install` 이 SDK aapt2·javac·d8·zipalign·apksigner 로 빌드, 허브 `POST /api/meetings/recorder_check|recorder_install`, 서명 키 reports/android/recorder.jks)이 15분마다 `GET /api/phone/meetings`(OwnTracks Basic 계정, 제목·시각만)로 받아 시작 1분 전 정확 알람 → 앱 자체 알림 [녹음 시작|건너뛰기] → 투명 화면을 거쳐 마이크 포그라운드 서비스(안드로이드 14 백그라운드 마이크 제한 회피) → Recordings/Voice Recorder/회의_이름_날짜.m4a(최대 4시간) → 끝 시각에 [녹음 종료|계속 녹음]. 그 폴더를 Syncthing(폰 송신 전용, 공유 전 녹음 13개는 .stignore 로 제외)이 PC inbox 로 → meeting_notes 가 회의록 + 텔레그램에 제목·길이만 알림. 앱이 90분 넘게 안 부르면 Worker 가 시작 때 텔레그램으로 대신 알림(rec_note, state recorder_seen). MacroDroid 는 무료판 7일 연장·상업 라이선스 문제로 안 씀(설치했다 지움). 포털 68e0a39f 배포, 12/14 10:17 '녹음 시험'으로 알림→녹음→Syncthing→회의록→텔레그램까지 실제 확인(말소리 없으면 다른 알림)
- 폰 adb 도구(phone_ctl, 2026-12-14): dump(화면 글자·좌표), packages, market(정해 둔 앱 Play 페이지), owntracks_region(설정 파일로 지역, 한글 이름 가능), rec_list/rec_ignore(Recordings 아래, 통화 녹음 폴더는 막음), battery_exempt. OwnTracks '회사' = 기흥테라타워 37.23135,127.07188 반경 200m. Syncthing 폰 ID RKPHFOS-…-FZ2SUQ3 승인은 `setup_syncthing.py accept <ID>`(허브 `POST /api/meetings/syncthing_accept`), 폰 Syncthing 은 배터리 절약 우선 끔·Wi-Fi 에서 실행
- Syncthing(계획서 W7): setup_syncthing.py(허브 `POST /api/meetings/syncthing`, Windows Python)가 v2 를 %LOCALAPPDATA%\Programs\Syncthing 에 설치, 시작 프로그램 vbs 로 자동 시작, reports/meetings/inbox 를 받기 전용 폴더 meetings-inbox 로 등록(done/failed 무시). PC 기기 ID 는 reports/meetings/syncthing.json. GUI http://127.0.0.1:8384
- 허브 간트 막대 끌기: 가운데=기간 옮기기, 오른쪽 끝=마감 바꾸기 → 확인 카드 → `POST /api/changes`(source gantt) → 승인 대기. Frappe Gantt 는 쓰지 않음

## 팀 에이전트 워크플로우

### 에이전트 역할
| 에이전트 | 프롬프트 | 역할 |
|---|---|---|
| PM | `.claude/agents/pm.md` | 작업 분해, 순서 결정, 팀 조율, 진행 보고 |
| Design Reviewer | `.claude/agents/design-reviewer.md` | HTML/CSS 5단계 분석, 점수화, 개선점 도출 |
| Frontend Dev | `.claude/agents/frontend-dev.md` | 코드 수정 (design_system → HTML 렌더러 순서) |
| QA Engineer | `.claude/agents/qa-engineer.md` | 7단계 검증 (import → 생성 → HTML → CSS → 다크모드 → 회귀) |

### 워크플로우
```
사용자 요청
    ↓
PM: 작업 분해 + 순서 결정
    ↓
Design Reviewer: 현재 상태 분석 → 이슈 목록
    ↓
Frontend Dev: 이슈 수정 (design_system.py 먼저 → HTML 렌더러)
    ↓
QA Engineer: 검증 (PASS → 완료 / FAIL → Frontend Dev로 복귀, 최대 3회)
    ↓
PM: 결과 보고
```

## 슬래시 커맨드

### 운영
| 커맨드 | 설명 |
|---|---|
| `/generate-report [project] [date]` | 리포트 생성 |
| `/dashboard` | 최신 대시보드 정보 |
| `/report-status [date]` | 리포트 상태 확인 |
| `/auto-commit` | 자동 커밋/푸시 (dry-run 기본) |
| `/add-project <name> <path> [profile]` | 프로젝트 추가 |

### 개발
| 커맨드 | 설명 |
|---|---|
| `/design-review [file\|portfolio]` | 디자인 리뷰 실행 |
| `/fix-design [scope]` | 디자인 이슈 수정 |
| `/qa [full]` | QA 검증 실행 |
| `/improve-design [scope]` | 전체 개선 사이클 (PM 조율) |

## 리포트 생성 테스트 명령
```bash
# 단일 프로젝트 (가장 빠름)
python scripts/generate_periodic_reports.py --repo "D:/Project/Program/AutoReport" --output-root "D:/Project/Program/AutoReport/reports/projects/AutoReport" --profile reporting_automation

# 전체 프로젝트
python scripts/generate_multi_project_reports.py

# 자동 커밋 점검
python scripts/auto_commit_push.py --dry-run
```

## 킴스 허브 통합 앱 (2026-12-14)
- 이름: "업무 허브" → **킴스 허브**. PC 허브 `/hub` 와 폰·웹 포털 `/` 이 같은 화면을 쓴다 (`scripts/kims_app.py`, CSS 는 `design_system.APP_CSS`).
  - 기존 허브 화면은 `/hub/classic` (간트에서 날짜 끌어 바꾸기, 근태 신청 등), 기존 폰 포털은 포털 `/classic`.
  - 화면: 홈(6칸 요약: 할 일·승인·다가오는 일정·메일·내 파일·프로젝트) / 캘린더(월·주·목록) / 간트(2주·6주·3달, 큰틀 눌러 펼침) / 메일 / 내 파일 / 챗. 드릴다운: 할 일·승인·프로젝트.
  - 원칙: 페이지 스크롤 없음. 칸·목록은 화면 높이에 맞춰 줄이거나 쪽으로 나누고(‹ ›, 좌우 스와이프, ←→ 키), 자세한 내용은 눌러서 시트(폰 아래, PC 오른쪽)로 본다.
- 데이터: `scripts/app_data.py` 의 `snapshot()` → PC `/api/app/snapshot`. 포털은 `/api/pc/sync` 의 `app`(=`cloud_payload()`, 바뀌었을 때나 30분마다) 를 D1 `app_snapshot` 에 두고, 방문 일정·승인 대기·질문을 더해 `/api/app/snapshot`(로그인 세션) 으로 준다.
  - 내 파일 = 문서 기록부 + 그룹웨어 내 결재·기안(mine) + PC 폴더(`MY_FILES_DIRS`, 없으면 문서·바탕 화면, 깊이 4, 2년, 300개). PC 에서만 `POST /api/app/open {id}` 로 연다(아는 id 만, 경로는 안 받음). 포털엔 전체 경로를 안 올린다.
  - 메일: 제목·보낸 사람·날짜·**미리보기 300자**까지 포털에 올린다 (사용자 결정 2026-12-14). 본문 전체는 여전히 PC 밖으로 안 나감.
  - 방문 일정과 폴더 훑기는 느려서 옛 값을 바로 주고 뒤에서 새로 받는다(`loading` 이면 화면이 6초 뒤 다시 부름).
- 폰 챗: `/api/app/chat` — 일정 넣기·주소·취소·목록은 포털이 바로 처리(후보 버튼 `/api/app/visit-pick`), 나머지는 PC 질문으로 넘겨 2분 안에 답.
- 화면 고친 뒤: `python scripts/build_portal_assets.py`(→ `cloudflare/portal/src/app.js`) 하고 포털 배포. 시험 `tests/test_app_data.py`, `cloudflare/portal/test/app.test.mjs`.

## 미리 준비 + 최종 완료 승인 (2026-12-14, `scripts/prep_work.py`)
- 종류: `mail_reply`(답장이 필요한 메일 → 회신 초안 `reply.md` + 필요하면 첨부 초안 `attach-*.md`), `doc`(Jira 문서 작업 마감 7일 안·진행 중, 캘린더 회의·방문 48시간 안 → 준비 자료), `code`(Jira 개발 작업 시작 7일 안·진행 중, startup_projects 저장소 → 제안 파일 `files/` + `manifest.json` + `plan.md`).
- 흐름: `prep_work.py scan`(일정 새로고침 파이프라인 `run_schedule_refresh.ps1`, 허브 승인 화면 "지금 찾기") → Claude 작업 대기열 `prep_mail_reply|prep_doc|prep_code` (예약 작업 평일 8:40·12:40·17:40, 지시는 `claude_jobs_prompt.md`) → Claude 가 `reports/prep/<id>/` 에 쓰고 `prep_work.py ready <id>` → 상태 review + 텔레그램·ntfy "승인 요청" → 킴스 허브 승인 대기 > 준비함(PC·폰)에서 **최종 완료 승인** / 다시 준비(말 남기기) / 필요 없음 → "완료" 알림.
  - 하루 새 항목 상한: 회신 8, 문서 4, 코드 2. 같은 키는 한 번만.
  - 코드 승인: PC 가 git 낮은 수준 명령(임시 인덱스 + commit-tree + update-ref)으로 `prep/<키>` 브랜치에만 커밋. 작업 폴더·현재 브랜치·main 은 그대로, 합치기·푸시는 사람이. 준비 뒤 파일이 바뀌었으면(base_sha1 불일치) 거절하고 다시 준비하게 함. plan 만 있으면 브랜치 없이 완료.
  - 메일: 확장이 요청 메일을 보낼 때 본문 앞 4000자를 PC 에만 둔다(`reports/mail_requests/bodies/`). Claude 예약 작업만 읽고 Gemini 로는 안 보낸다(대체 처리는 회신 틀만). 메일은 절대 자동 발송하지 않음 — 허브에서 제목·본문 복사.
  - 포털엔 회신·문서 초안 미리보기를 올리고(PC 에서 만든 초안), 코드 내용은 올리지 않는다(폰에선 계획만). 폰 결정은 `/api/app/prep-decide` → D1 `prep_decisions` → PC 동기화 때 적용.
  - Jira·그룹웨어에는 아무것도 쓰지 않는다(완료 승인은 알림만). 시험 `tests/test_prep_work.py`.
- 코드 변경안을 쓰려면 Claude 예약 작업에 해당 저장소 폴더가 연결돼 있어야 한다(없으면 Claude 가 `prep_work.py fail` 로 "저장소 폴더 연결 필요" 표시).

## 새 개발 흐름 (2026-12-14, `scripts/dev_flow.py`, 산출물 HTML `scripts/doc_html.py`)
- 킴스 허브 "개발" 화면 → 새 개발(이름·저장소(모니터링 프로젝트 / 새 폴더 = D:\Project\<이름> git init + 첫 커밋 / 없음)·시작일·요구사항 붙여넣기·파일). 폰은 `/api/app/dev-new` → D1 `dev_requests` → PC 동기화 때 생성.
- 단계(각각 prep_work `dev_*` 항목, Claude 예약 작업이 쓰고 준비함에서 최종 완료 승인): 요구사항 분석서 → 프로그램 계획서 → SW 설계문서 → 코드 변경안(계획서 `code: true` 작업마다, 기존 code 흐름·prep/<키> 브랜치) → 사용자 매뉴얼 → 발표 HTML.
  - 계획서 승인 = Jira 등록 확인: 에픽 생성(`provider.create_issue("epic")`) → `workflow.jira_plan_register.register_plan`(PlanRunStore 로 재시도 안전) → `meetings.json` 회의를 `visit_api("add")` 로 예약(카카오톡 캘린더·녹음 알림). Jira 기간은 기존 동기화로 Google 캘린더. Jira 연결(provider) 없으면 승인 거절.
  - 요구사항 변경(`/api/dev/<id>/change`, 폰 `/api/app/dev-change`): 변경영향분석 + 요구사항 개정판 + `plan_delta.json` → 승인 시 요구사항 판 올림, 날짜 변경은 Jira 변경 승인 대기(create_change), 새 작업은 계획서 개정판, `code` 키는 코드 변경안 다시, `docs` 는 설계·매뉴얼·발표 개정판.
- 산출물: `reports/dev/<id>/docs/` 에 `요구사항분석서|프로그램계획서|SW설계문서|사용자매뉴얼.md/.html`(A4), `발표자료.html`(16:9, section 한 장씩) + `발표자료.json`(PPT 옮기기용 제목·요점·표·노트). 이전 판은 `docs/history/`. PC 에서 `/hub/dev/<id>/<파일>` 로 연다. CSS 는 `design_system.DOC_CSS / SLIDE_CSS`.
- 개발 산출물·코드는 Gemini 대체 없이 Claude 만 쓴다(대체 시각이 오면 24시간 미룸). 시험 `tests/test_dev_flow.py`.
- SW 설계문서 양식(2026-12-15): `scripts/templates/sw_design_template.md` — GreencoreMaster `docs/SW_Design_v2.7` 의 구성·수준(머리말, 1~16장 + 변경 이력, 표 중심, 현행/목표, 코드 변경 계획, 확인 필요, 추적표). Claude 지시는 `claude_jobs_prompt.md` 의 `prep_dev_design`.
- 그림: `scripts/svg_fig.py` 의 `Fig`(가로 900, 흰 바탕, 맑은 고딕, 남색 상자, 신규=주황, 실패=적갈색)로 `<준비함 폴더>/images/figNN_*.svg`. 본문 한 줄 `![그림 N 제목](images/…)` 를 `doc_html.figure` 가 HTML 안에 넣는다(SVG 는 script·on* 속성 제거, PNG 는 data URI, 폴더 밖 경로 거부, 4MB 상한). `<!-- -->` 주석은 코드 블록 밖에서만 지운다.
- 승인되면 `dev_flow._render` 가 images 폴더를 `reports/dev/<id>/docs/images` 로 복사하고 HTML 에 그림을 넣는다. 승인 전 미리보기는 `/hub/prep/<id>/doc/<파일 번호>`(준비함 "문서로 보기 (그림 포함)", PC 만).

## 근태 화면 (2026-12-14)
- 홈 6번째 칸 = 근태(남은 연차·최근 근태), `#leave`: 연차 사용/부여, 남은 연차(인사 기준일 반영), 출장 횟수·장소 기록 수, 다음 근태, 달별 막대(연차 일수 + 출장 점), 목록(연차·휴가 / 출장 / 전체, 달 눌러 거르기). PC 는 지난해 보기(`/api/app/leave?year=`).
- 출장 장소: `reports/leave/places.json`(허브에서 직접 입력, `POST /api/leave/place`) → 없으면 그날의 방문·회의 일정(`reports/leave/visit_log.json`, 포털 방문 목록을 받을 때마다 남김)에서 가져옴.
- 연차 계산(`leave_ledger._reconcile`): 인사 메일(balance.json)의 기준일은 보낸 날일 뿐, 실제 자료는 내역 마지막 날(`data_until`)까지. 내역 합계 = 인사 사용일수이면 그룹웨어 승인 근태 중 내역에 없는 것을 날짜와 상관없이 더하고, 아니면 data_until 이후만 더함. `used_days`=오늘까지, `scheduled_days`=승인된 앞날, `remaining_days`=총 − 사용 − 예정. 근태 화면 "남은 연차" 칸을 누르면 계산 내역 시트.
- 그룹웨어 근태 문서는 확장이 본 목록만 쌓임(현재 2026-08 이후 11건). 1~7월 연차·반차는 인사 내역으로 채워지지만 출장은 인사 메일에 없어 빠질 수 있음.
- 프로젝트별 커밋 활동은 개발 화면·할 일 화면의 "프로젝트" 버튼으로.

## 킴스 허브 창 프로그램·PC 설정 (2026-12-14)
- `scripts/kims_window.py` (Windows 기본 Python 3.12, pywebview 6 + pystray + pillow): "킴스 허브" 창을 작업 영역 오른쪽 끝에 세로로 꽉 차게(너비 기본 480, 마지막 너비 기억 reports/schedule/kims_window.json) 띄운다.
  닫기(X)는 최소화(작업표시줄), 끝내기·오른쪽에 붙이기·항상 위에·새로고침은 알림 영역 아이콘 메뉴. 한 개만 실행(뮤텍스 Local\\KimsHubWindow, 두 번째 실행은 기존 창을 앞으로).
  허브가 안 떠 있으면 기다렸다 열고, 허브가 다시 뜨면 새로 불러온다. 로그 reports/schedule/kims_window.log, 아이콘 reports/schedule/kims_hub.ico.
- 킴스 허브 앱(PC 모드)은 403(허브 재시작으로 토큰이 바뀜)을 받으면 1분에 한 번까지 페이지를 새로 불러온다.
- `scripts/system_setup.py <window|power|check>` 를 허브 `POST /api/system/<cmd>`(토큰)로 실행, 결과는 `GET /api/system`(reports/schedule/system_setup.log).
  window = 패키지 설치 + 시작 프로그램·시작 메뉴 "킴스 허브.lnk" + 창 실행, power = 전원 연결 시 절전·최대 절전 안 함 + 덮개 닫아도 아무것도 안 함(배터리 설정은 그대로, 덮개 값은 숨김 항목이라 `powercfg /qh` 로 읽음),
  check = 허브 로그온 작업(AutoReport_HubProxy_AtLogon)·바로가기·창·전원 상태.

## Claude 우선·검색·회의록·Claude 앱 연결 (2026-12-14)
- 원칙: 생각이 필요한 일은 Claude 가 하고 Gemini 호출은 줄인다. `claude_jobs.mark_seen()`(Claude 예약 작업이 시작할 때 `python3 scripts/claude_jobs.py seen`)이나
  Claude 가 끝낸 일이 36시간 안에 있으면, Gemini 대체 종류(polish_draft, weekly_summary, mail_triage, reply_draft, chat_request, prep_doc)는 Gemini 대신 12시간씩 미룬다.
- 회의록 틀(meeting_notes.note_text): 회의 개요(일시·회의명·장소·참석자·목적) → 요약 → 안건별 논의 → 결정 사항 → 액션 아이템 → 다음 일정 → 전사. 모두 Claude(meeting_notes 일)가 채움.
- 검색(hub_search): 커밋·메일·Jira·문서(회의록 포함)·활동 + PC 내 문서 폴더 파일 이름(file) + 그룹웨어 결재 문서(gw). Gemini 에 넘길 때는 메일·문서 발췌를 빼고 file·gw 는 이름만.
- 허브 챗 규칙(Gemini 안 부름): "회의록"(목록), "<낱말> 찾아줘"(걸린 줄까지, 소스 낱말: 메일·문서·회의록·지라·커밋·활동·파일·결재),
  "…회의에서 … 뭐라고 했어?" 같은 내용 질문(CONTENT_Q_RE → PC 색인 검색 + 걸린 줄 + Claude 안내), "클로드에게: …"(chat_request 로 Claude 대기열).
- Claude 데스크톱 앱 연결: `scripts\install_claude_app_mcp.cmd`(사용자가 실행)가 claude_desktop_config.json 에 mcpServers."kims-hub"
  (Windows Python + scripts/mcp/autoreport_mcp_server.py, env AUTOREPORT_MCP_SCOPE=hub → hub_tools 도구만)를 더하고 백업을 남긴다.
  도구(scripts/mcp/hub_tools.py): search_records, read_document(md·txt·csv·json·html·docx·xlsx, 허브 '파일' 목록·reports 아래만), list_meetings,
  list_mails, get_mail_body(요청 메일 본문 4000자), get_tasks, get_calendar, get_leave, list_files, list_prep, list_dev, add_schedule, request_leave_form(허브 확인 카드),
  propose_jira_change(승인 큐), hub_status, list_approvals, get_activity, 주간보고. Jira·그룹웨어 직접 쓰기 없음. 점검: 허브 `POST /api/system/mcp_check`.
- Claude 앱 연결 최종 방식(2026-12-14): 이 Claude 앱(스토어판, 설정 폴더 Packages\\Claude_*\\LocalCache\\Roaming\\Claude)은 claude_desktop_config.json 항목을 쓰지 않아
  데스크톱 확장 `scripts/mcp/kims-hub.mcpb`(이름 kimshub, 표시 "킴스 허브", server/launch.py 가 저장소의 autoreport_mcp_server.py 를 runpy 로 실행)로 설치했다.
  설정 > 데스크톱 앱 > 확장 프로그램 "관리" > 고급 설정 > 확장 프로그램 설치. hub_tools 를 고치면 Claude 앱을 다시 켜야 반영된다.
- 메일 본문 PC 저장(2026-12-14): 메일 확장(v0.31.0) `saveMailBody` 가 메일을 열 때 본문 앞 2만 자를 `POST /api/mails/body` 로 보내고,
  `mail_log.save_body` 가 reports/mail/bodies/<key>.txt 에 쓰고 같은 제목 메일 기록에 `body` 키로 연결(최대 3000개 보관). 확장 팝업 "메일 본문 PC 저장"으로 끔.
  검색 색인(mail 의 body 열)과 Claude 앱 도구(list_mails 의 '본문 있음', get_mail_body)만 읽는다. Gemini(for_llm)·폰 포털(cloud_payload)에는 안 감.
- read_document 는 pptx(슬라이드·노트), hwpx(Contents/section*.xml), pdf(pypdf, Windows Python 에 설치)까지 읽는다. 예전 .hwp 는 못 읽음.
- 창 숨김(`scripts/quiet_subprocess.py`): 허브(재시작 뒤 콘솔 없음)·refresh_schedule·리포트 생성·주간보고·daily_brief·annual_review·meeting_notes·MCP 서버가
  시작할 때 install() 해서 모든 subprocess 에 CREATE_NO_WINDOW 를 붙인다 (git 실행 때 cmd 창이 뜨던 문제). 새 콘솔·DETACHED 를 고른 호출은 그대로.
- 커밋·push(사용자가 요청할 때만): reports/schedule/git_publish.json(저장소·브랜치·메시지·빼기 목록)을 쓰고 허브 `POST /api/system/git_publish`.
  Windows 의 git(사용자 GitHub 로그인)으로 기본 브랜치면 새 브랜치로 바꿔 커밋하고 push 한다. 결과는 `GET /api/system`.
  main 에 합치기: `POST /api/system/git_merge_main` (앞으로 감기로만, GitHub main 이 앞서 있거나 커밋 안 한 변경이 있으면 멈춤), 노트북은 main 으로 돌아온다.

## 메일 요약 바로가기 (2026-12-15, `scripts/kims_app.py`)
- 킴스 허브 메일 탭 "메일 요약" → 범위 고르기(오늘 받은·안 읽은·어제·최근 7일·첨부·지금 목록 그대로, 받은 메일만 = box≠SENT) → 화면 안 규칙 요약(Gemini·서버 호출 없음, 폰도 같음).
- 요약: 사람이 보낸 / 공지·안내(MSUM_NOTICE) / 알림·광고(no-reply·발신전용·(광고)·스팸관리) 나눔, 먼저 볼 메일(요청·회신·검토·결재·회의·긴급 태그 + 마감 날짜, RE: 메일은 미리보기로만 판단), 같은 주제(RE:/FW:/[..] 뗀 제목), 보낸 사람. 항목 누르면 그 메일을 연다.
- "Claude에게 본문까지 정리 맡기기" = 챗 "클로드에게: 메일 요약 — …"(PC `/api/chat`, 폰 `/api/app/chat` → `phone_reply` 가 ASK_CLAUDE_RE 를 막지 않음) → `chat_request` 일. 지시는 `claude_jobs_prompt.md` 의 "메일 요약" 문단. 시험 `tests/test_app_data.py::test_mail_summary_rules_in_app`(node).

## 출장 경로 캡처·유류비 (2026-12-16, `scripts/trip_route.py`)
- 킴스 허브 근태 → 출장 항목 → "출장 경로 · 유류비": 출장지·출발지·연비(기본 7 km/L)·유가·왕복 → `POST /api/trips/route` → `trip_route.make`.
- 출장지 칸에 "A → B" 로 들르는 곳 여럿(최대 6). 왕복이면 마지막 곳에서 출발지로 돌아오는 길까지 실제 경로로 잰다(편도 ×2 아님). 구간마다 거리·시간·주요 도로(`major_roads`: 같은 이름 합치고 1 km·4% 미만 빼고 6개)·IC/JC(카카오 안내만). 캡처는 번호 표시 지도 + 들른 곳 주소 + 구간 표.
- 경로: 포털 `/api/pc/visit` action `route`(Worker `tripRoute`: 카카오 장소 검색 + 카카오내비 `summary=false` 선, 안 되면 OSRM) → 포털이 옛 버전이거나 실패하면 PC 에서 Nominatim + OSRM.
- 그림: Pillow 로 OSM 타일(reports/trips/tiles 에 30일 캐시) 위에 경로선·출발/도착 표시 + 아래 표(출장일, 출발지, 출장지, 거리 편도·왕복, 연비·유가, 연료 L) + 유류비 상자. 지금 Python 에 Pillow 가 없으면 Windows Python 으로 `trip_route.py render <기록>`.
- 저장: reports/trips/<근태 문서 번호>.json + reports/trips/<날짜>_<출장지>.png, 이미지는 `/hub/trip/<번호>.png`. 기본값 reports/trips/settings.json(출발지·유가는 마지막 값, 연비는 "기본값으로" 체크할 때만 바뀜). 출발지·출장지가 같으면 경로를 다시 찾지 않고 다시 계산만.
- 근태신청서(formId 1222) 출장 표: 번호 | 출장구분(select "출장(외근)") | 시작일시(일자·시간) | 종료일시(일자·시간) | 현지출퇴근(출근·퇴근 체크박스) | 사유(현지 출퇴근 사유 포함). 출장지 칸은 따로 없고 사유에 "장소 목적" 으로 쓴다(예: "현보 본사 마스터EOL 셋업"). 현지출퇴근 출근 체크 = 직출, 퇴근 체크 = 직퇴. 문서 보기 주소 `#/popup?MicroModuleCode=eap&docAuth=0&docID=<번호>&formId=1222&callComp=UBAP002`.
- 확장이 문서를 볼 때 출장 표를 머리글(2줄, "현지출퇴근·출근" 식) 이름으로 읽어 허브 `/api/leave` records[].trip(place, reason, direct_out/in, 시각, fields)으로 보냄 → leave_ledger 에 저장 → 출장 칸 "신청서" 줄, 출장지 기본값(사유), 직출·직퇴 기본값.
- 경로: 출발 = 회사(직출이면 집), 끝 = 회사(직퇴면 집). "주소 확인"(`/api/trips/lookup`)이 곳마다 후보 3개를 보여 주고, 사람이 고른 좌표(confirmed)로만 `/api/trips/route`. 통째로 못 찾으면 앞 낱말부터 줄여 찾는다(`shorter`, matched 표시). 회사·집 주소는 settings.json(origin, home).
- 허브 명령 "12월 17일 그린코어로 출장 직출 직퇴" → intent direct_out/direct_in → 확장이 현지출퇴근 출근·퇴근을 체크하고 사유에 "장소 목적".
- 카카오 장소 검색은 카카오 디벨로퍼스 AutoReport 앱(ID 1693217) "제품 설정 → 카카오맵" 사용 설정이 ON 이어야 한다(2026-12-16 켬, 무료 쿼터 앱이라 다시 끌 수 없음). 꺼져 있으면 Worker `tripPlaces` 가 `kakaoLocalProbe` 결과(403 disabled OPEN_MAP_AND_LOCAL)를 돌려주고, 주소 확인 화면에 "카카오 장소 검색을 못 써서 OpenStreetMap으로" 가 뜬다. 고른 주소는 settings.json places 에 기억.
- 유류비 = 실제 경로 총거리 ÷ 연비 × 유가, 원 단위 반올림. 포털·폰에는 요약 숫자만(좌표·그림 없음). 시험 `tests/test_trip_route.py`, `cloudflare/portal/test/trip.test.mjs`.

## 근태 상신 승인 흐름 (2026-12-16, `scripts/gw_submit.py`)
- 요청: 허브 챗·텔레그램·폰 앱 챗에서 근태 문장(예 "12월 18일 그린코어로 출장 직퇴, 사유 시료 전달") → `gw_submit.request` → 준비함(prep_work) kind `gw_submit` "근태 상신" 항목(신청서.md: 종류·날짜·시간·현지출퇴근·사유·결재선, 출장지 카카오 주소 후보) + 폰 알림(포털 링크). Claude 일은 만들지 않는다. "…채워만 줘/초안/상신은 말고" 는 예전처럼 채우기만 하는 확인 카드.
- 승인(PC 승인 대기 "승인하고 상신" 또는 폰 앱 준비함) → `on_approved` → `hub_routes.queue_command(intent + submit=True + prep_id)` (근무 시간 밖이면 다음 근무일 08:40). "다시 준비"에 남긴 말은 출장지·주소 고침 → 주소 다시 찾아 승인 대기로.
- 확장(v0.33.0): 채우기 → 결재선 → `content.js submitAttendance`: 임시 저장 본문 물음 "취소" → `readBack` 으로 종류·날짜·시간·현지출퇴근·사유(장소 포함)·제목·결재선 이름을 요청과 비교, 다르면 상신 안 함 → 상단 `div.topBtn` "상신" 클릭 → "…하시겠습니까" 물음만 확인, 그 밖의 창은 실패로 그 글을 돌려줌 → 창이 닫히거나 작성 화면을 떠나면 상신 완료. 결과는 `/api/commands/<id>/filled|failed` 의 `submit` 으로.
- `finish_command` 가 prep_id 명령이면 `gw_submit.on_command_done`: 완료·실패 알림, 출장 상신 완료면 `after_submit` = 방문 일정 "일정: M/D 08:30 장소 출장, 주소 (n분)" 넣고 1번 후보로 확정(출발 알림) + 회사·집 주소가 있으면 `trip_route.make(req-<prep id>)` 경로 캡처·유류비.
- 시험 `tests/test_gw_submit.py`, 확장 `node dev/test-trip-fields.mjs`(상신 확인 창·결재선 불일치·오류 창). 실제 상신 화면은 2026-12-16 기준 확인 창 문구를 아직 못 봤다(첫 실제 상신 결과의 dialogs 를 보고 맞출 것).
- 그룹웨어 로그인 풀림(2026-12-16): 확장 v0.34.0 이 로그인 화면을 보면 아이디(32003161)를 채우고 `POST /api/gw/login-needed` → `hub_routes.gw_login_needed` 가 30분에 한 번 폰 알림. 상신 명령이 로그인 때문에 실패하면(`submit.login`) `gw_submit.on_command_done` 이 항목을 승인 대기(review)로 되돌리고 "로그인한 뒤 다시 승인" 알림. 비밀번호는 Claude 가 넣지 않는다: Claude 가 크롬에서 로그인 화면을 만나면 아이디만 넣고 비밀번호는 `chrome_form_request` 카드로 사용자가 직접 입력(또는 크롬 저장 비밀번호를 사용자가 고름). Windows Hello PIN 끄기(chrome://password-manager/settings)는 확장이 열 수 없는 화면이라 사용자가 직접.
- 유가 자동(2026-12-16, `scripts/fuel_price.py`): 오피넷 첫 화면 "유가추이" 자료(`/user/main/mainLineChartNewAjax.do`, DIV_CD=M·SIDO_CD=02, 유종 B027/D047/K015, 최근 30일 전국 평균 원/L)를 오늘 값이 없을 때만 읽어 `reports/trips/fuel_price.json` 에 날짜별로 쌓는다(실패 시 1시간 뒤). 첫 화면 HTML 은 NetFunnel 대기 화면이라 못 읽음. `trip_route.price_for`: 직접 넣은 유가 > 그날(없으면 앞날) 오피넷 전국 평균 > 예전 저장 유가. 기록에 `price_source`·`fuel`(gasoline/diesel/lpg, 설정 `fuel` 기본 휘발유). 손으로 넣은 유가는 더 이상 기본값으로 저장하지 않는다. 키 받은 공식 오피넷 API 로 바꾸려면 `fuel_price._fetch` 만 교체.
- 출장 기본 주소(2026-12-16 사용자): 집 = 영통자이아파트(경기 수원시 영통구 영통로89번길 83), 회사 = 용인기흥테라타워지식산업센터(경기 용인시 기흥구 서천로201번길 11). `reports/trips/settings.json`.
- 근태 상신 재시도: 상신 버튼을 누르기 전 실패(`submit.clicked == False`: 내용 불일치·결재선 실패·양식 못 엶)와 로그인 풀림(`submit.login`)은 `gw_submit.on_command_done` 이 항목을 승인 대기로 되돌린다. 누른 뒤 실패(`clicked` True)는 approved 로 두고 직접 확인하라고 알림(이중 상신 방지). 예전 확장(키 없음)은 예전처럼.
- 텔레그램 승인 버튼: `prep_work.notify(..., buttons=[{"text","data":"p:<prep id>:a|d"}])` → Worker `/api/pc/telegram/send` 가 `p:<12hex>:[ad]` 형식만 버튼으로 붙이고 "킴스 허브 열기" 링크 줄을 더한다. 버튼을 누르면 Worker 가 `appPrepDecide`(폰 앱 준비함과 같은 길)로 PC 에 넘기고 메시지에 "✅ 승인함 (텔레그램)" 을 붙인다. 지금은 근태 상신 승인 요청에만 붙인다. 시험 `cloudflare/portal/test/prep_tg.test.mjs`.
- `tests/test_jira_plan_register.py` CLI 시험은 저장소 위치를 테스트 파일 기준으로 찾는다(예전엔 D:/ 경로 고정이라 다른 곳에서 실패). artest 복사본에는 `.claude/commands`·`.githooks` 도 있어야 test_safe_jira_commands·post-commit 시험이 돈다.
- 근태 빈 칸 알림(2026-12-17 사용자 요청): `gw_submit.missing`(출장만: 출장지·목적. 근태신청서 안내문상 구분·시작·종료 필수, 현지출퇴근 체크 시 사유 필수라 연차 사유는 안 물음)·`defaults_used`(직출·직퇴 말 없음, 기본 시간)를 요청 답장·승인 요청 알림·신청서.md 에 적는다. 챗/텔레그램/폰에 "사유 …", "목적 …", "장소 …", "직출", "직퇴", "직출 직퇴", "둘 다 아님" 을 보내면 `gw_submit.fill_reply` 가 12시간 안의 가장 최근 근태 상신 승인 대기 신청서에 채우고 다시 알린다(`hub_chat.rule_reply`·`phone_reply` 맨 앞).
- 그룹웨어 로그인 풀림 기록: `hub_routes.gw_login_needed` 가 시각을 `reports/commands/gw_login_events.json` 에 남긴다(언제 풀리는지 보려고). 실제 로그인 화면은 두 단계(회사코드·아이디 → "다음" → 비밀번호), 주소 `#/login?logout=Y` 는 서버가 세션을 끊은 것. 한 곳 로그인만 유지되는 것으로 보임(크롬 로그인 때 내장 브라우저가 풀림, 2026-12-16).

## 메일 → 다음 할 일 (2026-12-17, `scripts/mail_actions.py`)
- 사용자 요청: 메일 요약에서 일정 등록·회신 초안(+필요한 자료 초안)·새 개발로 자연스럽게, 단계마다 묻기. 넣은 곳: 허브 앱 메일 화면(PC·폰)과 텔레그램 봇. 메일 확장 요약 패널은 넣지 않음(사용자 선택). 회신 초안은 Claude(본문 PC 밖으로 안 나감).
- `app_data.mails()` 가 메일마다 `reply`(회신 필요해 보이는 이유: 요청·회신·검토·긴급·기한), `guess`(일정 후보: 날짜·시간·장소·제목), `has_body`, `answer`(이미 고른 것)를 싣는다. 포털로 가는 값은 제목·앞 300자로만 계산(본문에서 뽑은 것도 밖으로 안 보냄). PC 화면의 일정 등록은 `POST /api/mail/guess` 로 본문까지 써서 다시 추정.
- 허브 앱: 메일을 열면 회신 필요해 보이면 "회신 초안을 만들까요? [회신 초안][회신 + 자료 초안][괜찮아요]", 그리고 "이 메일로 무엇을 할까요? [📅 일정 등록][✉️ 회신 초안][🧩 새 개발]". 각 단계 시트: 회신(알아서/확인·수락/일정 조율/자료 요청 + 자료 초안 체크 + 한 줄 지시), 일정(날짜·시간·제목·장소·길이 확인), 새 개발(이름 확인). PC 는 `POST /api/mail/action`, 폰은 포털 `/api/app/mail-action`.
- 텔레그램: "메일 요약" 또는 /메일 → 먼저 볼 메일(회신 필요·안 읽음·최근 2일) 6통과 번호별 [📅 일정][✉️ 회신][🧩 개발] 버튼. 버튼 데이터 `m:<메일 id>:<코드>` (r0/r1 회신(자료 빼기/같이) → q<스타일><자료> 확정, e → E 일정 확인·넣기, d → D 개발 확인, x 괜찮아요, c 취소). 일정은 Worker 가 바로 `addVisit`("회의: M/D HH:MM 제목, 장소 (분)"), 회신·개발·괜찮아요는 상태 `mail_actions` 에 쌓아 PC 동기화(`portal_sync` → `mail_actions.apply`)가 처리하고 결과를 알린다.
- 묻기: `mail_actions.offer_new` 가 동기화마다 36시간 안에 들어온 회신 필요해 보이는 메일을 텔레그램으로 묻는다(한 번에 3통, 하루 12통, 한 번 물은 메일은 다시 안 물음, `reports/mail/offers.json`, `"paused": true` 면 멈춤). 예전처럼 요청 메일에서 회신 초안을 바로 만들던 `prep_work.scan` 의 mail_reply 는 `PREP_MAIL_REPLY_AUTO=1` 일 때만.
- Claude `prep_mail_reply`: source 의 `with_docs`(자료 초안 만들지), `style`, `note` 를 따른다(claude_jobs_prompt.md).
- 허브 중복 실행 방지(2026-12-17): 재시작이 겹쳐 jira_proxy 가 두 개 떠서 텔레그램 알림이 두 번 간 일이 있었다. 이제 새로 뜬 허브가 `reports/.proxy.pid` 에 pid 를 쓰고, 다른 pid 를 본 허브는 15초 안에 스스로 끝난다.

## 개발 문서를 폰에서 보기 (2026-12-17, `scripts/portal_docs.py`)
- 동기화마다 승인된 개발 산출물 HTML(`reports/dev/<id>/docs/*.html`)과 준비함의 개발 문서 초안(승인 대기·승인, `/hub/prep/<id>/doc/<n>` 과 같은 그림 포함 HTML)을 포털에 올린다(`POST /api/pc/doc {key, html}`, 바뀐 것만 — `reports/portal/docs_sent.json` 해시, 없어진 것은 `{keep: [...]}` 로 지움, 한 번에 8개, 1.8MB까지).
- 폰 킴스 허브(로그인 쿠키)에서 PC 와 같은 주소 `/hub/dev/<id>/<파일>.html`, `/hub/prep/<id>/doc/<n>` 로 열린다. Worker 는 스크립트 막는 CSP 로 보여 준다. 코드·코드 변경안·요구사항 원문(input/)·메일 본문은 올리지 않는다.
- 폰 개발 화면: 산출물 [열기], 준비함 [문서로 보기 (그림 포함)], [다시 만들기](설계·매뉴얼·발표, `/api/app/dev-stage` → PC `dev_flow.restart_stage`, 준비 중·승인 대기면 거절).
- 개발 승인 요청 텔레그램은 [✅ 최종 완료 승인] 버튼(`p:<id>:a`)과 "킴스 허브 열기"가 붙고, 계획서는 "Jira 큰틀 1·작업 N·부작업 M·회의 K" 를 적어 보낸다.

## 메일 첨부 저장·찾기·보내기 (2026-12-17, `scripts/mail_attach.py`)
- 메일 확장(v0.35.0)이 그룹웨어에서 연 메일의 첨부를 받아 `POST /api/mails/attachment` 로 보낸다(광고·no-reply 제외, 파일당 30MB). 허브는 `문서\메일첨부\YYYY-MM\보낸사람_파일이름` 에 저장(같은 내용이면 다시 안 씀, 이름이 겹치면 "(2)"), 기록 `reports/mail/attachments.json`, 확장이 뽑은 글자 `reports/mail/attach_text/<id>.txt`. 저장 위치는 `MAIL_ATTACH_DIR` 로 바꿀 수 있다. 확장이 보낸 사람·날짜를 못 읽으면(실제 메일 화면에서 그랬음) 제목으로 찾은 메일 기록의 보낸 사람·날짜를 쓰고, 예전에 "보낸사람_" 으로 저장된 것은 `known` 호출 때 고쳐 이름을 바꾼다. 실제 확인(12/17): GCPAS 통합 EOL 컨셉 pptx 13.4MB 저장·글자 추출·내용 검색·허브 메일 화면 첨부 목록까지 됨.
- `POST /api/mails/attachments/known` 은 이미 저장한 첨부 이름(같은 제목·보낸 사람), `POST /api/mail/attach-open`(허브 화면 토큰 필요)은 PC 에서 파일 열기.
- PC 검색 색인에 source `attach`(이름·보낸 사람·제목·글자 앞 2만 자). Gemini 용 검색 결과에는 첨부 글자를 넣지 않는다.
- 허브 앱 메일 화면에 그 메일의 첨부 목록과 [열기](PC). 회신 초안 일(prep mail_reply)의 source 에 `attachments`(이름·경로·글자 파일)가 붙어 Claude 가 읽는다.
- 챗(PC·폰·텔레그램): "그린코어 견적 파일 찾아줘"(파일·첨부·문서·자료·견적서 같은 말이 있어야) → 메일 첨부·PC 파일(문서·바탕 화면·다운로드) 번호 목록. 이어서 "1번 열어줘"(PC 허브 챗) / "1번 보내줘"(폰·텔레그램 → Worker `/api/pc/telegram/document` 가 텔레그램 sendDocument, 20MB까지, 사람이 요청할 때만). 마지막 목록은 `reports/mail/last_found.json`.
