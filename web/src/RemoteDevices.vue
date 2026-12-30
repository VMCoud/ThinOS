<script setup>
import { computed, inject, onUnmounted, ref } from 'vue'
import RemoteNetwork from './RemoteNetwork.vue'
import RemoteAudio from './RemoteAudio.vue'
import RemoteDisplay from './RemoteDisplay.vue'
import RemotePeripherals from './RemotePeripherals.vue'
import { states, when, labels } from './fleet.js'
const props = defineProps({ device: Object })
const f = inject('fleet')
const tabs = { 网络: RemoteNetwork, 声音: RemoteAudio, 显示: RemoteDisplay, 外设: RemotePeripherals }
const tab = ref('网络')
const jobs = computed(() => f.data.jobs.filter(j => j.device === props.device.id))
const scan = computed(() => jobs.value.find(j => j.kind === 'inventory'))
const trial = computed(() => jobs.value.find(j => j.state === 'running' && /^试用至 \d+$/.test(j.detail)))
const now = ref(Date.now())
const timer = setInterval(() => { now.value = Date.now() }, 1000)
onUnmounted(() => clearInterval(timer))
const seconds = computed(() => Math.max(0, Number(trial.value?.detail.slice(4)) - Math.floor(now.value / 1000)))
const list = computed(() => {
  if (scan.value?.state !== 'done') return null
  try {
    const v = JSON.parse(scan.value.detail)
    return Array.isArray(v?.usb) ? v : null
  } catch { return null }
})
function run(kind, params, value = 0, password = '') {
  f.queue(kind, { params, value, password, ttl: 180 }, [props.device])
}
</script>
<template>
  <div class="remote">
    <div class="fleet-row">
      <h2>远程控制</h2>
      <small v-if="scan">{{ when(scan.created) }} · {{ states[scan.state] }}</small>
      <button class="primary" :disabled="f.busy || !!trial" @click="run('inventory', {})">读取设备与扫描热点</button>
    </div>
    <p v-if="jobs[0]">{{ labels[jobs[0].kind] }} · {{ states[jobs[0].state] }}
      {{ jobs[0].kind !== 'inventory' ? jobs[0].detail : '' }}</p>
    <div v-if="trial" class="fleet-row">
      <b>{{ labels[trial.kind] }} · {{ seconds }} 秒后回退</b>
      <button class="primary" :disabled="!seconds || f.busy" @click="f.send({action:'confirm',ids:[trial.id]})">确认保留</button>
    </div>
    <template v-if="list">
      <div class="fleet-row">
        <button v-for="(_,name) in tabs" :key="name" :class="tab===name?'primary':'secondary'" @click="tab=name">{{ name }}</button>
      </div>
      <fieldset :disabled="!!trial || f.busy">
        <component :is="tabs[tab]" :key="scan.id" :list="list" @run="run" />
      </fieldset>
    </template>
  </div>
</template>
