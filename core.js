"use strict";
// CSV values stay strings. Empty truth means pending. No inference from confidence.
const DEFAULT_FLOOR = 0.8;
const SCHEMA_VERSION = "1";
const REVIEW_ALGORITHM = "mulberry32-fisher-yates-rejection-v1";

function parseCSV(text) {
  if(typeof text !== 'string') throw Error("CSV input must be text.");
  const rows=[], sourceLines=[];
  let row=[], field="", quoted=false, closed=false, line=1, startLine=1;
  text=text.replace(/^\uFEFF/,"");
  for(let i=0;i<=text.length;i++){
    const c=text[i]??"\n";
    if(quoted){
      if(i===text.length)throw Error("Unclosed quoted field at source line "+startLine+".");
      if(c==='"'){
        if(text[i+1]==='"'){field+='"';i++;}
        else{quoted=false;closed=true;}
      }else{
        field+=c;
        if(c==='\n'||(c==='\r'&&text[i+1]!=='\n'))line++;
      }
    }else if(c===','||c==='\n'||c==='\r'){
      row.push(field.trim());field="";closed=false;
      if(c!==','){
        if(row.length>1||row[0]){rows.push(row);sourceLines.push(startLine);}
        row=[];
        if(c==='\r'&&text[i+1]==='\n')i++;
        line++;startLine=line;
      }
    }else if(closed){
      if(c!==' '&&c!=='\t')throw Error("Unexpected character after a closing quote at source line "+line+".");
    }else if(c==='"'){
      if(!/^[ \t]*$/.test(field))throw Error("Unexpected quote in an unquoted field at source line "+line+".");
      field="";quoted=true;
    }else field+=c;
  }
  if(rows.length<2)throw Error("Include a header and at least one prediction.");
  const header=rows.shift();sourceLines.shift();
  if(header.includes("")||new Set(header).size!==header.length)throw Error("Use unique, nonempty column names.");
  rows.forEach((r,i)=>{if(r.length!==header.length)throw Error("Wrong column count in data record "+(i+1)+" (source line "+sourceLines[i]+").");});
  return {header,rows,sourceLines};
}
function parseTargetPercent(value){
  if(typeof value!=='string'||!/^\d+(?:\.\d*)?$|^\.\d+$/.test(value.trim()))throw Error("Enter a numeric accuracy target between 0 and 100%.");
  const n=Number(value);
  if(!Number.isFinite(n)||n<0||n>100)throw Error("Choose a target between 0 and 100%.");
  return n/100;
}
function parseWhole(value,label,{min=0,max=Number.MAX_SAFE_INTEGER}={}){
  if(typeof value!=='string'||!/^\d+$/.test(value.trim()))throw Error(label+" must be a whole number from "+min+" to "+max+".");
  const n=Number(value);
  if(!Number.isSafeInteger(n)||n<min||n>max)throw Error(label+" must be a whole number from "+min+" to "+max+".");
  return n;
}
// Find the smallest integer correct count that passes exactly the same comparison
// as the status test. Avoid floating-point overshoot in ceil(floor * total).
function requiredCorrect(total,floor){
  let lo=0,hi=total;
  while(lo<hi){const mid=lo+Math.floor((hi-lo)/2);if(mid/total>=floor)hi=mid;else lo=mid+1;}
  return lo;
}
function assess(data,cols={},floor=DEFAULT_FLOOR){
  if(!Number.isFinite(floor)||floor<0||floor>1)throw Error("Choose a target between 0 and 100%.");
  if(!data||!Array.isArray(data.header)||!Array.isArray(data.rows)||!data.rows.length)throw Error("Include a header and at least one prediction.");
  const names=['prediction','actual','group','id'].map((k,i)=>cols[k]??(i<2||data.header.includes(k)?k:""));
  const used=names.filter(Boolean);
  if(new Set(used).size!==used.length)throw Error("Use a different column for each role.");
  const [p,t,g,id]=names.map(n=>n===""?-1:data.header.indexOf(n));
  if(p<0||t<0||used.some(n=>!data.header.includes(n)))throw Error("Select valid columns for predictions and outcomes.");
  const count=()=>({total:0,known:0,correct:0});
  const all=count(),groups=new Map(),classes=new Map(),pending=[],ids=new Set();
  function cls(k){if(!classes.has(k))classes.set(k,{actual:0,predicted:0,hits:0});return classes.get(k);}
  data.rows.forEach((r,i)=>{
    const sourceLine=data.sourceLines?.[i]??null;
    const where=" in data record "+(i+1)+(sourceLine===null?"":" (source line "+sourceLine+")");
    if(!Array.isArray(r)||r.length!==data.header.length)throw Error("Wrong column count"+where);
    if(!r[p])throw Error("Missing prediction"+where);
    if(id>=0){
      if(!r[id]||ids.has(r[id]))throw Error("Missing or duplicate ID"+where);
      ids.add(r[id]);
    }
    const key=r[g]||"";
    if(!groups.has(key))groups.set(key,count());
    for(const c of [all,groups.get(key)]){
      c.total++;
      if(r[t]){c.known++;if(r[p]===r[t])c.correct++;}
    }
    if(!r[t])pending.push({record:i+1,sourceLine,id:id>=0?r[id]:null});
    else{
      cls(r[t]).actual++;cls(r[p]).predicted++;
      if(r[p]===r[t])cls(r[t]).hits++;
    }
  });
  function finish(c){
    const pending=c.total-c.known,lower=c.correct/c.total,upper=(c.correct+pending)/c.total;
    const targetCorrect=requiredCorrect(c.total,floor);
    const correctNeeded=Math.max(0,targetCorrect-c.correct);
    const incorrectNeeded=Math.max(0,c.correct+pending-targetCorrect+1);
    return {...c,pending,coverage:c.known/c.total,accuracy:c.known?c.correct/c.known:null,lower,upper,
      status:lower>=floor?"Meets target":upper<floor?"Below target":"Unresolved",
      targetCorrect,additionalCorrectNeeded:correctNeeded<=pending?correctNeeded:null,
      additionalIncorrectNeeded:incorrectNeeded<=pending?incorrectNeeded:null,
      pendingAccuracyRequired:pending&&correctNeeded<=pending?correctNeeded/pending:null};
  }
  const perClass=Array.from(classes,([label,c])=>({label,...c,recall:c.actual?c.hits/c.actual:null,precision:c.predicted?c.hits/c.predicted:null}));
  const recalls=perClass.filter(c=>c.actual);
  const summary={schemaVersion:SCHEMA_VERSION,floor,columns:Object.fromEntries(['prediction','actual','group','id'].map((k,i)=>[k,names[i]||null])),overall:finish(all),groups:g<0?[]:Array.from(groups,([group,c])=>({group,...finish(c)})),
    perClass,majority:all.known?recalls.reduce((a,c)=>Math.max(a,c.actual),0)/all.known:null,
    balanced:recalls.length?recalls.reduce((a,c)=>a+c.recall,0)/recalls.length:null};
  return {summary,pending};
}
// Uniform partial Fisher-Yates over unresolved records, with injectable randomness.
function draw(pending,n,index){
  if(!Number.isSafeInteger(n)||n<1)throw Error("Enter a positive whole number.");
  const pool=pending.slice(),limit=Math.min(n,pool.length);
  for(let i=0;i<limit;i++){
    const j=i+index(pool.length-i);
    [pool[i],pool[j]]=[pool[j],pool[i]];
  }
  return pool.slice(0,limit);
}
function sample(pending,n,random=Math.random){return draw(pending,n,bound=>Math.floor(random()*bound));}
function seededSample(pending,n,seed){
  if(!Number.isInteger(seed)||seed<0||seed>0xffffffff)throw Error("Seed must be a whole number from 0 to 4294967295.");
  let state=seed>>>0;
  function next(){
    state=(state+0x6D2B79F5)>>>0;
    let t=state;
    t=Math.imul(t^(t>>>15),t|1);
    t^=t+Math.imul(t^(t>>>7),t|61);
    return (t^(t>>>14))>>>0;
  }
  // Reject the tail to avoid modulo bias in converting uint32 draws to indices.
  return draw(pending,n,bound=>{
    const cutoff=Math.floor(0x100000000/bound)*bound;
    let x;do{x=next();}while(x>=cutoff);
    return x%bound;
  });
}
function reviewDraw(pending,n,seed,datasetSha256,columns){
  if(!/^[0-9a-f]{64}$/.test(datasetSha256))throw Error("A SHA-256 dataset fingerprint is required.");
  const records=seededSample(pending,n,seed);
  return {schemaVersion:SCHEMA_VERSION,metadata:{algorithm:REVIEW_ALGORITHM,seed,datasetSha256,columns,requested:n,selected:records.length,pending:pending.length},records};
}
if(typeof module!=='undefined')module.exports={DEFAULT_FLOOR,SCHEMA_VERSION,REVIEW_ALGORITHM,assess,parseCSV,parseTargetPercent,parseWhole,sample,seededSample,reviewDraw};
