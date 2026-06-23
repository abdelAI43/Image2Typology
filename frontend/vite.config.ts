import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Honor a harness-/env-assigned port (Vite ignores PORT by default); fall
    // back to the usual 5173 for a plain `npm run dev`. strictPort:false lets it
    // bump to the next free port instead of failing if the chosen one is taken.
    port: process.env.PORT ? Number(process.env.PORT) : 5173,
    strictPort: false,
  },
})
