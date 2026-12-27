const api = require('../../utils/api');
const md = require('../../utils/markdown');

Page({
  data: {
    latestDay: '',
    questions: [],
    summary: null,
    highest: 0,
    reportBlocks: [],
    reportPreview: '',
    reportOpen: false,
    reportDay: ''
  },

  onLoad() {
    this.load();
  },

  onShow() {
    if (!this.data.latestDay) {
      this.load();
    }
  },

  load() {
    api.getSuggestions().then((s) => {
      const day = s.latest_day || '';
      getApp().globalData.latestDay = day;
      this.setData({
        latestDay: this.formatDay(day),
        questions: s.questions || []
      });
      return api.summary(day);
    }).then((sum) => {
      const levels = (sum && sum.ladder && sum.ladder.levels) || [];
      let highest = 0;
      levels.forEach((lv) => {
        if (lv.boards > highest) highest = lv.boards;
      });
      this.setData({ summary: sum, highest });
      return api.report().catch(() => null);
    }).then((r) => {
      if (!r || !r.answer) return;
      const blocks = md.parse(r.answer);
      this.setData({
        reportBlocks: blocks,
        reportPreview: md.preview(blocks, 120) || '点击展开查看今日复盘',
        reportDay: r.day || ''
      });
    }).catch(() => {
      tt.showToast({ title: '数据加载失败，请检查服务', icon: 'none' });
    });
  },

  formatDay(day) {
    if (!day || day.length !== 8) return day || '加载中';
    return day.slice(0, 4) + '-' + day.slice(4, 6) + '-' + day.slice(6, 8);
  },

  ask(e) {
    const q = e.currentTarget.dataset.q;
    tt.navigateTo({ url: '/pages/chat/chat?q=' + encodeURIComponent(q) });
  },

  openChat() {
    tt.navigateTo({ url: '/pages/chat/chat' });
  },

  openMe() {
    tt.navigateTo({ url: '/pages/me/me' });
  },

  toggleReport() {
    this.setData({ reportOpen: !this.data.reportOpen });
  }
});
