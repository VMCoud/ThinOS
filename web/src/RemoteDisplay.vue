<script setup>
import { ref, computed } from 'vue'
const { list } = defineProps({ list: Object })
const emit = defineEmits(['run'])
const index = ref(0)
const rotate = ref('normal')
const relative = ref('')
const other = ref('')
const screens = computed(() => [...new Set(list.modes.map(m=>m[0]))].filter(n=>n!==list.modes[index.value][0]))
function apply() {
  const [target,size,rate] = list.modes[index.value]
  emit('run','display',{target,size,rate,rotate:rotate.value,relative:relative.value,other:other.value})
}
</script>
<template>
  <p>试用后需在 45 秒内确认保留。</p>
  <div class="fleet-row" v-if="list.modes.length">
    <select v-model="index" aria-label="显示模式" @change="relative=other=''">
      <option v-for="(mode,i) in list.modes" :key="i" :value="i">{{ mode[3] }}</option>
    </select>
    <select v-model="rotate" aria-label="旋转"><option v-for="(name,id) in {normal:'正常',left:'向左',right:'向右',inverted:'倒置'}" :key="id" :value="id">{{ name }}</option></select>
    <template v-if="screens.length">
      <select v-model="relative" aria-label="排列"><option value="">保持位置</option>
        <option v-for="(name,id) in {'right-of':'右侧','left-of':'左侧',above:'上方',below:'下方','same-as':'镜像'}" :key="id" :value="id">{{ name }}</option></select>
      <select v-if="relative" v-model="other" aria-label="参考屏"><option v-for="name in screens" :key="name">{{ name }}</option></select>
    </template>
    <button class="primary" :disabled="!!relative && !other" @click="apply">试用显示</button>
  </div>
  <small v-else>未发现活动显示器</small>
</template>
