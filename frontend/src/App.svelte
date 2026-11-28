<script>
  import { onMount, tick } from 'svelte';
  import { getHealth, postChat, formatRange } from './lib/api.js';

  let messages = $state([]); // {role, content, results?, error?}
  let input = $state('');
  let sending = $state(false);
  let health = $state(null);
  let listEl;

  const examples = ['去年の夏に行った場所は？', '奈良公園に最後に行ったのはいつ？', '先月、電車で出かけた日は？'];

  async function refreshHealth() {
    try { health = await getHealth(); } catch { health = { db_ready: false, visits: 0, lmstudio: false }; }
  }
  onMount(refreshHealth);

  async function scrollDown() {
    await tick();
    listEl?.scrollTo({ top: listEl.scrollHeight, behavior: 'smooth' });
  }

  async function send(text = input) {
    const q = text.trim();
    if (!q || sending) return;
    input = '';
    messages.push({ role: 'user', content: q });
    sending = true;
    scrollDown();
    const payload = messages.filter((m) => !m.error).map(({ role, content }) => ({ role, content }));
    try {
      const r = await postChat(payload);
      messages.push({ role: 'assistant', content: r.answer, results: r.results });
    } catch (e) {
      messages.push({ role: 'assistant', content: e.message, error: true });
      refreshHealth();
    } finally {
      sending = false;
      scrollDown();
    }
  }

  function onKey(e) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send();
    }
  }
</script>

