/**
 * 开发要求：和 backend/models.py 对齐。只在此处拼接 API 地址及解析 HTTP 响应。
 * 网络错误和非成功响应以 Error 拒绝 Promise，任务失败仍返回 status=failed 的 Task。
 * @typedef {Object} Task
 * @property {string} id UUID
 * @property {'queued'|'running'|'succeeded'|'failed'} status
 * @property {'demo'|'baseline'} style
 * @property {number} created_at Unix 秒
 * @property {number} expires_at Unix 秒
 * @property {string|null} result_url 成功时的相对地址
 * @property {string|null} error 失败时可展示的提示
 */

/** 返回解析后的 JSON，204 返回 null。 */
function unpack(response) {
  if (response.statusCode === 204) return null
  const data = typeof response.data === 'string' ? JSON.parse(response.data) : response.data
  if (response.statusCode >= 400) {
    throw new Error(typeof data.detail === 'string' ? data.detail : '请求参数有误')
  }
  return data
}

/** @returns {Promise<Object|Array|null>} 解析后的 HTTP 响应体。 */
function request(path, method = 'GET', data) {
  return new Promise((resolve, reject) => {
    wx.request({
      url: getApp().globalData.apiBase + path, method, data, timeout: 10000,
      success: resolve,
      fail: () => reject(new Error('连接失败，请检查后台地址和服务'))
    })
  }).then(unpack)
}

/** @param {string} filePath 微信临时文件路径
 * @returns {Promise<{audio_id:string}>} 上传凭据，可用于再次生成。
 */
function upload(filePath) {
  return new Promise((resolve, reject) => {
    wx.uploadFile({
      url: getApp().globalData.apiBase + '/audio/upload',
      name: 'file', filePath, timeout: 30000,
      success: resolve,
      fail: () => reject(new Error('上传失败，请检查文件和网络'))
    })
  }).then(unpack)
}

/** @param {string} id 成功任务 UUID
 * @returns {Promise<string>} 可直接播放的临时 WAV 文件路径。
 */
function download(id) {
  return new Promise((resolve, reject) => {
    wx.downloadFile({
      url: getApp().globalData.apiBase + '/music/' + id + '/download',
      success(res) {
        if (res.statusCode === 200) resolve(res.tempFilePath)
        else reject(new Error('无法下载，作品可能已经过期'))
      },
      fail: () => reject(new Error('下载失败，请检查网络'))
    })
  })
}

module.exports = {
  upload, download,
  /** @returns {Promise<{mode:'demo'}>} 默认生成模式。 */
  health: () => request('/health'),
  /** @returns {Promise<Task>} 排队中的新任务。 */
  generate: (audioId, style = 'demo') =>
    request('/music/generate', 'POST', { audio_id: audioId, style }),
  /** @returns {Promise<Task>} 当前状态，成功后再下载。 */
  task: id => request('/tasks/' + id),
  /** @returns {Promise<Task>} 作品详情与任务状态使用同一结构。 */
  detail: id => request('/music/' + id),
  /** @returns {Promise<Task[]>} 新任务在前，无记录时为空数组。 */
  works: () => request('/music/list'),
  /** @returns {Promise<null>} 删除成功或记录本来就不存在。 */
  remove: id => request('/music/' + id, 'DELETE')
}
