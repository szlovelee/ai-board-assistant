# 아키텍처

> 상태: **화면·서버·게시판 DB·RAG 기술 선택 확정**. 아래 데이터 형태는 **변경 가능한 1차안**이다. 서비스 방향은 [기획 문서](PLAN.md)의 AI 학습 노트 위키이며 이름은 미정이다. 게시판과 RAG 질문·검색·답변 화면은 구현·확인했고, 독립 검토의 재색인 지적은 A안 운영 범위에서 해소됐다. 30개 데이터 확대·점수 재평가와 AI 추천 연결선은 남아 있다. 기준: [과제 안내](ASSIGNMENT.md), [RAG 테스트 기준](RAG_TESTS.md).

## 1. 기술 선택

| 구분 | 선택 | 이유·상태 |
|---|---|---|
| 화면 | HTML·CSS·JavaScript + `fetch` | **확정**. 가볍고 추가 프레임워크 의존 없이 원하는 형태로 구성하기 좋음 |
| 서버 | Flask | **확정**. 가볍고 사용 경험이 있음 |
| 게시판 DB | MongoDB | **확정**. 처음부터 최종 스키마를 고정하지 않고 작은 구조로 시작해 바꿔 갈 수 있음 |
| 벡터 저장소 | Chroma | **확정, 구현·확인**. 로컬 폴더에 저장. 별도 재색인 중 실행 서버와 동시 접근하지 않음 |
| Embedding | Gemini `gemini-embedding-2` (768차원) | **확정**. Gemini API 무료 요금제. 다국어 지원, 입력 한도 8,192토큰. 모델·차원을 바꾸면 저장한 벡터를 모두 다시 만들어야 함 |
| LLM | Gemini `gemini-3.5-flash-lite` | **확정, 구현·확인**. 무료 요금제 사용. 모델 이름은 설정값으로 두어 교체 가능하게 함 |

- **Gemini로 바꾼 이유:** 처음엔 OpenAI(`text-embedding-3-small`·`gpt-4o-mini`)로 정했으나, 사용 중인 ChatGPT Plus에는 API 크레딧이 없고 유료 충전을 하지 않기로 했다.
- **무료 요금제 조건:** 보낸 글·질문이 Google 제품 개선에 쓰일 수 있다. 민감한 내용은 게시하지 않는다. 분당 호출 제한이 있어 색인 중 막히면 재색인 스크립트를 다시 실행한다.

MongoDB 선택은 RAG의 필수 조건이 아니라, 게시판을 빠르게 만들면서 데이터 형태를 점진적으로 정하려는 결정이다. 화면·서버·DB 선택은 구현 완료를 뜻하지 않는다.

## 2. 연결 구조

`브라우저 → 게시판 API → Markdown 노트(게시글)·댓글 DB`

이후 같은 게시판 데이터를 `키워드·관련 노트 제안`, `RAG 검색·답변`, `MCP tool`, `Agent`가 사용한다. AI 기능이 DB와 별도의 게시글 원본을 유지하지 않도록 한다. API 경로는 [과제 안내의 예시](ASSIGNMENT.md)를 바탕으로 구현 단계에서 정한다.

## 3. 현재 구현된 소스 구조

아래는 **현재 코드**의 파일별 책임이다. RAG(`rag_*.py`, `assistant.js`)는 구현·확인한 범위만 포함하며, MCP·Agent는 아직 이 구조에 없다.

```text
board/
├── __init__.py                    Flask 앱 생성·설정·오류 응답·블루프린트 등록
├── posts_api.py / uploads_api.py  게시글·이미지 HTTP API
├── posts_validation.py           게시글·note 입력 검사
├── posts_store.py                MongoDB 게시글·note 저장/조회·응답 직렬화
├── rendering.py                  Markdown → HTML
├── rag_documents.py              게시글 → RAG 문서·chunk·지문
├── rag_index.py                  Gemini embedding·Chroma 색인·검색·재색인·저장 시 갱신
├── rag_answer.py                 근거 기준 적용·Gemini 답변 생성
├── rag_api.py                    POST /api/rag/ask
├── image_store.py                이미지 형식 검사·파일 저장
└── static/
    ├── index.html / style.css    화면 틀·스타일
    └── js/
        ├── main.js / view.js     해시 경로·화면 전환
        ├── api.js / dom.js       fetch·DOM 공통 도구
        ├── graph.js / posts.js   홈 그래프·목록·상세
        ├── assistant.js          AI 도우미 화면(화면 모양은 사용자 승인 전)
        └── editor.js / mermaid.js 작성·수정·이미지·다이어그램

tests/                         Python API·모듈(RAG는 test_rag.py) 시험 / Node 화면 시험
notebooks/                     basic_board.ipynb · rag.ipynb 실습
```

