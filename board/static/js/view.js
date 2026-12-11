// 화면 전환마다 증가하는 번호. 늦게 끝난 이전 요청이 새 화면을 덮어쓰지 않게 한다.
let view = 0;

export function nextView() {
  return ++view;
}

export function isCurrent(token) {
  return token === view;
}
