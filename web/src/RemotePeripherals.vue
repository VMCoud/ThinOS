<script setup>
defineProps({ list: Object })
const emit = defineEmits(['run'])
</script>
<template>
  <h3>USB 与存储</h3>
  <p>{{ list.usb.join('、') || '未发现设备' }}</p>
  <div class="fleet-line" v-for="[target,name,mounted] in list.storage" :key="target">
    <span>{{ name }}</span>
    <button class="secondary" @click="emit('run','storage',{target,action:mounted?'unmount':'mount'})">{{ mounted?'安全卸载':'挂载' }}</button>
  </div>
  <h3>蓝牙 · {{ list.bluetooth.length }}</h3>
  <div class="fleet-line" v-for="[target,name] in list.bluetooth" :key="target">
    <span>{{ name }} · {{ target }}</span>
    <button class="secondary" @click="emit('run','bluetooth',{target,action:'connect'})">连接</button>
    <button class="secondary" @click="emit('run','bluetooth',{target,action:'disconnect'})">断开</button>
  </div>
  <h3>打印队列 · {{ list.printer.length }}</h3>
  <div class="fleet-line" v-for="target in list.printer" :key="target">
    <span>{{ target }}</span>
    <button class="secondary" @click="emit('run','printer',{target,action:'default'})">设为默认</button>
    <button class="secondary" @click="emit('run','printer',{target,action:'test'})">打印测试页</button>
  </div>
</template>
