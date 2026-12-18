// profile.js —— 登录状态、数据保留说明与录音权限入口
const api = require('../../services/api.js')

Page({
  data: {
    loginText: '正在登录…',
    loginError: '',
    shortId: '—'
  },

  onShow() {
    this.refreshLogin()
  },

  refreshLogin() {
    api.ensureLogin()
      .then((session) => {
        const id = (session && session.userId) || ''
        this.setData({
          loginText: '已登录',
          loginError: '',
          shortId: id ? id.slice(0, 8) : '—'
        })
      })
      .catch((err) => {
        this.setData({ loginText: '未登录', loginError: err.message })
      })
  },

  onOpenSetting() {
    wx.openSetting({
      success: (res) => {
        const granted = res.authSetting && res.authSetting['scope.record']
        wx.showToast({
          title: granted ? '录音权限已开启' : '未开启录音权限',
          icon: granted ? 'success' : 'none'
        })
      }
    })
  }
})