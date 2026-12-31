<script setup>
import { computed, onUnmounted, provide, reactive, ref, shallowRef } from 'vue'
import { Moon, Sun, Bell, CalendarClock, UsersRound, Database, ChartLine, LayoutDashboard, Monitor, Layers, ShieldCheck, ListChecks, Package, Activity, ScrollText, Settings, RefreshCw, LogOut } from '@lucide/vue'
import { useTheme } from './App.vue'
import LoginPanel from './LoginPanel.vue'
import Dashboard from './Dashboard.vue'
import Devices from './Devices.vue'
import Templates from './Templates.vue'
import Policies from './Policies.vue'
import Tasks from './Tasks.vue'
import Updates from './Updates.vue'
import Diagnostics from './Diagnostics.vue'
import AuditLog from './AuditLog.vue'
import FleetSettings from './FleetSettings.vue'
import Monitoring from './Monitoring.vue'
import Alerts from './Alerts.vue'
import Schedules from './Schedules.vue'
import Users from './Users.vue'
import Backup from './Backup.vue'
import { api, targets, rollout, status, dispatch, labels, roles, visible, saveBlob } from './fleet.js'
import './fleet.css'

const { light, themeLabel } = useTheme()
const pages = {
  仪表盘: [LayoutDashboard, Dashboard, '#246ad8'], 终端管理: [Monitor, Devices, '#1673ec'], 实时监控: [ChartLine, Monitoring, '#008580'],
  告警中心: [Bell, Alerts, '#d6354e'], 自动化计划: [CalendarClock, Schedules, '#d7730a'], 配置模板: [Layers, Templates, '#8653ce'],
  安全策略: [ShieldCheck, Policies, '#285ec5'], 任务队列: [ListChecks, Tasks, '#259451'], 系统升级: [Package, Updates, '#a26035'],
  远程诊断: [Activity, Diagnostics, '#0395af'], 用户与权限: [UsersRound, Users, '#8353ce'], 备份与恢复: [Database, Backup, '#12836e'],
  操作日志: [ScrollText, AuditLog, '#647585'], 系统设置: [Settings, FleetSettings, '#636978'],
}
const page = ref('仪表盘')
const data = shallowRef(null)
const selected = ref([])
const schedule = reactive({ batch: 500, interval: 0, onlineOnly: false })
const busy = ref(false)
const error = ref('')
const message = ref('')
const token = ref('')
const picked = computed(() => targets(data.value?.devices ?? [], selected.value))
const role = computed(() => data.value?.me.Role)
const write = computed(() => role.value !== 'reader')
const manage = computed(() => ['root', 'ops'].includes(role.value))
const navigation = computed(() => Object.fromEntries(Object.entries(pages).filter(([name]) => visible(name, role.value))))
let sequence = 0
let timer
function go(name) {
  if (!visible(name, role.value)) return
  page.value = name
  message.value = ''
}
function logout() {
  clearInterval(timer)
  ++sequence
  if (token.value) api(token.value, 'logout', {}).catch(() => {})
  token.value = ''
  data.value = null
  selected.value = []
  Object.assign(schedule, { batch: 500, interval: 0, onlineOnly: false })
  busy.value = false
  go('仪表盘')
}
function fail(e) {
  if (e.status === 401) logout()
  error.value = e.message
}
async function refresh() {
  const current = ++sequence
  try {
    const next = await api(token.value, 'fleet')
    if (current !== sequence) return
    data.value = next
    selected.value = picked.value.map(d => d.id)
  } catch (e) {
    if (current === sequence) fail(e)
  }
}
async function login(credentials) {
  busy.value = true
  error.value = ''
  try {
    token.value = (await api('', 'login', credentials)).session
    await refresh()
    if (data.value) timer = setInterval(() => { if (!busy.value) refresh() }, 5000)
  } catch (e) { fail(e) }
  finally { busy.value = false }
}
async function send(body, path = 'fleet') {
  if (busy.value) return
  busy.value = true
  const current = ++sequence
  error.value = message.value = ''
  try {
    const response = await api(token.value, path, body)
    if (current !== sequence) return
    message.value = body.action === 'queue' ? '任务已创建，可在任务队列查看结果。' : '操作成功'
    if (path !== 'password') await refresh()
    return response
  } catch (e) { if (current === sequence) fail(e) }
  finally { busy.value = false }
}
function queue(kind, options = {}, explicit) {
  let devices = explicit ?? picked.value
  let timing = ''
  if (!explicit && kind !== 'upgrade') {
    try {
      const { batch, interval, onlineOnly } = schedule
      const plan = rollout(devices, data.value.now, batch, interval, onlineOnly && kind !== 'wake')
      timing = ' 每批 ' + batch + ' 台，末批延后 ' + plan.delay + ' 秒，跳过 ' +
        (devices.length - plan.devices.length) + ' 台。'
      devices = plan.devices
      options = { ...options, batch, interval }
    } catch (e) {
      error.value = e.message
      return
    }
  }
  if (!devices.length || busy.value) return
  const offline = devices.filter(d => status(d, data.value.now) === '离线').length
  const names = devices.slice(0, 6).map(d => d.name).join('、') + (devices.length > 6 ? '等' : '')
  const warning = kind === 'config' ? '将覆盖桌面、启动设置和权限。' : ''
  if (confirm('确认向 ' + names + '（共 ' + devices.length + ' 台）下发「' + labels[kind] + '」？' + warning + timing + ' 含离线 ' + offline + ' 台。')) {
    return send(dispatch(devices, kind, options))
  }
}
async function download(path, name) {
  if (busy.value) return
  busy.value = true
  try {
    const response = await fetch('/api/fleet/' + path, {
      method: path === 'backup' ? 'POST' : 'GET', headers: { Authorization: 'Bearer ' + token.value },
    })
    if (!response.ok) throw Error('下载失败，请检查权限及磁盘空间')
    saveBlob(await response.blob(), name)
  } catch (e) { fail(e) }
  finally { busy.value = false }
}
const trends = id => api(token.value, 'fleet/metrics?id=' + encodeURIComponent(id))
provide('fleet', reactive({ schedule, download, trends, role, write, manage, data, selected, picked, go, send, queue, busy, logout }))
onUnmounted(logout)
</script>

