<script setup>
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { Monitor, Trash2, X } from '@lucide/vue'
import { targets, redirectOptions, parseProfile, newStream, presets, presetOptions, streamNumbers, streamSwitches, codecs, decoders } from './config.js'

const props = defineProps({ editor: Object, busy: Boolean, disabled: Boolean, warning: String })
const emit = defineEmits(['submit', 'cancel'])
const { profile, action, base } = props.editor
const deleting = action === 'remove'
const title = { add: '添加桌面', edit: '编辑桌面', remove: '删除桌面' }[action]
const fields = [
  ['name', '桌面名称', '最多 32 个字符'],
  ['host', '主机地址', 'IPv4 或英文主机名'],
  ['port', '端口', '1–65535'],
  ['username', '用户名', '远程桌面账户'],
  ['domain', '域', '选填'],
]
const dialog = ref(null)
const form = reactive({ port: 3389, username: '', domain: '', audio: true, clipboard: false, ...profile })
form.redirect = { usb: '', ...profile.redirect }
const serial = ref((form.redirect.serial ?? []).join('\n'))
const stream = reactive({ ...(profile.moonlight ?? newStream()) })
const moon = ref(!!profile.moonlight)
const preset = computed(() => Object.keys(presets).find(name =>
  Object.entries(presetOptions(name)).every(([key, value]) => stream[key] === value)) ?? '')

function choosePreset(event) {
  const name = event.target.value
  if (name) Object.assign(stream, presetOptions(name))
  errors.value = {}
}
const errors = ref({})
onMounted(() => dialog.value.showModal())

function submit() {
  if (props.disabled) return
  if (deleting) return emit('submit', profile)
  form.redirect.serial = serial.value.split('\n').map(line => line.trim()).filter(Boolean)
  const result = parseProfile({ ...form, moonlight: moon.value ? stream : undefined })
  errors.value = result.errors
  if (Object.keys(result.errors).length) {
    nextTick(() => dialog.value?.querySelector('[aria-invalid="true"]')?.focus())
    return
  }
  emit('submit', result.profile)
}
</script>

