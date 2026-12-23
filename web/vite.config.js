import { defineConfig } from 'vite'
import tailwindcss from '@tailwindcss/vite'
export default defineConfig({
  base:'./',
  plugins:[tailwindcss()],
  server:{proxy:{'/api':'http://127.0.0.1:8000'}},
  build:{
    assetsDir:'dashboard-assets',
    assetsInlineLimit:55000,
    rolldownOptions:{
      output:{codeSplitting:{groups:[
        {name:'charts',test:/node_modules\/(recharts|d3-|victory-vendor|@reduxjs|redux)/},
        {name:'react',test:/node_modules\/(react|react-dom|scheduler)\//},
      ]}},
      onwarn(warn,defaultHandler){if(warn.code!=='MODULE_LEVEL_DIRECTIVE') defaultHandler(warn)}
    }
  }
})
