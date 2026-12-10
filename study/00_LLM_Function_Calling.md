# LLM 기초 + Function Calling

- **LLM API 호출 구조**: messages 배열과 system / user / assistant 역할 구분
  - API 키는 환경 변수(.env)로 관리
- **토큰과 컨텍스트 윈도우**: 입력 + 출력 길이 한계, 비용 계산 기준
- **System prompt**: 모델의 역할과 규칙 지정
- **구조화된 출력(JSON)**: JSON 형태 응답 강제와 파싱
  - temperature 낮게 → 출력 형식 안정
  - 파싱 실패 대비 예외 처리
- **Function Calling**: tool 이름, 설명, 입력 스키마(JSON Schema)를 모델에 전달하는 방식
  - tool 설명 문구가 모델의 tool 선택을 좌우
- **호출 흐름**: 모델의 tool 호출 요청 → 코드에서 실행 → 결과를 모델에 재전달하는 왕복 구조


``` mermaid
flowchart LR
  Q[/"사용자 질문"/] --> M["① messages 조립<br/>(Flask 백엔드)"]
  M --> L["② LLM API 호출"]
  L --> A(["③ 모델 답변"])
  A --> UI[/"AI 도우미 화면"/]

  RAG["01 RAG<br/>검색한 게시글을 messages에 추가"] -.-> M
  TOOL["00 Function Calling · 02 MCP<br/>tool 목록을 요청에 추가"] -.-> L
  AG["03 Agent<br/>①~③을 여러 번 반복"] -.-> M

  classDef core fill:#ffe9a8,stroke:#c99a00,color:#000
  classDef later fill:#e8eef7,stroke:#8aa0c0,color:#000
  class M,L,A core
  class RAG,TOOL,AG later
```

---

## 1. LLM API 구조
- **LLM API** : 모델이 실행되고 있는 회사 서버(OpenAI, Anthropic 등)에 HTTP 요청을 보내 답을 받는 통로
- `messages` 배열 : 대화 내용을 순서대로 담은 리스트
  ``` text
  [
    {"role": "system", "content": "너는 게시판 도우미다. 게시판 글에 근거해서만 답한다."},
    {"role": "user", "content": "문맥 교환이 뭐야?"}
  ]
  ```
  - 원소는 `{"role": 누구, "content": 내용}` 모양
  - **필요 이유** : LLM API 서버는 이전 호출을 기억하지 않음. 기본 호출 방식에서는 매 요청이 처음 보는 대화임. 따라서 대화를 이어가려면 지
  - role
    | 역할 | 주체 | 뜻 |
    | --- | --- | --- |
    | `system` | 개발자(백엔드 코드) | 모델의 역할과 규칙. 대화 내내 맨 앞에 유지 |
    | `user` | 사용자 입력 | 사람이 한 말 |
    | `assistant` | 모델이 이전에 한 답 | 서버가 기억하지 못하니 우리가 다시 넣어 줌 |
- **두 번째 호출** : 질문을 두 번 하면, 2차 호출 때 1차 질문과 1차 답이 다시 들어감
  ``` mermaid
  sequenceDiagram
    participant B as Flask 백엔드
    participant L as LLM API 서버
    B->>L: 1차 호출 messages = [system, user '문맥 교환이 뭐야?']
    L-->>B: assistant '실행 중인 프로세스를 바꿀 때 상태를 저장하고 복원하는 작업...'
    Note over B: 받은 답을 messages 끝에 assistant로 붙여 둠
    B->>L: 2차 호출 messages = [system, user 1차 질문, assistant 1차 답, user '그게 왜 비싸?']
    L-->>B: assistant '저장·복원 작업과 캐시가 다시 채워지는 비용 때문에...'
  ```
- 코드 모양
  ``` python
  from openai import OpenAI

  client = OpenAI()   # API 키는 환경 변수 OPENAI_API_KEY에서 자동으로 읽음

  resp = client.chat.completions.create(
      model="gpt-4o-mini",              # 사용할 모델 이름
      messages=[
          {"role": "system", "content": "너는 정글 Q&A 게시판 도우미다."},
          {"role": "user",   "content": "문맥 교환이 뭐야?"},
      ],
  )
  answer = resp.choices[0].message.content   # 모델이 만든 답 텍스트
  ```
  - 입력 : `model`과 `messages`
  - 출력 : `resp` 안에 모델 답이 들어 있고, 그 답의 role은 `assistant`
- API 키와 .env
  - **API 키** : 요청이 어떤 계정에서 보낸 것임을 증명하는 비밀 문자열. 요금도 이 키에 연결된 계정으로 청구됨
  - **환경 변수** : 프로그램 바깥(운영체제·실행 환경)이 프로그램에 넘겨주는 `이름=값` 쌍. 코드는 이름만 알고, 값은 실행하는 텀퓨터마다 따로 둘 수 있음. API 키는 환경변수이고, `OPENAI_API_KEY`와 같은 변수 이름을 사용
  - `.env` : `이름=값`을 적어두는 텍스트 파일. `python-dotenv` 패키지의 `load_dotenv()`가 읽어서 환경 변수로 올림
  ``` mermaid
  flowchart LR
    E[(".env 파일<br/>OPENAI_API_KEY 값 저장")]
    D["load_dotenv()<br/>.env 내용을 환경 변수로 올림"]
    V[("환경 변수<br/>os.environ")]
    C["OpenAI() 클라이언트가 읽음"]
    G[".gitignore에 .env 추가"]
    E --> D
    D --> V
    V --> C
    G -.->|git에 안 올라감| E
  ```

---

## 토큰과 컨텍스트 윈도우
``` mermaid
flowchart LR
  M[/"messages<br/>(system + 이전 대화 + 새 질문)"/] --> T["① 토큰으로 쪼갬"]
  subgraph W["한 번의 호출 = 컨텍스트 윈도우 한도 안"]
    IN[("② 입력 토큰")] --> LLM["③ 모델"]
    LLM --> OUT[("④ 출력 토큰")]
  end
  T --> IN
  OUT --> A(["답변 텍스트"])
  IN -.-> COST["요금 = 입력 토큰 수 x 입력 단가<br/>+ 출력 토큰 수 x 출력 단가"]
  OUT -.-> COST
```