<div class="app">
  <header>
    <h1>Kisekiyomi</h1>
    {#if health}
      <div class="status">
        <span class="dot" class:ok={health.lmstudio}></span>
        LM Studio {health.lmstudio ? '接続中' : '未接続'}
        <span class="sep">/</span>
        {health.db_ready ? `${health.visits.toLocaleString()}件` : 'データ未作成'}
      </div>
    {/if}
  </header>

  {#if health && !health.db_ready}
    <div class="notice">
      データがまだありません。次のコマンドで取り込んでください。
      <code>docker compose run --rm backend python -m app.ingest</code>
    </div>
  {/if}

  <main bind:this={listEl}>
    {#if messages.length === 0}
      <div class="empty">
        <p>行った場所や時期について聞いてみてください。</p>
        <div class="examples">
          {#each examples as ex}
            <button onclick={() => send(ex)} disabled={sending}>{ex}</button>
          {/each}
        </div>
      </div>
    {/if}
    {#each messages as m}
      <div class="msg {m.role}" class:error={m.error}>
        <div class="bubble">{m.content}</div>
        {#if m.results?.length}
          <details class="results" open={m.results.length <= 8}>
            <summary>根拠の記録 {m.results.length}件</summary>
            <ul>
              {#each m.results as h}
                <li>
                  <span class="when">{formatRange(h.start, h.end)}</span>
                  <span class="where">
                    {#if h.kind === 'trip'}<span class="tag">旅行</span>{/if}
                    <strong>{h.name}</strong>
                    <small>{h.address}</small>
                  </span>
                  <a href={h.maps_url} target="_blank" rel="noopener noreferrer" title="Google マップで開く">↗</a>
                </li>
              {/each}
            </ul>
          </details>
        {/if}
      </div>
    {/each}
    {#if sending}
      <div class="msg assistant"><div class="bubble thinking">検索しています…</div></div>
    {/if}
  </main>

  <form onsubmit={(e) => { e.preventDefault(); send(); }}>
    <textarea bind:value={input} onkeydown={onKey} rows="1" placeholder="質問を入力…（Enter で送信、Shift+Enter で改行）"
      disabled={sending}></textarea>
    <button type="submit" disabled={sending || !input.trim()}>送信</button>
  </form>
</div>

<style>
  :global(:root) {
    --bg: #f6f7f9; --surface: #ffffff; --text: #1d2330; --muted: #667085; --border: #e3e6eb;
    --accent: #2f6fed; --accent-text: #ffffff; --user: #2f6fed; --error-bg: #fdecec; --error: #b42318; --ok: #12b76a;
  }
  @media (prefers-color-scheme: dark) {
    :global(:root) {
      --bg: #12151b; --surface: #1b2029; --text: #e6e9ef; --muted: #98a2b3; --border: #2c3340;
      --accent: #5b8cff; --user: #3b6fe0; --error-bg: #3a1d1d; --error: #fda29b;
    }
  }
  :global(html, body) { margin: 0; height: 100%; background: var(--bg); color: var(--text);
    font-family: system-ui, -apple-system, "Hiragino Sans", "Noto Sans JP", sans-serif; }
  :global(#app) { height: 100%; }
  .app { display: flex; flex-direction: column; height: 100dvh; max-width: 860px; margin: 0 auto; }
  header { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 16px;
    border-bottom: 1px solid var(--border); flex-wrap: wrap; }
  h1 { font-size: 1.15rem; margin: 0; }
  .status { font-size: 0.85rem; color: var(--muted); display: flex; align-items: center; gap: 6px; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--error); }
  .dot.ok { background: var(--ok); }
  .notice { margin: 12px 16px 0; padding: 10px 12px; border-radius: 8px; background: var(--error-bg); font-size: 0.9rem; }
  .notice code { display: block; margin-top: 6px; overflow-x: auto; white-space: nowrap; }
  main { flex: 1; overflow-y: auto; padding: 16px; display: flex; flex-direction: column; gap: 14px; }
  .empty { margin: auto; text-align: center; color: var(--muted); }
  .examples { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; }
  .examples button { border: 1px solid var(--border); background: var(--surface); color: var(--text);
    border-radius: 999px; padding: 6px 12px; cursor: pointer; font: inherit; font-size: 0.9rem; }
  .msg { display: flex; flex-direction: column; max-width: 100%; }
  .msg.user { align-items: flex-end; }
  .bubble { white-space: pre-wrap; overflow-wrap: anywhere; padding: 10px 14px; border-radius: 14px; max-width: 85%;
    background: var(--surface); border: 1px solid var(--border); line-height: 1.6; }
  .user .bubble { background: var(--user); color: var(--accent-text); border-color: transparent; }
  .error .bubble { background: var(--error-bg); color: var(--error); }
  .thinking { color: var(--muted); }
  .results { margin-top: 6px; max-width: 85%; font-size: 0.88rem; }
  .results summary { cursor: pointer; color: var(--muted); }
  .results ul { list-style: none; padding: 0; margin: 6px 0 0; border: 1px solid var(--border); border-radius: 10px;
    background: var(--surface); }
  .results li { display: grid; grid-template-columns: auto 1fr auto; gap: 4px 10px; padding: 8px 10px;
    border-top: 1px solid var(--border); align-items: baseline; }
  .results li:first-child { border-top: none; }
  .when { color: var(--muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
  .where { min-width: 0; overflow-wrap: anywhere; }
  .where small { display: block; color: var(--muted); }
  .tag { font-size: 0.75rem; border: 1px solid var(--border); border-radius: 4px; padding: 0 4px; margin-right: 4px; }
  .results a { color: var(--accent); text-decoration: none; }
  @media (max-width: 560px) {
    .results li { grid-template-columns: 1fr auto; }
    .when { grid-column: 1 / -1; }
    .bubble, .results { max-width: 100%; }
  }
  form { display: flex; gap: 8px; padding: 12px 16px; border-top: 1px solid var(--border); background: var(--bg); }
  textarea { flex: 1; resize: none; font: inherit; padding: 10px 12px; border-radius: 10px; border: 1px solid var(--border);
    background: var(--surface); color: var(--text); min-height: 22px; max-height: 160px; field-sizing: content; }
  form button { font: inherit; padding: 0 18px; border-radius: 10px; border: none; background: var(--accent);
    color: var(--accent-text); cursor: pointer; }
  button:disabled { opacity: 0.5; cursor: default; }
</style>
