import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const target = 'http://127.0.0.1:8765'

export default defineConfig({
  plugins: [vue()],
  server: {
    proxy: {
      '/api': {
        target,
        changeOrigin: true,
        configure(proxy) {
          // Go checks both Host and Origin. Translate only same-origin local requests.
          proxy.on('proxyReq', (outgoing, req) => {
            const { host, origin } = req.headers
            if (/^(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/.test(host) && origin === 'http://' + host) {
              outgoing.setHeader('Origin', target)
            }
          })
        },
      },
    },
  },
})
