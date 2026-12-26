const api = require('../../utils/api');

Page({
  data: {
    code: '',
    member: false,
    membershipUntil: '',
    quota: { used: 0, limit: 10, remaining: 10 },
    redeeming: false
  },

  onShow() {
    this.load();
  },

  load() {
    api.me().then((r) => {
      this.apply(r);
    }).catch(() => {
      const app = getApp();
      app.login().then(() => {
        api.me().then((r) => this.apply(r)).catch(() => {});
      });
    });
  },

  apply(r) {
    const user = r.user || {};
    const quota = r.quota || { used: 0, limit: 10, remaining: 10 };
    this.setData({
      member: !!user.member,
      membershipUntil: user.membership_until || '',
      quota
    });
  },

  onInput(e) {
    this.setData({ code: e.detail.value });
  },

  redeem() {
    const code = (this.data.code || '').trim();
    if (!code || this.data.redeeming) return;
    this.setData({ redeeming: true });
    api.redeem(code).then((r) => {
      this.setData({ code: '', redeeming: false });
      this.apply({ user: { member: r.member, membership_until: r.membership_until }, quota: r.quota });
      tt.showToast({ title: '兑换成功', icon: 'success' });
    }).catch((e) => {
      this.setData({ redeeming: false });
      tt.showToast({ title: (e && e.detail) || '兑换失败', icon: 'none' });
    });
  }
});
