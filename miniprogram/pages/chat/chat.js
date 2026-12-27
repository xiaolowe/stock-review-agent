const api = require('../../utils/api');
const fmt = require('../../utils/format');
const md = require('../../utils/markdown');

Page({
  data: {
    messages: [],
    input: '',
    sending: false,
    scrollTo: ''
  },

  onLoad(options) {
    if (options && options.q) {
      const q = decodeURIComponent(options.q);
      this.setData({ input: q });
      this.send();
    }
  },

  onInput(e) {
    this.setData({ input: e.detail.value });
  },

  scroll() {
    this.setData({ scrollTo: 'bottom' });
  },

  send() {
    const text = (this.data.input || '').trim();
    if (!text || this.data.sending) return;
    this.conversationId = this.conversationId || tt.getStorageSync('conv_id') || '';
    const messages = this.data.messages.concat([{ role: 'user', text, steps: [] }]);
    this.setData({ messages, input: '', sending: true }, () => this.scroll());

    api.chat(text, this.conversationId).then((r) => {
      const steps = (r.steps || []).map((s) => ({
        tool: s.tool,
        ok: s.ok,
        latency_ms: Math.round(s.latency_ms || 0)
      }));
      const trace = r.trace_id ? 'trace ' + String(r.trace_id).slice(0, 8) + '…' : '';
      const quota = r.quota ? '今日剩余 ' + r.quota.remaining + ' 次' : '';
      const answer = r.answer || '（空回答）';
      messages.push({
        role: 'assistant', text: fmt.clean(answer), blocks: md.parse(answer),
        steps, trace, quota
      });
      if (r.conversation_id) {
        this.conversationId = r.conversation_id;
        tt.setStorageSync('conv_id', this.conversationId);
      }
      this.setData({ messages, sending: false }, () => this.scroll());
    }).catch((e) => {
      const detail = (e && e.detail) || '请求失败';
      const hint = e && e.status === 503 ? '\n\n（服务端未配置模型 key）' : '';
      messages.push({ role: 'assistant', text: detail + hint, steps: [] });
      this.setData({ messages, sending: false }, () => this.scroll());
    });
  }
});
