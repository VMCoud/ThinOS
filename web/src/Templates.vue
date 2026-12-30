<script setup>
import { inject, ref } from 'vue'
import ProfileDialog from './ProfileDialog.vue'
import StartupPanel from './StartupPanel.vue'
import { newProfile, removeProfile, settingsOf } from './config.js'
const f = inject('fleet')
const name = ref('')
const draft = ref({ revision: 1, defaultId: '', autoConnect: false, delay: 5, profiles: [] })
const editor = ref(null)
function copy(item) {
  name.value = item.name + ' 副本'
  draft.value = JSON.parse(JSON.stringify(item.config))
}
function edit(profile) {
  editor.value = { action: profile ? 'edit' : 'add', profile: profile || newProfile(), base: draft.value }
}
function apply(profile) {
  const items = draft.value.profiles
  const index = items.findIndex(p => p.id === profile.id)
  if (index < 0) items.push(profile)
  else items[index] = profile
  editor.value = null
}
function save() {
  f.send({ action: 'template', name: name.value.trim(), config: draft.value })
}
</script>
<template>
  <div class="fleet-grid">
    <section class="panel">
      <h2>编辑模板</h2>
      <input v-model="name" placeholder="模板名称" maxlength="64">
      <button v-if="f.picked[0]?.config" class="secondary" @click="copy(f.picked[0])">复制自 {{ f.picked[0].name }}</button>
      <div v-for="p in draft.profiles" :key="p.id" class="fleet-line">
        <span>{{ p.name }}<small>{{ p.moonlight ? 'Moonlight' : 'RDP' }} · {{ p.host }}</small></span>
        <button class="secondary" @click="edit(p)">编辑</button>
        <button class="danger" @click="draft = removeProfile(draft,p.id)">移除</button>
      </div>
      <button class="secondary" :disabled="draft.profiles.length >= 32" @click="edit(null)">添加桌面</button>
    </section>
    <StartupPanel :value="settingsOf(draft)" :profiles="draft.profiles" dirty :busy="f.busy" :disabled="!name.trim() || f.busy"
      @update="Object.assign(draft,$event)" @save="save" @reset="name=''; draft={ revision:1, profiles:[], defaultId:'', autoConnect:false, delay:5 }" />
  </div>
  <section class="panel">
    <h2>已保存模板</h2>
    <p>下发完整模板将替换桌面、启动设置和权限。空白模板使用初始权限。</p>
    <div v-for="t in f.data.templates" :key="t.id" class="fleet-line">
      <span>{{ t.name }} · {{ t.config.profiles.length }} 个桌面</span>
      <button class="secondary" @click="copy(t)">复制</button>
      <button class="primary" :disabled="!f.picked.length || f.busy" @click="f.queue('config',{config:t.config})">下发至 {{ f.picked.length }} 台</button>
    </div>
  </section>
  <ProfileDialog v-if="editor" :editor="editor" @submit="apply" @cancel="editor=null" />
</template>