```mermaid
flowchart LR
    UI["브라우저 화면<br/>static/js/main.js"] --> V["graph.js · posts.js · editor.js"]
    V --> APIJS["api.js · fetch"]
    UI --> AS["assistant.js"]
    AS --> APIJS
    APIJS --> APP["Flask 앱<br/>board/__init__.py"]
    APP --> PA["posts_api.py"]
    APP --> UA["uploads_api.py"]
    APP --> RA["rag_api.py"]
    PA --> VAL["posts_validation.py"]
    PA --> STORE["PostStore<br/>posts_store.py"]
    STORE --> MDB[("MongoDB<br/>posts")]
    STORE --> RENDER["rendering.py"]
    UA --> IMAGE["ImageStore<br/>image_store.py"]
    IMAGE --> DISK[("업로드 폴더")]
    RA --> ANS["RagAnswerer<br/>rag_answer.py"]
    ANS --> IDX["RagIndex<br/>rag_index.py"]
    ANS --> LLM["Gemini 답변"]
    IDX --> DOCS["rag_documents.py"]
    IDX --> CH[("Chroma")]
    IDX --> EMB["Gemini embedding"]
    PA -. "저장 시 색인 갱신" .-> SYNC["RagSync<br/>rag_index.py"]
    SYNC --> IDX
```

복사용 원문:

```text
flowchart LR
    UI["브라우저 화면<br/>static/js/main.js"] --> V["graph.js · posts.js · editor.js"]
    V --> APIJS["api.js · fetch"]
    UI --> AS["assistant.js"]
    AS --> APIJS
    APIJS --> APP["Flask 앱<br/>board/__init__.py"]
    APP --> PA["posts_api.py"]
    APP --> UA["uploads_api.py"]
    APP --> RA["rag_api.py"]
    PA --> VAL["posts_validation.py"]
    PA --> STORE["PostStore<br/>posts_store.py"]
    STORE --> MDB[("MongoDB<br/>posts")]
    STORE --> RENDER["rendering.py"]
    UA --> IMAGE["ImageStore<br/>image_store.py"]
    IMAGE --> DISK[("업로드 폴더")]
    RA --> ANS["RagAnswerer<br/>rag_answer.py"]
    ANS --> IDX["RagIndex<br/>rag_index.py"]
    ANS --> LLM["Gemini 답변"]
    IDX --> DOCS["rag_documents.py"]
    IDX --> CH[("Chroma")]
    IDX --> EMB["Gemini embedding"]
    PA -. "저장 시 색인 갱신" .-> SYNC["RagSync<br/>rag_index.py"]
    SYNC --> IDX
```

- **실제 클래스:** `PostStore`는 게시글 컬렉션을 받아 저장·조회하고, `ImageStore`는 업로드 폴더를 받아 이미지를 저장한다. `RagIndex`는 Chroma 색인·검색, `RagSync`는 글 변경 후 색인 갱신, `RagAnswerer`는 근거 기준 적용과 답변 생성을 맡는다. `ValidationError`와 이미지 거절 예외는 오류를 구분하는 클래스다. 나머지 파일은 주로 함수와 Flask 블루프린트로 구성된다.
- **데이터 흐름:** `posts_api`가 입력을 검사한 뒤 `PostStore`에 맡긴다. 상세 조회 때만 `rendering.py`가 Markdown을 HTML로 바꾼다. `uploads_api`는 `ImageStore`를 통해 파일을 저장하며 게시글 DB에는 이미지 자체가 아니라 본문의 경로만 남는다. RAG 질문은 `rag_api` → `RagAnswerer` → `RagIndex` 순으로 처리한다. `GEMINI_API_KEY`가 없으면 RAG 색인·답변이 꺼지고 도우미는 503으로 안내한다.
- **따라 해보기:** [기본 기능 실습 노트북](../notebooks/basic_board.ipynb)은 작은 입력으로 검증·렌더링·API·이미지 경로를 관찰한다. 별도의 자동 회귀 시험은 `tests/`에 둔다. [RAG 실습 노트북](../notebooks/rag.ipynb)은 6절 흐름을 예시 글 5개와 가짜 embedding·LLM으로 따라가는 관찰용이며, 테스트나 30개 데이터 재평가를 대신하지 않는다.

