// 서버 API 호출. 실패하면 서버의 오류 메시지를 담은 Error를 던진다.
export async function api(path, options = {}) {
  // FormData는 브라우저가 multipart 경계를 넣은 Content-Type을 정하게 둔다.
  const headers = options.body instanceof FormData ? {} : { "Content-Type": "application/json" };
  const res = await fetch(path, { ...options, headers });
  const data = await res.json().catch(() => null); // 204(삭제)는 본문이 없다
  if (!res.ok) throw new Error(data?.error?.message || `요청 실패 (${res.status})`);
  return data;
}

export const postUrl = (id) => `/api/posts/${encodeURIComponent(id)}`;
