import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    host: 'localhost',
    port: 3000,
    strictPort: true,
    proxy: {
      '/api/identity': {
        target: 'http://127.0.0.1:8001',
        rewrite: (path) => path.replace('/api/identity/', '/api'),
      },
      '/api/curriculum': {
        target: 'http://127.0.0.1:8002',
        rewrite: (path) => path.replace('/api/curriculum/', '/api'),
      },
      '/api/learner': {
        target: 'http://127.0.0.1:8003',
        rewrite: (path) => path.replace('/api/learner/', '/api'),
      },
      '/api/orchestration': {
        target: 'http://127.0.0.1:8006',
        rewrite: (path) => path.replace('/api/orchestration', '/api'),
      },
      '/api/assessment': {
        target: 'http://127.0.0.1:8005',
        rewrite: (path) => path.replace('/api/assessment/', '/api'),
      },
    },
  },
})