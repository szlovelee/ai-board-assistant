# ai-board-assistant

> RAG · MCP · Agent 기반 AI 게시판 도우미
> 프로젝트별 Markdown 학습 노트를 모아 키워드·관련 글·태그·짧은 설명을 제안하고 내용 점검을 돕는 AI 게시판 도우미 (서비스 이름 미정)

<!-- 한 줄 소개 / 대표 스크린샷 자리 -->

---

## 목차

1. [프로젝트 소개](#1-프로젝트-소개)
2. [사용 기술](#2-사용-기술)
3. [실행 방법과 환경 변수](#3-실행-방법과-환경-변수)
4. [웹 화면 설명](#4-웹-화면-설명)
5. [API 목록](#5-api-목록)
6. [데이터 구조](#6-데이터-구조)
7. [RAG 구현 방식](#7-rag-구현-방식)
8. [MCP tool 목록](#8-mcp-tool-목록)
9. [Agent 처리 흐름](#9-agent-처리-흐름)
10. [통합 시나리오 실행 결과](#10-통합-시나리오-실행-결과)
11. [테스트 질문 5개와 결과](#11-테스트-질문-5개와-결과)
12. [구현하며 배운 점](#12-구현하며-배운-점)
13. [한계점과 개선 아이디어](#13-한계점과-개선-아이디어)

---

## 1. 프로젝트 소개

<!-- 서비스 개요와 실제 구현 결과는 구현 후 기록 -->

서비스 방향과 과제 필수 기능의 관계는 [기획 문서](docs/PLAN.md)에 정리했다. 기획은 구현 증거와 구분한다.

새 화면의 디자인 기준은 [디자인 가이드](docs/DESIGN.md)에 정리했다. Pretendard 웹폰트는 `board/static/fonts/`에서 자체 제공한다.

## 2. 사용 기술

| 구분 | 기술 |
|---|---|
| Frontend | HTML·CSS·JavaScript + fetch (게시판 기본 화면 구현) |
| Backend | Flask (게시판 API 구현) |
| Database | MongoDB (`posts` 컬렉션, note는 게시글 안 `comments` 배열) |
| Markdown | markdown-it-py — 원문 HTML은 escape, `javascript:` 링크 차단. Notion `<aside>` 블록만 속성 없는 `<aside>`로 표시 |
| 수식 | mdit-py-plugins 0.7.0으로 `$...$`·`$$...$$`를 구분하고 KaTeX 0.19.1로 표시. KaTeX 파일·폰트는 `board/static/vendor/katex/`에 포함(MIT) |
| 다이어그램 | Mermaid 12.4.1 (`board/static/vendor/`에 포함, MIT). mermaid 코드블록이 있는 글에서만 불러옴 |
| LLM API | Gemini `gemini-3.5-flash-lite` (구현·확인) |
| Embedding | Gemini `gemini-embedding-2`, 768차원 (구현·확인) |
| Vector Store | Chroma (구현·확인) |

## 3. 실행 방법과 환경 변수

### 실행 방법

```bash
# 설치 (Python 3)
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt

# 환경 변수 (MongoDB가 실행 중이어야 함)
cp .env.example .env

# seed data 적재 — 아직 없음

# ID가 없는 기존 note에 ID 붙이기(note 수정·삭제 전 한 번). 내용·작성자·작성 시각은 그대로, 다시 실행해도 같은 결과
# 출력 예: "note ID 추가: 글 2개, note 3개". 실행 중 note가 바뀐 글은 건너뛰고 실패로 끝나므로 다시 실행한다
.venv/bin/flask --app board note-ids

# RAG 초기 색인·복구: 서버가 꺼진 상태에서 실행하고 성공 결과를 확인
.venv/bin/flask --app board rag-reindex
# 실행 중인 서버와 별도 재색인 명령에서 같은 Chroma 폴더를 동시에 열지 말 것

# 색인 완료 후 서버 실행 → http://127.0.0.1:5001 (macOS는 5000번을 AirPlay가 쓰는 경우가 많음)
.venv/bin/flask --app board run --port 5001

# 테스트: MongoDB 없이 실행되는 테스트만 돌고 나머지는 skip
.venv/bin/python -m pytest
# 실제 MongoDB 테스트 포함 (임시 DB를 만들고 끝나면 삭제)
TEST_MONGO_URI=mongodb://127.0.0.1:27017 .venv/bin/python -m pytest
# 화면 테스트 — Node.js 18 이상, 추가 설치 없음
node --experimental-vm-modules --test tests/*.test.cjs
```

로컬에 MongoDB가 없다면 Docker 예: `docker run -d --name ai-board-mongo -p 127.0.0.1:27017:27017 mongo:7` (같은 이름·포트가 이미 있으면 새로 만들지 말고 기존 것을 사용).

### 환경 변수

| 이름 | 설명 |
|---|---|
| `MONGO_URI` | MongoDB 주소. 기본값 `mongodb://127.0.0.1:27017` |
| `MONGO_DB_NAME` | DB 이름. 기본값 `ai_board` |
| `UPLOAD_DIR` | 업로드 이미지 저장 폴더. 기본값 `instance/uploads` (Git 제외, 서버를 다시 켜도 유지) |
| `TEST_MONGO_URI` | 테스트 전용. 설정하면 DB 테스트를 실행 |
| `GEMINI_API_KEY` | RAG embedding·답변용 API 키. 없으면 AI 도우미는 503으로 안내 |
| `RAG_CHROMA_DIR` | Chroma 저장 폴더. 기본값 `instance/chroma` (Git 제외) |
| `RAG_MIN_SCORE` | 조각별 근거 기준. 기본값 `0.64` (글 4개로 정한 임시값) |

## 4. 웹 화면 설명

### 홈 노트 그래프
기본 주소(`#/`). 넓은 화면에서 왼쪽은 `Note it. Own it.` 제목(Bodoni Moda SC)과 작성 링크를, 오른쪽은 저장된 글의 노드 그래프를 보여 준다. 노트 개수와 조작 안내는 그래프 쪽에 작게 표시한다. 왼쪽 영역은 향후 AI 질문·추천 기능을 넣을 자리다. 상단 메뉴는 크기가 고정된 아이콘이며, 현재 메뉴와 호버·키보드 포커스는 은은한 글로우로 구분한다. 점을 클릭하거나 Tab으로 이동해 Enter를 누르면 상세 화면으로 간다. 노드는 평소 비어 있고, 마우스를 올리거나 키보드로 포커스하면 흰색 중심의 그라데이션과 글로우가 나타난다. 강조색은 그래프 왼쪽의 청색에서 오른쪽의 보라색으로 달라진다. AI 추천 연결선은 **시험 적용** 중이다.

- 글마다 저장된 본문 조각 벡터의 평균으로 내용 유사도(cosine)를 계산한다. note 조각은 쓰지 않는다.
- 각 글을 가장 비슷한 글 하나와 잇고, 같은 쌍은 선 하나로 합친다. 점수 `0.80` 미만은 잇지 않는다(`board/graph_links.py`의 `MIN_SCORE`, 글 4개로 정한 임시값).
- 요청마다 Chroma에 저장된 벡터로 계산한다. Gemini를 부르지 않고 결과도 저장하지 않는다. 벡터가 없는 글은 선 없이 점만 보인다.
- 배치는 연결에 따른다(`board/static/js/graph_layout.js`, 의존성 없는 힘 기반 배치).
  - 연결된 점끼리 당기고(점수가 높을수록 더 가깝게), 모든 점끼리 밀어내며, 가운데로 약하게 끈다. 연결 없는 점은 따로 떨어진다.
  - 무작위 없이 목록 순서로 시작해 고정 횟수만 계산하므로 같은 데이터면 같은 위치다. 처음 그릴 때 움직이지 않는다.
  - 좌표는 원점(점들의 경계 상자 가운데) 중심이다. 화면에서는 오른쪽 그래프 영역 가운데에서 뷰포트 10%만큼 위·왼쪽(피봇, `graph_layout.js`의 `PIVOT_SHIFT`)에 원점을 그린다. 피봇은 화면 밖이나 헤더 아래로 가지 않는다.
  - 처음 크기는 점·레이블 전체가 오른쪽 그래프 영역 크기에 드는 맞춤 배율이다. 창 크기가 바뀌면 배치는 그대로 두고 맞춤 배율과 피봇만 다시 계산한다.
  - 그래프는 화면 전체 층에 그려져 화면 가장자리에서만 잘린다. 왼쪽 콘텐츠·노트 수 안내·헤더가 그래프보다 위에 있고, 그래프의 빈 곳은 클릭을 가로채지 않는다.
- 홈은 화면 높이에 맞춰 페이지 스크롤이 없다(다른 화면은 그대로 스크롤된다).
- 홈 화면 어디서든 휠(트랙패드 핀치 포함)을 움직이면 피봇을 기준으로 0.5~3배 확대·축소한다.
  - 점 사이 거리만 바뀌고 점·레이블 크기는 그대로다. 화면 밖으로 나간 점은 잘린다(드래그 이동 없음).
- 글 목록과 연결을 함께 받아 한 번만 배치한다. 연결 API가 실패하면 선 없이 밀어내기만으로 펼친다.
- 점수가 높을수록 선이 밝다. 선은 클릭을 받지 않는다. 목록 순서(Tab 순서)와 클릭·Enter 이동은 그대로다.
- 연결은 검증된 관계가 아니라 내용 유사도 추천이다. 그래프 오른쪽 위에 `선: AI 추천 연결 (내용 유사도)`로 표시한다.

### 게시글 목록
상단 '목록'(`#/list`). 제목·작성자·작성일·note 수·태그를 카드 목록으로 보여 준다.

### 게시글 상세
<!-- 스크린샷 + 설명 -->
Markdown 본문을 표시한다. ```` ```mermaid ```` 코드블록은 다이어그램 이미지로 바꾸고(원문은 '다이어그램 원문'에서 확인), 문법 오류면 오류 메시지와 원문을 보여 준다. Notion에서 복사한 `<aside>` … `</aside>` 블록은 상자로 표시한다. '수정'은 수정 화면(`#/posts/<id>/edit`)으로 가고, '삭제'는 확인 창에서 승인하면 글과 note를 지운 뒤 홈으로 돌아간다. 수정한 글은 작성일 옆에 수정 시각이 보인다. Python·JavaScript·JSON·Bash 등 언어를 적은 코드블록은 문법 색을 입히고, 언어가 없거나 모르는 언어면 원문 그대로 보여 준다. 화면 아래 note는 글을 읽으며 남기는 짧은 기록(보충 설명, 질문, 정정할 점)이다. note도 글 본문과 같은 규칙으로 Markdown·수식·Mermaid를 표시한다. 원문 HTML은 escape하며, 예외로 Notion `<aside>` 블록과 속성 없는 `<br>`, `<br/>`, `<br />`(대소문자 무관)만 허용한다. 코드 안의 `<br>`은 글자로 남는다. 넓은 화면에서는 본문을 가운데 좁은 읽기 폭으로 두고 양옆을 비워 둔다.

### 게시글 작성
<!-- 스크린샷 + 설명 -->
'이미지 첨부'로 PNG·JPEG·GIF·WebP(5MB 이하)를 올리면 본문 커서 위치에 `![파일명](/uploads/…)`이 들어간다. 게시글 태그는 최대 3개까지 저장할 수 있다. 작성·수정·note 화면에는 작성자 입력이 없다. 로그인 전이므로 새 글과 note는 서버가 작성자를 `unknown`으로 기록하고, 글을 수정해도 원래 작성자는 바뀌지 않는다(예전처럼 API에 `author`를 직접 보내면 그 값을 쓴다).

작성·수정 중 본문을 입력하고 **AI 제안 받기**를 누르면 기존 게시글의 태그 목록을 참고한 태그 최대 3개(기존/새 태그 구분), 명사 위주의 8자 이내 제목, 본문 오류 가능성과 수정 제안을 보여 준다. 수정 추천은 해당 글의 최근 note 최대 10개도 참고한다. 제목은 적용 버튼을 눌러야 바뀌고 태그는 선택한 것만 저장할 때 추가된다. 내용 점검은 원문을 바꾸지 않으며 작성자가 직접 수정한다. AI의 지적과 note의 내용은 사실 확정이 아니다. `GEMINI_API_KEY`가 없으면 제안 API는 503을 반환한다.

### AI 도우미
`#/assistant`에서 질문하면 게시판 글에 근거한 답변과 참고 글 링크를 표시한다. 검색할 근거가 없으면 그 사실을 알린다. 이어서 AI의 일반 설명을 **노트 근거와 별도로** 표시한다. 일반 설명을 확인한 뒤 참고 글 하나를 골라 `AI` 작성자 note로 저장할 수 있다. 글 상세에서 질문했다면 현재 글에 저장할 수 있다. 저장 원문은 `Q: {질문}`, 빈 줄, `A : {일반 설명}`의 두 문단 형식이며(이미 저장된 note는 바꾸지 않는다), 질문은 그 답변을 만든 질문이다. 5000자 제한은 이 전체 글자 수에 적용한다. AI note는 이후 수정 추천의 참고 자료로 쓰지만 RAG 검색 근거에서는 제외한다. 외부 API 실패는 별도 오류로 표시한다. 답변 Markdown은 게시글과 같은 서버 변환기로 표시한다.

## 5. API 목록

| Method | Path | 역할 |
|---|---|---|
| GET | `/api/posts` | 게시글 목록 조회 (구현) |
| GET | `/api/posts/<id>` | 게시글 상세 조회 — Markdown 원문 `body`와 렌더링한 `body_html` (구현) |
| POST | `/api/posts` | 게시글 작성 (구현) |
| PUT | `/api/posts/<id>` | 게시글 수정 — 작성과 같은 필드·검증, ID·작성일·note 유지, `updated_at` 기록. `author`를 보내지 않으면 원래 작성자 유지 (구현) |
| DELETE | `/api/posts/<id>` | 게시글 삭제 — 성공 시 204 (구현) |
| POST | `/api/posts/<id>/comments` | note 작성 — 경로·필드 이름은 호환을 위해 `comments` 유지. 응답·상세의 각 note는 `id`, `author`, 원문 `body`, 글 본문과 같은 변환기로 만든 `body_html`, `created_at`, `updated_at`(수정 전 `null`). ID 없는 기존 note는 `flask note-ids` 전까지 `id`가 `null` (구현) |
| PUT | `/api/posts/<id>/comments/<note_id>` | note 수정 — `{"body"}`만 받는다(작성과 같은 5000자 검증, `author` 등 다른 필드는 400). 작성자·작성 시각 유지, `updated_at` 기록, 수정한 note 반환. 글이나 note가 없으면 404 (구현) |
| DELETE | `/api/posts/<id>/comments/<note_id>` | note 삭제 — 성공 시 204, 글이나 note가 없으면 404 (구현) |
| POST | `/api/rag/ask` | `{"question":"..."}` → 근거 답변 `answer`, `answer_html`, `grounded`, `sources`(글 ID·제목)와 별도 일반 설명 `general_answer`, `general_answer_html`. 근거 부족이면 참고 글 없음 (구현) |
| GET | `/api/graph/links` | 홈 그래프 AI 추천 연결(시험 적용) → `{"links": [{"source", "target", "score"}], "min_score": 0.7}`. 현재 글 목록과 저장된 본문 벡터로 요청마다 계산, Gemini 호출·저장 없음. RAG가 꺼져 있으면 503 (구현) |
| POST | `/api/editor/suggest` | `{"title":"...","body":"..."}` → `title`(8자 이내), `tags`, `existing_tags`, `issues`(원문 발췌·이유·수정 제안). 글 저장/수정 없음 (구현; Gemini 실호출 미확인) |
| POST | `/api/agent/run` | 자연어 요청 기반 Agent 실행 (미구현) |
| POST | `/api/uploads` | 이미지 업로드 (multipart `file`) → `{"url": "/uploads/<무작위 이름>"}` (구현) |
| GET | `/uploads/<name>` | 업로드한 이미지 제공 (구현) |

오류 응답은 `{"error": {"code", "message"}}` 형태다. 입력 오류 400, 없는 글 404, 너무 큰 요청 413, 허용하지 않는 이미지 형식 415, DB 연결 실패 503.

## 6. 데이터 구조

<!-- 게시글/댓글 스키마, seed data 구성 -->

1차 화면·데이터 구성과 **현재 구현된 소스 파일·클래스 관계**는 [아키텍처 문서](docs/ARCHITECTURE.md)에 정리했다. 데이터 형태는 개발 중 변경 가능하다. 실습 노트북은 두 개다.

- [기본 기능 실습 노트북](notebooks/basic_board.ipynb): 입력 검사·Markdown·Flask API·이미지 업로드를 작은 셀로 확인한다. 기본 셀은 MongoDB 없이 실행되고, 마지막 DB 실습은 명시적으로 켜야 한다.
- [RAG 실습 노트북](notebooks/rag.ipynb): 현재 구현된 RAG 흐름(문서 변환 → chunk → 색인 → 검색 → 답변 → `/api/rag/ask`)을 예시 글 5개로 따라간다. 기본 셀은 Gemini·MongoDB·실제 Chroma 폴더를 쓰지 않고 임시 폴더와 가짜 embedding·LLM만 쓴다. 실제 Gemini 호출은 맨 아래 셀의 `RUN_GEMINI_EXERCISE`를 직접 `True`로 바꿀 때만 실행된다. 관찰용이며 자동 테스트나 seed 30개 기준의 재평가를 대신하지 않는다.

노트북을 실행할 때는 저장소의 `.venv`에 `ipykernel`을 설치하고 커널로 등록한다. 노트북 실행 UI가 없다면 별도로 설치한다.

```bash
.venv/bin/pip install ipykernel jupyterlab
.venv/bin/python -m ipykernel install --prefix .venv --name ai-board-assistant --display-name "Python (ai-board-assistant)"
.venv/bin/jupyter lab notebooks/basic_board.ipynb
# RAG 노트북은 같은 커널로 연다
.venv/bin/jupyter lab notebooks/rag.ipynb
```

코드는 책임별로 나눈다(화면 → HTTP API → 검증·저장소 → MongoDB·파일).

| 파일 | 역할 |
|---|---|
| `board/posts_api.py`, `board/uploads_api.py` | HTTP 요청·응답과 상태 코드만 |
| `board/posts_validation.py` | 게시글·note 입력 검증, 작성자 기본값(`unknown`) |
| `board/posts_store.py` | MongoDB 조회·변경과 응답 형태 직렬화 |
| `board/rendering.py` | Markdown·`<aside>` 렌더링, 코드블록 문법 강조(Pygments) |
| `board/image_store.py` | 업로드 이미지 형식·크기 검증과 저장 |
| `board/rag_documents.py` | 게시글 → RAG 문서·chunk 변환, 지문 |
| `board/rag_index.py` | Gemini embedding, Chroma 색인·검색, 재색인, 저장 시 색인 갱신(`RagSync`) |
| `board/rag_answer.py`, `board/rag_api.py` | 근거 기준 적용·LLM 답변 생성 / `/api/rag/ask` HTTP 처리 |
| `board/graph_links.py`, `board/graph_api.py` | 홈 그래프 AI 추천 연결(시험 적용) 계산 / `/api/graph/links` HTTP 처리 |
| `board/static/js/*.js` | `main`(라우팅), `api`, `dom`, `view`(화면 전환 번호), `graph`, `posts`(목록·상세·삭제), `editor`(작성·수정·이미지 첨부), `mermaid`, `assistant`(AI 도우미 화면) |

`tests/test_structure.py`가 API 파일의 MongoDB 직접 사용, 하위 모듈의 Flask 의존, 프런트엔드 책임 섞임을 검사한다.

## 7. RAG 구현 방식

### 문서 변환과 chunking
게시글의 제목·본문·태그와 사람 작성자 댓글을 문서로 바꾼다. 긴 글은 Markdown 제목과 문단을 기준으로 최대 1,200자 조각(약 200자 겹침)으로 나눈다. 조각에는 원래 글의 ID·제목을 남긴다.

### Embedding과 검색
`gemini-embedding-2`(768차원)로 벡터를 만들고 로컬 Chroma에 저장한다. 질문과 가까운 조각 상위 5개를 찾는다. 글을 저장·수정·삭제하거나 note를 추가·수정·삭제하면 색인도 갱신한다. 작성자가 `AI`인 note는 화면과 수정 추천에는 남기되 검색 문서에는 넣지 않는다.

### 프롬프트 구성
남은 조각만 `gemini-3.5-flash-lite`에 전달하며, 근거 밖 내용은 지어내지 말라고 지시한다. 답변은 안전한 Markdown HTML과 참고 글 ID·제목을 함께 돌려준다.

### 근거 부족 처리
유사도 `0.64` 미만은 **조각마다** 제외한다. 남은 조각이 없으면 LLM을 부르지 않고 근거 부족으로 답한다. 이 기준은 글 4개로 정한 임시값이므로 seed data 30개 이후 재평가한다. 수동 재색인은 **서버를 먼저 종료 → 명령 성공 확인 → 새로 시작** 순서로 한다. 상세 기준·검증 결과는 [RAG 테스트 기준](docs/RAG_TESTS.md)과 [아키텍처](docs/ARCHITECTURE.md#6-rag-설계--1차안)를 참고한다. 코드 흐름은 [RAG 실습 노트북](notebooks/rag.ipynb)으로 따라가 볼 수 있다.

## 8. MCP tool 목록

| Tool | 역할 | 입력 |
|---|---|---|
| | | |

### 입력값 검증
### 오류 응답
### 호출 로그

## 9. Agent 처리 흐름

<!-- 요청 이해 → 작업 판단 → tool 선택 → 실행 → 결과 확인 → 최종 답변 -->

### 요청 유형 분류
### 반복 제어 (최대 반복 횟수, 무한 반복 방지)
### 실패 처리
### 실행 로그

## 10. 통합 시나리오 실행 결과

<!-- 질문형 노트 초안 입력 → "AI로 점검" → Agent가 유사 글·MCP 상세 조회 후 제안 → 게시글 저장 -->

## 11. 테스트 질문 5개와 결과

| # | 질문 | 요청 유형 | 사용 tool | 결과 요약 |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |
| 4 | | | | |
| 5 | | | | |

## 12. 구현하며 배운 점

## 13. 한계점과 개선 아이디어

- **Mermaid 색:** 검정·회색·Dusk Violet 토큰을 적용하지만, 글 원문의 `%%{init: …}%%`, `style`, `classDef` 지시는 이 테마보다 우선할 수 있다. 이런 지시로 바꾼 색은 대비를 보장하지 않는다.
- **수정·삭제 권한 없음:** 로그인이 없는 로컬 데모라 글 ID를 아는 누구나 `PUT`/`DELETE`로 수정·삭제할 수 있다. 삭제는 되돌릴 수 없고, 본문이 참조하던 업로드 이미지 파일은 지우지 않고 남긴다. note도 같은 이유로 ID를 아는 누구나 수정·삭제할 수 있다.
- **이미지 업로드:** 본문에는 `/uploads/…` 경로만 저장한다. 업로드 후 글을 저장하지 않고 나가거나 본문에서 이미지 Markdown을 지우면 파일이 폴더에 남으며, 아직 정리 기능이 없다. 형식은 파일 앞부분(시그니처)으로만 확인하고 이미지 전체를 해석·재인코딩하지 않는다.
- **Mermaid:** 페이지 CSP(`'self'`)를 완화하지 않으려고 다이어그램을 SVG 이미지로 넣는다. 그래서 다이어그램 글자를 선택하거나 클릭할 수 없고, 글꼴 차이로 줄바꿈이 원본 편집기와 조금 다를 수 있다.
