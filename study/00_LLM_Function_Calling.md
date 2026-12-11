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

---

## 1. LLM API 구조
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

## 2. 토큰과 컨텍스트 윈도우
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
- **토큰** : 모델이 텍스트를 처리하는 최소 조각
  - 단위는 단어 하나일 수도, 단어 일부일 수도, 글자 하나보다 작을 수도 있음
  - 토크나이저: 텍스트를 토큰으로 쪼개는 규칙
  - 같은 뜻이라도 한국어가 토큰을 더 많이 쓴다 (`context switch` : 2개 | `문맥 교환` : 4개)
- **컨텍스트 윈도우** : 호출 한 번에 다룰 수 있는 토큰 수의 한계 (입력과 출력을 합친 값)
  - 모델이 한 번에 볼 수 있는 토큰의 최대 길이
  - 입력 토큰 + 출력 토큰 ≤ 컨텍스트 윈도우 (출력도 입력에 붙어서 새로운 입력이 됨)
  - 입력만으로 이미 한계를 넘으면 요청이 거부됨
  - 답을 쓰다가 한계에 닿으면 답이 중간에 잘림 
- **요금** : 보통 100만 토큰당 단가로 매김
  - 보통 입력 단가와 출력 단가가 따로 있고, 출력이 더 비싼 경우가 대부분임
  
  ---

  ## 3. System Prompt

  ``` mermaid
  flowchart LR
    DEV[/"① 개발자가 코드에 고정해 둔 지시문<br/>(역할·규칙·형식)"/] --> SYS["② system 메시지로 넣음<br/>(messages 맨 앞)"]
    USER[/"③ 사용자 질문<br/>'문맥 교환이 뭐야?'"/] --> U["④ user 메시지로 넣음<br/>(system 뒤)"]
    SYS --> MSG[("⑤ messages 배열")]
    U --> MSG
    MSG --> LLM["⑥ LLM API 호출<br/>(매 호출마다 system도 다시 전송)"]
    LLM --> A(["⑦ 규칙을 따른 답변"])

    classDef core fill:#ffe9a8,stroke:#c99a00,color:#000
    class DEV,SYS core
  ```

- **System Prompt** : 호출할 때마다 똑같이 맨 앞에 붙여 보내는 모델용 작업 지시서
  - `message` 배열 맨 앞의 `{"role": "system", ...}`
  - 개발자(Flask 백엔드 코드)가 미리 정해둠 (비교 : user 메시지는 사용자가 매번 바꿈)
  - 주로 "이 서비스가 어떻게 동작해야 하는가"를 적기에 알맞음
  - 요즘 모델은 system 메시지를 user 메시지보다 우선해서 따르도록 학습되어 있음
  - 포함 내용
    - 역할 : 답의 말투와 관점을 정함
    - 근거 규칙 : RAG의 경우 DB의 답을 근거로 사용하도록
    - 모를 때 행동 : 관련 데이터가 부족하거나 알 수 없을 때는 근거가 부족하다고 답하도록
    - 출력 형식 : 답변 끝에 참고 자료의 ID를 적는다는 설정 등
- 프롬프트의 강제성
  - **System prompt는 부닥이지 잠금 장치가 아님**
  - 모델은 확률적으로 답하기 때문에, 대부분은 규칙을 따르지만, 항상 지킨다는 보장이 없음
  - 일반적인 답변 상황은 대부분 지켜지지만, 경계 상황에서는 주의해야 함 (검색 결과가 없거나, 사용자의 프롬프트가 시스템 프롬프트를 뚫으려 할 때)
  - 따라서 **어겨도 괜찮은 규칙은 프롬프트로 부탁하고, 어기면 안 되는 규칙은 코드로 막는다**
- 비용 주의
  - 시스템 프롬프트도 매 호출마다 다시 보내고, 매번 입력 토큰으로 요금이 붙음
  - 규칙은 필요한 것만 짧고 분명하게 쓰는 게 좋음

---

## 4. 구조화된 출력 (JSON)

