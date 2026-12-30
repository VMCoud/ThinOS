<script setup>
import { reactive, ref } from 'vue'
const { list } = defineProps({ list: Object })
const emit = defineEmits(['run'])
const ip = reactive({ target: list.interfaces[0]?.[0] || '', action:'auto', address:'', gateway:'', dns:'' })
const radio = ref(list.interfaces[1]?.[0])
const address = ref('')
const password = ref('')
function join() {
  emit('run','wifi',{target:radio.value,address:address.value},0,password.value)
  password.value = ''
}
</script>
<template>
  <p>网络试用 45 秒。请在中心确认，超时将自动回退。</p>
  <div class="fleet-row">
    <select v-model="ip.target" aria-label="活动接口"><option v-for="nic in list.interfaces[0]" :key="nic">{{ nic }}</option></select>
    <select v-model="ip.action" aria-label="地址模式"><option value="auto">DHCP</option><option value="manual">静态 IPv4</option></select>
    <template v-if="ip.action==='manual'">
      <input v-model.trim="ip.address" placeholder="IPv4 / 前缀长度">
      <input v-model.trim="ip.gateway" placeholder="网关">
    </template>
    <input v-model.trim="ip.dns" placeholder="DNS，多个用逗号分隔">
    <button class="primary" :disabled="!ip.target" @click="emit('run','ipv4',ip)">试用网络</button>
  </div>
  <div v-if="radio" class="fleet-row">
    <select v-model="radio" aria-label="无线网卡"><option v-for="nic in list.interfaces[1]" :key="nic">{{ nic }}</option></select>
    <select v-model="address" aria-label="热点"><option value="">选择热点</option>
      <option v-for="[id,name] in list.wifi" :key="id" :value="id">{{ name }}</option></select>
    <input v-model="password" type="password" autocomplete="off" placeholder="Wi-Fi 密码">
    <button class="primary" :disabled="!address" @click="join">连接</button>
    <button class="secondary" @click="emit('run','wifiOff',{target:radio})">断开</button>
  </div>
</template>
