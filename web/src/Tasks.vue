<script setup>
import { inject, ref } from 'vue'
import { states, when, labels } from './fleet.js'
const f = inject('fleet')
const filter = ref('')
</script>
<template>
  <section class="panel">
    <div class="fleet-row"><h2>最近 500 项任务</h2>
      <select v-model="filter"><option value="">全部状态</option><option v-for="(name,k) in states" :key="k" :value="k">{{ name }}</option></select>
    </div>
    <div class="scroll"><table>
      <thead><tr><th>终端</th><th>操作</th><th>计划执行</th><th>到期</th><th>状态</th><th>结果</th></tr></thead>
      <tbody><tr v-for="job in f.data.jobs.filter(j=>!filter || j.state===filter)" :key="job.id">
        <td>{{ job.name }}</td><td>{{ labels[job.kind] }}<small v-if="job.plan">自动计划</small></td><td>{{ when(job.due) }}</td><td>{{ when(job.expires) }}</td>
        <td><b :data-state="job.state">{{ states[job.state] }}</b></td>
        <td><button class="secondary" v-if="f.write && job.state==='queued'" @click="f.send({action:'cancel',ids:[job.id]})">取消</button>
          <pre v-else-if="job.kind==='inventory' && job.state==='done'">设备清单已更新</pre>
          <pre v-else>{{ job.detail || '—' }}</pre></td>
      </tr></tbody>
    </table></div>
    <p v-if="!f.data.jobs.length">暂无任务</p>
  </section>
</template>