``` mermaid
flowchart LR
  L["① LLM 호출"] --> T[/"② 모델 응답<br/>(항상 문자열 str)"/]
  T --> P["③ json.loads()<br/>문자열 → 파이썬 dict"]
  P --> D[("④ dict<br/>answer · sources · enough_evidence")]
  D --> A(["⑤ 답변 영역에 answer 표시"])
  D --> S(["⑥ 참고 게시글 목록에 sources 표시"])

  classDef core fill:#ffe9a8,stroke:#c99a00,color:#000
  class T,P,D core
```
- **구조화된 출력** : 모델이 자유로운 글 대신 코드가 바로 읽을 수 있는 정해진 모양(JSON)으로 답하게 하는 것
- **자유글 vs JSON**
  - 자유글로 작성한 경우, 모델의 답변 형식이 조금씩 달라짐 → 코드로 파싱하는 과정이 복잡, 처리 불가할 수도
    ``` text
    ...작업입니다. 참고: #12 PintOS 문맥 교환 질문          → "참고:" 뒤를 잘라야 함
    ...작업입니다.\n[출처] 12번 글 - PintOS 문맥 교환 질문   → "[출처]" 뒤를 잘라야 함
    ```
  - JSON으로 받으면 표시 방식이 하나로 고정됨
    ``` json
    {
      "answer": "문맥 교환은 CPU가 실행 중인 프로세스를 바꿀 때 상태를 저장하고 복원하는 작업입니다.",
      "sources": [{"id": 12, "title": "PintOS 문맥 교환 질문"}],
      "enough_evidence": true
    }
    ```
- 파싱 : 문자열을 읽어서 프로그램이 다룰 수 있는 자료 구조로 바꾸는 것
  ``` mermaid
  flowchart TD
    R[/"모델 응답 도착"/] --> C1{"① 응답 상태 검사<br/>거절? 잘림? 비었음?"}
    C1 -- 문제없음 --> C2{"② 문법 검사<br/>json.loads 성공?"}
    C2 -- 성공 --> C3{"③ 키·타입 검사<br/>answer·sources·enough_evidence"}
    C3 -- 통과 --> OK(["화면에 답변 + 참고 게시글 표시"])

    C1 -- 문제 --> RT{"④ 재시도 횟수 남았나?<br/>(최대 1번)"}
    C2 -- 실패 --> RT
    C3 -- 실패 --> RT
    RT -- 예 --> CALL["LLM 다시 호출"]
    CALL --> R
    RT -- 아니오 --> FB(["⑤ 대체 응답<br/>'지금은 답변을 만들지 못했어요'"])
    RT -.-> LOG[("원본 응답을 로그에 남김")]

    classDef core fill:#ffe9a8,stroke:#c99a00,color:#000
    class C1,C2,C3 core
  ```
  - 모델 응답(`resp.choices[0].message.content`)은 JSON 모양이어도, JSON은 그냥 "문자열"임
  - 파이썬 표준 라이브러리의 `json.loads(문자열)` → JSON을 `dict`로 변환
    ``` python
    import json
    data = json.loads(text)     # text : 모델이 준 문자열
    data["answer"]              # 답변 글
    for s in data["sources"]:
      print(s["id"]m s"title")
    ```
  - 실패 대비
    | 단계 | 실패 | 실패 검사 |
    | --- | --- | --- |
    | 응답 상태 | 잘림 | `resp.choices[0].finish_respon = "length"` |
    | 응답 상태 | 거절 | `message.refusal`에 거절 이유 + `content` 비어 있음 |
    | 문법 | JSON이 아님 | `json.loads`가 `json.JSONDecodeError`를 냄 |
    | 키·타입 | 모양이 다름 | 키가 있는지, 타입이 맞는지 직접 확인 |
    - 검사 코드
      ``` python
      import json

      class AnswerFormatError(Exception):
          """모델 응답을 화면에 쓸 수 있는 모양으로 바꾸지 못했을 때 내는 오류"""

      def parse_answer(content, finish_reason="stop", refusal=None):
          # ① 응답 상태 검사
          if refusal:
              raise AnswerFormatError(f"모델이 거절함: {refusal}")
          if finish_reason == "length":
              raise AnswerFormatError("토큰 한도에 닿아 응답이 잘림")
          if content is None:
              raise AnswerFormatError("응답 내용이 비어 있음")
          # ② 문법 검사 (문자열 → dict)
          try:
              data = json.loads(content)
          except json.JSONDecodeError as e:
              raise AnswerFormatError(f"JSON 문법 오류: {e}")
          # ③ 키·타입 검사
          if not isinstance(data, dict):
              raise AnswerFormatError("최상위가 객체가 아님")
          if not isinstance(data.get("answer"), str):
              raise AnswerFormatError("answer가 없거나 문자열이 아님")
          if not isinstance(data.get("enough_evidence"), bool):
              raise AnswerFormatError("enough_evidence가 없거나 참/거짓이 아님")
          sources = data.get("sources")
          if not isinstance(sources, list):
              raise AnswerFormatError("sources가 없거나 목록이 아님")
          for s in sources:
              if not (isinstance(s, dict) and isinstance(s.get("id"), int)
                      and isinstance(s.get("title"), str)):
                  raise AnswerFormatError(f"sources 항목 모양이 틀림: {s}")
          return data
      ```
    - 재시도
      ``` python
      FALLBACK = {"answer": "지금은 답변을 만들지 못했어요. 잠시 후 다시 시도해 주세요.",
                  "sources": [], "enough_evidence": False}
      MAX_RETRY = 1

      def ask(call_llm):
          for attempt in range(1 + MAX_RETRY):          # 처음 1번 + 재시도 1번
              content, finish = call_llm()
              try:
                  return parse_answer(content, finish_reason=finish)
              except AnswerFormatError as e:
                  print(f"시도 {attempt+1} 실패: {e}")   # 실제로는 원본 응답과 함께 로그에 남김
          return FALLBACK
      ```
