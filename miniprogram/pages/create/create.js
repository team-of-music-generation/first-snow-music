/**
 * 开发要求：管理录音、提交与状态轮询。按任务 ID 恢复查询，下载成功后才替换上次成品。
 * submit()、poll(id) 返回 Promise<void>，其余页面回调返回 void。
 * 页面结果通过 setData 写入 source/result（临时路径）、pending（UUID）和 error（错误文本）。
 */
const api = require('../../services/api')
const createPlayer = require('../../utils/player')
const TASK_KEY = 'firstSnowPendingTask'

Page({
  data: {
    source: '', result: '', playing: '', status: '', error: '',
    recording: false, busy: false, pending: '', baseline: false, resultStyle: ''
  },

  onLoad() {
    this.player = createPlayer(this)
    this.recorder = wx.getRecorderManager()
    this.recorder.onStop(({ tempFilePath, duration }) => {
      this.setData({ recording: false })
      if (duration < 5000) {
        this.setData({ error: '录音太短，请至少哼唱 5 秒' })
        return
      }
      this.setSource(tempFilePath)
    })
    this.recorder.onError(() => {
      this.setData({ recording: false, error: '无法录音，请检查麦克风权限或选择文件' })
    })
  },

  onShow() {
    this.visible = true
    this.resume()
  },

  onHide() {
    this.visible = false
    this.player.stop()
    if (this.data.recording) this.recorder.stop()
    clearTimeout(this.timer)
  },

  onUnload() {
    this.visible = false
    clearTimeout(this.timer)
    this.player.destroy()
  },

  record() {
    if (this.data.recording) {
      this.recorder.stop()
      return
    }
    this.player.stop()
    this.setData({ error: '', recording: true })
    this.recorder.start({
      duration: 15000, format: 'mp3', sampleRate: 16000,
      numberOfChannels: 1, encodeBitRate: 48000
    })
  },

  choose() {
    wx.chooseMessageFile({
      count: 1, type: 'file', extension: ['wav', 'mp3'],
      success: ({ tempFiles }) => {
        const file = tempFiles[0]
        if (file.size > 10 * 1024 * 1024) {
          this.setData({ error: '文件超过 10 MB' })
          return
        }
        this.setSource(file.path)
      }
    })
  },

  setSource(path) {
    this.player.stop()
    this.audioId = ''
    wx.removeStorageSync(TASK_KEY)
    this.setData({ source: path, result: '', error: '', pending: '' })
  },

  play(event) {
    this.player.toggle(event.currentTarget.dataset.path)
  },

  selectMode(event) {
    this.setData({ baseline: event.detail.value })
  },

  async submit() {
    if (this.data.busy || !this.data.source) return
    this.player.stop()
    this.setData({ busy: true, status: '上传中', error: '' })
    try {
      if (!this.audioId) {
        const upload = await api.upload(this.data.source)
        this.audioId = upload.audio_id
      }
      this.setData({ status: '提交中' })
      const task = await api.generate(this.audioId, this.data.baseline ? 'baseline' : 'demo')
      wx.setStorageSync(TASK_KEY, task.id)
      this.setData({ pending: task.id })
      this.resume()
    } catch (err) {
      this.audioId = ''
      this.setData({ busy: false, error: err.message })
    }
  },

  resume() {
    const id = wx.getStorageSync(TASK_KEY)
    if (!id || !this.visible || this.polling) return
    clearTimeout(this.timer)
    this.setData({ busy: true, status: '正在查询', pending: id, error: '' })
    this.deadline = Date.now() + 120000
    this.poll(id)
  },

  async poll(id) {
    this.polling = true
    try {
      const task = await api.task(id)
      if (task.status === 'failed') {
        wx.removeStorageSync(TASK_KEY)
        this.setData({ busy: false, pending: '', error: task.error })
      } else if (task.status === 'succeeded') {
        this.setData({ status: '下载中' })
        const result = await api.download(id)
        this.player.stop()
        wx.removeStorageSync(TASK_KEY)
        this.setData({ busy: false, result, resultStyle: task.style, pending: '' })
      } else if (Date.now() >= this.deadline) {
        this.setData({ busy: false, error: '等待超时，请稍后查询' })
      } else if (this.visible) {
        this.setData({ status: task.status === 'queued' ? '排队中' : '生成中' })
        this.timer = setTimeout(() => this.poll(id), 1200)
      }
    } catch (err) {
      this.setData({ busy: false, error: err.message })
    } finally {
      this.polling = false
    }
  },

  exportFile() {
    if (!wx.shareFileMessage) {
      wx.showToast({ title: '请使用支持文件分享的微信版本', icon: 'none' })
      return
    }
    wx.shareFileMessage({
      filePath: this.data.result, fileName: 'first-snow.wav',
      fail: () => wx.showToast({ title: '文件未发送', icon: 'none' })
    })
  }
})
