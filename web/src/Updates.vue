<script setup>
import { inject, ref } from 'vue'
import { when } from './fleet.js'
const f = inject('fleet')
const batch = ref(1)
const interval = ref(300)
const file = ref(null)
</script>
<template>
  <section class="panel">
    <h2>签名升级包</h2>
    <div class="fleet-row">
      <input type="file" accept=".thinos" @change="file=$event.target.files[0]">
      <button class="secondary" :disabled="!file || f.busy" @click="f.send(file,'fleet/upload')">{{ f.busy ? '处理中…' : '上传并验签' }}</button>
    </div>
    <p>每批按终端列表顺序执行。计划时间到达后，离线终端有 24 小时接收升级。</p>
    <div class="fleet-row">
      <label>每批台数<input type="number" v-model.number="batch" min="1" max="500"></label>
      <label>批次间隔（秒）<input type="number" v-model.number="interval" min="0" max="86400"></label>
    </div>
    <div v-for="r in f.data.releases" :key="r.id" class="fleet-line">
      <span>{{ r.name }}<small>{{ when(r.created) }} · SHA256 {{ r.id }}</small></span>
      <button class="primary" :disabled="!f.picked.length || f.busy || batch<1 || interval<0" @click="f.queue('upgrade',{release:r.id,batch,interval,ttl:86400})">升级 {{ f.picked.length }} 台</button>
    </div>
    <button class="secondary" @click="f.go('任务队列')">查看升级进度</button>
  </section>
</template>