- 형식의 강제성
  - 프롬프트로 부탁 : system prompt에 "JSON으로만 답해" → 보장 없음
  - **JSON mode** : 요청에 `response_format={"type":"json_object"}` → 문법상 올바른 JSON. 하지만 키 이름과 타입 등이 보장되지 않음
  - **Structured Outputes** : 요청에 `response_format={"type"="json_schema", ...}` → 문법 + 정해준 키, 타입, 필수 여부 등을 지킴
    ``` json
    {
      "type": "object",
      "properties": {
        "answer":          {"type": "string"},
        "sources":         {"type": "array", "items": {
                              "type": "object",
                              "properties": {"id": {"type": "integer"}, "title": {"type": "string"}},
                              "required": ["id", "title"], "additionalProperties": false}},
        "enough_evidence": {"type": "boolean"}
      },
      "required": ["answer", "sources", "enough_evidence"],
      "additionalProperties": false
    }
    ```
- temparature : 모델이 다음 토큰을 고를 때, 1등 후보만 계속 고를지, 낮은 수누이 후보도 섞어 고를지 정함
  ``` mermaid
  flowchart LR
    IN[/"① 지금까지의 토큰<br/>'{&quot;'"/] --> M["② 모델이<br/>후보마다 점수(logits) 매김"]
    M --> D["③ 점수 ÷ temperature"]
    D --> S["④ softmax<br/>점수 → 확률"]
    S --> P["⑤ 확률대로 하나 뽑음"]
    P --> OUT(["⑥ 다음 토큰<br/>'answer'"])
    OUT -.->|"뒤에 붙여서 다시 ①로"| IN

    classDef core fill:#ffe9a8,stroke:#c99a00,color:#000
    class D core
  ```
  - 계산 일반형 : 
    $$
    p_i = \frac{e^{\,z_i / T}}{\displaystyle\sum_{j=1}^{n} e^{\,z_j / T}}
    $$
    - $T$는 temparature
    - $T$가 1보다 작으면 점수 사이의 차이가 커짐. $e^x$는 차이를 크게 벌리는 함수라서, 점수 카이가 커지면 1등의 확률이 1에 가까워짐.
    - 반대로 $T$가 1보다 크면 차이가 줄고, 확률이 고르게 퍼짐
  - 근거가 명확하고 일관성 있는 답이 목적인 프로젝트에는 낮은 값 (0~0.3)이 어울림

---

## 5. Function Calling
``` mermaid
flowchart LR
  Q[/"사용자 질문<br/>'PintOS 문맥 교환 글 찾아줘'"/] --> M["① messages 조립"]
  T[("② tool 정의 목록<br/>이름 · 설명 · 입력 스키마")] --> L
  M --> L["③ LLM API 호출<br/>messages + tools"]
  L --> R(["④ 모델 응답<br/>tool 호출 요청<br/>search_posts<br/>keyword='문맥 교환'"])
  R -.->|"실행과 결과 재전달은 00-6"| X["우리 코드가 실행"]

  classDef core fill:#ffe9a8,stroke:#c99a00,color:#000
  class T,L,R core
```
- **Function Calling** : 서비스 코드에 있는 함수 목록을 LLM 요청에 같이 보내는 기능
  - 모델은 서비스의 DB에 어떤 데이터가 있는지 볼 수 없음
  - 모델이 아는 건 학습할 때 본 글과 이번 요청의 `messages`에 들어 있는 내용 뿐
  - 모델이 할 수 있는 일을 메뉴판처럼 알려줌 → 모델은 어떤 함수를 어떤 값으로 부를지 판단
