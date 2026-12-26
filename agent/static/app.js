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
  // 最近几轮问答，随请求发给后端理解「那它呢」这类追问；后端只用来解析指代。
  let history = [];
  const HISTORY_LIMIT = 8;

  const escapeHtml = (s) => String(s)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');

  const format = (s) => escapeHtml(s)
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/^(\s*)[-*]\s+/gm, '$1• ');

  // 模型输出的是 Markdown（表格/标题/列表居多）。先整体转义，再按行还原成 HTML，
  // 保证模型内容不会注入标签。
  const inline = (s) => s
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');

  const splitRow = (line) => line
    .replace(/^\s*\|/, '')
    .replace(/\|\s*$/, '')
    .split('|')
    .map((c) => c.trim());

  function renderMarkdown(src) {
    const lines = escapeHtml(String(src || ''))
      .replace(/\r\n?/g, '\n')
      .split('\n');
    const out = [];
    let list = null;
    const closeList = () => {
      if (list) { out.push(`</${list}>`); list = null; }
    };
    const isTableSep = (s) => /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(s) && s.includes('-');

    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      const t = line.trim();

      if (!t) { closeList(); i += 1; continue; }

      if (t.startsWith('```')) {
        closeList();
        const buf = [];
        i += 1;
        while (i < lines.length && !lines[i].trim().startsWith('```')) {
          buf.push(lines[i]);
          i += 1;
        }
        i += 1;
        out.push(`<pre><code>${buf.join('\n')}</code></pre>`);
        continue;
      }

      if (t.includes('|') && i + 1 < lines.length && isTableSep(lines[i + 1])) {
        closeList();
        const head = splitRow(t);
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].includes('|') && lines[i].trim()) {
          rows.push(splitRow(lines[i]));
          i += 1;
        }
        const th = head.map((c) => `<th>${inline(c)}</th>`).join('');
        const tr = rows
          .map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join('')}</tr>`)
          .join('');
        out.push(`<div class="md-table"><table><thead><tr>${th}</tr></thead><tbody>${tr}</tbody></table></div>`);
        continue;
      }

      const heading = t.match(/^(#{1,6})\s+(.*)$/);
      if (heading) {
        closeList();
        const n = heading[1].length;
        out.push(`<h${n}>${inline(heading[2])}</h${n}>`);
        i += 1;
        continue;
      }

      if (/^([-*_])\1{2,}$/.test(t)) { closeList(); out.push('<hr>'); i += 1; continue; }

      if (/^>\s?/.test(t)) {
        closeList();
        out.push(`<blockquote>${inline(t.replace(/^>\s?/, ''))}</blockquote>`);
        i += 1;
        continue;
      }

      const ul = t.match(/^[-*+]\s+(.*)$/);
      const ol = t.match(/^\d+[.)]\s+(.*)$/);
      if (ul || ol) {
        const kind = ul ? 'ul' : 'ol';
        if (list !== kind) { closeList(); out.push(`<${kind}>`); list = kind; }
        out.push(`<li>${inline((ul || ol)[1])}</li>`);
        i += 1;
        continue;
      }

      closeList();
      const para = [t];
      i += 1;
      while (i < lines.length) {
        const nt = lines[i].trim();
        if (!nt || nt.includes('|') || /^(#{1,6})\s/.test(nt) || /^[-*+]\s+/.test(nt)
            || /^\d+[.)]\s+/.test(nt) || nt.startsWith('```')) break;
        para.push(nt);
        i += 1;
      }
      out.push(`<p>${para.map(inline).join('<br>')}</p>`);
    }
    closeList();
    return out.join('');
  }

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
    const md = document.createElement('div');
    md.className = 'md';
    if (text) md.innerHTML = role === 'assistant' ? renderMarkdown(text) : format(text);
    bubble.appendChild(md);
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

  async function requestOnce(question) {
    const resp = await fetch('/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: question,
        history: history.slice(-HISTORY_LIMIT),
      }),
    });
    let data = {};
    try { data = await resp.json(); } catch (_) { /* ignore */ }
    if (!resp.ok) {
      const err = new Error(data.detail || `请求失败（HTTP ${resp.status}）`);
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  // 读 SSE：delta 增量、step 工具进度、done 最终结果、error 错误
  async function streamChat(question, onDelta, onStep) {
    const resp = await fetch('/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: question,
        history: history.slice(-HISTORY_LIMIT),
      }),
    });
    if (!resp.ok || !resp.body) return null;  // 老服务/代理不支持流式，退回一次性接口
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buf = '';
    let done = null;
    let error = null;
    for (;;) {
      const chunk = await reader.read();
      if (chunk.done) break;
      buf += decoder.decode(chunk.value, { stream: true });
      let cut;
      while ((cut = buf.indexOf('\n\n')) >= 0) {
        const raw = buf.slice(0, cut);
        buf = buf.slice(cut + 2);
        const line = raw.split('\n').find((l) => l.startsWith('data: '));
        if (!line) continue;
        let ev;
        try { ev = JSON.parse(line.slice(6)); } catch (_) { continue; }
        if (ev.type === 'delta') onDelta(ev.text);
        else if (ev.type === 'step') onStep(ev);
        else if (ev.type === 'done') done = ev;
        else if (ev.type === 'error') error = ev.detail || '请求失败';
      }
    }
    if (error && !done) throw new Error(error);
    return done;
  }

  function renderChart(spec) {
    if (!spec || !Array.isArray(spec.values) || spec.values.length < 2) return null;
    const wrap = document.createElement('div');
    wrap.className = 'chart';
    const w = 560;
    const unit = escapeHtml(spec.unit || '');
    const max = Math.max(...spec.values);
    const min = Math.min(...spec.values, 0);
    if (spec.type === 'bar') {
      const rowH = 22;
      const h = spec.values.length * rowH + 6;
      const labelW = 120;
      const barW = w - labelW - 56;
      let rows = '';
      spec.values.forEach((v, i) => {
        const y = i * rowH + 3;
        const len = max > 0 ? Math.max(2, (v / max) * barW) : 2;
        rows += `<text x="0" y="${y + 15}" class="chart-label">${escapeHtml(spec.labels[i])}</text>`
          + `<rect x="${labelW}" y="${y + 3}" width="${len.toFixed(1)}" height="14" rx="3" class="chart-bar"></rect>`
          + `<text x="${(labelW + len + 6).toFixed(1)}" y="${y + 15}" class="chart-value">${v}${unit}</text>`;
      });
      wrap.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img">${rows}</svg>`;
      return wrap;
    }
    const h = 150;
    const padL = 34;
    const padR = 10;
    const padT = 12;
    const padB = 24;
    const span = (max - min) || 1;
    const pts = spec.values.map((v, i) => {
      const x = padL + (i * (w - padL - padR)) / (spec.values.length - 1);
      const y = padT + (1 - (v - min) / span) * (h - padT - padB);
      return [x, y, v];
    });
    const line = pts.map((q) => `${q[0].toFixed(1)},${q[1].toFixed(1)}`).join(' ');
    const dots = pts.map((q) => `<circle cx="${q[0].toFixed(1)}" cy="${q[1].toFixed(1)}" r="2.5" class="chart-dot"><title>${q[2]}${unit}</title></circle>`).join('');
    const first = spec.labels[0];
    const last = spec.labels[spec.labels.length - 1];
    wrap.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img">`
      + `<text x="0" y="${padT + 4}" class="chart-value">${max}</text>`
      + `<text x="0" y="${h - padB}" class="chart-value">${min}</text>`
      + `<polyline points="${line}" class="chart-line"></polyline>${dots}`
      + `<text x="${padL}" y="${h - 6}" class="chart-label">${escapeHtml(first)}</text>`
      + `<text x="${w - padR}" y="${h - 6}" class="chart-label" text-anchor="end">${escapeHtml(last)}</text>`
      + '</svg>';
    return wrap;
  }

  function finish(bubble, data, question) {
    const md = bubble.querySelector('.md');
    md.innerHTML = renderMarkdown(data.answer || '（空回答）');
    [...bubble.querySelectorAll('.meta')].forEach((n) => n.remove());
    const tokens = data.usage ? data.usage.total_tokens : 0;
    addMeta(bubble, data.steps, { trace_id: data.trace_id, tokens });
    const chartNode = renderChart(data.chart);
    const meta = bubble.querySelector('.meta');
    if (chartNode && meta) bubble.insertBefore(chartNode, meta);
    else if (chartNode) bubble.appendChild(chartNode);
    if (data.answer) {
      history.push({ role: 'user', content: question },
                   { role: 'assistant', content: data.answer });
      if (history.length > HISTORY_LIMIT) history = history.slice(-HISTORY_LIMIT);
    }
    setFollowups();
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
    const bubble = addMessage('assistant', '');
    const md = bubble.querySelector('.md');
    md.innerHTML = '<span class="typing"><i></i><i></i><i></i></span>';
    let answer = '';
    let liveMeta = null;
    try {
      const result = await streamChat(
        question,
        (piece) => {
          if (!answer) md.innerHTML = '';
          answer += piece;
          md.innerHTML = renderMarkdown(answer);
          scrollToBottom();
        },
        (step) => {
          if (!liveMeta) {
            liveMeta = document.createElement('div');
            liveMeta.className = 'meta';
            bubble.appendChild(liveMeta);
          }
          const tag = document.createElement('span');
          tag.className = `tool ${step.ok ? 'ok' : 'bad'}`;
          tag.textContent = `${step.tool} ${step.ok ? '✓' : '✗'}`;
          liveMeta.appendChild(tag);
        },
      );
      if (result) {
        finish(bubble, result, question);
      } else {
        finish(bubble, await requestOnce(question), question);
      }
    } catch (err) {
      const hint = err.status === 503 ? '\n\n（服务端未配置模型 key）' : '';
      md.innerHTML = renderMarkdown(`请求失败：${err.message}${hint}`);
      bubble.parentElement.classList.add('error');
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
    history = [];
    renderChips(suggestChips, suggestions, 6);
    input.focus();
  });

  loadSuggestions();
  input.focus();
})();
