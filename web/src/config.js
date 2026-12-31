export const PROFILE_LIMIT = 32
export const DELAYS = [0, 3, 5, 10, 15, 30]

export function newProfile() {
  return {
    id: crypto.randomUUID(),
    name: '', host: '', port: 3389, username: '', domain: '',
    audio: true, clipboard: false,
  }
}

function validHost(host) {
  if (!host || host.length > 253) return false
  const parts = host.split('.')
  if (/^[0-9.]+$/.test(host)) {
    return parts.length === 4 && parts.every(
      part => /^(0|[1-9][0-9]{0,2})$/.test(part) && Number(part) <= 255,
    )
  }
  return parts.every(part => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(part))
}

function validText(value, limit) {
  return value && [...value].length <= limit && !/[\p{Cc}\p{Bidi_Control}\p{Zl}\p{Zp}]/u.test(value)
}

export const presets = {
  节能模式: [1280, 720, 30, 5000, 'H.264'],
  智能均衡: [1920, 1080, 60, 20000, 'auto'],
  极速响应: [1920, 1080, 120, 40000, 'auto'],
  极致画质: [3840, 2160, 60, 80000, 'HEVC'],
}
export const streamSwitches = {
  audio: '播放声音', vsync: '垂直同步', pacing: '帧同步', stats: '性能统计',
  absoluteMouse: '桌面鼠标模式', multiController: '多手柄', hdr: 'HDR', yuv444: 'YUV 4:4:4',
  reconnect: '断线重连',
}
export const streamNumbers = {
  width: ['宽度', 640, 7680], height: ['高度', 360, 4320],
  fps: ['帧率', 15, 240], bitrate: ['码率 Kbps', 500, 150000],
}
export const codecs = ['auto', 'H.264', 'HEVC', 'AV1']
export const decoders = { auto: '自动', hardware: '硬件', software: '软件' }

export function presetOptions(name) {
  const [width, height, fps, bitrate, codec] = presets[name]
  return { width, height, fps, bitrate, codec, hdr: false, yuv444: false,
    vsync: name !== '极速响应', pacing: name !== '极速响应' }
}

export function newStream() {
  return { app: 'Desktop', ...presetOptions('智能均衡'), decoder: 'auto',
    audio: true, stats: false, absoluteMouse: true, multiController: true, reconnect: true }
}

function parseStream(form) {
  const source = form.moonlight
  const moonlight = { app: source.app.trim(), codec: source.codec, decoder: source.decoder }
  const profile = { id: form.id, name: form.name.trim(), host: form.host.trim(), moonlight }
  const errors = {}
  if (!validText(profile.name, 32)) errors.name = '请输入 1–32 个字符，不含控制字符'
  if (!validHost(profile.host)) errors.host = '请输入有效的 IPv4 地址或英文主机名'
  if (!validText(moonlight.app, 128) || moonlight.app.startsWith('-')) errors.app = '请填写有效的应用名称'
  for (const [key, [, low, high]] of Object.entries(streamNumbers)) {
    const value = source[key]
    if (!Number.isInteger(value) || value < low || value > high) errors[key] = '范围 ' + low + '–' + high
    else if ((key === 'width' || key === 'height') && value % 2) errors[key] = '请输入偶数'
    moonlight[key] = value
  }
  for (const key of Object.keys(streamSwitches)) {
    if (typeof source[key] !== 'boolean') errors[key] = '开关无效'
    moonlight[key] = source[key]
  }
  if (!codecs.includes(source.codec)) errors.codec = '编码无效'
  if (!Object.hasOwn(decoders, source.decoder)) errors.decoder = '解码方式无效'
  if (source.hdr && source.codec === 'H.264') errors.codec = 'HDR 需要 HEVC、AV1 或自动编码'
  return { profile, errors }
}

export function validStream(profile) {
  const stream = profile.moonlight
  return !!stream && typeof stream.app === 'string' &&
    !Object.keys(parseStream(profile).errors).length
}

export const targets = {
  sink: ['扬声器', '系统默认输出', 'audio'],
  source: ['麦克风', '系统默认输入', 'microphone'],
  queue: ['打印队列', '全部打印队列', 'printer'],
  cameraId: ['摄像头', '自动选择单台摄像头', 'camera'],
}

