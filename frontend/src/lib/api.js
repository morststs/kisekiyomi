async function request(path, options) {
  const res = await fetch(path, options);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = body.detail;
    throw new Error(typeof d === 'string' ? d : `エラーが発生しました（${res.status}）`);
  }
  return body;
}

export const getHealth = () => request('/api/health');

export const postChat = (messages) =>
  request('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ messages }),
  });


/** "2025-05-19T10:00:00+09:00" の現地時刻部分をそのまま整形する */
export function formatRange(start, end) {
  const [d, t] = start.split('T');
  const [ed, et] = end.split('T');
  const [y, m, day] = d.split('-');
  const s = `${y}/${m}/${day} ${t.slice(0, 5)}`;
  return ed === d ? `${s}-${et.slice(0, 5)}` : `${s}-${ed.slice(5).replace('-', '/')} ${et.slice(0, 5)}`;
}
