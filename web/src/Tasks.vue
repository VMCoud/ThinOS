<script setup>
import { computed, inject, ref } from 'vue'
import { taskSummary, states, when, labels } from './fleet.js'
const f = inject('fleet')
const filter = ref('')
const query = ref('')
const selectedOnly = ref(false)
const jobs = computed(() => f.data.jobs.filter(j =>
  (!filter.value || j.state === filter.value) &&
  (!selectedOnly.value || f.selected.includes(j.device)) &&
  [j.name, labels[j.kind], j.id].join(' ').toLowerCase().includes(query.value.trim().toLowerCase())))
const totals = computed(() => taskSummary(jobs.value))
const queued = computed(() => jobs.value.filter(job => job.state === 'queued').map(job => job.id))
function cancelQueued() {
  if (confirm('取消当前筛选结果中的 ' + queued.value.length + ' 个排队任务？')) {
    f.send({action:'cancel', ids:queued.value})
  }
}
</script>
<template>
  <section class="panel">
    <div class="fleet-row"><h2>最近 500 项任务</h2>
      <select v-model="filter"><option value="">全部状态</option><option v-for="(name,k) in states" :key="k" :value="k">{{ name }}</option></select>
    </div>
    <div class="fleet-row">
      <input v-model="query" placeholder="搜索终端、操作或任务 ID">
      <label><input type="checkbox" v-model="selectedOnly">仅已选终端</label>
      <button v-if="f.write" :disabled="!queued.length || f.busy" class="secondary" @click="cancelQueued">取消筛选内排队任务 · {{ queued.length }}</button>
    </div>
    <p>共 {{ jobs.length }} 项　已完成 {{ totals.done }}　等待或执行中 {{ totals.pending }}　需关注 {{ totals.attention }}</p>
    <div class="scroll"><table>
      <thead><tr><th>终端</th><th>操作</th><th>计划执行</th><th>到期</th><th>状态</th><th>结果</th></tr></thead>
      <tbody><tr v-for="job in jobs" :key="job.id">
        <td>{{ job.name }}</td><td>{{ labels[job.kind] }}<small v-if="job.plan">自动计划</small></td><td>{{ when(job.due) }}</td><td>{{ when(job.expires) }}</td>
        <td><b :data-state="job.state">{{ states[job.state] }}</b></td>
        <td><button class="secondary" v-if="f.write && job.state==='queued'" @click="f.send({action:'cancel',ids:[job.id]})">取消</button>
          <pre v-else-if="job.kind==='inventory' && job.state==='done'">设备清单已更新</pre>
          <pre v-else>{{ job.detail || '—' }}</pre></td>
      </tr></tbody>
    </table></div>
    <p v-if="!jobs.length">暂无任务</p>
  </section>
</template>
