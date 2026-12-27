const api = require('../../utils/api');

Page({
  data: {
    loggedIn: false,
    quota: { used: 0, limit: 10, remaining: 10 }
  },

  onShow() {
    this.load();
  },

  load() {
    api.me().then((r) => {
      this.apply(r);
    }).catch(() => {
      getApp().login().then(() => {
        api.me().then((r) => this.apply(r)).catch(() => {});
      });
    });
  },

  apply(r) {
    this.setData({
      loggedIn: true,
      quota: r.quota || { used: 0, limit: 10, remaining: 10 }
    });
  },

  openLegal(e) {
    const type = e.currentTarget.dataset.type || 'privacy';
    tt.navigateTo({ url: '/pages/legal/legal?type=' + type });
  }
});
