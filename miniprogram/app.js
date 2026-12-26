const api = require('./utils/api');

App({
  globalData: {
    apiBase: 'http://127.0.0.1:8012',
    latestDay: '',
    token: ''
  },

  onLaunch() {
    this.login();
  },

  login() {
    return new Promise((resolve) => {
      tt.login({
        success: (res) => {
          api.login(res.code).then((r) => {
            this.globalData.token = r.token;
            tt.setStorageSync('token', r.token);
            resolve(r);
          }).catch(() => resolve(null));
        },
        fail: () => resolve(null)
      });
    });
  }
});