## 4. 화면 구성 — 학습 노트 위키

홈 그래프에서 노트를 찾고 관련 글을 따라 읽는 흐름을 중심에 둔다. 과제의 게시판 목록·상세·작성 화면과 질문형 글 점검 흐름도 유지한다.

| 화면 | 1차 구성 |
|---|---|
| 공통 상단 | 서비스 이름은 미정. 노트 찾기(간단한 키워드 검색), 글 작성 버튼 |
| 홈 노트 그래프 | 저장된 노트를 점으로, AI 추천 연결을 선으로 표시. 점을 클릭하면 노트 상세로 이동 |
| 노트 목록 | 제목, 짧은 설명(`description`), 태그, 작성자, 작성일 |
| 노트 상세 | Markdown 본문, 댓글 목록·작성, AI 요약 버튼, 관련 노트 링크 |
| 노트 작성 | 제목·Markdown 본문·태그·작성자 입력, AI로 점검 버튼, 저장 |
| AI 도우미 | 저장된 노트에 관한 질문 입력, 답변, 참고 게시글 표시 |

- **그래프 디자인:** Obsidian Graph View와 InfraNodus를 참고해 우주 같은 분위기를 지향한다. 그래프는 장식이 아니라 노트 탐색 기능이며, 선은 검증된 사실이 아닌 ‘AI 추천 연결’로 구분한다.
- **노트 정리:** 본문에서 주요 키워드·태그·짧은 설명(`description`)을 생성하고 관련 글을 제안한다. 제안된 연결은 사용자 확인 없이 홈 그래프에 바로 표시한다. 연결의 저장·갱신·수정 방식은 미정이다.
- **내용 점검:** 오류 가능성이 있는 부분과 정정 추천 문구를 보여준다. AI가 원문을 직접 고치거나 사실 여부를 확정하지 않으며, 작성자가 판단한다.
- **AI로 점검:** 질문형 글 초안에서 유사 글·상세 정보를 조회한 뒤 중복 가능성, 개선 제목·태그, 관련 글, 새 글/기존 글 댓글 작성 제안을 표시한다. 저장 여부는 작성자가 결정한다.
- **1차 제외:** 투표, 평판, 채택된 답변, 회원 계정. 댓글을 별도 답변 기능으로 늘리지 않는다.

## 5. 게시글·댓글 데이터 형태

MongoDB `posts` 컬렉션의 게시글 문서에 댓글 배열을 포함한다. 학습 노트도 게시글로 저장한다.

| 위치 | 1차 필드 | 용도 |
|---|---|---|
| 게시글 | `_id`, `title`, `description`, `body`, `author`, `tags`, `created_at`, `comments` | 노트 또는 질문형 글, AI 생성 짧은 설명·태그, 댓글 보관 |
| `comments`의 각 항목 | `author`, `body`, `created_at` | 글에 달린 댓글 보관 |

- **식별자:** DB의 `_id`를 화면·API에서는 문자열 `id`로 전달한다.
- **태그:** 문자열 배열로 다룬다.
- **짧은 설명:** `description`은 목록에서 볼 짧은 소개다. 상세 화면의 AI 요약 버튼 결과와는 별개다.
- **본문:** `body`는 Markdown 원문으로 저장하고, 화면에서는 읽을 수 있게 렌더링한다. 렌더링 시 사용자 입력을 안전하게 처리한다.
- **작성 시각:** API에서 일관된 ISO 8601 문자열로 전달한다.
- **조회:** 목록은 게시글 정보를 보여주고, 상세는 댓글과 관련 노트 링크도 함께 보여준다. 링크의 저장 형태는 미정이다.
- **과제 범위:** 작성자는 입력한 문자열로 받고, 직접 작성한 노트를 포함해 seed 게시글 30개 이상을 준비한다.
- **변경 가능:** 이 형태는 첫 구현 기준이지 최종 스키마가 아니다. 필요하면 필드를 추가하거나 댓글을 별도 컬렉션으로 옮길 수 있다.
- **제외:** 본문 자동 재작성과 `.md` 파일 일괄 가져오기는 구현하지 않는다.

