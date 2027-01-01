(() => {
  const chat = document.getElementById('chat');
  const welcome = document.getElementById('welcome');
  const suggestChips = document.getElementById('suggestChips');
  const followups = document.getElementById('followups');
  const form = document.getElementById('composer');
  const input = document.getElementById('input');
  const sendBtn = document.getElementById('sendBtn');
  const clearBtn = document.getElementById('clearBtn');
  const historyBtn = document.getElementById('historyBtn');
  const historyMask = document.getElementById('historyMask');
  const historyList = document.getElementById('historyList');
  const historyClose = document.getElementById('historyClose');
  const featuresBtn = document.getElementById('featuresBtn');
  const featureMask = document.getElementById('featureMask');
  const featureClose = document.getElementById('featureClose');
  const reportBtn = document.getElementById('reportBtn');
  const latestDay = document.getElementById('latestDay');
  const reportCard = document.getElementById('reportCard');
  const reportBody = document.getElementById('reportBody');
  const reportToggle = document.getElementById('reportToggle');
  const reportDay = document.getElementById('reportDay');
  const reportDownload = document.getElementById('reportDownload');

  let busy = false;
  let suggestions = [];
  let lastQuestion = '';
  // 最近几轮问答，随请求发给后端理解「那它呢」这类追问；后端只用来解析指代。
  let history = [];
  const HISTORY_LIMIT = 8;
  // 服务端会话：跨刷新保留上下文；没登录也能用，ID 本身即凭证
  let conversationId = localStorage.getItem('conv_id') || '';
  const HISTORY_KEY = 'review_history_v1';

  function loadHistoryList() {
    try {
      const raw = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
      return Array.isArray(raw) ? raw : [];
    } catch (_) {
      return [];
    }
  }

  function saveHistoryList(list) {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(list.slice(0, 20)));
  }

  function rememberConversation(id, question) {
    if (!id) return;
    const list = loadHistoryList().filter((x) => x.id !== id);
    list.unshift({
      id,
      title: String(question || '未命名对话').slice(0, 48),
      updated: Date.now(),
    });
    saveHistoryList(list);
    if (!historyMask.hidden) renderHistoryList();
  }

  function removeHistoryItem(id) {
    saveHistoryList(loadHistoryList().filter((x) => x.id !== id));
    renderHistoryList();
  }

  function renderHistoryList() {
    historyList.innerHTML = '';
    const list = loadHistoryList();
    if (!list.length) {
      const empty = document.createElement('div');
      empty.className = 'history-time';
      empty.textContent = '还没有历史对话';
      historyList.appendChild(empty);
      return;
    }
    list.forEach((item) => {
      const row = document.createElement('div');
      row.className = 'history-item';
      const box = document.createElement('div');
      const title = document.createElement('div');
      title.className = 'history-title';
      title.textContent = item.title;
      const time = document.createElement('div');
      time.className = 'history-time';
      time.textContent = new Date(item.updated || Date.now()).toLocaleString('zh-CN');
      box.append(title, time);
      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'history-del';
      del.textContent = '×';
      del.title = '从列表移除（不删除服务端会话）';
      del.addEventListener('click', (e) => {
        e.stopPropagation();
        removeHistoryItem(item.id);
      });
      row.append(box, del);
      row.addEventListener('click', () => openConversation(item.id));
      historyList.appendChild(row);
    });
  }

  function openHistory() {
    renderHistoryList();
    historyMask.hidden = false;
  }

  function closeHistory() {
    historyMask.hidden = true;
  }

  function openFeatures() {
    featureMask.hidden = false;
  }

  function closeFeatures() {
    featureMask.hidden = true;
  }

  async function openConversation(id) {
    try {
      const resp = await fetch(`/conversations/${id}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      const list = data.messages || [];
      if (!list.length) throw new Error('会话为空');
      [...chat.querySelectorAll('.msg')].forEach((n) => n.remove());
      followups.innerHTML = '';
      welcome.hidden = true;
      conversationId = id;
      localStorage.setItem('conv_id', id);
      list.forEach((m) => addMessage(
        m.role === 'assistant' ? 'assistant' : 'user', m.content));
      closeHistory();
      scrollToBottom();
    } catch (_) {
      removeHistoryItem(id);
    }
  }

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

      if (/^(&gt;|>)\s?/.test(t)) {
        closeList();
        out.push(`<blockquote>${inline(t.replace(/^(&gt;|>)\s?/, ''))}</blockquote>`);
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

  // 明文 HTTP 下 navigator.clipboard 不可用，降级到 execCommand
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise((resolve, reject) => {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      ta.setSelectionRange(0, text.length);
      try {
        const ok = document.execCommand('copy');
        ok ? resolve() : reject(new Error('copy failed'));
      } catch (err) {
        reject(err);
      } finally {
        ta.remove();
      }
    });
  }

  function scrollToBottom(force = true) {
    // 用户往上翻看历史时不要强行拉回；流式增量只在接近底部时跟随
    if (!force) {
      const near = chat.scrollHeight - chat.scrollTop - chat.clientHeight < 140;
      if (!near) return;
    }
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

  // 浏览器不给剪贴板权限时，退一步把 ID 选中，用户自己复制
  function selectTraceId(box) {
    const target = box.querySelector('.trace-id span');
    if (!target || !window.getSelection) return;
    const range = document.createRange();
    range.selectNodeContents(target);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
  }

  function showTraceModal(traceId) {
    const mask = document.createElement('div');
    mask.className = 'trace-mask';
    const box = document.createElement('div');
    box.className = 'trace-box';
    box.innerHTML = `<div class="trace-head">
        <span class="trace-title">trace ${String(traceId).slice(0, 8)}…</span>
        <span class="trace-actions">
          <button type="button" class="ghost" data-act="copy">复制 ID</button>
          <button type="button" class="ghost" data-act="close">关闭</button>
        </span>
      </div>
      <div class="trace-id">完整 ID：<span data-id>${escapeHtml(traceId)}</span></div>
      <div class="trace-body">加载中…</div>`;
    mask.appendChild(box);
    document.body.appendChild(mask);
    const body = box.querySelector('.trace-body');
    box.addEventListener('click', (e) => {
      const act = e.target && e.target.dataset ? e.target.dataset.act : '';
      if (act === 'close') mask.remove();
      if (act === 'copy') {
        copyText(traceId).then(() => {
          e.target.textContent = '已复制';
        }).catch(() => {
          selectTraceId(box);
          e.target.textContent = '已选中，按 ⌘C';
        });
      }
    });
    mask.addEventListener('click', (e) => {
      if (e.target === mask) mask.remove();
    });
    const idNode = box.querySelector('.trace-id span');
    if (idNode) idNode.addEventListener('click', () => selectTraceId(box));

    fetch(`/trace/${traceId}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((data) => {
        const spans = data.spans || [];
        const byId = new Map(spans.map((s) => [s.span_id, s]));
        const depthOf = (s) => {
          let depth = 0;
          let parent = s.parent_span_id;
          while (parent && byId.has(parent) && depth < 8) {
            depth += 1;
            parent = byId.get(parent).parent_span_id;
          }
          return depth;
        };
        body.innerHTML = '';
        spans.forEach((s) => {
          const row = document.createElement('div');
          row.className = `trace-row status-${String(s.status || 'unset').toLowerCase()}`;
          row.style.paddingLeft = `${10 + depthOf(s) * 16}px`;
          const ms = Number(s.duration_ms || 0);
          row.innerHTML = `<span class="tr-name">${escapeHtml(s.name)}</span>
            <span class="tr-ms">${ms.toFixed(1)}ms</span>
            <span class="tr-status">${s.status && s.status !== 'UNSET' ? escapeHtml(s.status) : '—'}</span>`;
          const err = s.attributes && (s.attributes['tool.error'] || s.attributes['error']);
          if (err) {
            const d = document.createElement('div');
            d.className = 'tr-err';
            d.textContent = err;
            row.appendChild(d);
          }
          body.appendChild(row);
        });
        if (!spans.length) body.textContent = '这条 trace 没有 span';
      })
      .catch((err) => {
        body.textContent = `加载失败：${err.message}`;
      });
  }

  function addMeta(bubble, steps, extra) {
    const meta = document.createElement('div');
    meta.className = 'meta';
    // 同一工具失败后重试成功时，不把中间那次失败显示成红叉
    const okTools = new Set((steps || []).filter((s) => s.ok).map((s) => s.tool));
    let retries = 0;
    (steps || []).forEach((s) => {
      if (!s.ok && okTools.has(s.tool)) {
        retries += 1;
        return;
      }
      const t = document.createElement('span');
      t.className = `tool ${s.ok ? 'ok' : 'bad'}`;
      const ms = Number(s.latency_ms || 0);
      t.textContent = `${s.tool} ${s.ok ? '✓' : '✗'} ${ms.toFixed(0)}ms`;
      if (s.error) t.title = s.error;
      meta.appendChild(t);
    });
    if (retries) {
      const r = document.createElement('span');
      r.className = 'tool retry';
      r.textContent = `重试 ${retries} 次`;
      r.title = '有一次参数错误，模型已自行修正';
      meta.appendChild(r);
    }
    if (extra && extra.trace_id) {
      const tr = document.createElement('span');
      tr.className = 'trace';
      tr.textContent = `trace ${String(extra.trace_id).slice(0, 8)}…`;
      tr.title = '点击查看这次请求的 span';
      tr.addEventListener('click', () => showTraceModal(extra.trace_id));
      meta.appendChild(tr);
    }
    if (extra && extra.usage) {
      const usage = extra.usage;
      const total = Number(usage.total_tokens || 0);
      const input = Number(usage.prompt_tokens || 0);
      const output = Number(usage.completion_tokens || 0);
      const fmt = (n) => n.toLocaleString('zh-CN');
      const tk = document.createElement('span');
      if (extra.cached) {
        tk.textContent = total
          ? `缓存命中 · 本次 0 tokens（原始 ${fmt(total)}）`
          : '缓存命中 · 本次 0 tokens';
        tk.title = '这次没有调用模型；数字是首次生成这条回答时的消耗';
      } else {
        tk.textContent = total
          ? `${fmt(total)} tokens（输入 ${fmt(input)} / 输出 ${fmt(output)}）`
          : '0 tokens';
        tk.title = `输入 ${input}，输出 ${output}，合计 ${total}`;
      }
      meta.appendChild(tk);
    }
    if (meta.childElementCount) bubble.appendChild(meta);
  }

  async function requestOnce(question) {
    const resp = await fetch('/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: question, conversation_id: conversationId }),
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
      body: JSON.stringify({ message: question, conversation_id: conversationId }),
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

  function addFeedback(bubble, data, question) {
    const meta = bubble.querySelector('.meta');
    if (!meta) return;
    const wrap = document.createElement('span');
    wrap.className = 'feedback';
    const label = document.createElement('span');
    label.className = 'feedback-label';
    label.textContent = '这条回答：';
    const note = document.createElement('span');
    note.className = 'feedback-note';
    note.hidden = true;
    const submit = async (rating) => {
      up.disabled = true;
      down.disabled = true;
      try {
        const r = await fetch('/feedback', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            rating,
            question,
            answer: data.answer || '',
            trace_id: data.trace_id || '',
            source: 'web',
          }),
        });
        if (!r.ok) throw new Error('反馈提交失败');
        note.textContent = '已记录，谢谢';
      } catch (err) {
        note.textContent = '提交失败，稍后再试';
        up.disabled = false;
        down.disabled = false;
      }
      note.hidden = false;
    };
    const up = document.createElement('button');
    up.type = 'button';
    up.className = 'ghost feedback-btn';
    up.textContent = '有帮助';
    up.addEventListener('click', () => submit(1));
    const down = document.createElement('button');
    down.type = 'button';
    down.className = 'ghost feedback-btn';
    down.textContent = '没帮助';
    down.addEventListener('click', () => submit(-1));
    wrap.append(label, up, down, note);
    meta.appendChild(wrap);
  }

  function finish(bubble, data, question) {
    const md = bubble.querySelector('.md');
    md.innerHTML = renderMarkdown(data.answer || '（空回答）');
    [...bubble.querySelectorAll('.meta')].forEach((n) => n.remove());
    addMeta(bubble, data.steps,
            { trace_id: data.trace_id, usage: data.usage, cached: data.cached });
    addFeedback(bubble, data, question);
    const chartNode = renderChart(data.chart);
    const meta = bubble.querySelector('.meta');
    if (chartNode && meta) bubble.insertBefore(chartNode, meta);
    else if (chartNode) bubble.appendChild(chartNode);
    if (data.conversation_id) {
      conversationId = data.conversation_id;
      localStorage.setItem('conv_id', conversationId);
      rememberConversation(conversationId, question);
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
    let pending = false;
    const paint = () => {
      pending = false;
      md.innerHTML = answer ? renderMarkdown(answer) : '';
      scrollToBottom(false);
    };
    try {
      const result = await streamChat(
        question,
        (piece) => {
          answer += piece;
          if (!pending) {
            pending = true;
            requestAnimationFrame(paint);
          }
        },
        (step) => {
          if (!step.ok) return;  // 失败的那次等最终 meta 统一处理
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

  function setExampleDay(day) {
    let mmdd = '';
    if (day && day.length >= 8) {
      mmdd = `${day.slice(4, 6)}-${day.slice(6, 8)}`;
    } else {
      const d = new Date();
      mmdd = `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    }
    input.placeholder = `例如：${mmdd} 的情绪怎么样？`;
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
      setExampleDay(day);
      renderChips(suggestChips, suggestions, 6);
    } catch (_) {
      latestDay.textContent = '数据未就绪';
      setExampleDay('');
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

  historyBtn.addEventListener('click', openHistory);
  historyClose.addEventListener('click', closeHistory);
  historyMask.addEventListener('click', (e) => {
    if (e.target === historyMask) closeHistory();
  });

  featuresBtn.addEventListener('click', openFeatures);
  featureClose.addEventListener('click', closeFeatures);
  featureMask.addEventListener('click', (e) => {
    if (e.target === featureMask) closeFeatures();
  });
  document.querySelectorAll('[data-feature-q]').forEach((btn) => {
    btn.addEventListener('click', () => {
      closeFeatures();
      send(btn.dataset.featureQ || '');
    });
  });

  clearBtn.addEventListener('click', () => {
    [...chat.querySelectorAll('.msg')].forEach((n) => n.remove());
    followups.innerHTML = '';
    welcome.hidden = false;
    history = [];
    if (conversationId) {
      fetch(`/conversations/${conversationId}`, { method: 'DELETE' }).catch(() => {});
      removeHistoryItem(conversationId);
      conversationId = '';
      localStorage.removeItem('conv_id');
    }
    renderChips(suggestChips, suggestions, 6);
    input.focus();
  });

  async function restoreConversation() {
    if (!conversationId) return;
    try {
      const resp = await fetch(`/conversations/${conversationId}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      const list = data.messages || [];
      if (!list.length) return;
      welcome.hidden = true;
      list.forEach((m) => addMessage(
        m.role === 'assistant' ? 'assistant' : 'user', m.content));
      const firstUser = list.find((m) => m.role === 'user');
      rememberConversation(conversationId,
        (firstUser && firstUser.content) || '当前对话');
    } catch (_) {
      conversationId = '';
      localStorage.removeItem('conv_id');
    }
  }

  function showReport(data) {
    if (!data || !data.answer) return;
    reportBody.innerHTML = renderMarkdown(data.answer);
    reportCard.hidden = false;
    reportDownload.href = `/report/${data.day}.md`;
    reportDownload.setAttribute('download', `review-${data.day}.md`);
    if (reportDay.value !== data.day) reportDay.value = data.day;
  }

  async function showReportModal(day) {
    const mask = document.createElement('div');
    mask.className = 'trace-mask';
    const box = document.createElement('div');
    box.className = 'trace-box';
    box.innerHTML = `<div class="trace-head">
        <span class="trace-title">今日复盘</span>
        <span class="trace-actions">
          <select class="report-day" data-role="day" hidden></select>
          <a class="ghost" data-role="download" href="#" download>下载</a>
          <button type="button" class="ghost" data-act="close">关闭</button>
        </span>
      </div>
      <div class="report-modal-body">加载中…</div>`;
    mask.appendChild(box);
    document.body.appendChild(mask);
    const body = box.querySelector('.report-modal-body');
    const select = box.querySelector('[data-role="day"]');
    const download = box.querySelector('[data-role="download"]');

    const load = async (target) => {
      try {
        const listResp = await fetch('/reports?limit=3');
        if (listResp.ok) {
          const list = (await listResp.json()).reports || [];
          if (list.length) {
            select.innerHTML = list
              .map((r) => `<option value="${r.day}">${r.day.slice(4, 6)}-${r.day.slice(6, 8)}</option>`)
              .join('');
            select.hidden = list.length < 2;
            if (!target) target = list[0].day;
          }
        }
        const url = target ? `/report?date=${target}` : '/report';
        const resp = await fetch(url);
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const data = await resp.json();
        body.innerHTML = renderMarkdown(data.answer || '（空报告）');
        download.href = `/report/${data.day}.md`;
        select.value = data.day;
      } catch (err) {
        body.textContent = `加载失败：${err.message}`;
      }
    };

    box.addEventListener('click', (e) => {
      if (e.target && e.target.dataset && e.target.dataset.act === 'close') mask.remove();
    });
    mask.addEventListener('click', (e) => {
      if (e.target === mask) mask.remove();
    });
    select.addEventListener('change', () => load(select.value));
    await load(day);
  }

  reportBtn.addEventListener('click', () => showReportModal());

  async function loadReport(day) {
    try {
      const listResp = await fetch('/reports?limit=3');
      if (listResp.ok) {
        const list = (await listResp.json()).reports || [];
        if (list.length) {
          reportDay.innerHTML = list
            .map((r) => `<option value="${r.day}">${r.day.slice(4, 6)}-${r.day.slice(6, 8)}</option>`)
            .join('');
          reportDay.hidden = list.length < 2;
          if (!day) day = list[0].day;
        }
      }
      const url = day ? `/report?date=${day}` : '/report';
      const resp = await fetch(url);
      if (!resp.ok) return;
      showReport(await resp.json());
    } catch (_) { /* 没有报告就不显示 */ }
  }

  reportDay.addEventListener('change', () => loadReport(reportDay.value));

  reportToggle.addEventListener('click', () => {
    const collapsed = reportCard.classList.toggle('collapsed');
    reportToggle.textContent = collapsed ? '展开' : '收起';
  });

  loadSuggestions();
  loadReport();
  restoreConversation();
  input.focus();
})();
