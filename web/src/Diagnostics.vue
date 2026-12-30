<script setup>
import { inject, computed } from 'vue'
import { states, when } from './fleet.js'
const f = inject('fleet')
const reports = computed(() => f.data.jobs.filter(j=>j.kind==='diagnose' && (!f.picked.length || f.selected.includes(j.device))))
</script>
<template>
  <div class="fleet-row">
    <button class="primary" :disabled="f.busy || !f.picked.length" @click="f.queue('diagnose')">诊断选中的 {{ f.picked.length }} 台终端</button>
    <button class="secondary" @click="f.go('终端管理')">选择终端</button>
  </div>
  <p v-if="!reports.length">暂无诊断报告</p>
  <div class="fleet-grid">
    <section v-for="job in reports" :key="job.id" class="panel">
      <h2>{{ job.name }} · {{ states[job.state] }}</h2><small>{{ when(job.created) }}</small><pre>{{ job.detail }}</pre>
    </section>
  </div>
</template>
