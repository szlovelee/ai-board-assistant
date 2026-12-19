# ai-board-assistant

Markdown 학습 노트를 모아 탐색하고 복습하는 로컬 AI 게시판.

## 서비스 개요

- **주제:** Notebook(게시글)에 학습 내용을 기록하고, Sticky Memo(댓글 형식의 추가 글)와 Page Flags(태그)로 정리한다.
- **배경:** 노트가 쌓이면 전에 공부한 내용을 찾거나 연결하기 어렵다. 읽고 기록했다는 사실만으로는 실제로 이해했는지도 알기 어렵다.
- **목적:** 관련 Notebook을 찾아 다시 읽고, 구간별 서술형 퀴즈와 답변 기록으로 다시 볼 내용을 확인한다. AI 판단과 학습 점수는 전체 개념의 숙달을 증명하지 않는다.

## 기능과 화면

아래는 로컬 서버의 Notebook 37개가 있는 데이터에서 캡처한 **데스크톱 1440×900** 화면이다. 데이터베이스 내용은 저장소에 포함되지 않아 새 환경의 화면은 다를 수 있다.

### 홈 · `#/`

Notebook을 점으로, 내용 유사도로 추천된 연결을 선으로 보여 준다. 점을 선택하면 해당 Notebook으로 이동한다. 연결은 검증된 선수 지식 관계가 아니다.

![홈의 Notebook 그래프](docs/images/home.png)

### Notebook 목록 · `#/list`

제목·작성자·작성일·Page Flags·Sticky Memo 수를 확인한다. Page Flags 필터와 뜻이 비슷한 Notebook을 찾는 의미 검색을 제공한다.

![Notebook 목록과 필터](docs/images/list.png)

### Notebook 상세 · `#/posts/{id}`

Markdown 본문과 Sticky Memo를 읽고 작성·수정한다. 왼쪽 AI 패널에서는 일반 개념 설명을 질문하고, 답변을 확인한 뒤 Sticky Memo 초안으로 저장할 수 있다. **과제의 AI 요약 버튼은 아직 없다.**

![Notebook 상세와 AI 질문 패널](docs/images/detail.png)

### Notebook 작성 · `#/new`

Markdown·이미지·Page Flags를 입력한다. `AI 점검하기`는 제목·Page Flags·내용 수정과 오류 가능성을 제안하지만, 점검만으로 저장하거나 본문을 자동 수정하지 않는다. `직접 입력`으로 AI 없이 작성할 수도 있다. 수정은 상세에서 진입한다.

![Notebook 작성 화면](docs/images/editor.png)

### 학습 가이드 · `#/assistant`

Page Flags별 Notebook 그래프, 평균 학습 온도와 다음 학습을 보여 준다. Page Flag를 선택하면 해당 범주의 Notebook으로 범위를 좁힌다. 온도는 퀴즈 기록 기반 점수의 표시이지 실제 숙달률이 아니다.

![학습 가이드의 Page Flags 그래프](docs/images/guide.png)

**개념 상세 · `#/assistant/concepts/{id}`:** Notebook의 구간별 상태와 관련 Notebook을 확인하고, 한 구간의 서술형 퀴즈에 답하거나 다시 답한다.

![개념 상세의 구간별 학습 화면](docs/images/concept.png)

### AI Agent · `#/agent`

질문을 입력하면 학습 상태·개념 상세·Notebook 검색 근거 중 필요한 읽기 도구를 골라 학습 순서·복습 방법·관련 Notebook을 안내하는 프로토타입이다. Agent는 Notebook을 저장하지 않는다. 과제의 요청 유형 4가지와 작성 화면 통합은 미완료다.

![독립 AI Agent 탭](docs/images/agent.png)

## 아키텍처

| 영역 | 기술 | 역할 |
|---|---|---|
| 화면 | HTML·CSS·JavaScript, `fetch`; Markdown·KaTeX·Mermaid | 화면 이동, API 호출, 본문·수식·도표 표시 |
| 앱 서버 | Python·Flask | 게시판·학습·RAG·Agent HTTP API와 저장·색인 처리 |
| 원본 데이터 | MongoDB | Notebook·Sticky Memo와 퀴즈 기록 저장 |
| 검색 벡터 | 로컬 Chroma, Gemini `gemini-embedding-2` | Notebook 조각 임베딩 저장·유사도 검색 |
| AI 생성 | Gemini `gemini-3.5-flash-lite` | 근거 답변, 작성 점검, 퀴즈 판단, Agent 판단 |
| MCP 서버 | Python FastMCP(별도 프로세스) | 외부 MCP 호스트가 호출할 게시판 도구 노출 |

