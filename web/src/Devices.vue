<script setup>
import { inject, computed, ref } from 'vue'
import { operations, rollout, status, when } from './fleet.js'
import DeviceDetail from './DeviceDetail.vue'
const f = inject('fleet')
const search = ref('')
const team = ref(null)
const filter = ref('')
const kind = ref('refresh')
const value = ref(50)
const focus = ref('')
const code = ref('')
const groups = computed(() => [...new Set(f.data.devices.map(d => d.team))].sort())
const devices = computed(() => f.data.devices.filter(d =>
  (team.value === null || team.value === d.team) && (!filter.value || status(d,f.data.now) === filter.value) &&
  [d.name,d.id,d.team,...Object.values(d.info || {})].join(' ').toLowerCase().includes(search.value.trim().toLowerCase())))
const active = computed(() => devices.value.filter(d => d.state === 'active').map(d => d.id))
const preview = computed(() => {
  try {
    const { batch, interval, onlineOnly } = f.schedule
    const plan = rollout(f.picked, f.data.now, batch, interval, onlineOnly && kind.value !== 'wake')
    return plan.devices.length + ' 台 · ' + Math.ceil(plan.devices.length / batch) +
      ' 批 · 末批延后 ' + plan.delay + ' 秒'
  } catch (e) { return e.message }
})
const detail = computed(() => f.data.devices.find(d => d.id === focus.value))
async function invite() {
  const result = await f.send({ action: 'invite' })
  if (result) code.value = result.code
}
function group() {
  const name = prompt('分组名称，留空移至未分组')
  if (name !== null) f.send({ action: 'group', ids: f.selected, name: name.trim() })
}
function remove(d) {
  if (confirm('确认移除并撤销终端「' + d.name + '」的凭据？')) f.send({ action: 'remove', ids: [d.id] })
}
</script>

<template>
  <section class="panel">
    <div class="fleet-row">
      <input v-model="search" placeholder="搜索名称、IP、MAC 或序列号">
      <select v-model="team" aria-label="设备分组"><option :value="null">全部分组</option>
        <option v-for="g in groups" :key="g" :value="g">{{ g || '未分组' }}</option>
      </select>
      <select v-model="filter" aria-label="状态"><option value="">全部状态</option>
        <option v-for="s in ['在线','待审批','离线','等待桌面']" :key="s">{{ s }}</option>
      </select>
      <button v-if="f.manage" class="primary" :disabled="f.busy" @click="invite">生成注册码</button>
    </div>
    <p v-if="code">一次有效，15 分钟内在终端的「设备设置 → 集中管理」中输入。<code>{{ code }}</code></p>
    <div class="fleet-row">
      <button class="secondary" :disabled="!active.length" @click="f.selected = active">选中筛选结果</button>
      <button class="secondary" @click="f.selected = []">清空</button>
      <button class="secondary" :disabled="!f.picked.length" v-if="f.manage" @click="group">调整分组</button>
      <template v-if="f.write">
      <select v-model="kind" aria-label="远程操作"><option v-for="(title,k) in operations" :key="k" :value="k">{{ title }}</option></select>
      <input v-if="kind==='volume'" v-model.number="value" type="number" min="0" max="100" aria-label="音量">
      <button class="primary" :disabled="!f.picked.length || f.busy" @click="f.queue(kind,{value})">执行 · {{ f.picked.length }} 台</button>
      </template>
    </div>
    <fieldset v-if="f.write && f.picked.length" class="rollout">
      <legend>分批执行</legend>
      <div class="fleet-row">
        <label>每批台数<input type="number" min="1" max="500" v-model.number="f.schedule.batch"></label>
        <label>间隔（秒）<input type="number" min="0" max="86400" v-model.number="f.schedule.interval"></label>
        <label><input type="checkbox" v-model="f.schedule.onlineOnly">仅在线设备</label>
        <b>{{ preview }}</b>
      </div>
      <small>本次登录期间适用于远程操作、诊断、模板和策略。唤醒包含离线设备，升级另设批次。</small>
      <details><summary>核对已选终端 · {{ f.picked.length }} 台</summary>
        <div v-for="d in f.picked" :key="d.id">{{ d.name }} · {{ d.team || '未分组' }} · {{ status(d,f.data.now) }}</div>
      </details>
    </fieldset>
    <div class="scroll">
      <table><thead><tr><th>终端名称</th><th>分组</th><th>IP 地址</th><th>状态</th><th>会话</th><th>版本</th><th>最后心跳</th><th>操作</th></tr></thead>
        <tbody><tr v-for="d in devices" :key="d.id">
          <td><label><input v-model="f.selected" type="checkbox" :value="d.id" :disabled="d.state!=='active'">{{ d.name }}</label></td>
          <td>{{ d.team || '未分组' }}</td><td>{{ d.info?.IP || '—' }}</td>
          <td><b :data-state="status(d,f.data.now)">{{ status(d,f.data.now) }}</b></td>
          <td>{{ d.info?.会话 || '—' }}</td><td>{{ d.info?.版本 || '—' }}</td><td>{{ when(d.seen) }}</td>
          <td><div class="fleet-row">
            <button v-if="f.manage && d.state==='pending'" class="primary" @click="f.send({action:'approve',ids:[d.id]})">批准</button>
            <button v-else class="secondary" @click="focus = d.id">详情</button>
            <button v-if="f.manage" class="danger" @click="remove(d)">移除</button>
          </div></td>
        </tr></tbody>
      </table>
    </div>
    <p v-if="!devices.length">没有匹配的终端</p>
  </section>
  <DeviceDetail v-if="detail" :device="detail" @close="focus = ''" />
</template>
