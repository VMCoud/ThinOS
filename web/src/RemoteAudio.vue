<script setup>
import { reactive } from 'vue'
const { list } = defineProps({ list: Object })
const emit = defineEmits(['run'])
const selected = reactive({ sink: list.sink[0]?.[0], source: list.source[0]?.[0] })
const levels = reactive({ sink: 50, source: 50 })
</script>
<template>
  <div v-for="(name,type) in {sink:'输出设备',source:'麦克风'}" :key="type" class="fleet-row">
    <label>{{ name }}</label>
    <template v-if="selected[type]">
      <select v-model="selected[type]" :aria-label="name"><option v-for="[id,label] in list[type]" :key="id" :value="id">{{ label }}</option></select>
      <input type="range" min="0" max="100" v-model.number="levels[type]" :aria-label="name+'音量'">
      <button class="secondary" v-for="(title,action) in {volume:'应用 '+levels[type]+'%',default:'设为默认',mute:'静音',unmute:'取消静音'}"
        :key="action" @click="emit('run','sound',{target:selected[type],action,type},levels[type])">{{ title }}</button>
    </template>
    <small v-else>未发现设备</small>
  </div>
</template>
