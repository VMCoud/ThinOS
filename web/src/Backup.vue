<script setup>
import { inject, ref } from 'vue'
import { saveBlob, restoreCommand } from './fleet.js'
const f = inject('fleet')
const file = ref(null)
const error = ref('')
function save() {
  const items = f.picked.map(({id,name,config})=>({id,name,config}))
  saveBlob(new Blob([JSON.stringify(items,null,2)],{type:'application/json'}),'thinos-config.json')
}
async function restore() {
  error.value = ''
  try {
    if (file.value.size>500*1024) throw Error('请拆分为 500 KiB 以内的文件')
    const body = restoreCommand(JSON.parse(await file.value.text()),f.data.devices)
    const names = f.data.devices.filter(d=>body.ids.includes(d.id)).map(d=>d.name)
    if (confirm('按文件内设备 ID 覆盖 '+names.length+' 台终端的桌面、启动设置及权限？\n'+names.join('、'))) f.send(body)
  } catch (e) { error.value=e.message }
}
</script>
<template>
  <section class="panel">
    <h2>终端清单</h2>
    <button class="secondary" @click="f.download('export','devices.csv')">导出设备 CSV</button>
  </section>
  <section class="panel" v-if="f.write">
    <h2>配置备份与批量恢复</h2>
    <button class="secondary" :disabled="!f.picked.length || f.picked.some(d=>!d.config)" @click="save">备份已选 {{ f.picked.length }} 台配置</button>
    <p>恢复按 JSON 文件中的设备 ID 匹配。每次最多 500 台、500 KiB。</p>
    <div class="fleet-row"><input type="file" accept=".json" @change="file=$event.target.files[0]"><button class="primary" :disabled="!file || f.busy" @click="restore">导入并恢复</button></div>
    <p role="alert">{{ error }}</p>
  </section>
  <section class="panel" v-if="f.role==='root'">
    <h2>管理中心数据库</h2>
    <p>包含账号验证信息、设备配置、日志及升级包。请将备份保存在私有目录。</p>
    <button class="secondary" :disabled="f.busy" @click="f.download('backup','fleet.db')">下载 SQLite 备份</button>
  </section>
</template>
