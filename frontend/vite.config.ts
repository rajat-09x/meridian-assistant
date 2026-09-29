import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const API = 'http://127.0.0.1:8000'

// `npm run dev` serves the UI on :5173 and forwards API calls to FastAPI on :8000.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(
      ['/assistant', '/customers', '/disputes', '/stats', '/health', '/docs', '/openapi.json'].map(
        (path) => [path, API],
      ),
    ),
  },
})
