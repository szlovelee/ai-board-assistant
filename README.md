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

구현 전 서비스 방향과 과제 필수 기능의 관계는 [기획 문서](docs/PLAN.md)에 정리했다. 아직 구현 결과는 아니다.

새 화면의 디자인 기준은 [디자인 가이드](docs/DESIGN.md)에 정리했다. Pretendard 웹폰트는 `board/static/fonts/`에서 자체 제공한다.

## 2. 사용 기술

| 구분 | 기술 |
|---|---|
| Frontend | HTML·CSS·JavaScript + fetch (게시판 기본 화면 구현) |
| Backend | Flask (게시판 API 구현) |
| Database | MongoDB (`posts` 컬렉션, note는 게시글 안 `comments` 배열) |
| Markdown | markdown-it-py — 원문 HTML은 escape, `javascript:` 링크 차단. Notion `<aside>` 블록만 속성 없는 `<aside>`로 표시 |
| 다이어그램 | Mermaid 12.4.1 (`board/static/vendor/`에 포함, MIT). mermaid 코드블록이 있는 글에서만 불러옴 |
| LLM API | |
| Embedding | |
| Vector Store | |

## 3. 실행 방법과 환경 변수

### 실행 방법

```bash
# 설치 (Python 3)
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt

# 환경 변수 (MongoDB가 실행 중이어야 함)
cp .env.example .env

# seed data 적재 — 아직 없음

# 서버 실행 → http://127.0.0.1:5001 (macOS는 5000번을 AirPlay가 쓰는 경우가 많음)
.venv/bin/flask --app board run --port 5001

# 테스트: MongoDB 없이 실행되는 테스트만 돌고 나머지는 skip
.venv/bin/python -m pytest
# 실제 MongoDB 테스트 포함 (임시 DB를 만들고 끝나면 삭제)
TEST_MONGO_URI=mongodb://127.0.0.1:27017 .venv/bin/python -m pytest
# 화면(app.js) 테스트 — Node.js 18 이상, 추가 설치 없음
node --experimental-vm-modules --test tests/home_graph.test.cjs tests/editor_mermaid.test.cjs tests/post_edit.test.cjs
```

로컬에 MongoDB가 없다면 Docker 예: `docker run -d --name ai-board-mongo -p 127.0.0.1:27017:27017 mongo:7` (같은 이름·포트가 이미 있으면 새로 만들지 말고 기존 것을 사용).

### 환경 변수

| 이름 | 설명 |
|---|---|
| `MONGO_URI` | MongoDB 주소. 기본값 `mongodb://127.0.0.1:27017` |
| `MONGO_DB_NAME` | DB 이름. 기본값 `ai_board` |
| `UPLOAD_DIR` | 업로드 이미지 저장 폴더. 기본값 `instance/uploads` (Git 제외, 서버를 다시 켜도 유지) |
| `TEST_MONGO_URI` | 테스트 전용. 설정하면 DB 테스트를 실행 |

## 4. 웹 화면 설명

### 홈 노트 그래프
기본 주소(`#/`). 넓은 화면에서 왼쪽은 `Note it. Own it.` 제목(Bodoni Moda SC)과 작성 링크를, 오른쪽은 저장된 글의 노드 그래프를 보여 준다. 노트 개수와 조작 안내는 그래프 쪽에 작게 표시한다. 왼쪽 영역은 향후 AI 질문·추천 기능을 넣을 자리다. 상단 메뉴는 크기가 고정된 아이콘이며, 현재 메뉴와 호버·키보드 포커스는 은은한 글로우로 구분한다. 점을 클릭하거나 Tab으로 이동해 Enter를 누르면 상세 화면으로 간다. 노드는 평소 비어 있고, 마우스를 올리거나 키보드로 포커스하면 흰색 중심의 그라데이션과 글로우가 나타난다. 강조색은 그래프 왼쪽의 청색에서 오른쪽의 보라색으로 달라진다. 노트 사이의 AI 추천 연결선은 아직 구현하지 않아 점만 표시한다.

### 게시글 목록
상단 '목록'(`#/list`). 제목·작성자·작성일·note 수·태그를 카드 목록으로 보여 준다.

### 게시글 상세
<!-- 스크린샷 + 설명 -->
Markdown 본문을 표시한다. ```` ```mermaid ```` 코드블록은 다이어그램 이미지로 바꾸고(원문은 '다이어그램 원문'에서 확인), 문법 오류면 오류 메시지와 원문을 보여 준다. Notion에서 복사한 `<aside>` … `</aside>` 블록은 상자로 표시한다. '수정'은 수정 화면(`#/posts/<id>/edit`)으로 가고, '삭제'는 확인 창에서 승인하면 글과 note를 지운 뒤 홈으로 돌아간다. 수정한 글은 작성일 옆에 수정 시각이 보인다. Python·JavaScript·JSON·Bash 등 언어를 적은 코드블록은 문법 색을 입히고, 언어가 없거나 모르는 언어면 원문 그대로 보여 준다. 화면 아래 note는 글을 읽으며 남기는 짧은 기록(보충 설명, 질문, 정정할 점)이다. 넓은 화면에서는 본문을 가운데 좁은 읽기 폭으로 두고 양옆을 비워 둔다.

