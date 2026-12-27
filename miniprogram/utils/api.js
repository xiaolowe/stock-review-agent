function base() {
  return getApp().globalData.apiBase;
}

function token() {
  try {
    return tt.getStorageSync('token') || '';
  } catch (e) {
    return '';
  }
}

function request(path, options) {
  const opts = options || {};
  const header = { 'content-type': 'application/json' };
  const t = token();
  if (t) header.Authorization = 'Bearer ' + t;
  return new Promise((resolve, reject) => {
    tt.request({
      url: base() + path,
      method: opts.method || 'GET',
      data: opts.data,
      header,
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data);
          return;
        }
        const detail = (res.data && res.data.detail) || '请求失败';
        reject({ status: res.statusCode, detail });
      },
      fail(err) {
        reject({ status: 0, detail: (err && err.errMsg) || '网络错误' });
      }
    });
  });
}

module.exports = {
  getSuggestions() {
    return request('/chat/suggestions');
  },
  summary(date) {
    return request('/tools/summary' + (date ? '?date=' + date : ''));
  },
  report() {
    return request('/report');
  },
  chat(message, conversationId) {
    const data = { message };
    if (conversationId) data.conversation_id = conversationId;
    return request('/chat', { method: 'POST', data });
  },
  login(code) {
    return request('/auth/douyin', { method: 'POST', data: { code } });
  },
  me() {
    return request('/auth/me');
  }
};
