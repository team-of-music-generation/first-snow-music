// works.js —— 刷新列表、下载试听、确认删除
const api = require('../../services/api.js')
const player = require('../../utils/player.js')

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

function formatTime(seconds) {
  if (!seconds) return '—'
  const date = new Date(seconds * 1000)
  const two = (n) => (n < 10 ? '0' + n : '' + n)
  return (date.getMonth() + 1) + '-' + two(date.getDate()) + ' ' + two(date.getHours()) + ':' + two(date.getMinutes())
}

Page({
  data: {
    tasks: [],
    loading: true
  },

  onShow() {
    this.load()
  },

  onPullDownRefresh() {
    this.load(() => wx.stopPullDownRefresh())
  },

  onUnload() {
    player.destroy()
  },

  onHide() {
    player.stop()
  },

  load(done) {
    this.setData({ loading: true })
    api.works()
      .then((list) => {
        const tasks = (Array.isArray(list) ? list : []).map((t) => Object.assign({}, t, {
          statusText: STATUS_TEXT[t.status] || t.status,
          styleText: STYLE_TEXT[t.style] || t.style || '—',
          createdText: formatTime(t.created_at)
        }))
        this.setData({ tasks: tasks, loading: false })
      })
      .catch((err) => {
        this.setData({ loading: false })
        wx.showToast({ title: err.message, icon: 'none' })
      })
      .then(() => { if (done) done() })
  },

  onRefresh() {
    this.load()
  },

  // 下载并试听
  onPlay(e) {
    const task = this.data.tasks[e.currentTarget.dataset.index]
    if (!task) return
    wx.showLoading({ title: '加载中…' })
    api.download(task.id)
      .then((path) => {
        wx.hideLoading()
        player.play(path, {
          onError: () => wx.showToast({ title: '播放失败', icon: 'none' })
        })
      })
      .catch((err) => {
        wx.hideLoading()
        wx.showToast({ title: err.message, icon: 'none' })
      })
  },

  // 确认后删除
  onDelete(e) {
    const task = this.data.tasks[e.currentTarget.dataset.index]
    if (!task) return
    wx.showModal({
      title: '删除作品',
      content: '确定删除这个作品吗？删除后无法恢复。',
      confirmColor: '#c0504d',
      success: (res) => {
        if (!res.confirm) return
        api.remove(task.id)
          .then(() => {
            wx.showToast({ title: '已删除', icon: 'success' })
            this.load()
          })
          .catch((err) => wx.showToast({ title: err.message, icon: 'none' }))
      }
    })
  }
})