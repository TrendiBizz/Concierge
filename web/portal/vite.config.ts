import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  base: '/studio/',
  plugins: [react()],
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            {name: 'studio-ui', test: /src\/(icons|installPrompt|celebrate|locales\/en)\./},
            {name: 'theme', test: /node_modules\/@astryxdesign\/theme-neutral/},
            {name: 'commands', test: /node_modules\/(cmdk|@radix-ui|@floating-ui|vaul)\//},
            {name: 'display', test: /node_modules\/(sonner|qrcode-generator|@number-flow|number-flow)\//},
            {name: 'react-runtime', test: /node_modules\/(react|react-dom|scheduler)\//},
          ],
        },
      },
    },
  },
})
