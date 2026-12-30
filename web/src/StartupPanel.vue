<script setup>
import { ChevronDown, Power, LoaderCircle } from '@lucide/vue'
import { DELAYS, withDefault } from './config.js'

defineProps({
  value: { type: Object, required: true },
  profiles: { type: Array, required: true },
  dirty: Boolean,
  disabled: Boolean,
  busy: Boolean,
})
defineEmits(['update', 'save', 'reset'])
</script>

<template>
  <form id="startup" class="panel startup" @submit.prevent="$emit('save')">
    <h2><span class="category-icon"><Power :size="16" aria-hidden="true" /></span>启动设置</h2>
    <div class="startup-fields">
      <label for="default">默认桌面</label>
      <div class="select-box">
        <select id="default" :value="value.defaultId" :disabled="disabled || !profiles.length"
                @change="$emit('update', withDefault(value, $event.target.value))">
          <option value="">不指定</option>
          <option v-for="p in profiles" :key="p.id" :value="p.id">{{ p.name }}</option>
        </select>
        <ChevronDown :size="16" aria-hidden="true" />
      </div>
      <label class="toggle-line" for="auto">
        启动时自动连接
        <input id="auto" class="switch" type="checkbox" role="switch" :checked="value.autoConnect"
               :disabled="disabled || !value.defaultId"
               @change="$emit('update', { ...value, autoConnect: $event.target.checked })">
      </label>
      <p v-if="profiles.find(p => p.id === value.defaultId)?.moonlight" class="hint">请先在终端配对，倒计时结束后会直接串流。</p>
      <p v-else class="hint">{{ value.defaultId ? '连接密码需在设备上输入。' : '请先选择默认桌面，再开启自动连接。' }}</p>
      <label for="delay">连接倒计时</label>
      <div class="select-box">
        <select id="delay" :value="value.delay" :disabled="disabled || !value.autoConnect"
                @change="$emit('update', { ...value, delay: Number($event.target.value) })">
          <option v-for="d in DELAYS" :key="d" :value="d">{{ d ? d + ' 秒' : '立即连接' }}</option>
        </select>
        <ChevronDown :size="16" aria-hidden="true" />
      </div>
      <slot />
      <div class="actions">
        <button v-if="dirty" type="button" class="secondary" :disabled="busy" @click="$emit('reset')">取消</button>
        <button type="submit" :class="dirty ? 'primary' : 'secondary'" :disabled="disabled || !dirty">
          <LoaderCircle v-if="busy && dirty" class="spin" :size="16" />
          {{ busy && dirty ? '正在保存…' : '保存设置' }}
        </button>
      </div>
    </div>
  </form>
</template>
