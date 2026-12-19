const test=require('node:test'),assert=require('node:assert/strict');
const {parseCSV,assess,sample}=require('../core');
const log=s=>parseCSV('prediction,actual\n'+s);
test('partial outcomes can reverse apparent success',()=>{
 const r=assess(log('a,a\na,\na,'),{},.8).summary.overall;
 assert.equal(r.accuracy,1);assert.equal(r.lower,1/3);assert.equal(r.upper,1);assert.equal(r.status,'Unresolved');
});
test('zero labels',()=>assert.equal(assess(log('a,')).summary.overall.accuracy,null));
test('known failure',()=>assert.equal(assess(log('a,b\nb,'),{},.51).summary.overall.status,'Below target'));
test('equality passes',()=>assert.equal(assess(log('a,a\nb,'),{},.5).summary.overall.status,'Meets target'));
test('multiclass',()=>{
 const r=assess(log('a,a\nb,a\nc,c')).summary;
 assert.equal(r.majority,2/3);assert.equal(r.balanced,.75);assert.equal(r.perClass[1].recall,null);
});
test('quoted fields and UTF8',()=>assert.deepEqual(parseCSV('\uFEFFa,b\r\n"x,1","x""y\n2"').rows,[['x,1','x"y\n2']]));
test('invalid CSV',()=>{for(const s of ['a,a\n1,2','a,b\n1','a,b\n1,"oops'])assert.throws(()=>parseCSV(s));});
test('unique IDs',()=>assert.throws(()=>assess(parseCSV('id,prediction,actual\n1,a,a\n1,b,b'))));
test('mapping, grouping and arbitrary strings',()=>{
 const r=assess(parseCSV('a,b,c\n0,0,__proto__\n1,0,other'),{prediction:'a',actual:'b',group:'c'});
 assert.equal(r.summary.groups.length,2);assert.equal(r.summary.overall.correct,1);
});
test('missing predictions and bad target',()=>{assert.throws(()=>assess(log(',1')));assert.throws(()=>assess(log('a,b'),{},2));});
test('review excludes known and samples without replacement',()=>{
 const r=assess(log('a,a\nb,\nc,')).pending;
 assert.equal(new Set(sample(r,9).map(x=>x.record)).size,2);assert.equal(sample(r,1,()=>0)[0].record,2);
});
test('bounds over all ways to complete labels',()=>{
 for(let n=1;n<18;n++) for(let known=0;known<=n;known++)for(let hits=0;hits<=known;hits++){
 const s=assess(log('a,a\n'.repeat(hits)+'a,b\n'.repeat(known-hits)+'a,\n'.repeat(n-known))).summary.overall;
 for(let h=0;h<=n-known;h++)assert.ok((hits+h)/n>=s.lower&&(hits+h)/n<=s.upper);
 }
});
