const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {spawnSync}=require('node:child_process');
const {generate}=require('../examples/generate-million');
const metadata=require('../examples/replay/metadata.json');
const savedPending=require('../examples/million-pending-report.json'),savedFull=require('../examples/million-resolved-report.json');
const root=path.resolve(__dirname,'..');
function cli(file,...args){
 const r=spawnSync(process.execPath,[path.join(root,'cli.js'),file,'80',...args],{encoding:'utf8',timeout:120000});
 assert.ifError(r.error);assert.equal(r.stderr,'');
 return {status:r.status,report:JSON.parse(r.stdout)};
}
test('million-row real-prediction replay, pending sampling and complete reconciliation',{timeout:180000},()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'shiftlab-million-'));
 try{
  const {pendingPath,fullPath}=generate(dir);
  assert.throws(()=>generate(dir),/already exists/);
  const partial=cli(pendingPath,'25','42'),complete=cli(fullPath);
  assert.equal(partial.status,3);assert.equal(complete.status,2);
  assert.deepEqual(partial.report,savedPending);
  assert.deepEqual(complete.report,savedFull);
  const p=partial.report.overall,f=complete.report.overall;
  assert.equal(p.total,metadata.total);assert.equal(f.total,p.total);
  assert.equal(p.pending,metadata.expected.pending);
  assert.equal(p.known,metadata.expected.labelled);
  assert.equal(p.correct,metadata.expected.confirmedCorrect);
  assert.equal(f.correct,metadata.expected.fullCorrect);
  assert.equal(f.accuracy,metadata.expected.archivedFullAccuracy);
  assert.equal(f.pending,0);assert.ok(p.lower<=f.accuracy&&f.accuracy<=p.upper);
  assert.equal(partial.report.groups.length,24);
  for(let i=0;i<complete.report.groups.length;i++){
   const a=partial.report.groups[i],b=complete.report.groups[i];
   assert.equal(a.group,b.group);assert.equal(a.total,b.total);
   assert.ok(a.lower<=b.accuracy&&b.accuracy<=a.upper);
  }
  const ids=partial.report.review;
  assert.equal(ids.length,25);assert.equal(new Set(ids.map(r=>r.id)).size,25);
  for(const r of ids){assert.equal(r.record%5,0);assert.equal(r.sourceLine,r.record+1);assert.equal(r.id,'r'+String(r.record).padStart(7,'0'));}
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
});
