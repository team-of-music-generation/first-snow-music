/**
 * 开发要求：每页使用一个播放器，换源前停止旧音频，退出时销毁实例。
 * @param {Object} page 带 setData 方法和 data.playing 路径的页面
 * @returns {{toggle: function(string):void, stop: function():void, destroy: function():void}}
 */
function createPlayer(page) {
  const audio = wx.createInnerAudioContext()
  const reset = () => page.setData({ playing: '' })
  audio.onEnded(reset)
  audio.onError(() => {
    reset()
    wx.showToast({ title: '无法播放音频', icon: 'none' })
  })
  return {
    toggle(path) {
      const previous = page.data.playing
      audio.stop()
      if (!path || previous === path) {
        reset()
        return
      }
      page.setData({ playing: path })
      audio.src = path
      audio.play()
    },
    stop() {
      audio.stop()
      reset()
    },
    destroy() { audio.destroy() }
  }
}

module.exports = createPlayer
