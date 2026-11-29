import { resolve } from 'node:path'
import { defineConfig } from 'vitest/config'
import { loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const customerBuild = mode === 'customer'
  const backendProxy = {
    target: 'http://127.0.0.1:8000',
    changeOrigin: true,
  }

  return {
    base: customerBuild ? '/static/customer/' : env.VITE_BASE_PATH || '/',
    plugins: [react()],
    server: {
      proxy: {
        '/api': backendProxy,
        '/cuenta': backendProxy,
        '/manage': backendProxy,
        '/static': backendProxy,
      },
    },
    build: customerBuild
      ? {
          outDir: '../api/static/customer',
          emptyOutDir: true,
          manifest: true,
          rollupOptions: {
            input: resolve(process.cwd(), 'src/main.tsx'),
          },
        }
      : undefined,
    test: {
      environment: 'node',
    },
  }
})
