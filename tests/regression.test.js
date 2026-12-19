const test=require('node:test'),assert=require('node:assert/strict');
const {parseCSV,assess,parseTargetPercent,parseWhole,seededSample,reviewDraw}=require('../core');
const {spawnSync}=require('node:child_process');
const {readFileSync,mkdtempSync,writeFileSync,rmSync}=require('node:fs');
const {tmpdir}=require('node:os');
const {join,resolve}=require('node:path');
const cli=(...args)=>spawnSync(process.execPath,[resolve(__dirname,'../cli.js'),...args],{encoding:'utf8'});
const demo=resolve(__dirname,'../examples/tickets.csv');
const log=s=>parseCSV('prediction,actual\n'+s);
test('library and both CLI defaults are 80%',()=>{
 assert.equal(assess(log('a,a')).summary.floor,.8);
 const r=cli(demo);assert.equal(r.status,3);assert.equal(JSON.parse(r.stdout).floor,.8);
});
test('surrounding horizontal whitespace and quoted newlines',()=>{
 const d=parseCSV('id, prediction, actual\r\n\r\n  "a,1" \t, "a\r\nb" , \r\nnext,a,a');
 assert.deepEqual(d.rows,[['a,1','a\r\nb',''],['next','a','a']]);
 assert.deepEqual(d.sourceLines,[3,5]);
 assert.deepEqual(assess(d).pending,[{record:1,sourceLine:3,id:'a,1'}]);
 for(const s of ['a,b\nfoo"x",a','a,b\n"x"foo,b','a,b\n"x\n'])assert.throws(()=>parseCSV(s));
});
test('physical lines and record numbers survive CR and blank rows',()=>{
 const d=parseCSV('prediction,actual\r\ra,\r"b\nc",\r\na,a');
 assert.deepEqual(d.sourceLines,[3,4,6]);assert.deepEqual(assess(d).pending.map(r=>[r.record,r.sourceLine]),[[1,3],[2,4]]);
});
test('invalid target rejected rather than silently converted',()=>{
 for(const t of ['',' ','NaN','Infinity','-1','101','0x50','80abc','1e2']){
   assert.throws(()=>parseTargetPercent(t));const r=cli(demo,t);assert.equal(r.status,1);assert.equal(r.stdout,'');
 }
 for(const t of ['0','100','.5','80.5',' 80 '])assert.ok(Number.isFinite(parseTargetPercent(t)));
});
test('strict sample size and seed validation',()=>{
 for(const s of ['','-1','1.2','0x2','Infinity','1e2'])assert.throws(()=>parseWhole(s,'Sample size'));
 for(const args of [['80',''],['80','-1'],['80','1','4294967296'],['80','1',''],['80','0','3']])assert.equal(cli(demo,...args).status,1);
});
test('review reproducibility and metadata',()=>{
 const d=assess(log('a,\n'.repeat(30)));const seed=42,hash='a'.repeat(64);
 const a=reviewDraw(d.pending,12,seed,hash,d.summary.columns);
 assert.deepEqual(a,reviewDraw(d.pending,12,seed,hash,d.summary.columns));
 assert.notDeepEqual(a.records,seededSample(d.pending,12,43));
 assert.equal(new Set(a.records.map(x=>x.record)).size,12);
 assert.equal(a.metadata.seed,seed);assert.equal(a.metadata.datasetSha256,hash);
 assert.equal(a.metadata.selected,12);assert.equal(a.metadata.requested,12);
 assert.equal(seededSample(d.pending,40,0).length,30);assert.throws(()=>seededSample(d.pending,5,-1));
 assert.deepEqual(reviewDraw([],3,0,hash,{}).records,[]);
});
test('CLI seeded export repeats exactly and includes fingerprint',()=>{
 const a=cli(demo,'80','2','0'),b=cli(demo,'80','2','0');
 assert.equal(a.status,3);assert.equal(a.stdout,b.stdout);
 const r=JSON.parse(a.stdout);assert.match(r.datasetSha256,/^[0-9a-f]{64}$/);
 assert.equal(r.reviewMetadata.datasetSha256,r.datasetSha256);
 assert.equal(r.reviewMetadata.seed,0);assert.equal(r.review.length,2);
 assert.ok(r.review.every(x=>x.sourceLine===x.record+1));
 const auto=JSON.parse(cli(demo,'80','2').stdout);assert.ok(Number.isInteger(auto.reviewMetadata.seed));
});
test('BOM is ignored in fingerprints; ordering changes fingerprints',()=>{
 const dir=mkdtempSync(join(tmpdir(),'shiftlab-'));
 try{
  const f=join(dir,'fixture.csv'),s='prediction,actual\na,\nb,b';
  writeFileSync(f,s);const a=JSON.parse(cli(f).stdout).datasetSha256;
  writeFileSync(f,'\uFEFF'+s);assert.equal(JSON.parse(cli(f).stdout).datasetSha256,a);
  writeFileSync(f,'prediction,actual\nb,b\na,');assert.notEqual(JSON.parse(cli(f).stdout).datasetSha256,a);
 }finally{rmSync(dir,{recursive:true,force:true});}
});
test('decision thresholds are exact and edge cases remain honest',()=>{
 const o=assess(log('a,a\n'.repeat(180)+'a,b\n'.repeat(20)+'a,\n'.repeat(800))).summary.overall;
 assert.equal(o.additionalCorrectNeeded,620);assert.equal(o.additionalIncorrectNeeded,181);assert.equal(o.pendingAccuracyRequired,.775);assert.equal(o.coverage,.2);
 for(const n of [1,2,3,7,10,100])for(const floor of [0,.07,.5,.8,1])for(let k=0;k<=n;k++){
  const o=assess(log('a,a\n'.repeat(k)+'a,\n'.repeat(n-k)),{},floor).summary.overall;
  const need=Array.from({length:n-k+1},(_,i)=>i).find(i=>(k+i)/n>=floor)??null;
  const fail=Array.from({length:n-k+1},(_,i)=>i).find(i=>(n-i)/n<floor)??null;
  assert.equal(o.additionalCorrectNeeded,need);
  assert.equal(o.additionalIncorrectNeeded,fail);
 }
 const below=assess(log('a,b\na,b'),{},.8).summary.overall;
 assert.equal(below.additionalCorrectNeeded,null);assert.equal(below.additionalIncorrectNeeded,0);assert.equal(below.pendingAccuracyRequired,null);
});
test('snapshot example transitions as more outcomes resolve',()=>{
 const early=assess(parseCSV(readFileSync(resolve(__dirname,'../examples/delayed-early.csv'),'utf8'))).summary.overall;
 const late=assess(parseCSV(readFileSync(resolve(__dirname,'../examples/delayed-late.csv'),'utf8'))).summary.overall;
 assert.equal(early.total,120);assert.equal(early.pending,96);assert.equal(early.status,'Unresolved');
 assert.equal(late.total,early.total);assert.equal(late.pending,0);assert.equal(late.status,'Below target');
 assert.ok(late.accuracy>=early.lower&&late.accuracy<=early.upper);
});
test('generated browser asset matches source exactly',()=>{
 const r=spawnSync(process.execPath,[resolve(__dirname,'../build.js'),'--check'],{encoding:'utf8'});
 assert.equal(r.status,0,r.stderr);
});