```mermaid
flowchart LR
    Browser["브라우저"] -->|"fetch · HTTP JSON"| Flask["Flask 앱 서버<br/>게시판·학습·RAG·Agent API"]
    Host["외부 MCP 호스트"] -->|"MCP JSON-RPC · stdio"| MCP["별도 MCP 서버"]
    MCP -->|"로컬 HTTP JSON"| Flask
    Flask --> Mongo[("MongoDB<br/>Notebook·학습 기록")]
    Flask --> Chroma[("Chroma<br/>검색 벡터")]
    Flask --> Files[("로컬 파일<br/>업로드 이미지")]
    Flask -->|"임베딩·생성 API"| Gemini["Gemini"]
```

브라우저는 Flask에 직접 요청하고 MCP 서버와는 통신하지 않는다. MCP 서버도 DB나 Gemini에 직접 접속하지 않고 **같은 Flask API**를 호출한다. Agent는 Flask 안에서 읽기 도구와 RAG 경로를 사용한다. 상세 모듈·API는 [아키텍처 문서](docs/ARCHITECTURE.md)에 있다.

## AI 도구: 쌓인 노트를 어떻게 활용하는가

### RAG · 다시 찾기와 근거 있는 답변

- **적용 분야:** 목록의 의미 검색, Notebook을 근거로 한 답변 API, Agent의 짧은 근거 안내.
- **선택 이유:** 노트가 늘면 단어가 정확히 일치하지 않아도 관련 내용을 찾아야 한다. 모델의 일반 지식만으로 답하면 *내 Notebook의 내용*과 섞일 수 있어 검색 결과와 출처로 답변 범위를 제한한다.
- **적용 방법:** 제목·본문·Page Flags·Sticky Memo를 검색 문서로 만들고, 긴 본문은 구간별 조각으로 나눠 Gemini embedding을 Chroma에 저장한다. 질문과 유사한 조각을 찾아 기준 점수 미만을 제외하고, 남은 조각을 Gemini에 전달해 답한다. 근거가 없으면 근거 부족으로 처리한다. **출처 있는 답변 API는 있지만 독립 AI 도우미 질문 화면은 현재 없다.**

### MCP · 같은 노트를 도구로 사용하기

- **적용 분야:** 외부 AI 호스트에 기존 Page Flags 조회(`list_page_flags`), Notebook 저장(`save_markdown_note`), 검색(`search_notes`), 학습 상태 조회(`get_study_status`), 본문·Sticky Memo 요약(`summarize_note`) 도구를 제공한다.
- **선택 이유:** AI가 노트를 활용할 때 화면 동작을 흉내 내거나 별도 DB 로직을 중복 구현하지 않도록 게시판 기능을 명시적인 입력·결과를 가진 도구로 노출한다.
- **적용 방법:** 외부 MCP 클라이언트 에이전트가 Markdown을 읽고 `list_page_flags()`로 서버의 현재 이름을 조회한다. 본문에 맞는 기존 Page Flags를 우선 고르고, 부족하거나 맞는 이름이 없으면 새 이름을 만든 뒤 제목과 함께 `save_markdown_note(markdown, title, page_flags)`에 넘긴다. MCP 서버는 이 값을 검증해 로컬 Flask 저장 API로 보내며 서버 AI 제안 API는 부르지 않는다. 저장 후 RAG 색인·그래프 조회는 앱 서버가 처리한다. 도구 요청·응답은 로컬 테스트로 확인했지만 **외부 MCP 호스트 연결은 확인하지 않았다.**

### Agent · 무엇을 다시 공부할지 판단하기

- **적용 분야:** `#/agent`에서 학습 순서, 복습 방법, Notebook 근거 질문에 응답한다.
- **선택 이유:** 단순 검색 결과만으로는 퀴즈 기록과 약한 구간을 함께 살펴 “다음에 무엇을 공부할까”라는 질문에 답하기 어렵다.
- **적용 방법:** Gemini가 학습 상태 도구, 개념 상세 조회, RAG 근거 안내 중 하나를 선택한다. 서버가 결과를 실행·관찰해 다시 판단하고 답변과 관련 Notebook을 표시한다. 반복 횟수·중복 호출 제한, 도구 실패 반영, 실행 기록을 둔다. **작성 점검과 중복 확인을 수행하는 Agent는 아니다.**

## 한계 및 기타 기록

