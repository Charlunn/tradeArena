// Execute the production async reader with controlled response ordering.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('static/manage.js','utf8');
const read=source.slice(source.indexOf('  async function loadDecisionReport(){'),source.indexOf("  $('decision-panel').ontoggle="));
const report=id=>({summary:{total:1,by_controller:{},expert_annotations:0},subjects:[],recent:[{id,controller:'human',kind:'orders',intent:{},outcome:{accepted:true}}]});
function fixture(){
 const replies=[],nodes=new Map();
 const ctx={decisionReadSerial:0,decisionReport:null,selectedDecisionId:null,evidenceDecisionId:null,isLeaving:()=>false,safe:x=>String(x??''),assessmentOutcome:()=>'',encodeURIComponent,
  api:()=>new Promise(resolve=>replies.push(resolve)), $:id=>{if(!nodes.has(id))nodes.set(id,{value:id==='decision-room'?'room-one':'',innerHTML:'',hidden:true});return nodes.get(id);}};
 vm.createContext(ctx);vm.runInContext(read,ctx);return {ctx,replies,nodes};
}
test('a completed refresh keeps the selected immutable evidence visible',async()=>{
 const {ctx,replies}=fixture();const pending=ctx.loadDecisionReport();
 ctx.selectedDecisionId='selected';ctx.evidenceDecisionId='selected';ctx.$('decision-evidence').hidden=false;
 replies[0](report('selected'));await pending;
 assert.equal(ctx.$('decision-evidence').hidden,false);assert.equal(ctx.selectedDecisionId,'selected');
});
test('a late older report cannot replace the latest result or hide its selection',async()=>{
 const {ctx,replies}=fixture();const old=ctx.loadDecisionReport(),current=ctx.loadDecisionReport();
 replies[1](report('latest'));await current;ctx.selectedDecisionId='latest';ctx.evidenceDecisionId='latest';ctx.$('decision-evidence').hidden=false;
 replies[0](report('old'));await old;
 assert.equal(ctx.decisionReport.recent[0].id,'latest');assert.equal(ctx.$('decision-evidence').hidden,false);
});
test('a latest report without the selected record closes stale evidence',async()=>{
 const {ctx,replies}=fixture();ctx.selectedDecisionId='old';ctx.evidenceDecisionId='old';ctx.$('decision-evidence').hidden=false;
 const pending=ctx.loadDecisionReport();replies[0](report('different-room-or-filter'));await pending;
 assert.equal(ctx.$('decision-evidence').hidden,true);assert.equal(ctx.selectedDecisionId,null);
});

test('annotation selection cannot keep evidence for a different missing record',async()=>{
 const {ctx,replies}=fixture();ctx.selectedDecisionId='annotation';ctx.evidenceDecisionId='missing';ctx.$('decision-evidence').hidden=false;
 const pending=ctx.loadDecisionReport();replies[0](report('annotation'));await pending;
 assert.equal(ctx.$('decision-evidence').hidden,true);assert.equal(ctx.evidenceDecisionId,null);assert.equal(ctx.selectedDecisionId,'annotation');
});
