<script setup>
import { inject, reactive } from 'vue'
const f = inject('fleet')
const labels = {
  "devicePolicy": {
    "wifi": "连接 Wi-Fi",
    "network": "管理网络、网卡和 IP",
    "audio": "扬声器和音量",
    "microphone": "麦克风",
    "display": "显示设置",
    "bluetooth": "蓝牙",
    "input": "鼠标和键盘",
    "idle": "自动息屏",
    "shutdown": "关机",
    "reboot": "重启",
    "suspend": "挂起",
    "hibernate": "休眠"
  },
  "securityPolicy": {
    "scrcpy": "Android 投屏与控制",
    "peripherals": "查看外部设备",
    "storage": "使用 USB 存储",
    "printing": "管理本机打印机",
    "preview": "预览本机摄像头",
    "hardware": "查看硬件信息",
    "monitor": "查看性能监控",
    "clipboard": "共享 RDP 剪贴板",
    "files": "RDP 文件传输",
    "microphone": "重定向麦克风",
    "printer": "重定向打印机",
    "camera": "重定向 USB 摄像头",
    "usb": "重定向指定 USB 外设"
  }
}
const initial = { devicePolicy: ['wifi','audio','microphone','display','shutdown','reboot'],
  securityPolicy: ['hardware','monitor','clipboard','peripherals','scrcpy'] }
const policy = reactive({})
function load(config) {
  for (const key in labels) {
    policy[key] = Object.fromEntries(Object.keys(labels[key]).map(k =>
      [k, config?.[key]?.[k] ?? initial[key].includes(k)]))
  }
}
load(f.picked[0]?.config)
function send() {
  const config = { revision: 1, defaultId: '', delay: 5, profiles: [], autoConnect: false, ...policy }
  f.queue('policy', { config })
}
</script>
<template>
  <div class="fleet-row">
    <button class="secondary" @click="load(null)">初始权限</button>
    <button v-if="f.picked[0]?.config" class="secondary" @click="load(f.picked[0].config)">读取 {{ f.picked[0].name }}</button>
    <button class="primary" :disabled="!f.picked.length || f.busy" @click="send">下发至 {{ f.picked.length }} 台</button>
  </div>
  <div class="fleet-grid">
    <section class="panel" v-for="(items, key) in labels" :key="key">
      <h2>{{ key==='devicePolicy' ? '用户权限' : '安全策略' }}</h2>
      <label v-for="(title,k) in items" :key="k" class="toggle-line">{{ title }}
        <input v-model="policy[key][k]" type="checkbox" role="switch" class="switch">
      </label>
    </section>
  </div>
</template>
