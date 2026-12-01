import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const apiProxyTarget = process.env.XIAOXIE_API_PROXY_TARGET || 'http://127.0.0.1:8130'

export default defineConfig({
  plugins: [react()],
  build: {
    // ELKJS is loaded only when the Skill blueprint needs layout; keep the known lazy chunk from failing size checks.
    chunkSizeWarningLimit: 1600
  },
  server: {
    proxy: {
      '/api': apiProxyTarget,
      '/ws': {
        target: apiProxyTarget.replace(/^http/, 'ws'),
        ws: true
      }
    }
  }
})
