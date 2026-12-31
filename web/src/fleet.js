export const operations = {
  wake: '远程唤醒', refresh: '刷新配置', diagnose: '远程诊断', volume: '设置音量', mute: '静音', unmute: '取消静音',
  disconnect: '断开会话', reboot: '重启', shutdown: '关机', suspend: '挂起',
}
export const labels = { ...operations,
  inventory: '读取设备', wifi: '连接 Wi-Fi', wifiOff: '断开 Wi-Fi', ipv4: '网络配置', display: '显示设置',
  sound: '声音设置', bluetooth: '蓝牙', printer: '打印机', storage: 'USB 存储', confirm: '确认保留',
  plan: '创建计划', stopPlan: '删除计划', runPlan: '执行计划', skip: '跳过', user: '保存账号', deleteUser: '删除账号',
  ack: '处理告警', import: '恢复配置', backup: '数据库备份', config: '配置下发', policy: '策略下发', upgrade: '升级',
  invite: '生成注册码', register: '申请注册', approve: '批准注册', remove: '移除终端',
  group: '调整分组', rename: '重命名', template: '保存模板', cancel: '取消任务', upload: '上传升级包' }
export const states = { queued: '等待执行', running: '执行中', done: '已完成', unknown: '结果未知',
  failed: '失败', expired: '已过期', cancelled: '已取消', conflict: '版本冲突' }
export const when = time => new Date(time * 1000).toLocaleString('zh-CN', { hour12: false })

export function status(device, now) {
  if (device.state === 'pending') return '待审批'
  if (now - device.seen > 20) return '离线'
  return device.info?.会话 ? '在线' : '等待桌面'
}

export function targets(devices, ids) {
  return devices.filter(d => d.state === 'active' && ids.includes(d.id))
}

export function dispatch(devices, kind, options = {}) {
  return { ...options, action: 'queue', kind, ids: devices.map(d => d.id),
    revisions: Object.fromEntries(devices.map(d => [d.id, d.config?.revision ?? 0])) }
}

export async function api(token, path, body) {
  const upload = body instanceof File
  const response = await fetch('/api/' + path, {
    method: body ? 'POST' : 'GET', redirect: 'error',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': upload ? 'application/octet-stream' : 'application/json' },
    body: upload ? body : JSON.stringify(body),
  })
  const data = await response.json()
  if (!response.ok) throw Object.assign(new Error(data.error || '操作失败'), { status: response.status })
  return data
}

export const roles = { root: '超级管理员', ops: '运维管理员', group: '普通管理员', reader: '只读用户' }

export function visible(page, role) {
  if (['用户与权限', '操作日志'].includes(page)) return role === 'root'
  if (['配置模板', '自动化计划', '系统升级'].includes(page)) return ['root', 'ops'].includes(role)
  if (['安全策略', '远程诊断'].includes(page)) return role !== 'reader'
  return true
}

export function saveBlob(blob, name) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

export function restoreCommand(items, devices) {
  if (!Array.isArray(items) || !items.length || items.length > 500) throw Error('请选择含 1–500 台终端的配置备份')
  const configs = {}
  const ids = []
  const revisions = {}
  for (const item of items) {
    const device = devices.find(d => d.id === item?.id && d.state === 'active')
    if (!device?.config || !item.config || ids.includes(item.id)) throw Error('备份包含重复、未同步或未授权终端')
    ids.push(item.id)
    configs[item.id] = item.config
    revisions[item.id] = device.config.revision
  }
  return { action: 'import', ids, configs, revisions }
}

export function rollout(devices, now, batch, interval, onlineOnly) {
  const eligible = devices.filter(d => d.state === 'active' && (!onlineOnly || status(d, now) === '在线'))
  if (!eligible.length || eligible.length > 500) throw Error('请选择 1–500 台符合条件的终端')
  if (!Number.isInteger(batch) || batch < 1 || batch > 500 ||
      !Number.isInteger(interval) || interval < 0 || interval > 86400) {
    throw Error('每批 1–500 台，间隔 0–86400 秒，请输入整数')
  }
  return { devices: eligible, delay: Math.floor((eligible.length - 1) / batch) * interval }
}

export function taskSummary(jobs) {
  const count = (...values) => jobs.filter(j => values.includes(j.state)).length
  return { done: count('done'), pending: count('queued', 'running'),
    attention: count('failed', 'conflict', 'unknown', 'expired') }
}
