import {mkdtempSync,cpSync,writeFileSync,rmSync,realpathSync} from 'node:fs';
import {tmpdir,homedir} from 'node:os';
import {join,resolve} from 'node:path';
import {spawn} from 'node:child_process';
import {createServer} from 'node:net';
export default async () => {
 for(const port of [8037,49373]) await new Promise<void>((ok,fail)=>{const s=createServer();s.once('error',fail);s.listen(port,'127.0.0.1',()=>s.close(()=>ok()));});
 const root=realpathSync(mkdtempSync(join(tmpdir(),'m3-demo-owned-')));
 const store=join(root,'store');
 cpSync(join(homedir(),'.advancedWeather/m3'),store,{recursive:true});
 writeFileSync(join(root,'owner'),'m3-demo');
 process.env.M3_DEMO_STORE=store;
 const cwd=resolve(__dirname,'../../../../..');
 const children=[spawn('python3.14',['poc/map/run.py','--port','8037'],{cwd,env:{...process.env,M3_STORE:store},stdio:'inherit'}),spawn('npm',['run','dev','--prefix','poc/map/web','--','--config','../e2e/m3/demo/vite.config.mjs','--port','49373','--strictPort'],{cwd,stdio:'inherit',detached:true})];
 const cleanup=()=>{for(const [i,p] of children.entries()){try{i?process.kill(-p.pid!,'SIGTERM'):p.kill('SIGTERM');}catch{}}rmSync(root,{recursive:true,force:true});};
 try {
  for(const port of [8037,49373]){let ready=false;for(let i=0;i<120;i++){try{if((await fetch(`http://127.0.0.1:${port}`)).ok){ready=true;break;}}catch{}await new Promise(r=>setTimeout(r,500));}if(!ready)throw Error('Local server failed to start');}
 } catch(e){cleanup();throw e;}
 return cleanup;
};
