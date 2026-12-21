import {cp, rm} from 'node:fs/promises'
import {spawnSync} from 'node:child_process'

const result=spawnSync(process.execPath,['node_modules/vite/bin/vite.js','build'],{stdio:'inherit'})
if(result.status!==0) process.exit(result.status??1)
// Keep the Python research workbench and all research snapshots untouched.
await rm('../docs/dashboard-assets',{recursive:true,force:true})
await cp('dist/dashboard-assets','../docs/dashboard-assets',{recursive:true})
await cp('dist/index.html','../docs/index.html')
