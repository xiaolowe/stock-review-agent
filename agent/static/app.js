(() => {
  const chat = document.getElementById('chat');
  const welcome = document.getElementById('welcome');
  const suggestChips = document.getElementById('suggestChips');
  const followups = document.getElementById('followups');
  const form = document.getElementById('composer');
  const input = document.getElementById('input');
  const sendBtn = document.getElementById('sendBtn');
  const clearBtn = document.getElementById('clearBtn');
  const latestDay = document.getElementById('latestDay');

  let busy = false;
  let suggestions = [];
  let lastQuestion = '';

  const escapeHtml = (s) => String(s)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');

  const format = (s) => escapeHtml(s)
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/^(\s*)[-*]\s+/gm, '$1• ');

  function scrollToBottom() {
    chat.scrollTop = chat.scrollHeight;
  }

  function chip(text, onClick) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'chip';
    b.textContent = text;
    b.addEventListener('click', onClick);
    return b;
  }

  function renderChips(container, list, limit = 6) {
    container.innerHTML = '';
    list.slice(0, limit).forEach((q) => {
      container.appendChild(chip(q, () => send(q)));
    });
  }

  function setBusy(v) {
    busy = v;
    sendBtn.disabled = v;
    input.disabled = v;
  }

  function addMessage(role, text) {
    const msg = document.createElement('div');
    msg.className = `msg ${role}`;
    const avatar = document.createElement('div');
    avatar.className = 'avatar';
    avatar.textContent = role === 'user' ? '我' : '复';
    const bubble = document.createElement('div');
    bubble.className = 'bubble';
    bubble.innerHTML = format(text);
    msg.appendChild(avatar);
    msg.appendChild(bubble);
    chat.appendChild(msg);
    scrollToBottom();
    return bubble;
  }

  function addMeta(bubble, steps, extra) {
    const meta = document.createElement('div');
    meta.className = 'meta';
    (steps || []).forEach((s) => {
      const t = document.createElement('span');
      t.className = `tool ${s.ok ? 'ok' : 'bad'}`;
      const ms = Number(s.latency_ms || 0);
      t.textContent = `${s.tool} ${s.ok ? '✓' : '✗'} ${ms.toFixed(0)}ms`;
      if (s.error) t.title = s.error;
      meta.appendChild(t);
    });
    if (extra && extra.trace_id) {
      const tr = document.createElement('span');
      tr.className = 'trace';
      tr.textContent = `trace ${String(extra.trace_id).slice(0, 8)}…`;
      tr.title = '点击复制 trace_id';
      tr.addEventListener('click', async () => {
        try {
          await navigator.clipboard.writeText(extra.trace_id);
          tr.textContent = 'trace 已复制';
        } catch (_) { /* ignore */ }
      });
      meta.appendChild(tr);
    }
    if (extra && extra.tokens) {
      const tk = document.createElement('span');
      tk.textContent = `${extra.tokens} tokens`;
      meta.appendChild(tk);
    }
    if (meta.childElementCount) bubble.appendChild(meta);
  }

  function addTyping() {
    const msg = document.createElement('div');
    msg.className = 'msg assistant';
    msg.id = 'typing';
    msg.innerHTML = `<div class="avatar">复</div>
      <div class="bubble"><span class="typing"><i></i><i></i><i></i></span></div>`;
    chat.appendChild(msg);
    scrollToBottom();
  }

  function removeTyping() {
    document.getElementById('typing')?.remove();
  }

  async function send(text) {
    const question = String(text || input.value || '').trim();
    if (!question || busy) return;
    lastQuestion = question;
    welcome.hidden = true;
    input.value = '';
    autoGrow();
    followups.innerHTML = '';
    addMessage('user', question);
    setBusy(true);
    addTyping();
    try {
      const resp = await fetch('/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: question }),
      });
      removeTyping();
      let data = {};
      try { data = await resp.json(); } catch (_) { /* ignore */ }
      if (!resp.ok) {
        const detail = data.detail || `请求失败（HTTP ${resp.status}）`;
        const bubble = addMessage('assistant', detail);
        bubble.parentElement.classList.add('error');
        if (resp.status === 503) {
          addMeta(bubble, [], {});
          const hint = document.createElement('div');
          hint.className = 'meta';
          hint.textContent = '配置 DEEPSEEK_API_KEY 后即可对话。';
          bubble.appendChild(hint);
        }
        return;
      }
      const tokens = data.usage ? data.usage.total_tokens : 0;
      const bubble = addMessage('assistant', data.answer || '（空回答）');
      addMeta(bubble, data.steps, { trace_id: data.trace_id, tokens });
      setFollowups();
    } catch (err) {
      removeTyping();
      addMessage('assistant', `连接失败：${err.message}`);
    } finally {
      setBusy(false);
      scrollToBottom();
    }
  }

  function setFollowups() {
    const pool = suggestions.filter((q) => q !== lastQuestion);
    renderChips(followups, pool, 3);
  }

  function autoGrow() {
    input.style.height = 'auto';
    input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
  }

  async function loadSuggestions() {
    try {
      const resp = await fetch('/chat/suggestions');
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      suggestions = data.questions || [];
      const day = data.latest_day || '';
      latestDay.textContent = day
        ? `数据截至 ${day.slice(0, 4)}-${day.slice(4, 6)}-${day.slice(6, 8)}`
        : '数据未就绪';
      renderChips(suggestChips, suggestions, 6);
    } catch (_) {
      latestDay.textContent = '数据未就绪';
      suggestions = [
        '今天的情绪温度是多少？',
        '今天涨停最多的题材是哪个？',
        '最近 5 个交易日的情绪趋势如何？',
      ];
      renderChips(suggestChips, suggestions, 6);
    }
  }

  form.addEventListener('submit', (e) => {
    e.preventDefault();
    send();
  });

  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  });
  input.addEventListener('input', autoGrow);

  clearBtn.addEventListener('click', () => {
    [...chat.querySelectorAll('.msg')].forEach((n) => n.remove());
    followups.innerHTML = '';
    welcome.hidden = false;
    renderChips(suggestChips, suggestions, 6);
    input.focus();
  });

  loadSuggestions();
  input.focus();
})();
