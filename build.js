const fs=require('node:fs'),path=require('node:path');
const read=f=>fs.readFileSync(path.join(__dirname,f),'utf8').replace(/^\uFEFF/,'');
const html=read('template.html').replace('/*LICENSE*/',()=>read('LICENSE').trimEnd()).replace('/*CORE*/',()=>read('core.js')).replace('/*EXAMPLE*/',()=>JSON.stringify(read('examples/tickets.csv')).replaceAll('<','\\u003c'));
const output=path.join(__dirname,'ShiftLab-Monitor.html');
if(process.argv.includes('--check')){
  if(!fs.existsSync(output)||fs.readFileSync(output,'utf8')!==html){
    console.error("Generated HTML is stale. Run node build.js and commit the result.");process.exitCode=1;
  }else console.log("Generated HTML is current.");
}else fs.writeFileSync(output,html);
