<script setup>
import { computed, inject } from 'vue'
import { status, states, when, labels } from './fleet.js'
const f = inject('fleet')
const counts = computed(() => {
  const stats = { 全部终端: f.data.devices.length, 在线: 0, 离线: 0, 待审批: 0, 等待桌面: 0 }
  for (const device of f.data.devices) stats[status(device, f.data.now)]++
  return stats
})
const groups = computed(() => {
  const result = new Map()
  for (const d of f.data.devices) {
    const key = d.team || '未分组'
    const group = result.get(key) || { name: key, total: 0, online: 0 }
    group.total++
    if (status(d, f.data.now) === '在线') group.online++
    result.set(key, group)
  }
  return [...result.values()]
})
</script>

<template>
  <div class="metrics">
    <button v-for="(count, title) in counts" :key="title" class="panel" @click="f.go('终端管理')">
      <small>{{ title }}</small><strong>{{ count }}</strong>
    </button>
  </div>
  <button class="secondary" v-if="f.data.alerts.some(a=>!a.ended)" @click="f.go('告警中心')">
    当前告警 · {{ f.data.alerts.filter(a=>!a.ended).length }}
  </button>
  <div class="fleet-grid">
    <section class="panel">
      <h2>分组在线率</h2>
      <p v-if="!groups.length">在终端管理中生成一次性注册码，连接第一台终端。</p>
      <div v-for="team in groups" :key="team.name" class="fleet-line">
        <span>{{ team.name }}</span><progress :max="team.total" :value="team.online" />
        <small>{{ team.online }} / {{ team.total }} 台</small>
      </div>
      <button class="primary" @click="f.go('终端管理')">管理终端</button>
    </section>
    <section class="panel">
      <h2>最近任务</h2>
      <p v-if="!f.data.jobs.length">暂无任务</p>
      <div v-for="j in f.data.jobs.slice(0,6)" :key="j.id" class="fleet-line">
        <span>{{ j.name }} · {{ labels[j.kind] }}<small>{{ when(j.created) }}</small></span>
        <b :data-state="j.state">{{ states[j.state] }}</b>
      </div>
      <button class="secondary" @click="f.go('任务队列')">查看任务</button>
    </section>
  </div>
</template>
