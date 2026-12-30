<script>
import { computed, ref, watch } from 'vue'

export function useTheme() {
  const light = ref(true)
  const themeLabel = computed(() => light.value ? '深色模式' : '浅色模式')
  const tint = document.querySelector('meta[name="theme-color"]')
  watch(light, value => {
    document.documentElement.dataset.theme = value ? 'light' : 'dark'
    tint.content = getComputedStyle(document.documentElement).getPropertyValue('--base').trim()
  }, { immediate: true })
  return { light, themeLabel }
}
</script>

<script setup>
import { nextTick, onUnmounted, shallowRef } from 'vue'
import { CircleCheck, KeyRound, LogOut, Moon, ShieldCheck, Sun } from '@lucide/vue'
import LoginPanel from './LoginPanel.vue'
import DesktopList from './DesktopList.vue'
import StartupPanel from './StartupPanel.vue'
import ProfileDialog from './ProfileDialog.vue'
import { useDevice } from './device.js'
import { settingsOf, withDefault, removeProfile, moveProfile, newProfile } from './config.js'

const { config, changePassword, changeError, busy, error, syncError, needsReload, login, logout, save } = useDevice()
const { light, themeLabel } = useTheme()
const startup = shallowRef(null)
const editor = shallowRef(null)
const credentials = ref(null)

const changing = ref(false)
async function openCredentials() {
  changing.value = true
  await nextTick()
  changeError.value = ''
  credentials.value?.showModal()
}

function submitCredentials(event) {
  const fields = event.target.elements
  if (fields.next.value !== fields.confirmation.value) {
    changeError.value = '两次输入的新密码不一致'
    return
  }
  const values = { password: fields.current.value, newPassword: fields.next.value }
  event.target.reset()
  changePassword(values)
}

const notice = ref('')
let timer
onUnmounted(() => clearTimeout(timer))

// Keep the exact snapshot that populated the form, including its revision.
const base = computed(() => editor.value?.base ?? startup.value?.base)
const stale = computed(() => base.value && base.value.revision !== config.value?.revision)
const locked = computed(() => busy.value || needsReload.value || stale.value)
const warning = computed(() => {
  if (stale.value) return '设备配置已更新，当前修改未保存。请取消后核对最新配置。'
  return error.value || syncError.value
})

watch(config, value => {
  if (!value) {
    startup.value = editor.value = null
    changing.value = false
    notice.value = ''
  }
})

function reset() {
  startup.value = editor.value = null
  error.value = notice.value = ''
}

function updateSettings(value) {
  const snapshot = startup.value?.base ?? config.value
  const same = Object.entries(settingsOf(snapshot)).every(([k, v]) => value[k] === v)
  startup.value = same ? null : { base: snapshot, value }
  notice.value = error.value = ''
}

function open(action, profile) {
  reset()
  editor.value = { action, profile: profile ? structuredClone(profile) : newProfile(), base: config.value }
}

async function commit(next, message) {
  if (locked.value) return
  notice.value = ''
  if (await save(next)) {
    reset()
    notice.value = message
    clearTimeout(timer)
    timer = setTimeout(() => { notice.value = '' }, 2500)
  }
}

function submitProfile(profile) {
  const { action, base } = editor.value
  if (action === 'remove') {
    return commit(removeProfile(base, profile.id), '已删除桌面')
  }
  const profiles = action === 'add'
    ? [...base.profiles, profile]
    : base.profiles.map(p => p.id === profile.id ? profile : p)
  return commit({ ...base, profiles }, action === 'add' ? '已添加桌面' : '已保存桌面')
}
</script>

<template>
  <header :class="{ 'login-bar': !config }">
    <div class="wrap bar">
      <template v-if="config">
        <div class="brand"><img src="/favicon.svg" alt="">ThinOS</div>
        <span class="version">配置版本 {{ config.revision }}</span>
        <span class="role"><ShieldCheck :size="18" />管理员</span>
      </template>
      <button type="button" class="secondary theme-toggle" :aria-label="themeLabel"
              :title="themeLabel" @click="light = !light">
        <component :is="light ? Moon : Sun" :size="18" aria-hidden="true" />
        <span>{{ themeLabel }}</span>
      </button>
      <button v-if="config" class="logout" :disabled="busy || !!base" @click="openCredentials"><KeyRound :size="16" aria-hidden="true" />修改密码</button>
      <button v-if="config" class="logout" :disabled="busy" @click="logout()"><LogOut :size="17" />退出</button>
    </div>
  </header>
  <LoginPanel v-if="!config" :busy="busy" :error="error" @login="login" />
  <template v-else>
    <main class="wrap workspace">
      <p v-if="warning && !editor" class="banner error" role="alert">{{ warning }}</p>
      <DesktopList :config="config" :disabled="locked || !!startup"
        @add="open('add')" @edit="open('edit', $event)" @remove="open('remove', $event)"
        @move="(i, offset) => commit(moveProfile(config, i, offset), '已调整顺序')"
        @set-default="commit(withDefault(config, $event.id), '已设为默认桌面')" />
      <StartupPanel :value="startup?.value ?? settingsOf(config)"
        :profiles="(startup?.base ?? config).profiles" :dirty="!!startup"
        :busy="busy" :disabled="locked" @update="updateSettings" @reset="reset"
        @save="startup && commit({ ...startup.base, ...startup.value }, '已保存启动设置')">
        <p v-if="startup" class="hint" role="status">保存或取消启动设置后可编辑桌面。</p>
      </StartupPanel>
      <p v-if="notice" class="notice" role="status"><CircleCheck :size="18" />{{ notice }}</p>
    </main>
    <dialog v-if="changing" ref="credentials" class="panel credentials" aria-labelledby="change-title"
            @cancel.prevent="!busy && credentials.close()" @close="changing = false">
      <form @submit.prevent="submitCredentials">
        <h2 id="change-title" class="dialog-title"><KeyRound :size="21" aria-hidden="true" />修改管理员密码</h2>
        <p>保存后，所有管理员会话都需要重新登录。</p>
        <label>当前密码<input name="current" type="password" autocomplete="current-password" required></label>
        <label>新密码<input name="next" type="password" placeholder="至少 8 个字符" autocomplete="new-password" required minlength="8"></label>
        <label>确认新密码<input name="confirmation" type="password" autocomplete="new-password" required></label>
        <p v-if="changeError" class="error" role="alert">{{ changeError }}</p>
        <div class="actions">
          <button type="button" class="secondary" :disabled="busy" @click="credentials.close()">取消</button>
          <button type="submit" class="primary" :disabled="busy">保存新密码</button>
        </div>
      </form>
    </dialog>
    <ProfileDialog v-if="editor" :editor="editor" :busy="busy" :disabled="locked"
      :warning="warning" @cancel="reset" @submit="submitProfile" />
  </template>
</template>
