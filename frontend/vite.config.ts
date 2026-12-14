import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// Only read the port settings needed by the dev server. Keep credentials out of the bundle.
const keys = ['NUSA_WEB_PORT', 'NUSA_API_PORT', 'NUSA_API_HOST_PORT', 'NUSA_DEV_API_URL', 'PORT', 'API_ADDRESS']
const env = { ...loadEnv('example', '..', keys), ...loadEnv('development', '..', keys) }

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: Number(env.NUSA_WEB_PORT || env.PORT),
    watch: { usePolling: true },
    proxy: {
      '^/api/': {
        target: env.NUSA_DEV_API_URL || (env.API_ADDRESS
          ? `http://${env.API_ADDRESS}`
          : `http://127.0.0.1:${env.NUSA_API_HOST_PORT || env.NUSA_API_PORT}`),
        rewrite: (path) => path.startsWith('/api/v1/') ? path : path.replace(/^\/api/, ''),
      },
    },
  },
})