<template>
  <dialog ref="dialog" class="panel" aria-labelledby="dialog-title"
          @cancel.prevent="!busy && $emit('cancel')">
    <form autocomplete="off" @submit.prevent="submit">
      <div class="section-heading">
        <h2 id="dialog-title" class="dialog-title">
          <component :is="deleting ? Trash2 : Monitor" :class="{ destructive: deleting }" :size="21" aria-hidden="true" />
          {{ title }}
        </h2>
        <button type="button" class="icon-button" aria-label="关闭" :disabled="busy"
                @click="$emit('cancel')"><X :size="19" /></button>
      </div>
      <template v-if="deleting">
        <p>确定删除“<bdi>{{ profile.name }}</bdi>”吗？此操作无法撤销。</p>
        <p v-if="base.defaultId === profile.id">删除后将清除默认桌面并关闭自动连接。</p>
      </template>
      <template v-else>
        <label class="protocol-field">连接协议
          <select id="protocol" v-model="moon" :disabled="busy" @change="errors = {}">
            <option :value="false">FreeRDP</option>
            <option :value="true">Moonlight</option>
          </select>
        </label>
        <div class="fields">
          <label v-for="[key, label, hint] in (moon ? fields.slice(0, 2) : fields)" :key="key" :class="moon ? 'name' : key">
            {{ label }}
            <input :id="key" v-model="form[key]" :placeholder="hint" :disabled="busy"
                   :inputmode="key === 'port' ? 'numeric' : 'text'" spellcheck="false"
                   :aria-invalid="!!errors[key]" :aria-describedby="errors[key] ? key + '-error' : undefined"
                   @input="delete errors[key]">
            <span v-if="errors[key]" :id="key + '-error'" class="error">{{ errors[key] }}</span>
          </label>
        </div>
        <template v-if="moon">
          <label class="stream-app">串流应用
            <input id="stream-app" v-model="stream.app" placeholder="Sunshine 应用名称" :disabled="busy"
                   :aria-invalid="!!errors.app" @input="delete errors.app">
            <span class="error" v-if="errors.app">{{ errors.app }}</span>
          </label>
          <p class="hint">首次使用请在终端管理界面选择「配对与串流设置」，完成配对并读取应用。</p>
          <label class="protocol-field">性能模式
            <select id="preset" :value="preset" :disabled="busy" @change="choosePreset">
              <option v-for="(_, name) in presets" :key="name">{{ name }}</option>
              <option value="" disabled>自定义</option>
            </select>
          </label>
          <div class="stream-grid">
            <label v-for="([title, low, high], key) in streamNumbers" :key="key">{{ title }}
              <input :id="key" v-model.number="stream[key]" type="number" :min="low" :max="high"
                     :disabled="busy" :aria-invalid="!!errors[key]" @input="delete errors[key]">
              <span v-if="errors[key]" class="error">{{ errors[key] }}</span>
            </label>
            <label>视频编码
              <select v-model="stream.codec" :disabled="busy" :aria-invalid="!!errors.codec" @change="delete errors.codec">
                <option v-for="codec in codecs" :key="codec" :value="codec">{{ codec === 'auto' ? '自动' : codec }}</option>
              </select>
              <span v-if="errors.codec" class="error">{{ errors.codec }}</span>
            </label>
            <label>解码方式
              <select v-model="stream.decoder" :disabled="busy">
                <option v-for="(name, key) in decoders" :key="key" :value="key">{{ name }}</option>
              </select>
            </label>
          </div>
          <div class="stream-grid options">
            <label v-for="(title, key) in streamSwitches" :key="key" class="toggle-line">{{ title }}
              <input v-model="stream[key]" type="checkbox" class="switch" role="switch" :disabled="busy"
                     @change="delete errors.codec">
            </label>
          </div>
        </template>
        <template v-else>
          <p class="hint">连接时在设备上输入密码，ThinOS 不保存密码。</p>
          <label class="toggle-line">播放远程音频
            <input v-model="form.audio" type="checkbox" class="switch" role="switch" :disabled="busy">
          </label>
          <label class="toggle-line">共享剪贴板
            <input v-model="form.clipboard" type="checkbox" class="switch" role="switch" :disabled="busy">
          </label>
          <details class="redirect">
            <summary>外设重定向</summary>
            <p class="hint">受终端安全策略和 FreeRDP 客户端能力限制。</p>
            <div class="stream-grid options">
              <label v-for="(title, key) in redirectOptions" :key="key" class="toggle-line">{{ title }}
                <input v-model="form.redirect[key]" type="checkbox" class="switch" role="switch" :disabled="busy">
              </label>
            </div>
            <p class="hint">留空使用默认选项。可在终端选择设备，或填写 PulseAudio 名称、CUPS 队列及摄像头标识。</p>
            <div class="stream-grid targets">
              <label v-for="([name, hint, channel], key) in targets" :key="key">{{ name }}
                <input :id="key" v-model="form.redirect[key]" :placeholder="hint" maxlength="255"
                       :disabled="busy || !(channel === 'audio' ? form.audio : form.redirect[channel])"
                       :aria-invalid="!!errors[key]" @input="delete errors[key]">
                <span v-if="errors[key]" class="error">{{ errors[key] }}</span>
              </label>
            </div>
            <label class="stream-app">指定 USB 外设
              <input id="usb" v-model="form.redirect.usb" :disabled="busy" placeholder="厂商号:产品号，留空关闭"
                     :aria-invalid="!!errors.usb" @input="delete errors.usb">
              <span v-if="errors.usb" class="error">{{ errors.usb }}</span>
            </label>
            <label class="stream-app">USB 串口
              <textarea id="serial" v-model="serial" rows="3" :disabled="busy" spellcheck="false"
                        placeholder="COM3=串口标识" :aria-invalid="!!errors.serial" @input="delete errors.serial"></textarea>
              <span v-if="errors.serial" class="error">{{ errors.serial }}</span>
            </label>
            <p class="hint">从终端「USB 串口」复制设备标识，每行填写一个映射。需允许重定向指定 USB 外设。</p>
          </details>
        </template>
      </template>
      <p v-if="warning" class="error" role="alert">{{ warning }}</p>
      <div class="actions">
        <button type="button" class="secondary" :disabled="busy" @click="$emit('cancel')">取消</button>
        <button type="submit" :class="deleting ? 'danger' : 'primary'" :disabled="disabled">
          {{ busy ? '正在提交…' : deleting ? '确认删除' : '保存桌面' }}
        </button>
      </div>
    </form>
  </dialog>
</template>
