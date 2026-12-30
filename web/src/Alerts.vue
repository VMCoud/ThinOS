<script setup>
import { computed, inject, ref } from 'vue'
import { when } from './fleet.js'
const f = inject('fleet')
const all = ref(false)
const rows = computed(()=>f.data.alerts.filter(a=>all.value || !a.ended))
const names = { 温度:'CPU 温度 ≥ 85 °C', 系统盘占用:'系统盘占用 ≥ 90%', 离线:'心跳中断超过 20 秒' }
</script>
<template>
  <section class="panel">
    <div class="fleet-row"><h2>当前告警与历史</h2><label><input type="checkbox" v-model="all">显示已恢复</label></div>
    <div class="fleet-line" v-for="a in rows" :key="a.id">
      <span>{{ f.data.devices.find(d=>d.id===a.device)?.name || '已移除' }} · {{ names[a.kind] }}
        <small>{{ when(a.started) }} {{ a.ack && ' · 处理人 '+a.ack }}</small></span>
      <b v-if="a.ended" data-state="done">已结束 · {{ when(a.ended) }}</b>
      <button v-else-if="f.write && !a.ack" class="secondary" @click="f.send({action:'ack',ids:[a.id]})">标记已处理</button>
      <b v-else>{{ a.ack ? '已处理' : '待处理' }}</b>
    </div>
    <p v-if="!rows.length">暂无告警</p>
  </section>
</template>