## 6. RAG 설계 — 1차안

> RAG 1차 구현·확인 기준이다. chunk 값과 검색 기준은 30개 데이터로 재평가할 수 있다.

### 게시글·벡터 동기화 (확정)

| 상황 | 벡터 처리 |
|---|---|
| 글 작성 | 저장 직후 해당 글의 chunk를 만들어 Chroma에 추가 |
| 글 수정·댓글 추가 | 해당 글의 기존 chunk를 지우고 다시 생성 |
| 글 삭제 | 해당 글의 chunk 삭제 |
| 기존 글 | 기능 도입 전에 저장된 글은 처음 한 번 전체 색인 필요 |

- **이유:** 저장한 글이 바로 검색되어야 한다.
- **방법:** chunk마다 게시글 ID와 **색인한 내용의 지문(해시)**을 저장해 글 단위로 지우고 다시 만든다.

### embedding 실패 시 처리 (확정)

- **글 저장은 그대로 성공:** embedding API(Gemini) 호출이 실패해도 게시판 기능은 막지 않는다. 그 글은 다시 색인할 때까지 검색되지 않는다.
- **실패 기록은 따로 두지 않음:** 실패 사실은 서버 로그에만 남긴다.
- **재색인 스크립트가 비교로 찾음:** MongoDB의 현재 글과 Chroma의 지문을 비교해 어긋난 것만 처리한다. 처음 전체 색인도 같은 스크립트로 한다.

| 비교 결과 | 처리 |
|---|---|
| MongoDB에만 있음 | 새로 색인 |
| 지문이 다름 | 다시 색인 |
| Chroma에만 있음 | 삭제 |

- **이유:** 실패 순간의 기록은 그 기록 자체가 빠질 수 있다. 원본과 색인을 직접 비교하면 서버가 중간에 꺼져도 맞출 수 있다.
- **지문을 쓰는 이유:** 현재 댓글 추가는 `updated_at`을 바꾸지 않아 수정 시각 비교로는 댓글 변경을 놓친다.

### 재색인 운영 순서 (확정)

1. **게시판 서버를 먼저 종료한다.** 서버가 Chroma 폴더를 연 상태에서 별도 프로세스의 `rag-reindex`를 실행하지 않는다.
2. 같은 MongoDB와 Chroma 경로를 지정해 `.venv/bin/flask --app board rag-reindex`를 실행하고 성공 결과를 확인한다. 실패했다면 원인을 해결하고 서버를 다시 켜기 전에 재실행한다.
3. **재색인이 성공한 뒤 서버를 새로 시작한다.** 그때부터 새 색인으로 검색한다.

- **이유:** 별도 프로세스가 Chroma를 갱신하는 동안 이미 실행 중인 서버는 옛 검색 상태를 유지하거나 삭제된 조각을 반환할 수 있음이 독립 검토에서 재현됐다. 재색인 전후로 서버를 껐다 켜서 동시에 같은 Chroma 폴더를 열지 않는다.
- **범위:** 평소 글 작성·수정·댓글·삭제의 즉시 갱신은 서버 프로세스 안에서 계속 처리한다. 위 순서는 수동 전체 재색인 명령에만 적용한다.

### chunk 분할 규칙 (1차값)

| 규칙 | 값 |
|---|---|
| 1차 분할 | Markdown 제목(`#`~`###`) 단위 |
| 긴 구역 | 1,200자 이하로 문단 경계에서 다시 분할 |
| 겹침(overlap) | 앞 조각 끝 약 200자를 다음 조각에 포함 |
| 짧은 구역 | 200자 미만이면 다음 구역과 합침 |
| 코드 블록 | 가능하면 중간에서 자르지 않음 |
| 조각 앞머리 | 글 제목과 구역 제목을 붙임 |
| 댓글 | 본문과 별도 조각으로 만들고 같은 게시글 ID를 연결 |

