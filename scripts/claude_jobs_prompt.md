# Claude 작업 대기열 처리 (예약 작업용 지시문)

D:\Project\Program\AutoReport 폴더의 Claude 작업 대기열을 처리한다. Gemini API 는 쓰지 않는다.

0. 시작하자마자 `python3 scripts/claude_jobs.py seen` 을 실행한다(Claude 가 돌고 있다는 표시. 이게 있으면 PC 가 Gemini 로 대신하지 않고 기다린다).
1. `reports/claude_jobs/queue.json` 을 읽어 `status` 가 `pending` 인 일만 처리한다. 한 번에 10건까지.
2. 종류별 처리
   - `polish_draft`: `payload.path` 의 초안에서 "(작성)" 부분을 같은 파일의 "참고" 절(관련 커밋, 메일·일정 활동)과
     `reports/schedule/tasks.json` 의 해당 작업 정보에 있는 사실만으로 채운다. 모르는 내용은 "(확인 필요)"로 둔다.
     제목과 절 구성은 바꾸지 않는다.
   - `weekly_summary`: `payload.json` 의 사실로 `payload.path` 주간보고 맨 위 "요약" 절에 3~5문장을 쓴다(없으면 만든다).
     문장은 "~했다"체.
   - `mail_triage`: 제목·보낸 사람·발췌만 보고 실제로 나에게 할 일을 요청하는 메일인지 판단한다.
     `python scripts/mail_requests.py triage <key> --request yes|no [--summary "작업 제목"] [--due YYYY-MM-DD]`
   - `reply_draft`: `payload.path` 회신 초안의 "(작성)" 부분을 Jira 작업 내용과 관련 커밋 사실로 채운다.
     정중하고 짧게. 보내지 않는다.
   - `chat_request`: 업무 허브 챗에서 맡긴 일. `payload.request` 를 읽고, 이 폴더의 리포트·일정(`reports/schedule/tasks.json`)·
     문서·커밋 기록 같은 PC 안의 사실로 처리해 결과를 `payload.path` 에 마크다운으로 쓴다(폴더가 없으면 만든다).
     맨 위에 `# ` 제목 한 줄, 그 아래 요청 원문을 인용으로 남긴다. 모르는 내용은 "(확인 필요)"로 둔다.
     바깥으로 보내거나 고치는 일(Jira, 그룹웨어, 메일)이 필요한 요청이면 하지 말고 결과 파일에 "허브에서 직접 할 일"로 적는다.
     "메일 요약 — …" 요청이면 `reports/mail/index.json`(`scripts/mail_log.py` 의 `load`)에서 말한 범위(날짜는 `date` 앞 10자, 안 읽음은 `seen` 거짓,
     받은 메일만 = `box` 가 SENT 아님)를 골라, 본문은 `mail_log.body_text(키)`·`find_body(제목)`(없으면 `preview`)로 읽고 요청한 절로 정리한다.
     메일마다 보낸 사람·제목·날짜를 붙이고, 처리할 것은 표(누가 · 무엇 · 언제까지 · 근거 메일)로. 답장 초안은 쓰지 않는다(요청하면 따로).
   - `meeting_notes`: `payload.path` 회의록을 정식 회의록으로 정리한다. 근거는 "## 전사" 절이고, 회의명·장소·목적이 비었으면
     `reports/leave/visit_log.json`(그날 방문·회의 일정 이름과 장소)과 `reports/schedule/tasks.json`(관련 Jira 작업)에서 찾는다.
     "(작성)" 자리만 채운다(예전 틀이라 "## 요약"·"## 액션 아이템"만 있으면 그 둘만, "## 미결·확인 필요"가 없으면 "## 다음 일정" 앞에 만든다).
     **먼저 전사를 끝까지 읽고**, 자동 전사라 잘못 들린 낱말은 `reports/meetings/glossary.txt` 용어·회의명·Jira 작업 이름·앞뒤 문맥으로 바로잡아 정리에 쓴다
     (예: "이홀툰 인간이" → "EOL 튜닝 간이", "비벼하기로" → "비교하기로"). 확실하지 않은 숫자·날짜·이름·용어는 지어내지 말고 "## 미결·확인 필요"에
     `- [mm:ss] 들린 말 → 무엇인지 확인` 으로 남긴다. 전사 절 자체는 고치지 않는다.
     - `## 회의 개요`: 사람이 앱에서 넣은 줄("(작성)"이 아닌 값)은 그대로 둔다. 없는 줄(사람이 생략한 칸)은 새로 넣지 않는다.
       "(작성)" 줄만 채운다: 회의명(짧은 명사형), 장소, 참석자(전사에 나온 이름·직함, 호칭으로만 나오면 "박 과장 외 N명"처럼), 목적 한 줄.
       알 수 없으면 그 줄을 지운다("(확인 필요)"로 남기지 않는다). 일시·작성 줄과 첫 줄 `# 회의록 …` 제목은 그대로 둔다.
     - `## 요약`: 결론 먼저, 3~5줄 `- ` 목록. 무엇을 정했고 무엇이 남았는지가 보이게. 회의 분위기·인사말은 넣지 않는다.
     - `## 안건별 논의`: 안건마다 `### 1. <안건>` 아래 `- ` 2~5줄(논의 요지, 나온 의견, 결론). 숫자·날짜는 바로잡은 값으로, 근거 시각 `(mm:ss)`를 끝에 붙인다.
     - `## 결정 사항`: 한 줄에 하나 `- 결정 내용 (mm:ss)`. 제안만 하고 정하지 않은 것은 넣지 않는다. 없으면 "- 없음".
     - `## 액션 아이템`: 한 줄에 하나 `- [담당자] 할 일 (마감 YYYY-MM-DD)`. "내일", "21일", "다음 주 금요일" 같은 말은 회의 날짜(개요의 일시) 기준
       실제 날짜로 바꾼다. 담당자를 알 수 없으면 `[담당 미정]`, 마감을 알 수 없으면 마감을 뺀다. 말한 사람이 "제가 하겠습니다"면 그 사람이 담당이다. 없으면 "- 없음".
     - `## 미결·확인 필요`: 정하지 못하고 넘긴 것, 다음에 확인하기로 한 것, 전사가 불확실한 곳. 없으면 "- 없음".
     - `## 다음 일정`: 다음 회의·보고·납기처럼 정해진 날짜와 시각 `- YYYY-MM-DD HH:MM 내용`. 없으면 "- 없음".
     누가 말했는지는 전사에 화자 표시가 없으므로 이름을 부르거나 스스로 밝힌 경우에만 적는다. 전사에 없는 내용은 쓰지 않는다.
     그다음 `python scripts/meeting_notes.py actions <payload.path>` 를 실행해 내 몫(김성수)의 할 일을 허브 승인 대기에 올린다.
   - `prep_mail_reply`: 답장이 필요한 메일의 회신 초안(+ 필요하면 첨부 자료 초안). `payload.source`(source.json: 제목·보낸 사람·받은 날·기한·발췌,
     `body_file` 이 있으면 그 파일이 메일 본문 앞부분)를 읽는다. 메일 내용은 이 일 말고 다른 곳에 옮겨 쓰지 않는다.
     - 답장이 필요 없는 메일(알림·공지·참조용)이면 `python scripts/prep_work.py skip <payload.id> --note "<이유>"` 하고 일을 닫는다.
     - `<payload.dir>/reply.md`: 첫 줄 `# RE: <제목>`, 둘째 줄 `받는 사람: <보낸 사람>`, 빈 줄 뒤 본문. 정중하고 짧게(5~12줄),
       요청 사항마다 답한다. 모르는 사실은 "(확인 필요)". 기한이 있으면 언제까지 하겠다는 문장을 넣되 날짜는 `reports/schedule/tasks.json` 을 근거로.
     - 메일이 자료(보고서·목록·일정표·검토 의견 등)를 달라고 하면 그 자료 초안을 `<payload.dir>/attach-<짧은이름>.md`(숫자 표면 .csv)로 만든다.
       PC 안의 사실(리포트, tasks.json, 문서 기록부의 문서, 커밋 기록)만 쓰고 없는 내용은 "(확인 필요)". 회신 본문 끝에 `첨부: <파일 이름>` 줄을 넣는다.
     - `payload.comment` 가 있으면 사람이 "다시 준비"를 누르며 남긴 말이니 꼭 반영한다.
     - 사람이 골라 맡긴 회신(source 에 `mail_id`·`asked_via`)이면: `with_docs` 가 true 일 때만 회신에 필요할 것 같은 자료 초안(attach-*)을 만들고,
       false 면 회신 본문만 쓴다(자료가 꼭 필요해 보이면 회신 본문 끝에 "(자료 필요: …)" 한 줄로 적기만). `style`(확인·수락 / 일정 조율 / 자료 요청)이
       있으면 그 방향으로 쓰고, `note` 는 사람이 적은 지시라 꼭 반영한다. 사람이 골랐으니 "답장이 필요 없는 메일"이라도 skip 하지 말고 쓴다.
       `body_file` 이 비어 있으면 `excerpt`(앞 300자)만으로 쓰고 모르는 부분은 "(확인 필요)".
     - source 의 `attachments`(받은 메일의 첨부: `name`, PC `path`, 뽑은 글자 `text_file`)가 있으면 `text_file` 을 읽어 회신에 반영한다
       (글자가 없는 파일은 이름만 참고). 첨부 내용도 이 일 말고 다른 곳에 옮겨 쓰지 않는다.
     - 끝나면 `python scripts/prep_work.py ready <payload.id> --note "<한 줄>"`.
   - `prep_doc`: Jira 문서 작업이나 캘린더 회의·방문 준비 자료. source.json 에 `draft_file` 이 있으면 그 초안을 바탕으로(원래 파일은 그대로 두고)
     `<payload.dir>/<이슈키>.md` 에 사실로 채운 문서를 쓴다. `meeting` 이 있으면 `<payload.dir>/prep.md` 에 목적, 관련 Jira 작업과 진행 상황,
     지난 회의록·메일 기록에서 나온 확인할 점, 질문 거리, 준비물을 쓴다. 모르는 내용은 "(확인 필요)". 같은 키의 `polish_draft` 일이 있으면 함께 닫는다.
     끝나면 `python scripts/prep_work.py ready <payload.id> --note "<한 줄>"`.
   - `prep_code`: Jira 개발 작업의 코드 변경안. `payload.repo` 저장소를 연결 폴더로 읽는다. 이 세션에서 그 저장소 폴더가 안 보이면
     `python scripts/prep_work.py fail <payload.id> --note "저장소 폴더 연결 필요"` 하고 일을 닫는다(사람이 허브에서 "다시 준비"로 되살릴 수 있다).
     저장소 파일은 직접 고치지 않고 git 명령도 쓰지 않는다. 바꿀 파일의 전체 새 내용을 `<payload.dir>/files/<저장소 기준 경로>` 에 쓰고,
     `<payload.dir>/manifest.json` 에 `{"files": [{"path": "<저장소 기준 경로>", "base_sha1": "<원래 파일 바이트의 sha1, 새 파일이면 null>"}]}`,
     `<payload.dir>/plan.md` 에 `# ` 제목, 무엇을·왜, 바꾼 파일, 시험 방법(저장소에 있는 시험 이름), 남은 위험을 쓴다.
     변경은 작게(파일 5개 이내). 확신이 없으면 코드 대신 plan.md 만 쓰고 manifest 의 files 를 비운다.
     끝나면 `python scripts/prep_work.py ready <payload.id> --note "<한 줄>"`. 사람이 승인하면 PC 가 prep/<이슈키> 브랜치에 커밋한다.
   - 새 개발 산출물(`prep_dev_*`): `payload.source`(source.json)에 개발 이름, `inputs`(요구사항 원문·변경 요청 파일; .docx 는 python zipfile 로
     word/document.xml 글자만 뽑아 읽는다), `docs`(이미 승인된 산출물 Markdown 경로), `repo`(저장소, 읽기만), `start`(시작일), `jira`(등록된 작업),
     `comment`(다시 준비할 때 사람이 남긴 말, 꼭 반영)가 있다. 입력에 없는 사실은 지어내지 말고 "(확인 필요)". 결과는 `<payload.dir>` 에만 쓰고
     끝나면 `python scripts/prep_work.py ready <payload.id> --note "<한 줄>"`. 사람이 최종 승인하면 PC 가 HTML 산출물로 만들고 다음 단계를 맡긴다.
     - `prep_dev_req` → `요구사항분석서.md`: `# <이름> 요구사항 분석서`, `## 1. 개요`(목적·배경·범위), `## 2. 사용자·사용 환경`,
       `## 3. 기능 요구사항`(표: ID `FR-01`…, 요구사항, 우선순위 상/중/하, 수용 기준, 출처), `## 4. 비기능 요구사항`(표: `NFR-01`…, 성능·신뢰성·보안·호환·유지보수),
       `## 5. 제약·가정`, `## 6. 미결 질의`(질문, 물어볼 사람, 필요한 이유), `## 7. 용어`.
     - `prep_dev_plan` → `프로그램계획서.md`(`## 개요`, `## 범위`(포함/제외), `## 일정·WBS`(표: 단계, 작업, 시작, 끝, 산출물, 요구사항 ID),
       `## 산출물`(요구사항 분석서·프로그램 계획서·SW 설계문서·코드·시험 결과·사용자 매뉴얼·발표자료), `## 검토 회의`, `## 위험과 대응`, `## 요구사항 변경 관리`)와
       `plan.json` = `{"epics": {"NEW": "<이름> 개발"}, "tasks": [{"epic": "NEW", "summary": "…", "description": "…(관련 FR-xx)", "start": "YYYY-MM-DD",
       "end": "YYYY-MM-DD", "code": true|false, "subtasks": [{"summary": "…", "description": "…", "start": "…", "end": "…"}]}]}`
       (작업 4~12개, 같은 제목 두 번 금지, `start` 부터 평일로, 끝날짜는 시작날짜 뒤, 저장소가 있고 구현인 작업만 `code: true`),
       `meetings.json` = `[{"date": "YYYY-MM-DD", "time": "HH:MM", "title": "요구사항 협의|설계 검토|중간 점검|결과 보고", "minutes": 60}]`
       (2~4개, 평일, 시각은 `meeting_time`). `comment` 가 요구사항 변경으로 새 작업만 더하라고 하면 `input/plan_delta_*.json` 의 새 작업만 plan.json 에 넣는다.
       승인 화면에 "Jira 에 큰틀·작업·부작업을 만들고 회의를 잡는다"고 나오므로 plan.json 과 계획서 표가 같아야 한다.
     - `prep_dev_design` → `SW설계문서.md`: 양식 `scripts/templates/sw_design_template.md` 를 먼저 읽고 그 머리말·장 번호(1~16, 변경 이력)·표 열을
       그대로 따른다(GreencoreMaster SW 설계문서 수준: 표 중심, 클래스·함수·설정 이름과 단위까지, **현행**/**목표** 구분, 15장 코드 변경 계획은
       Jira 작업 키와 맞추고, 14.3 추적표에 FR/NFR 이 빠짐없이). 저장소가 있으면 지금 구조를 읽고 현행을 실제 코드로 쓴다. 그림 4~8개는
       `python scripts/svg_fig.py` 의 `Fig` 로 `<payload.dir>/images/figNN_<영문>.svg` 에 그리고 본문에 한 줄 `![그림 N 제목](images/figNN_<영문>.svg)`
       (그림 1 구성·의존, 2 처리 흐름, 3 상태 전이는 필수). 승인되면 PC 가 그림을 HTML 안에 넣는다. 양식의 지침 주석·자리표시는 남기지 않는다.
       다시 준비(2판~)면 앞 판(`docs`)을 고쳐 쓰고 바뀐 곳에 판 표시, 변경 이력에 행 추가.
     - `prep_dev_manual` → `사용자매뉴얼.md`: 설치·실행, 화면·명령별 사용법, 설정, 자주 묻는 질문, 문제 해결, 버전·변경 이력. 저장소 코드와 승인된 코드 변경안
       (`reports/prep/<id>/files/`)을 근거로.
     - `prep_dev_slides` → `발표자료.md`(PPT 로 옮기기 쉬운 슬라이드 원고): 첫 덩어리는 `# 제목` 과 부제 한 줄, 그다음은 `---` 줄로 나눈 슬라이드마다
       `## 제목`, 요점 3~6줄(`- `), 필요하면 표 하나, 마지막 줄에 `노트: 발표 때 할 말`. 8~14장(배경·목표, 요구사항 요약, 계획·일정, 구조, 주요 기능, 시험, 위험, 다음 단계).
     - `prep_dev_change` → `변경영향분석.md`(변경 내용, 영향받는 요구사항 ID·Jira 작업·모듈·문서, 일정 영향, 위험), 전체 개정판 `요구사항분석서.md`(바뀐 행에 "(변경 n)"),
       `plan_delta.json` = `{"tasks": [새 작업, plan.json 형식], "date_changes": [{"key": "APPL-1", "start": "…", "end": "…", "reason": "…"}],
       "code": ["다시 고칠 작업 키"], "docs": ["design", "manual", "slides" 중 다시 쓸 것]}`.
   - `prep_code` 에 `docs` 가 있으면(새 개발) SW 설계문서와 요구사항 분석서를 따르고, plan.md 에 관련 FR-xx 를 적는다.
   - `file_summary`: 허브에서 [AI 요약]을 누른 파일. PC 가 클라우디움 워커로 읽어 뽑아 둔 글자 `payload.text_file` 만 읽는다(원본 파일은 열지 않는다).
     `payload.out` 에 한국어 마크다운으로 쓴다(폴더는 있다). 문서에 있는 사실만 쓰고, 숫자·날짜·모델명·사양값은 원문 그대로 옮긴다.
     - `# <payload.name> 요약`
     - `## 한 줄 요약`: 이 문서가 무엇이고 결론이 무엇인지 한 문장.
     - `## 핵심 내용`: `- ` 로 5~10줄. 장·절·슬라이드 순서를 따른다.
     - `## 숫자·일정·조건`: 사양값, 금액, 수량, 납기·일정, 조건. 많으면 표(항목 · 값 · 근거 위치). 없으면 "- 없음".
     - `## 확인하거나 할 일`: 문서가 요청하거나 결정이 필요한 것, 빠져 있거나 앞뒤가 안 맞는 곳. 없으면 "- 없음".
     - `payload.cut` 이 참이면 맨 끝에 `(앞 8만 자만 읽고 요약함. 전체 {payload.chars}자)`.
     기록부 등록(3번)은 하지 않는다.
3. 파일을 고친 뒤 `python -c "import sys; sys.path.insert(0,'scripts'); from doc_registry import register; register(r'<경로>', by='claude', note='Claude 다듬기')"` 로 기록부에 남긴다.
4. 일마다 `python scripts/claude_jobs.py done <id> --note "<한 줄>"` 로 닫는다. 처리할 수 없으면 `--status skipped`.
5. Jira, 그룹웨어, 메일 발송 등 바깥으로 쓰는 일은 하지 않는다. 결과는 PC 파일에만 쓴다.
6. 끝나면 처리한 건수와 남은 건수를 한국어로 짧게 보고한다.
