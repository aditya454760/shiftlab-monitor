#!/usr/bin/env node
"use strict";
const fs=require('node:fs'),crypto=require('node:crypto');
const {parseCSV,assess,parseTargetPercent,parseWhole,reviewDraw}=require('./core');
try{
  const args=process.argv.slice(2),[file,threshold="80",size="0",seed]=args;
  if(!file||file==="--help"){
    console.log("node cli.js predictions.csv [target_percent] [sample_size] [seed_uint32]");
    process.exit(file?0:1);
  }
  if(args.length>4)throw Error("Too many arguments. Use --help.");
  const target=parseTargetPercent(threshold),n=parseWhole(size,"Sample size");
  if(seed!==undefined&&n===0)throw Error("Specify a positive sample size to use a review seed.");
  const seedNumber=seed===undefined?null:parseWhole(seed,"Seed",{max:0xffffffff});
  const text=fs.readFileSync(file,'utf8').replace(/^\uFEFF/,"");
  const hash=crypto.createHash('sha256').update(text,'utf8').digest('hex');
  const {summary,pending}=assess(parseCSV(text),{},target);
  summary.datasetSha256=hash;
  if(n){
    const review=reviewDraw(pending,n,seedNumber??crypto.randomBytes(4).readUInt32LE(),hash,summary.columns);
    summary.review=review.records;
    summary.reviewMetadata=review.metadata;
  }
  console.log(JSON.stringify(summary,null,2));
  process.exitCode={"Meets target":0,"Below target":2,"Unresolved":3}[summary.overall.status];
}catch(e){console.error(e.message);process.exitCode=1;}
