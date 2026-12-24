import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { target: ['chrome87', 'safari14'], assetsInlineLimit: 0 },
  server: { proxy: { '/api': 'http://localhost:8000' } },
})
