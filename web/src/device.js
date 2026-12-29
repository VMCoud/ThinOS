import { onScopeDispose, ref, shallowRef } from 'vue'
import { DELAYS, PROFILE_LIMIT, validStream } from './config.js'

function isConfig(data) {
  return data && Number.isSafeInteger(data.revision) && data.revision > 0 &&
    typeof data.defaultId === 'string' && typeof data.autoConnect === 'boolean' &&
    DELAYS.includes(data.delay) && Array.isArray(data.profiles) &&
    data.profiles.length <= PROFILE_LIMIT && data.profiles.every(profile =>
      profile && ['id', 'name', 'host'].every(key => typeof profile[key] === 'string') &&
      ('moonlight' in profile ? validStream(profile) :
        typeof profile.username === 'string' && typeof profile.domain === 'string' &&
        Number.isInteger(profile.port) && typeof profile.audio === 'boolean' && typeof profile.clipboard === 'boolean'))
}

async function request(path, method, token, controller, body) {
  const timeout = setTimeout(() => controller.abort(), 10000)
  const headers = {}
  if (token) headers.Authorization = 'Bearer ' + token
  if (body) headers['Content-Type'] = 'application/json'
  try {
    const response = await fetch('/api/' + path, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
      keepalive: path === 'logout',
      signal: controller.signal,
      mode: 'same-origin',
      credentials: 'omit',
      cache: 'no-store',
      redirect: 'error',
    })
    const data = await response.json().catch(() => null)
    if (!response.ok) {
      const reason = typeof data?.error === 'string' ? data.error : '设备请求失败（' + response.status + '）'
      throw Object.assign(new Error(reason), { status: response.status })
    }
    if (path === 'logout' || path === 'password') return
    const config = path === 'login' ? data?.config : data
    if (response.headers.get('X-ThinOS-Role') !== 'admin' || !isConfig(config) ||
        (method === 'PUT' && config.revision <= body.revision)) {
      throw new Error('设备返回的配置或权限异常，请重新登录')
    }
    if (path === 'login' && (typeof data.session !== 'string' || !/^[a-zA-Z0-9_-]{43}$/.test(data.session))) {
      throw new Error('登录响应无效')
    }
    return { config, session: data.session }
  } catch (err) {
    if (controller.signal.aborted) throw new Error('设备响应超时，请检查连接')
    if (err instanceof TypeError) throw new Error('无法访问设备，请检查连接')
    throw err
  } finally {
    clearTimeout(timeout)
  }
}

export function useDevice() {
  const config = shallowRef(null)
  const changeError = ref('')
  const busy = ref(false)
  const error = ref('')
  const syncError = ref('')
  const needsReload = ref(false)
  let token = ''
  let timer
  let active

  function logout(reason = '') {
    clearInterval(timer)
    active?.abort()
    active = null
    if (token) request('logout', 'POST', token, new AbortController(), {}).catch(() => {})
    token = ''
    changeError.value = ''
    config.value = null
    busy.value = needsReload.value = false
    syncError.value = ''
    error.value = reason
  }
  function leave() {
    logout()
  }
  window.addEventListener('pagehide', leave)
  onScopeDispose(() => {
    window.removeEventListener('pagehide', leave)
    logout()
  })

  // Each request owns the right to publish its result. A save supersedes a
  // background read, and a logout invalidates both, even after fetch resolved.
  async function run(kind, body) {
    if (busy.value || (kind === 'poll' && active)) return false
    active?.abort()
    const controller = active = new AbortController()
    if (kind !== 'poll') {
      busy.value = true
      error.value = ''
    }
    try {
      const auth = kind === 'login' || kind === 'password'
      const response = await request(auth ? kind : 'config', auth ? 'POST' : body ? 'PUT' : 'GET',
                                     token, controller, body)
      if (active !== controller) return false
      if (kind === 'password') {
        logout('密码已修改，请使用新密码登录')
        return true
      }
      const data = response.config
      if (kind === 'login') {
        token = response.session
        timer = setInterval(refresh, 3000)
      }
      if (config.value?.revision !== data.revision) config.value = data
      needsReload.value = false
      syncError.value = ''
      return true
    } catch (err) {
      if (active !== controller) return false
      if (err.status === 401) {
        logout(kind === 'login' ? '用户名或密码错误' : '登录已失效，请重新登录')
      } else if (kind === 'password') {
        changeError.value = err.status ? err.message : '修改结果未知，请重新登录核实'
      } else if (kind === 'poll') {
        syncError.value = err.message
      } else if (err.status === 409) {
        needsReload.value = true
        error.value = '设备配置已更新，本次修改未保存。请核对最新配置后重试。'
      } else {
        error.value = err.message
        if (kind === 'save' && !err.status) {
          // The device may already have committed the PUT. Never replay it.
          needsReload.value = true
          error.value += '。保存结果未知，请先核对设备配置。'
        }
      }
      return false
    } finally {
      if (active === controller) {
        active = null
        busy.value = false
        if (kind === 'save' && needsReload.value) refresh()
      }
    }
  }

  function refresh() {
    if (token) return run('poll')
  }

  function login(credentials) {
    if (!config.value && !busy.value) return run('login', credentials)
  }

  function changePassword(values) {
    changeError.value = ''
    if (token) return run('password', values)
  }

  function save(next) {
    if (!token || needsReload.value || next.revision !== config.value?.revision) return false
    return run('save', next)
  }

  return { config, changePassword, changeError, busy, error, syncError, needsReload, login, logout, refresh, save }
}
