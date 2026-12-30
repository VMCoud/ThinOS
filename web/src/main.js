import { createApp } from 'vue'
import App from './App.vue'
import FleetApp from './FleetApp.vue'
import './style.css'

fetch('/api/mode', { cache: 'no-store' })
  .then(response => response.json())
  .then(mode => createApp(mode.fleet ? FleetApp : App).mount('#app'))
  .catch(() => { document.querySelector('#app').textContent = '加载失败，请刷新页面。' })
