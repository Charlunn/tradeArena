const fs=require('fs'),vm=require('vm');let blob;
const source=fs.readFileSync('static/room.js','utf8').split('\nconst $ =')[0];
const ctx={TextEncoder,TextDecoder,Blob,DataView,Uint8Array,Map,window:{},URL:{createObjectURL:b=>(blob=b,'blob:test'),revokeObjectURL:()=>{}},document:{createElement:()=>({click(){}})},setTimeout:()=>{}};
vm.runInNewContext(source,ctx);
ctx.window.OfficeExport.excel('数值回归',['金额','编号','字符串'],[['1,554.73','00123','=SUM(A1)'],['-16,825.08','2026-10-12','空白'],['0.039360','','—']]);
blob.arrayBuffer().then(b=>fs.writeFileSync(process.argv[2]||'/tmp/pr9-numeric-regression.xlsx',Buffer.from(b)));
