/**
 * 开发要求：列表按服务端顺序展示，播放前确认成功状态，删除前请求用户确认。
 * refresh()、listen(event) 返回 Promise<void>，其余回调返回 void。
 * items 的每项为 {id:string, title:string, created:string, status:string, ready:boolean}。
 */
const api = require('../../services/api')
const createPlayer = require('../../utils/player')

Page({
  data: { items: [], playing: '', message: '' },

  onLoad() { this.player = createPlayer(this) },

  onShow() {
    this.visible = true
    this.refresh()
  },

  onHide() {
    this.visible = false
    this.player.stop()
  },

  onUnload() { this.player.destroy() },

  async refresh() {
    this.setData({ message: '正在查询…' })
    try {
      const tasks = await api.works()
      const labels = { queued: '排队中', running: '生成中', succeeded: '已完成', failed: '生成失败' }
      const items = tasks.map(task => ({
        id: task.id,
        title: task.style === 'baseline' ? '规则续写' : '示例旋律',
        created: new Date(task.created_at * 1000).toLocaleString(),
        status: labels[task.status],
        ready: task.status === 'succeeded'
      }))
      this.setData({ items, message: items.length ? '' : '还没有作品，去创作页录一段吧。' })
    } catch (err) {
      this.setData({ message: err.message })
    }
  },

  async listen(event) {
    const id = event.currentTarget.dataset.id
    if (this.loading) return
    if (this.data.playing && this.currentId === id) {
      this.player.stop()
      return
    }
    this.loading = true
    this.currentId = id
    this.player.stop()
    try {
      const path = await api.download(id)
      if (this.visible && this.currentId === id) this.player.toggle(path)
    } catch (err) {
      this.setData({ message: err.message })
    } finally {
      this.loading = false
    }
  },

  remove(event) {
    const id = event.currentTarget.dataset.id
    wx.showModal({
      title: '删除这条作品？',
      success: async ({ confirm }) => {
        if (!confirm) return
        if (this.currentId === id) {
          this.currentId = ''
          this.player.stop()
        }
        try {
          await api.remove(id)
          this.refresh()
        } catch (err) {
          this.setData({ message: err.message })
        }
      }
    })
  }
})
