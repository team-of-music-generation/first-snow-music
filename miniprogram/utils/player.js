// utils/player.js —— 管理单个音频播放器
// 规则：全局只保留一个 InnerAudioContext；切换音源时先停掉旧的；页面退出时释放。
// 这样可避免「原音」与「生成结果」两个声音叠在一起播放。

let ctx = null
let currentSrc = ''

function getCtx() {
  if (!ctx) {
    ctx = wx.createInnerAudioContext()
    ctx.obeyMuteSwitch = false
  }
  return ctx
}

// 播放指定音源。src 为本地临时文件路径或网络地址。
function play(src, handlers) {
  const audio = getCtx()
  // 切换音源：先停并清空回调，避免旧 onEnded 误触发。
  audio.stop()
  audio.offPlay && audio.offPlay()
  audio.offPause && audio.offPause()
  audio.offEnded && audio.offEnded()
  audio.offError && audio.offError()

  audio.src = src
  currentSrc = src

  if (handlers) {
    if (handlers.onPlay) audio.onPlay(handlers.onPlay)
    if (handlers.onPause) audio.onPause(handlers.onPause)
    if (handlers.onEnded) audio.onEnded(handlers.onEnded)
    if (handlers.onError) audio.onError((err) => handlers.onError(err))
  }

  audio.play()
}

function pause() {
  if (ctx) ctx.pause()
}

function resume() {
  if (ctx) ctx.play()
}

function stop() {
  if (ctx) {
    ctx.stop()
    currentSrc = ''
  }
}

// 判断某音源是否正在播放，用于 UI 上切换「播放 / 暂停」按钮。
function isPlaying(src) {
  return !!(ctx && currentSrc === src && ctx.paused === false)
}

// 页面卸载时调用：彻底释放播放器资源。
function destroy() {
  if (ctx) {
    ctx.stop()
    ctx.destroy()
    ctx = null
    currentSrc = ''
  }
}

module.exports = { play, pause, resume, stop, isPlaying, destroy }