- **tool** : 모델에게 알려주는 호출할 수 있는 함수 하나.
  ``` python
  tools = [{
      "type": "function",
      "function": {
          "name": "search_posts",                                   # ① 이름
          "description": "게시판에서 키워드·태그·기간으로 게시글을 검색한다. "
                        "사용자가 특정 주제의 글을 찾을 때 사용한다.",   # ② 설명
          "parameters": {                                           # ③ 입력 스키마 (JSON Schema)
              "type": "object",
              "properties": {
                  "keyword": {"type": "string",  "description": "제목·본문에서 찾을 단어"},
                  "tag":     {"type": "string",  "description": "태그 하나. 예: 'PintOS'"},
                  "days":    {"type": "integer", "description": "최근 며칠 안의 글만. 생략하면 전체 기간"}
              },
              "required": ["keyword"],
              "additionalProperties": False
          }
      }
  }]
  ```
  - 요청과 응답 모양
    ``` python
    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=messages,
        tools=tools,                 # 새로 추가된 부분
    )
    msg = resp.choices[0].message
    ```
    - `finish_reason`으로 답 확인 가능 (평소 답은 `"stop"`, tool 호출 요청 시 `"tool_calls"`)
      ``` text
      '{"keyword": "문맥 교환", "tag": "PintOS"}'   (str)
              │ json.loads
              ▼
       {'keyword': '문맥 교환', 'tag': 'PintOS'}      (dict)
      ```
  - 설명 문구와 tool 선택
    - 모델은 `name`, `description`, `parameters`에 적힌 글자 뿐
    - `description`을 어떻게 쓰냐에 따라 모델이 고르는 tool이 달라짐
    - 설명 포함 : 무엇을 하는지, 언제 쓰고 언제 쓰지 않는지, 각 파라미터의 뜻, 한계

---

## 6. 호출 흐름
- Function Calling은 LLM을 두 번 호출하는 왕복 구조
  - **1차 호출** : 모델이 "이 tool을 이 파라미터로 실행해줘"라고 요청
  - **실행** : 서비스 코드가 함수를 실제로 실행
  - **2차 호출** : 그 결과를 `messages`에 붙여서 모델을 다시 호출
  ``` mermaid
  sequenceDiagram
    participant B as Flask 백엔드
    participant L as LLM API 서버
    participant F as search_posts (우리 함수)
    participant DB as MongoDB

    B->>L: ① 1차 호출 messages = [system, user] + tools
    L-->>B: ② assistant tool_calls<br/>search_posts {'keyword':'문맥 교환', 'tag':'PintOS'}<br/>finish_reason = 'tool_calls'
    Note over B: ③ arguments를 json.loads로 dict로 바꾼 뒤 함수 실행
    B->>F: search_posts(keyword='문맥 교환', tag='PintOS')
    F->>DB: 검색
    DB-->>F: 게시글 목록
    F-->>B: [{'id': 12, 'title': 'PintOS 문맥 교환 질문'}]
    Note over B: ④ messages 끝에 assistant(tool 요청)와 tool(실행 결과)을 붙임
    B->>L: ⑤ 2차 호출 messages = [system, user, assistant, tool] + tools
    L-->>B: ⑥ assistant '12번 글 PintOS 문맥 교환 질문이 있어요.'<br/>finish_reason = 'stop'
  ```
  - 2차 응답에서 모델이 또 다른 tool을 요청할 수 있음. `finish_reason`이 `stop`이 될 때까지 반복하는 구조가 **Agent**임
  - 함수 실행이 실패하면 오류 내용도 tool 메시지에 문자열로 넣어 보낼 수 있으며, 모델이 상황에 맞는 답을 만들 수 있게 됨. (MCP에서 이어서 논의)
- messages가 자라는 모습
  - 1차 호출 전 : system, user
  - 2차 호출 전 : system, user, assistant(tool 요청), tool(실행 결과)
  ``` python
  msg = resp.choices[0].message                    # 1차 응답
  if resp.choices[0].finish_reason == "tool_calls":
      messages.append(msg)                         # ④-1 assistant(tool 요청) 그대로
      for call in msg.tool_calls:
          args = json.loads(call.function.arguments)        # str → dict
          result = TOOLS[call.function.name](**args)        # 이름으로 실제 함수를 찾아 실행
          messages.append({"role": "tool",                  # ④-2 실행 결과
                          "tool_call_id": call.id,
                          "content": json.dumps(result, ensure_ascii=False)})  # dict/list → str
      resp = client.chat.completions.create(model=..., messages=messages, tools=tools)  # ⑤ 2차 호출
  ```