- **과제와의 차이:** AI 도우미 질문·답변·참고 글 화면, Notebook 상세 AI 요약 버튼, Agent 요청 유형 4가지와 작성 화면 통합 시연은 미완료다. [현재 작업](docs/TODO.md)과 [과제 원문](docs/ASSIGNMENT.md)을 구분해 본다.
- **검증 범위:** 2026-12-17 로컬 Notebook 37개에서 제한된 검색 질문으로 기준 0.64를 임시 유지했다. Redis 질문의 실제 답변에 표현 모순 1건이 있었고 전체 답변 품질이 승인된 것은 아니다([M03 기록](docs/RAG_TESTS.md#37개-글로-검색-기준-재확인-m03)). 테스트 질문 5개와 그 결과·배운 점의 제출용 정리는 아직 남았다.
- **학습 한계:** AI 점검은 틀린 내용을 확정 판정하거나 원문을 자동 교정하지 않는다. Page Flags 제안은 본문에 근거 구절이 없으면 0개일 수도 있다. 퀴즈 판단과 학습 점수는 한정된 확인 기록이며 이해도 보증이 아니다.
- **운영 한계:** 로그인 없는 로컬 데모다. 작성자 문자열은 본인 확인 수단이 아니다. Gemini 키와 인터넷 연결이 없으면 AI·색인 기능을 사용할 수 없다. 민감한 노트를 올리지 않는다.

## 시연 방법

### 준비와 실행

Python 3, MongoDB, Gemini API 키가 필요하다. 화면 자동 테스트를 실행하려면 Node.js도 필요하다. `.env.example`의 MongoDB 주소·DB 이름·Chroma 경로를 확인하고 **기존 로컬 데이터를 덮어쓰지 않는다.**

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env
# .env에 GEMINI_API_KEY를 설정하고 MongoDB를 실행한다.
.venv/bin/python run.py
# 브라우저: http://127.0.0.1:5001
```

데이터베이스 덤프나 37개 Notebook의 자동 seed 스크립트는 저장소에 포함되지 않는다. 새 환경에서는 직접 Notebook을 작성하거나 별도로 준비한 데이터를 사용한다. **기존 글을 처음 색인하거나 재색인할 때만** 앱 서버를 종료한 뒤 `.venv/bin/flask --app board rag-reindex`를 실행하고, 완료 후 서버를 다시 시작한다. 서버와 재색인 명령이 같은 Chroma 폴더를 동시에 열지 않는다.

### 화면 시연 순서

1. **홈 → 목록:** 그래프에서 Notebook을 열고, 목록에서는 Page Flags와 의미 검색으로 글을 찾는다.
2. **작성 → 상세:** Markdown 초안에서 `AI 점검하기`와 `직접 입력`을 비교한다. 제안을 검토한 후 저장하고, 상세에서 본문·Sticky Memo와 일반 AI 설명을 확인한다. 저장은 실제 DB를 바꾸므로 시연용 데이터에서만 진행한다.
3. **학습 가이드 → 개념 상세:** Page Flag를 눌러 범위를 좁히고 다음 학습을 연다. 구간별 퀴즈와 답변 기록을 확인한다.
4. **AI Agent:** “Network 공부 순서를 추천해줘”처럼 질문해 도구 선택, 답변, 관련 Notebook 링크와 개발자용 단계 기록을 확인한다. 실제 Gemini의 답변 품질은 별도 확인이 필요하다.

MCP 프로토콜은 웹 탭이 아니라 별도 프로세스의 도구다. Flask를 먼저 실행한 뒤 `.venv/bin/python -m board.mcp_server`를 MCP 호스트의 stdio 서버로 등록한다. 외부 호스트 연결은 아직 검증하지 않았다. 자동 테스트는 `.venv/bin/python -m pytest`와 `node --experimental-vm-modules --test --test-concurrency=1 tests/*.test.cjs`로 실행한다(MongoDB 통합 테스트는 `TEST_MONGO_URI` 필요).

## 문서 길잡이

- [ASSIGNMENT](docs/ASSIGNMENT.md): 변경하지 않는 과제 원문
- [PLAN](docs/PLAN.md): 서비스 목적과 채택·제외·미정 결정
- [TODO](docs/TODO.md): 완료 근거와 남은 작업
- [ARCHITECTURE](docs/ARCHITECTURE.md): 코드 구조·API·데이터 계약
- [DESIGN](docs/DESIGN.md) · [학습 가이드 UI](docs/LEARNING_GUIDE_UI.md) · [개념 상세](docs/CONCEPT_DETAIL_PLAN.md): 화면 기준
- [RAG_TESTS](docs/RAG_TESTS.md): RAG 기준과 실측 기록