**정한 근거**

- **실제 글 구조:** 기존 노트 4개는 제목 구역이 4~7개이고, 구역 길이는 128~5,724자로 차이가 크다. 그래서 제목으로 먼저 나누고, 긴 구역만 다시 나눈다.
- **1,200자:** 한국어 기준 약 600~1,000토큰으로 추정한다. embedding 입력 한도(8,191토큰)보다 충분히 작고, 한 조각이 한 주제에 집중된다. 검색된 조각 3~5개를 답변에 넣어도 입력 비용이 적다.
- **겹침 200자:** 문장이나 설명이 경계에서 잘려도 앞뒤 조각에 함께 남게 한다.
- **제목 앞머리:** "TCP" 같은 본문 조각에 주제 정보가 빠지면 검색이 약해지므로 제목을 함께 벡터로 만든다.
- **코드 블록 보존:** 노트에 코드 블록이 많아(최대 22개) 중간에서 잘리면 의미가 깨진다.

### 검색 값 — top-k·근거 부족 기준 (확정, 임시값)

| 값 | 결정 |
|---|---|
| 가져올 조각 | 유사도 상위 5개 |
| 근거 부족 기준 | **0.64**. 이보다 낮은 조각은 **조각마다** 버린다 |
| 참고 글 | 남은 조각을 게시글 단위로 묶어 최대 3개 |
| 근거 부족 응답 | 남은 조각이 없으면 LLM 답변 없이 근거 부족으로 답한다 |

**정한 근거 (M01, 글 4개·질문 7개)**

| 질문 구분 | 1위 점수 범위 | 결과 |
|---|---|---|
| 관련 질문 4개 | 0.7328 ~ 0.8116 | 모두 맞는 글·맞는 구역이 1위 |
| 관계없는 질문 3개 | 0.4997 ~ 0.5461 | — |

- **0.64:** 관계없는 질문 최고점(0.546)과 관련 질문 최저점(0.733)의 중간값이다.
- **조각마다 적용:** B+ 트리 질문 5위에 다른 글(RAG) 조각이 0.5536으로 섞였다. 1위에만 기준을 적용하면 이런 조각이 근거에 들어간다.
- **한계:** 적은 데이터로 정한 임시값이다. 30개로 늘린 뒤 같은 질문으로 다시 확인하고 조정한다.

### 답변 표시 (확정)

- **Markdown으로 표시:** AI 답변은 게시글 상세와 같은 서버 Markdown 변환기(`render_markdown`)로 HTML을 만들어 보여 준다.
- **이유:** 노트 위키가 Markdown 중심이고, 일반 글자로 보이면 백틱 같은 기호가 남는다. 이미 원문 HTML escape·위험 링크 차단을 갖춘 변환기를 재사용한다.

### 구현 순서 (추천)

API 키가 필요 없는 단계부터 테스트를 먼저 작성해 하나씩 진행한다.

| 순서 | 단계 | API 키 |
|---|---|---|
| 1 | 게시글 → RAG 문서 변환 (제목·본문·태그·댓글) | 불필요 |
| 2 | chunk 분할 | 불필요 |
| 3 | embedding 생성·Chroma 저장, 지문 비교 재색인 스크립트 | 필요 |
| 4 | 기존 글 4개 색인 후 점수 확인 → top-k·근거 부족 기준 결정 | 필요 |
| 5 | 답변 생성, 참고 글 ID·제목, 근거 부족 응답 | 필요 |
| 6 | 글 작성·수정·삭제·댓글 시 자동 갱신 | 필요 |
| 7 | `/api/rag/ask`와 AI 도우미 화면 | 필요 |

- **자동 테스트:** 임시 DB·임시 Chroma 폴더와 가짜 embedding을 쓴다. 실제 글이 있는 DB는 직접 실행해 확인할 때만 쓴다.

## 7. 나중에 정할 것

1. AI 추천 연결을 그래프에 바로 표시하는 동안, 이를 저장·갱신·수정하는 방식은 이후 정한다.
2. Nginx 사용 여부는 Flask 선택과 별개다. 배포 요구가 생길 때 판단한다.

이 문서는 채택한 1차 구성을 기록한다. 구현·테스트 완료를 뜻하지 않는다.
