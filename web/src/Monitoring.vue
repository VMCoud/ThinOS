<script setup>
import { computed, inject, ref, watch } from 'vue'
const f = inject('fleet')
const devices = computed(() => f.data.devices.filter(d=>d.state==='active'))
const selected = ref(f.picked[0]?.id || devices.value[0]?.id)
const device = computed(() => devices.value.find(d=>d.id===selected.value))
const samples = ref([])
const error = ref('')
const units = { CPU:'%', 内存占用:'%', 系统盘占用:'%', 温度:' °C', 下载:' Mbps', 上传:' Mbps' }
watch([selected, () => f.data.now], async ([id], [previous], cleanup) => {
  if (id!==previous) samples.value = []
  if (!id) return
  let stale = false
  cleanup(() => { stale = true })
  try {
    const data = await f.trends(id)
    if (!stale) {
      samples.value = data.reverse()
      error.value = ''
    }
  } catch { if (!stale) error.value = '采样读取失败' }
}, { immediate:true })
const charts = computed(() => Object.entries(units).map(([key,unit]) => {
  const values = samples.value.filter(s=>Number.isFinite(s.sample[key]))
  const max = Math.max(unit===' Mbps'?1:100,...values.map(s=>s.sample[key]))
  const points = values.map(s=>[(s.at-f.data.now+3600)/9,96-90*s.sample[key]/max])
  return { key, unit, max, points:points.join(' '), last:points.at(-1), value:values.at(-1)?.sample[key] }
}))
</script>
<template>
  <div class="fleet-row">
    <select v-model="selected" aria-label="监控终端"><option v-for="d in devices" :value="d.id" :key="d.id">{{ d.name }}</option></select>
    <span>{{ device?.info?.会话 || '等待桌面' }}</span><small>最近 60 分钟 · {{ samples.length }} 次采样</small>
  </div>
  <p v-if="error">{{ error }}</p>
  <div class="fleet-grid">
    <section class="panel" v-for="c in charts" :key="c.key">
      <h2>{{ c.key }}</h2><strong>{{ c.value == null ? '—' : c.value+c.unit }}</strong>
      <svg v-if="c.last" viewBox="0 0 400 100" role="img" :aria-label="c.key+'趋势'">
        <path d="M0 6H400 M0 51H400 M0 96H400" stroke="var(--rule)" />
        <polyline :points="c.points" fill="none" stroke="var(--accent)" stroke-width="2" />
        <circle :cx="c.last[0]" :cy="c.last[1]" r="3" fill="var(--accent)" />
      </svg>
      <small>{{ c.last ? '纵轴 0 – '+c.max+c.unit : '等待终端采样' }}</small>
    </section>
  </div>
</template>
