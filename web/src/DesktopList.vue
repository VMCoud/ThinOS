<script setup>
import { ArrowDown, ArrowUp, Pencil, Plus, Star, Trash2, UserRound } from '@lucide/vue'
import { PROFILE_LIMIT } from './config.js'

defineProps({ config: { type: Object, required: true }, disabled: Boolean })
defineEmits(['add', 'edit', 'remove', 'move', 'set-default'])
</script>

<template>
  <section class="library" aria-labelledby="desktop-heading">
    <div class="section-heading">
      <h1 id="desktop-heading">远程桌面</h1>
      <span class="count" :aria-label="'共 ' + config.profiles.length + ' 个桌面，最多 32 个'">
        {{ config.profiles.length }} / {{ PROFILE_LIMIT }}
      </span>
      <button v-if="config.profiles.length" class="primary" @click="$emit('add')"
              :disabled="disabled || config.profiles.length >= PROFILE_LIMIT">
        <Plus :size="18" />添加桌面
      </button>
    </div>

    <div v-if="!config.profiles.length" class="empty panel">
      <div class="illustration"><img src="./display.svg" alt=""></div>
      <h2>还没有远程桌面</h2>
      <p>添加桌面后，即可在 ThinOS 设备上发起连接。</p>
      <button class="primary" :disabled="disabled" @click="$emit('add')"><Plus :size="18" />添加桌面</button>
    </div>

    <ol v-else class="panel desktop-list">
      <li v-for="(profile, index) in config.profiles" :key="profile.id">
        <img src="./display.svg" alt="">
        <div class="details">
          <div class="desktop-name">
            <h2 dir="auto">{{ profile.name }}</h2>
            <span v-if="profile.id === config.defaultId" class="badge">默认</span>
          </div>
          <div class="endpoint">
            <span class="protocol">{{ profile.moonlight ? 'Moonlight' : 'RDP' }}</span>
            <bdi>{{ profile.moonlight ? profile.host : profile.host + ':' + profile.port }}</bdi>
          </div>
          <div v-if="profile.moonlight" class="account"><bdi>{{ profile.moonlight.app }}</bdi>
            {{ profile.moonlight.width }}×{{ profile.moonlight.height }} · {{ profile.moonlight.fps }} FPS
          </div>
          <div v-else class="account"><UserRound :size="14" /><bdi>{{ profile.domain ? profile.domain + '\\' : '' }}{{ profile.username }}</bdi></div>
        </div>
        <div class="tools" role="group" :aria-label="profile.name + ' 的操作'">
          <button class="icon-button" :class="{ favorite: profile.id === config.defaultId }"
                  :title="profile.id === config.defaultId ? '默认桌面' : '设为默认'"
                  :aria-label="profile.id === config.defaultId ? '默认桌面' : '设为默认'"
                  :disabled="disabled || profile.id === config.defaultId" @click="$emit('set-default', profile)">
            <Star :size="18" :fill="profile.id === config.defaultId ? 'currentColor' : 'none'" />
          </button>
          <button class="icon-button" aria-label="上移" title="上移" :disabled="disabled || !index"
                  @click="$emit('move', index, -1)"><ArrowUp :size="18" /></button>
          <button class="icon-button" aria-label="下移" title="下移"
                  :disabled="disabled || index === config.profiles.length - 1"
                  @click="$emit('move', index, 1)"><ArrowDown :size="18" /></button>
          <button class="icon-button" aria-label="编辑" title="编辑" :disabled="disabled"
                  @click="$emit('edit', profile)"><Pencil :size="17" /></button>
          <button class="icon-button remove" aria-label="删除" title="删除" :disabled="disabled"
                  @click="$emit('remove', profile)"><Trash2 :size="17" /></button>
        </div>
      </li>
    </ol>
  </section>
</template>
