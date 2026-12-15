// 开发要求：统一配置服务地址。App 注册返回 void，globalData.apiBase 为带 /api 后缀的字符串。
App({
  globalData: {
    apiBase: 'http://127.0.0.1:8000/api'
  }
})
