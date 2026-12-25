const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'), vm=require('node:vm');
const htmlPath=require('node:path').resolve(__dirname,'../ShiftLab-Monitor.html');
class Element {
  constructor(){this.children=[];this.style={};this.value='';}
  append(...elements){this.children.push(...elements);}
  replaceChildren(...items){this.children=items;this.textContent='';}
  insertRow(){const row=new Element();this.append(row);return row;}
  add(o){this.append(o);}
  setAttribute(k,v){this[k]=v;}
}
test('built HTML logic with a simulated DOM',()=>{
 const html=fs.readFileSync(htmlPath,'utf8');
 const nodes=Object.fromEntries(Array.from(html.matchAll(/ id="([^"]+)"/g),m=>[m[1],new Element()]));
 nodes.target.value='80';
 const document={getElementById:k=>nodes[k],createElement:()=>new Element()};
 const ctx=vm.createContext({document,Option:class{}});
 vm.runInContext(html.split('<script>')[1].split('</script>')[0],ctx);
 nodes.demo.onclick();
 assert.equal(nodes.report.hidden,false);
 assert.match(nodes.status.textContent,/Unresolved/);
 assert.equal(nodes.groups.children[0].children.length,4);
 nodes.target.value='60';nodes.controls.onchange();
 assert.match(nodes.status.textContent,/Meets target/);
 nodes.clear.onclick();assert.ok(nodes.report.hidden);
 ctx.loadCSV('pred,truth\ncat,cat\ndog,dog','example');
 assert.equal(nodes.report.hidden,true);
 nodes.pred.value='pred';nodes.truth.value='truth';nodes.confirmMapping.onclick();
 assert.match(nodes.range.textContent,/100.00%/);
 ctx.loadCSV('id,id\n1,2','bad');assert.ok(nodes.report.hidden);
 nodes.pred.value='id';nodes.truth.value='id';nodes.confirmMapping.onclick();assert.ok(nodes.error.textContent);
});

test('embedded browser export uses matching seed, fingerprint and CLI schema',async()=>{
 const {createHash,webcrypto}=require('node:crypto');
 const {reviewDraw,assess,parseCSV}=require('../core');
 const text='id,prediction,actual,group\n\na,a,,red\nb,b,b,blue\nc,b,,blue';
 const html=fs.readFileSync(htmlPath,'utf8');
 const nodes=Object.fromEntries(Array.from(html.matchAll(/ id="([^"]+)"/g),m=>[m[1],new Element()]));
 nodes.target.value='80';nodes.n.value='2';nodes.seed.value='42';
 const downloaded=[];let blob;
 const document={getElementById:k=>nodes[k],body:new Element(),createElement:tag=>{
  const e=new Element();if(tag==='a'){e.click=()=>downloaded.push(blob);e.remove=()=>{};}return e;
 }};
 const ctx=vm.createContext({document,Option:class{},crypto:webcrypto,TextEncoder,Uint8Array,Blob,
  URL:{createObjectURL:b=>(blob=b,'blob:test'),revokeObjectURL:()=>{}},setTimeout:()=>{}});
 vm.runInContext(html.split('<script>')[1].split('</script>')[0],ctx);
 ctx.loadCSV(text,'fixture.csv');nodes.seed.value='42';
 await nodes.sample.onclick();await nodes.save.onclick();
 const draw=JSON.parse(await downloaded[0].text()),report=JSON.parse(await downloaded[1].text());
 const {summary,pending}=assess(parseCSV(text));
 const hash=createHash('sha256').update(text).digest('hex');
 assert.deepEqual(draw,reviewDraw(pending,2,42,hash,summary.columns));
 assert.deepEqual(report,{...summary,datasetSha256:hash});
});