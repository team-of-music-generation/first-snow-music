// services/api.js —— 统一封装 wx.request / wx.uploadFile / wx.downloadFile
//
// 后端接口（9 个）：
//   GET  /health                       不需要登录
//   POST /login                        {code} -> {token,user_id,expires_at}
//   GET  /audio/upload                 multipart file -> {audio_id}
//   POST /music/generate               {audio_id?,style} -> Task
//   GET  /tasks/:id                    -> Task
//   GET  /music/list                   -> Task[]
//   GET  /music/:id                    -> Task
//   GET  /music/:id/download           -> WAV 临时文件
//   DELETE /music/:id                  -> 204
//
// 除 /health、/login 外都会自动带 Authorization: Bearer <token>；
// token 失效时自动 wx.login 重登并重试一次。

const SESSION_KEY = 'snowAuthSession'

let session = null
let loginPromise = null

function appInstance() {
  return typeof getApp === 'function' ? getApp() : null
}

function baseUrl() {
  const app = appInstance()
  return (app && app.globalData && app.globalData.apiBase) || 'http://127.0.0.1:8000/api'
}

function loadSession() {
  if (session) return session
  const saved = wx.getStorageSync(SESSION_KEY)
  if (saved && saved.token) {
    session = {
      token: saved.token,
      userId: saved.userId || '',
      expiresAt: Number(saved.expiresAt) || 0
    }
  }
  return session
}

function saveSession(data) {
  session = {
    token: data.token,
    userId: data.user_id || '',
    expiresAt: Number(data.expires_at) || 0
  }
  wx.setStorageSync(SESSION_KEY, session)
  return session
}

function sessionValid(s) {
  return !!(s && s.token && s.expiresAt * 1000 > Date.now() + 60000)
}

function parseBody(data) {
  if (typeof data !== 'string') return data
  try { return JSON.parse(data) } catch (e) { return data }
}

function errorFrom(status, data, fallback) {
  let detail = data
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) detail = detail.detail
  if (Array.isArray(detail)) {
    detail = detail.map((item) => item && (item.msg || item)).filter(Boolean).join('；')
  }
  if (typeof detail !== 'string' || !detail) detail = fallback || ('请求失败（' + status + '）')
  const err = new Error(detail)
  err.statusCode = status
  return err
}

function rawRequest(method, path, data, token) {
  return new Promise((resolve, reject) => {
    const header = { 'content-type': 'application/json' }
    if (token) header.Authorization = 'Bearer ' + token
    wx.request({
      url: baseUrl() + path,
      method: method,
      data: data,
      header: header,
      timeout: 10000,
      success(res) {
        if (res.statusCode === 204) { resolve(null); return }
        if (res.statusCode >= 200 && res.statusCode < 300) { resolve(res.data); return }
        reject(errorFrom(res.statusCode, res.data))
      },
      fail(err) {
        reject(new Error('连接失败，请检查后台地址和服务' + (err && err.errMsg ? '：' + err.errMsg : '')))
      }
    })
  })
}

function requestLogin() {
  if (loginPromise) return loginPromise
  loginPromise = new Promise((resolve, reject) => {
    wx.login({
      success(res) {
        if (res && res.code) resolve(res.code)
        else reject(new Error('微信登录失败，请重试'))
      },
      fail() { reject(new Error('微信登录失败，请重试')) }
    })
  })
    .catch((err) => {
      // 仅本地模拟器兜底：后端 local 模式接受任意非空 code；生产域名不会走这里。
      const base = baseUrl()
      if (base.indexOf('http://127.0.0.1') === 0 || base.indexOf('http://localhost') === 0) {
        return 'local-debug'
      }
      throw err
    })
    .then((code) => {
      if (!code) throw new Error('微信登录失败，请重试')
      return rawRequest('POST', '/login', { code: code })
    })
    .then((data) => {
      if (!data || !data.token) throw new Error('登录失败：后台未返回 token')
      return saveSession(data)
    })
  loginPromise = loginPromise.then(
    (value) => { loginPromise = null; return value },
    (err) => { loginPromise = null; throw err }
  )
  return loginPromise
}

function ensureLogin(force) {
  if (!force) {
    const current = loadSession()
    if (sessionValid(current)) return Promise.resolve(current)
  }
  return requestLogin()
}

function authorized(call) {
  return ensureLogin(false).then((current) =>
    call(current.token).catch((err) => {
      if (err && err.statusCode === 401) {
        return ensureLogin(true).then((fresh) => call(fresh.token))
      }
      throw err
    })
  )
}

function uploadOnce(filePath, token) {
  return new Promise((resolve, reject) => {
    wx.uploadFile({
      url: baseUrl() + '/audio/upload',
      filePath: filePath,
      name: 'file',
      header: { Authorization: 'Bearer ' + token },
      timeout: 30000,
      success(res) {
        const data = parseBody(res.data)
        if (res.statusCode >= 200 && res.statusCode < 300) { resolve(data); return }
        reject(errorFrom(res.statusCode, data, '上传失败（' + res.statusCode + '）'))
      },
      fail() { reject(new Error('上传失败，请检查音频文件和网络')) }
    })
  })
}

function downloadOnce(id, token) {
  return new Promise((resolve, reject) => {
    wx.downloadFile({
      url: baseUrl() + '/music/' + id + '/download',
      header: { Authorization: 'Bearer ' + token },
      success(res) {
        if (res.statusCode === 200 && res.tempFilePath) { resolve(res.tempFilePath); return }
        const err = new Error(res.statusCode === 401 ? '登录已过期，请重新登录' : '无法下载，作品可能尚未完成或已过期')
        err.statusCode = res.statusCode
        reject(err)
      },
      fail() { reject(new Error('下载失败，请检查网络')) }
    })
  })
}

function upload(filePath) {
  return authorized((token) => uploadOnce(filePath, token))
}

function generate(audioId, style) {
  const payload = { style: style || 'demo' }
  if (audioId) payload.audio_id = audioId
  return authorized((token) => rawRequest('POST', '/music/generate', payload, token))
}

function task(id) {
  return authorized((token) => rawRequest('GET', '/tasks/' + id, undefined, token))
}

function detail(id) {
  return authorized((token) => rawRequest('GET', '/music/' + id, undefined, token))
}

function works() {
  return authorized((token) => rawRequest('GET', '/music/list', undefined, token))
}

function download(id) {
  return authorized((token) => downloadOnce(id, token))
}

function remove(id) {
  return authorized((token) => rawRequest('DELETE', '/music/' + id, undefined, token))
}

module.exports = {
  ensureLogin,
  getSession: () => loadSession(),
  health: () => rawRequest('GET', '/health'),
  upload,
  generate,
  task,
  detail,
  works,
  download,
  remove
}
