#!/usr/bin/env node
"use strict";
// Reconstruct two portable CSV snapshots from archived binary predictions and
// outcomes. No model retraining, network requests, or fabricated predictions.
const fs=require('node:fs'),path=require('node:path'),zlib=require('node:zlib'),crypto=require('node:crypto');
const metadata=require('./replay/metadata.json');
function generate(destination){
 const dir=path.resolve(destination||path.join(__dirname,'generated'));
 fs.mkdirSync(dir,{recursive:true});
 const pairs=zlib.gunzipSync(fs.readFileSync(path.join(__dirname,'replay/pairs.bin.gz')));
 if(pairs.length!==metadata.total||crypto.createHash('sha256').update(pairs).digest('hex')!==metadata.sha256UncompressedPairs)throw Error('Replay data integrity check failed.');
 if(metadata.groups.reduce((s,g)=>s+g.total,0)!==pairs.length)throw Error('Replay group counts are invalid.');
 const pendingPath=path.join(dir,'million-pending.csv'),fullPath=path.join(dir,'million-resolved.csv');
 if(fs.existsSync(pendingPath)||fs.existsSync(fullPath))throw Error('Output already exists; choose a new output folder.');
 let index=0,pendingChunk='id,prediction,actual,group\n',fullChunk=pendingChunk,pendingFd,fullFd;
 try{
  // Exclusive creation avoids replacing existing files, even after the check.
  pendingFd=fs.openSync(pendingPath,'wx');fullFd=fs.openSync(fullPath,'wx');
  const flush=()=>{fs.writeFileSync(pendingFd,pendingChunk);fs.writeFileSync(fullFd,fullChunk);pendingChunk=fullChunk='';};
  for(const {group,total} of metadata.groups){
   for(let i=0;i<total;i++){
    const pair=pairs[index++];if(pair>3)throw Error('Invalid replay class pair.');
    const pred=pair>>1,actual=pair&1,id='r'+String(index).padStart(7,'0');
    pendingChunk+=id+','+pred+','+(index%5===0?'':actual)+','+group+'\n';
    fullChunk+=id+','+pred+','+actual+','+group+'\n';
    if(index%8192===0)flush();
   }
  }
  flush();
 }catch(error){
  // Only remove outputs created by this invocation.
  if(pendingFd!==undefined){fs.closeSync(pendingFd);pendingFd=undefined;fs.unlinkSync(pendingPath);}
  if(fullFd!==undefined){fs.closeSync(fullFd);fullFd=undefined;fs.unlinkSync(fullPath);}
  throw error;
 }finally{
  if(pendingFd!==undefined)fs.closeSync(pendingFd);
  if(fullFd!==undefined)fs.closeSync(fullFd);
 }
 return {pendingPath,fullPath};
}
if(require.main===module){
 try{console.log(JSON.stringify(generate(process.argv[2]),null,2));}
 catch(error){console.error(error.message);process.exitCode=1;}
}
module.exports={generate};
