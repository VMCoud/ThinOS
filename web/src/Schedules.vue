<script setup>
import { computed, inject, ref } from 'vue'
import { labels, when } from './fleet.js'
const f = inject('fleet')
const groups = computed(()=>[...new Set(f.data.devices.filter(d=>d.state==='active').map(d=>d.team))])
const team = ref(groups.value[0])
const kind = ref('refresh')
const date = ref('')
const repeat = ref('once')
const retries = ref(0)
const catchup = ref(false)
const custom = ref([])
const week = ['日','一','二','三','四','五','六']
const days = computed(()=>repeat.value==='daily'?127:repeat.value==='once'?0:custom.value.reduce((v,d)=>v|(1<<d),0))
function schedule() {
  const next = Date.parse(date.value+'Z') / 1000
  if (confirm('为「'+(team.value || '未分组')+'」创建'+labels[kind.value]+'计划？执行时按当时的组成员下发。')) {
    f.send({action:'plan',next,kind:kind.value,team:team.value,days:days.value,retries:retries.value,catchup:catchup.value})
  }
}
function remove(p) {
  if (confirm('删除计划并取消尚未执行的任务？')) f.send({action:'stopPlan',name:p.id})
}
</script>
<template>
  <div class="fleet-grid">
    <section class="panel">
      <h2>创建分组计划</h2>
      <form @submit.prevent="schedule">
        <label>设备组<select v-model="team">
          <option v-for="g in groups" :key="g" :value="g">{{ g || '未分组' }}</option></select></label>
        <label>操作<select v-model="kind"><option v-for="k in ['refresh','diagnose','wake','shutdown','reboot','mute','unmute']" :key="k" :value="k">{{ labels[k] }}</option></select></label>
        <label>起始时间（UTC）<input type="datetime-local" required v-model="date"></label>
        <label>重复<select v-model="repeat"><option value="once">一次</option><option value="daily">每天</option><option value="weekly">每周指定日期</option></select></label>
        <div class="fleet-row" v-if="repeat==='weekly'"><label v-for="(day,i) in week" :key="day"><input type="checkbox" v-model="custom" :value="i">{{ day }}</label></div>
        <label>失败重试次数<input v-model.number="retries" type="number" required min="0" max="3"></label>
        <label><input type="checkbox" v-model="catchup">离线后 24 小时内补执行</label>
        <button class="primary" :disabled="team===undefined || f.busy || (repeat==='weekly' && !days)">创建计划</button>
      </form>
    </section>
    <section class="panel">
      <h2>计划列表</h2><p v-if="!f.data.plans.length">暂无计划</p>
      <div class="fleet-line" v-for="p in f.data.plans" :key="p.id">
        <span>{{ p.team || '未分组' }} · {{ labels[p.kind] }}
          <small>{{ p.next ? '下次（本地）'+when(p.next) : '已结束' }}</small>
          <small>{{ p.days ? '每周 '+week.filter((_,i)=>p.days&(1<<i)).join('、')+' UTC' : '一次' }} · 重试 {{ p.retries }} 次 · {{ p.catchup?'补执行':'按时执行' }}</small>
        </span>
        <button class="danger" @click="remove(p)">删除</button>
      </div>
      <button class="secondary" @click="f.go('任务队列')">查看执行记录</button>
    </section>
  </div>
</template>
