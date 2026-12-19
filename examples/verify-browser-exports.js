#!/usr/bin/env node
"use strict";
const fs=require('node:fs'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const {parseCSV,assess,reviewDraw}=require('../core');
try{
 const [csv,reportFile,reviewFile]=process.argv.slice(2);
 if(!csv||!reportFile||!reviewFile||process.argv.length!==5)throw Error('Usage: node examples/verify-browser-exports.js INPUT.csv shiftlab-report.json review-ids.json');
 const text=fs.readFileSync(csv,'utf8').replace(/^\uFEFF/,'');
 const hash=crypto.createHash('sha256').update(text,'utf8').digest('hex');
 const report=JSON.parse(fs.readFileSync(reportFile,'utf8')),review=JSON.parse(fs.readFileSync(reviewFile,'utf8'));
 const {summary,pending}=assess(parseCSV(text),Object.fromEntries(Object.entries(report.columns).map(([key,value])=>[key,value??''])),report.floor);
 assert.deepEqual(report,{...summary,datasetSha256:hash},'Browser report differs from independently computed local report.');
 assert.deepEqual(review,reviewDraw(pending,review.metadata.requested,review.metadata.seed,hash,summary.columns),'Browser review differs from deterministic local replay.');
 console.log('PASS: report, SHA-256 fingerprint, column mapping, and seeded review IDs match.');
}catch(e){console.error(e.message);process.exitCode=1;}
