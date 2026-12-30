<script setup>
import { inject, ref } from 'vue'
import { roles } from './fleet.js'
const f = inject('fleet')
const name = ref('')
const team = ref('')
const role = ref('reader')
const password = ref('')
function save() {
  if (f.data.users.some(u=>u.name===name.value) && !confirm('重置现有用户的密码与授权，并使旧会话失效？')) return
  f.send({action:'user',name:name.value,role:role.value,team:team.value,password:password.value})
  password.value = ''
}
function remove(user) {
  if (confirm('删除用户 '+user.name+'？')) f.send({action:'deleteUser',name:user.name})
}
</script>
<template>
  <div class="fleet-grid">
    <section class="panel"><h2>添加或重置账号</h2>
      <form @submit.prevent="save">
        <label>用户名<input v-model.trim="name" required maxlength="64"></label>
        <label>新密码<input type="password" v-model="password" autocomplete="new-password" minlength="8" required></label>
        <label>角色<select v-model="role"><option v-for="(label,id) in roles" :key="id" :value="id">{{ label }}</option></select></label>
        <label v-if="role==='group'">授权分组<input required v-model.trim="team" list="teams">
          <datalist id="teams"><option v-for="g in new Set(f.data.devices.map(d=>d.team))" :key="g">{{ g }}</option></datalist></label>
        <button class="primary" :disabled="f.busy">保存账号</button>
      </form>
    </section>
    <section class="panel"><h2>附加账号</h2>
      <p v-if="!f.data.users.length">暂无附加账号</p>
      <div class="fleet-line" v-for="u in f.data.users" :key="u.name">
        <span>{{ u.name }}<small>{{ roles[u.role] }} {{ u.team }}</small></span>
        <button class="secondary" @click="name=u.name;role=u.role;team=u.team;password=''">重置</button>
        <button class="danger" @click="remove(u)">删除</button>
      </div>
    </section>
  </div>
</template>