<template>
  <template v-if="!data">
    <header class="login-bar">
      <div class="wrap bar">
        <button type="button" class="secondary theme-toggle" @click="light = !light">
          <component :is="light ? Moon : Sun" :size="18" aria-hidden="true" />{{ themeLabel }}
        </button>
      </div>
    </header>
    <LoginPanel fleet :busy="busy" :error="error" @login="login" />
  </template>
  <div v-else class="fleet">
    <aside>
      <div class="brand"><img src="/favicon.svg" alt="">ThinOS</div>
      <nav aria-label="管理分类">
        <button v-for="([icon, , tint], name) in navigation" :key="name" :class="{ active: page === name }" :aria-current="page === name ? 'page' : undefined" @click="go(name)">
          <span class="category-icon" :style="{ '--tint': tint }" aria-hidden="true">
            <component :is="icon" :size="16" />
          </span>{{ name }}
        </button>
      </nav>
      <small>{{ data.me.Name }} · {{ roles[role] }}</small>
      <button :disabled="busy" @click="logout"><LogOut :size="17" />退出登录</button>
    </aside>
    <main>
      <div class="fleet-row heading">
        <div><small>集中管理中心 · {{ data.host }}</small><h1>{{ page }}</h1></div>
        <button type="button" class="secondary theme-toggle" :aria-label="themeLabel"
                :title="themeLabel" @click="light = !light">
          <component :is="light ? Moon : Sun" :size="18" aria-hidden="true" />
        </button>
        <button class="secondary" @click="go('终端管理')">已选 {{ picked.length }} 台</button>
        <button class="secondary" :disabled="busy" aria-label="刷新" @click="refresh"><RefreshCw :size="17" /></button>
      </div>
      <button v-if="error || message" class="feedback" :class="{ error }" role="status" @click="error = message = ''">{{ error || message }}　×</button>
      <component :is="pages[page][1]" />
    </main>
  </div>
</template>
