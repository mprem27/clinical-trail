import {readdirSync} from 'node:fs';
import {join} from 'node:path';
import {spawnSync} from 'node:child_process';
function find(dir){
 return readdirSync(dir,{withFileTypes:true}).flatMap(entry=>{
   const path=join(dir,entry.name);
   return entry.isDirectory()?find(path):entry.name.endsWith('.test.mjs')?[path]:[];
 });
}
const files=find('src');
if(!files.length)throw new Error('No frontend tests found');
process.exitCode=spawnSync(process.execPath,['--test','--test-concurrency=3',...files],{stdio:'inherit'}).status??1;

