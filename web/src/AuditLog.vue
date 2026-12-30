<script setup>
import { inject, ref, computed } from 'vue'
import { labels, when } from './fleet.js'
const f = inject('fleet')
const query = ref('')
const rows = computed(()=>f.data.audit.filter(a=>[a.actor,a.action,labels[a.action],a.target,target(a.target)].join(' ').toLowerCase().includes(query.value.toLowerCase())))
function target(text) {
  return text.split(',').map(id=>f.data.devices.find(d=>d.id===id)?.name || id).join('、')
}
</script>
<template>
  <section class="panel">
    <h2>最近 300 条操作记录</h2>
    <div class="fleet-row">
      <input v-model.trim="query" placeholder="搜索操作人、操作或目标">
      <button class="secondary" @click="f.download('export?kind=audit','audit.csv')">导出全部 CSV</button>
    </div>
    <p v-if="!rows.length">暂无记录</p>
    <div class="fleet-line" v-for="item in rows" :key="item.id">
      <span>{{ item.actor }} · {{ labels[item.action] || item.action }} · {{ target(item.target) || '管理中心' }}</span><small>{{ when(item.at) }}</small>
    </div>
  </section>
</template>
