// create.js —— 创作页：录音/选文件、登录、提交、任务恢复、轮询、对比播放与导出
const api = require('../../services/api.js')
const player = require('../../utils/player.js')

const TASK_KEY = 'lastTaskId'
const STATUS_TEXT = {
  queued: '排队中',
  running: '生成中',
  succeeded: '已完成',
  failed: '失败'
}
const STYLE_TEXT = {
  demo: '示例旋律（固定示例）',
  baseline: '中性续写',
  calm: '舒缓',
  bright: '明亮'
}
const STYLE_OPTIONS = [
  { value: 'baseline', name: '中性续写', desc: '保留主题，平稳发展' },
  { value: 'calm', name: '舒缓', desc: '节奏更慢，更平稳' },
  { value: 'bright', name: '明亮', desc: '节奏更快，变化更大' }
]

Page({
  data: {
    serverOk: false,
    serverText: '正在检查后台…',
    recording: false,
    recordSeconds: 0,
    sourcePath: '',
    sourceName: '',
    mode: 'demo',
    styleOptions: STYLE_OPTIONS,
    styleIndex: 0,
    styleValue: 'baseline',
    selectedStyleName: STYLE_OPTIONS[0].name,
    selectedStyleDesc: STYLE_OPTIONS[0].desc,
    generating: false,
    task: null,
    statusText: '',
    styleLabel: '',
    playingSource: false,
    playingResult: false,
    comparing: false,
    resultPath: ''
  },

  recorder: null,
  pollTimer: null,
  recordTimer: null,
  pollDeadline: 0,
  audioId: '',

  onLoad() {
    this.recorder = wx.getRecorderManager()
    this.recorder.onStop((res) => this.onRecordStop(res))
    this.recorder.onError((err) => {
      this.stopRecordTimer()
      this.setData({ recording: false })
      wx.showToast({ title: '录音失败', icon: 'none' })
      console.error('recorder error', err)
    })
    this.checkServer()
    this.restoreTask()
  },

  onShow() {
    if (this.data.task && this.isPending(this.data.task.status)) this.startPolling()
  },

  onUnload() {
    this.stopPolling()
    this.stopRecordTimer()
    player.destroy()
  },

  onHide() {
    this.stopPolling()
    if (this.data.recording) this.recorder.stop()
  },

  // ---------- 后台健康检查与登录 ----------
  checkServer() {
    api.health()
      .then(() => {
        this.setData({ serverOk: true, serverText: '后台已连接 · 正在登录…' })
        return api.ensureLogin()
      })
      .then(() => this.setData({ serverOk: true, serverText: '后台已连接 · 已登录' }))
      .catch((err) => this.setData({ serverOk: false, serverText: err.message }))
  },

  // ---------- 任务恢复 ----------
  restoreTask() {
    const id = wx.getStorageSync(TASK_KEY)
    if (!id) return
    api.task(id)
      .then((task) => {
        if (task && this.isPending(task.status)) {
          this.applyTask(task)
          this.startPolling()
        }
      })
      .catch(() => wx.removeStorageSync(TASK_KEY))
  },

  // ---------- 音源 ----------
  setSource(path, name) {
    this.stopPolling()
    player.stop()
    this.audioId = ''
    wx.removeStorageSync(TASK_KEY)
    this.setData({
      sourcePath: path,
      sourceName: name || '已选择音频',
      playingSource: false,
      playingResult: false,
      comparing: false,
      task: null,
      statusText: '',
      styleLabel: '',
      resultPath: ''
    })
  },

  // ---------- 录音 ----------
  onToggleRecord() {
    if (this.data.generating) return
    if (this.data.recording) {
      this.recorder.stop()
    } else {
      wx.getSetting({
        success: (res) => {
          if (res.authSetting['scope.record'] === false) {
            wx.showModal({
              title: '需要录音权限',
              content: '请在设置中允许录音',
              success: (m) => { if (m.confirm) wx.openSetting() }
            })
            return
          }
          this.doStartRecord()
        },
        fail: () => this.doStartRecord()
      })
    }
  },

  doStartRecord() {
    this.setData({ recording: true, recordSeconds: 0 })
    this.recorder.start({
      duration: 15000,
      format: 'mp3',
      sampleRate: 16000,
      numberOfChannels: 1,
      encodeBitRate: 48000
    })
    this.recordTimer = setInterval(() => {
      this.setData({ recordSeconds: this.data.recordSeconds + 1 })
    }, 1000)
  },

  onRecordStop(res) {
    this.stopRecordTimer()
    this.setData({ recording: false })
    if (!res || !res.tempFilePath) return
    const duration = Number(res.duration) || this.data.recordSeconds * 1000
    if (duration < 5000) {
      wx.showToast({ title: '录音至少 5 秒', icon: 'none' })
      return
    }
    this.setSource(res.tempFilePath, '录音 ' + Math.round(duration / 1000) + 's')
  },

  stopRecordTimer() {
    if (this.recordTimer) {
      clearInterval(this.recordTimer)
      this.recordTimer = null
    }
  },

  // ---------- 从聊天文件选择 ----------
  onChooseFile() {
    if (this.data.generating) return
    wx.chooseMessageFile({
      count: 1,
      type: 'file',
      extension: ['mp3', 'wav', 'm4a'],
      success: (res) => {
        const f = res.tempFiles && res.tempFiles[0]
        if (!f) return
        if (f.size > 10 * 1024 * 1024) {
          wx.showToast({ title: '文件超过 10 MB', icon: 'none' })
          return
        }
        this.setSource(f.path, f.name)
      }
    })
  },

  onClearSource() {
    player.stop()
    this.audioId = ''
    this.setData({
      sourcePath: '',
      sourceName: '',
      playingSource: false,
      playingResult: false,
      comparing: false
    })
  },

  // ---------- 模式与风格 ----------
  onSwitchMode(e) {
    if (this.data.generating) return
    this.setData({ mode: e.currentTarget.dataset.mode })
  },

  onStyleChange(e) {
    const index = Number(e.detail.value) || 0
    const option = STYLE_OPTIONS[index] || STYLE_OPTIONS[0]
    this.setData({
      styleIndex: index,
      styleValue: option.value,
      selectedStyleName: option.name,
      selectedStyleDesc: option.desc
    })
  },

  // ---------- 生成 ----------
  async onGenerate() {
    if (this.data.generating) return
    const isDemo = this.data.mode === 'demo'
    if (!isDemo && !this.data.sourcePath) {
      wx.showToast({ title: '请先准备音源', icon: 'none' })
      return
    }
    this.setData({ generating: true })
    wx.showLoading({ title: '正在提交…' })

    try {
      const style = isDemo ? 'demo' : this.data.styleValue
      let audioId = null
      if (!isDemo) {
        if (!this.audioId) {
          const up = await api.upload(this.data.sourcePath)
          if (!up || !up.audio_id) throw new Error('后台上传未返回 audio_id')
          this.audioId = up.audio_id
        }
        audioId = this.audioId
      }

      const created = await api.generate(audioId, style)
      if (!created || !created.id) throw new Error('后台未返回任务 id')
      wx.setStorageSync(TASK_KEY, created.id)
      this.stopPolling()
      player.stop()
      this.setData({
        resultPath: '',
        playingSource: false,
        playingResult: false,
        comparing: false
      })
      this.applyTask(created)
      this.startPolling()
      wx.showToast({ title: '已提交', icon: 'success' })
    } catch (err) {
      wx.showModal({ title: '生成失败', content: err.message, showCancel: false })
    } finally {
      wx.hideLoading()
      this.setData({ generating: false })
    }
  },

  // ---------- 轮询 ----------
  startPolling() {
    this.stopPolling()
    this.pollDeadline = Date.now() + 120000
    this.pollTimer = setInterval(() => this.refreshTask(), 2000)
  },

  stopPolling() {
    if (this.pollTimer) {
      clearInterval(this.pollTimer)
      this.pollTimer = null
    }
  },

  refreshTask() {
    const id = this.data.task && this.data.task.id
    if (!id) return this.stopPolling()
    if (this.pollDeadline && Date.now() > this.pollDeadline) {
      this.stopPolling()
      wx.showToast({ title: '等待超时，请点查询状态', icon: 'none' })
      return
    }
    api.task(id)
      .then((task) => {
        this.applyTask(task)
        if (this.isFinished(task.status)) {
          this.stopPolling()
          if (task.status === 'succeeded') this.fetchResult(id)
        }
      })
      .catch(() => {})
  },

  onRefreshTask() {
    const id = this.data.task && this.data.task.id
    if (!id) return
    wx.showLoading({ title: '查询中…' })
    api.task(id)
      .then((task) => {
        this.applyTask(task)
        if (this.isFinished(task.status)) {
          this.stopPolling()
          if (task.status === 'succeeded') this.fetchResult(id)
        }
        wx.hideLoading()
        wx.showToast({ title: '已更新', icon: 'success' })
      })
      .catch((err) => {
        wx.hideLoading()
        wx.showToast({ title: err.message, icon: 'none' })
      })
  },

  applyTask(task) {
    this.setData({
      task: task,
      statusText: STATUS_TEXT[task.status] || task.status,
      styleLabel: STYLE_TEXT[task.style] || task.style || '—'
    })
  },

  isPending(status) {
    return status === 'queued' || status === 'running'
  },

  isFinished(status) {
    return status === 'succeeded' || status === 'failed'
  },

  // ---------- 播放 ----------
  async fetchResult(id) {
    try {
      const path = await api.download(id)
      this.setData({ resultPath: path })
    } catch (err) {
      console.error('download result failed', err)
    }
  },

  onPlaySource() {
    if (!this.data.sourcePath) return
    if (this.data.playingSource) {
      player.pause()
      this.setData({ playingSource: false })
      return
    }
    player.play(this.data.sourcePath, {
      onEnded: () => this.setData({ playingSource: false }),
      onError: () => this.setData({ playingSource: false })
    })
    this.setData({ playingSource: true, playingResult: false })
  },

  onPlayResult() {
    if (!this.data.task) return
    const play = (path) => {
      player.play(path, {
        onEnded: () => this.setData({ playingResult: false }),
        onError: () => this.setData({ playingResult: false })
      })
      this.setData({ playingResult: true, playingSource: false })
    }
    if (this.data.resultPath) {
      play(this.data.resultPath)
    } else {
      wx.showLoading({ title: '加载中…' })
      this.fetchResult(this.data.task.id).then(() => {
        wx.hideLoading()
        if (this.data.resultPath) play(this.data.resultPath)
      })
    }
  },

  // 对比播放：先原音后结果，用 onEnded 串联。
  onCompare() {
    if (this.data.comparing) {
      player.stop()
      this.setData({ comparing: false, playingSource: false, playingResult: false })
      return
    }
    if (!this.data.sourcePath || !this.data.task) return

    const playResult = () => {
      if (!this.data.resultPath) {
        this.fetchResult(this.data.task.id).then(() => this.playResultForCompare())
      } else {
        this.playResultForCompare()
      }
    }

    this.setData({ comparing: true, playingSource: true, playingResult: false })
    player.play(this.data.sourcePath, {
      onEnded: () => {
        this.setData({ playingSource: false })
        playResult()
      },
      onError: () => this.setData({ comparing: false, playingSource: false })
    })
  },

  playResultForCompare() {
    if (!this.data.resultPath) {
      this.setData({ comparing: false })
      return
    }
    player.play(this.data.resultPath, {
      onEnded: () => this.setData({ comparing: false, playingResult: false }),
      onError: () => this.setData({ comparing: false, playingResult: false })
    })
    this.setData({ playingResult: true, playingSource: false })
  },

  // ---------- 导出 ----------
  onExport() {
    if (!this.data.resultPath) {
      wx.showToast({ title: '结果尚未加载', icon: 'none' })
      return
    }
    wx.shareFileMessage({
      filePath: this.data.resultPath,
      fileName: '初雪音乐-' + this.data.task.id + '.wav',
      success: () => {},
      fail: (err) => {
        if (err.errMsg && err.errMsg.indexOf('cancel') >= 0) return
        wx.showToast({ title: '分享未成功', icon: 'none' })
      }
    })
  }
})
