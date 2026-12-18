// app.js —— 小程序入口与 API 基础地址
// 联调阶段：开发者工具通过 SSH 隧道访问后台，apiBase 保持本地回环地址。
// 真机 / 上线阶段：改为受控的 HTTPS 地址，例如 https://music.example.com/api。
App({
  globalData: {
    // 后端接口基础前缀。所有接口路径在 services/api.js 中相对此地址拼接。
    // 登录由 services/api.js 在首次需要时调用 wx.login -> POST /login 完成。
    apiBase: 'http://127.0.0.1:8000/api'
  }
})