### 게시글 작성
<!-- 스크린샷 + 설명 -->
'이미지 첨부'로 PNG·JPEG·GIF·WebP(5MB 이하)를 올리면 본문 커서 위치에 `![파일명](/uploads/…)`이 들어간다. 작성·수정·note 화면에는 작성자 입력이 없다. 로그인 전이므로 새 글과 note는 서버가 작성자를 `unknown`으로 기록하고, 글을 수정해도 원래 작성자는 바뀌지 않는다(예전처럼 API에 `author`를 직접 보내면 그 값을 쓴다).

### AI 도우미
<!-- 스크린샷 + 설명 -->

## 5. API 목록

| Method | Path | 역할 |
|---|---|---|
| GET | `/api/posts` | 게시글 목록 조회 (구현) |
| GET | `/api/posts/<id>` | 게시글 상세 조회 — Markdown 원문 `body`와 렌더링한 `body_html` (구현) |
| POST | `/api/posts` | 게시글 작성 (구현) |
| PUT | `/api/posts/<id>` | 게시글 수정 — 작성과 같은 필드·검증, ID·작성일·note 유지, `updated_at` 기록. `author`를 보내지 않으면 원래 작성자 유지 (구현) |
| DELETE | `/api/posts/<id>` | 게시글 삭제 — 성공 시 204 (구현) |
| POST | `/api/posts/<id>/comments` | note 작성 — 경로·필드 이름은 호환을 위해 `comments` 유지 (구현) |
| POST | `/api/rag/ask` | 게시판 데이터 기반 질문 답변 (미구현) |
| POST | `/api/agent/run` | 자연어 요청 기반 Agent 실행 (미구현) |
| POST | `/api/uploads` | 이미지 업로드 (multipart `file`) → `{"url": "/uploads/<무작위 이름>"}` (구현) |
| GET | `/uploads/<name>` | 업로드한 이미지 제공 (구현) |

오류 응답은 `{"error": {"code", "message"}}` 형태다. 입력 오류 400, 없는 글 404, 너무 큰 요청 413, 허용하지 않는 이미지 형식 415, DB 연결 실패 503.

## 6. 데이터 구조

<!-- 게시글/댓글 스키마, seed data 구성 -->

1차 화면·데이터 구성과 **현재 구현된 소스 파일·클래스 관계**는 [아키텍처 문서](docs/ARCHITECTURE.md)에 정리했다. 데이터 형태는 개발 중 변경 가능하다. [기본 기능 실습 노트북](notebooks/basic_board.ipynb)은 입력 검사·Markdown·Flask API·이미지 업로드를 작은 셀로 확인한다. 기본 셀은 MongoDB 없이 실행되고, 마지막 DB 실습은 명시적으로 켜야 한다.

노트북을 실행할 때는 저장소의 `.venv`에 `ipykernel`을 설치하고 커널로 등록한다. 노트북 실행 UI가 없다면 별도로 설치한다.

```bash
.venv/bin/pip install ipykernel jupyterlab
.venv/bin/python -m ipykernel install --prefix .venv --name ai-board-assistant --display-name "Python (ai-board-assistant)"
.venv/bin/jupyter lab notebooks/basic_board.ipynb
```

코드는 책임별로 나눈다(화면 → HTTP API → 검증·저장소 → MongoDB·파일).

| 파일 | 역할 |
|---|---|
| `board/posts_api.py`, `board/uploads_api.py` | HTTP 요청·응답과 상태 코드만 |
| `board/posts_validation.py` | 게시글·note 입력 검증, 작성자 기본값(`unknown`) |
| `board/posts_store.py` | MongoDB 조회·변경과 응답 형태 직렬화 |
| `board/rendering.py` | Markdown·`<aside>` 렌더링, 코드블록 문법 강조(Pygments) |
| `board/image_store.py` | 업로드 이미지 형식·크기 검증과 저장 |
| `board/static/js/*.js` | `main`(라우팅), `api`, `dom`, `view`(화면 전환 번호), `graph`, `posts`(목록·상세·삭제), `editor`(작성·수정·이미지 첨부), `mermaid` |

`tests/test_structure.py`가 API 파일의 MongoDB 직접 사용, 하위 모듈의 Flask 의존, 프런트엔드 책임 섞임을 검사한다.

## 7. RAG 구현 방식

<!-- 문서 변환 → chunk 분할 → embedding → top-k 검색 → context 구성 → 답변 생성 -->

### 문서 변환과 chunking
### Embedding과 검색
### 프롬프트 구성
### 근거 부족 처리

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
- **수정·삭제 권한 없음:** 로그인이 없는 로컬 데모라 글 ID를 아는 누구나 `PUT`/`DELETE`로 수정·삭제할 수 있다. 삭제는 되돌릴 수 없고, 본문이 참조하던 업로드 이미지 파일은 지우지 않고 남긴다. note 수정·삭제는 없다.
- **이미지 업로드:** 본문에는 `/uploads/…` 경로만 저장한다. 업로드 후 글을 저장하지 않고 나가거나 본문에서 이미지 Markdown을 지우면 파일이 폴더에 남으며, 아직 정리 기능이 없다. 형식은 파일 앞부분(시그니처)으로만 확인하고 이미지 전체를 해석·재인코딩하지 않는다.
- **Mermaid:** 페이지 CSP(`'self'`)를 완화하지 않으려고 다이어그램을 SVG 이미지로 넣는다. 그래서 다이어그램 글자를 선택하거나 클릭할 수 없고, 글꼴 차이로 줄바꿈이 원본 편집기와 조금 다를 수 있다.
