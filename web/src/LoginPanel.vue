<script setup>
import { ref } from 'vue'
import { ArrowRight, CircleAlert, Eye, EyeOff, UserRound, KeyRound, LoaderCircle, LockKeyhole } from '@lucide/vue'

defineProps({ busy: Boolean, error: String, fleet: Boolean })
const emit = defineEmits(['login'])
const username = ref('admin')
const input = ref(null)
const visible = ref(false)

function submit() {
  const value = input.value.value
  input.value.value = ''
  visible.value = false
  emit('login', { username: username.value.trim(), password: value })
}
</script>

<template>
  <main class="login-page">
    <section class="login-panel panel">
      <div class="brand"><img src="/favicon.svg" alt="" width="60" height="60">ThinOS</div>
      <h1>管理员登录</h1>
      <p>{{ fleet ? '登录 ThinOS 集中管理中心' : '管理此设备的远程桌面和启动设置' }}</p>
      <form @submit.prevent="submit">
        <label for="account">用户名</label>
        <div class="login-field">
          <UserRound :size="19" aria-hidden="true" />
          <input id="account" v-model="username" required maxlength="128" :readonly="busy"
                 autocomplete="username" autocapitalize="off" spellcheck="false" placeholder="输入用户名">
        </div>
        <label for="secret">密码</label>
        <div class="login-field">
          <KeyRound :size="19" aria-hidden="true" />
          <input id="secret" ref="input" :type="visible ? 'text' : 'password'" required
                 :readonly="busy" autocomplete="current-password" autocapitalize="off" spellcheck="false"
                 placeholder="输入管理员密码" aria-describedby="session-hint">
          <button type="button" class="icon-button" :aria-label="visible ? '隐藏密码' : '显示密码'"
                  @click="visible = !visible">
            <component :is="visible ? EyeOff : Eye" :size="19" />
          </button>
        </div>
        <p v-if="error" role="alert" class="error"><CircleAlert :size="16" />{{ error }}</p>
        <button type="submit" class="primary" :disabled="busy">
          <LoaderCircle v-if="busy" class="spin" :size="19" />
          {{ busy ? '正在登录…' : '登录' }}
          <ArrowRight v-if="!busy" :size="18" />
        </button>
      </form>
      <p id="session-hint"><LockKeyhole :size="14" />刷新页面或退出后需重新登录</p>
    </section>
  </main>
</template>
