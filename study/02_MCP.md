# 02. MCP

- **MCP**: AI 앱과 외부 도구를 연결하는 표준 통신 규약
- **Function Calling과의 관계**: 같은 tool 호출 개념을 앱 간에 공유할 수 있게 표준화한 것
- **Host / Client / Server 구조**: AI 앱(Host) 안의 Client가 도구를 가진 Server에 접속
- **Tools**: Server가 노출하는 실행 가능한 기능 (과제 범위, resources·prompts는 이름만 파악)
  - 입력값 검증: 필수 인자 누락, 타입 오류, 존재하지 않는 post_id (과제 필수)
  - 오류 응답: 실패 사유를 담은 일관된 형식으로 반환 (과제 필수)
  - 호출 로그: 시각, tool 이름, 인자, 결과 기록 (과제 필수)
  - 반환값은 LLM이 읽기 쉬운 짧은 형태로
- **tools/list, tools/call**: tool 목록 조회와 tool 실행 요청 (JSON-RPC 메시지)
- **Python SDK 서버 구현**: 데코레이터로 함수를 tool로 등록하는 방식
  - stdio 방식에서 stdout에 print 금지 → 로그는 stderr나 파일로
  - 실제 클라이언트 연결 없이 로컬 스크립트로 테스트 가능