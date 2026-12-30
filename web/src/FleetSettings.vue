<script setup>
import { inject, ref } from 'vue'
const f = inject('fleet')
const password = ref('')
const next = ref('')
async function change() {
  const result = await f.send({ password: password.value, newPassword: next.value }, 'password')
  password.value = next.value = ''
  if (result) f.logout()
}
</script>
<template>
  <section class="panel">
    <h2>管理中心地址</h2>
    <code>https://{{ f.data.host }}</code>
    <p>终端主动连接此地址，每 5 秒同步一次。超过 20 秒未收到心跳时标记为离线。</p>
    <form @submit.prevent="change">
      <h2>修改管理员密码</h2>
      <label>当前密码<input type="password" autocomplete="current-password" required v-model="password"></label>
      <label>新密码<input type="password" autocomplete="new-password" minlength="8" required v-model="next"></label>
      <button class="primary" :disabled="f.busy">保存并重新登录</button>
    </form>
  </section>
</template>
