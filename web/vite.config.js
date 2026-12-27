import {defineConfig} from 'vite'
import vue from '@vitejs/plugin-vue'
import {arenaData} from './arena-data.js'

export default defineConfig({
  plugins: [vue(),arenaData()],
  build:{rollupOptions:{input:['index.html','arena.html']}},
  server: {
    strictPort: true,
    port: 18742,
    proxy: { '/api': process.env.CLIMBHUB_GATEWAY || 'http://127.0.0.1:18740' }
  }
})
