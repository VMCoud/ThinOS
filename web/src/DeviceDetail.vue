<script setup>
import { inject } from 'vue'
import RemoteDevices from './RemoteDevices.vue'
import { when } from './fleet.js'
const props = defineProps({ device: Object })
defineEmits(['close'])
const f = inject('fleet')
function rename() {
  const name = prompt('终端名称', props.device.name)
  if (name) f.send({ action: 'rename', ids: [props.device.id], name })
}
</script>
<template>
  <section class="panel">
    <div class="fleet-row"><h2>{{ device.name }}</h2>
      <button class="secondary" v-if="f.write" @click="rename">重命名</button>
      <button class="primary" v-if="f.write" @click="f.queue('diagnose',{},[device])">运行诊断</button>
      <button class="secondary" @click="$emit('close')">关闭详情</button>
    </div>
    <small>{{ device.id }}</small>
    <div class="fleet-grid"><div v-for="(v,k) in device.info" :key="k"><small>{{ k }}</small>{{ v }}</div></div>
    <RemoteDevices v-if="f.write" :key="device.id" :device="device" />
    <h2 v-if="f.write">配置历史 · 当前版本 {{ device.config?.revision || '—' }}</h2>
    <div v-for="h in f.data.history.filter(h=>h.device===device.id)" :key="h.id" class="fleet-line">
      <span>版本 {{ h.config.revision }} · {{ h.config.profiles.length }} 个桌面 · {{ when(h.created) }}</span>
      <button class="secondary" @click="f.queue('config',{config:h.config},[device])">恢复此版本</button>
    </div>
  </section>
</template>