export const redirectOptions = {
  microphone: '重定向麦克风', printer: '重定向打印机', drive: '映射 USB 存储', camera: 'USB 摄像头',
}

export function parseProfile(form) {
  if (form.moonlight) return parseStream(form)
  const port = String(form.port).trim()
  const profile = {
    id: form.id,
    name: form.name.trim(),
    host: form.host.trim(),
    port: Number(port),
    username: form.username.trim(),
    domain: form.domain.trim(),
    audio: form.audio,
    clipboard: form.clipboard,
  }
  const errors = {}
  if (!validText(profile.name, 32)) errors.name = '请输入 1–32 个字符，不含控制字符'
  if (!validHost(profile.host)) errors.host = '请输入有效的 IPv4 地址或英文主机名'
  if (!/^\d+$/.test(port) || profile.port < 1 || profile.port > 65535) {
    errors.port = '请输入 1–65535 的整数'
  }
  if (form.redirect) {
    const redirect = { usb: form.redirect.usb.trim().toLowerCase() }
    for (const key of Object.keys(redirectOptions)) redirect[key] = form.redirect[key] === true
    if (redirect.usb && !/^[0-9a-f]{4}:[0-9a-f]{4}$/.test(redirect.usb)) {
      errors.usb = '请输入四位十六进制厂商号和产品号，以冒号分隔'
    }
    for (const key of Object.keys(targets)) {
      const name = form.redirect[key]?.trim()
      if (!name) continue
      const pattern = key === 'cameraId'
        ? /^[0-9a-f]{4}:[0-9a-f]{4}@[0-9]+-[0-9]+(?:\.[0-9]+)*$/
        : /^[A-Za-z0-9_][A-Za-z0-9_.-]{0,254}$/
      if (name.length > 255 || !pattern.test(name) || (key === 'source' && name.endsWith('.monitor'))) {
        errors[key] = key === 'cameraId' ? '格式应为 1234:abcd@1-2.3' : '请输入有效的本机设备标识'
      }
      redirect[key] = name
    }
    const serial = form.redirect.serial ?? []
    const ports = new Set()
    const devices = new Set()
    for (const mapping of serial) {
      const match = /^(COM[1-9][0-9]?)=([0-9a-f]{4}-[0-9a-f]{4}-[A-Za-z0-9_-]{1,180}-[0-9]{1,3})$/.exec(mapping)
      if (!match || ports.has(match[1]) || devices.has(match[2])) {
        errors.serial = '请检查串口标识和 COM1–COM99，每个设备和端口只能使用一次'
        break
      }
      if (match[2].slice(0, 9).replace('-', ':') === redirect.usb) {
        errors.serial = '同型号设备不能同时使用 USB 透传和串口映射'
        break
      }
      ports.add(match[1])
      devices.add(match[2])
    }
    if (serial.length) redirect.serial = serial
    if (Object.values(redirect).some(Boolean)) profile.redirect = redirect
  }
  if (!validText(profile.username, 128)) {
    errors.username = '请输入 1–128 个字符，不含控制字符'
  } else if (/^-|[\s/\\,:]/u.test(profile.username)) {
    errors.username = '不能以 - 开头或包含空格、斜杠、反斜杠、逗号和冒号'
  }
  if (!/^[a-z0-9_.-]{0,64}$/i.test(profile.domain)) {
    errors.domain = '最多 64 个字符，仅限英文字母、数字、点、下划线和短横线'
  }
  return { profile, errors }
}

export function settingsOf({ defaultId, autoConnect, delay }) {
  return { defaultId, autoConnect, delay }
}

export function withDefault(config, defaultId) {
  return { ...config, defaultId, autoConnect: !!defaultId && config.autoConnect }
}

export function removeProfile(config, id) {
  const next = { ...config, profiles: config.profiles.filter(p => p.id !== id) }
  return config.defaultId === id ? withDefault(next, '') : next
}

export function moveProfile(config, index, offset) {
  const profiles = [...config.profiles]
  const end = index + offset
  if (!profiles[index] || !profiles[end]) return config
  profiles.splice(end, 0, ...profiles.splice(index, 1))
  return { ...config, profiles }
}
