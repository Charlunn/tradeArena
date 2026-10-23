const test=require('node:test'),assert=require('node:assert/strict');
const match=require('./retail_browser_response.cjs');
const response=(url,status=200)=>({url:()=>url,status:()=>status});
test('captures the actual managed retail snapshot and rejects recovering/foreign rooms',()=>{
 const actual='http://127.0.0.1:18891/api/world?view=enterprise&room_id=retailui0001&delivery_day=2026-11-03';
 assert.equal(match(response(actual)),true);
 assert.equal(match(response(actual,202)),false);
 assert.equal(match(response(actual,403)),false);
 assert.equal(match(response(actual.replace('retailui0001','anotherroom1'))),false);
});
test('a successful legacy endpoint is not the workbench request',()=>{
 assert.equal(match(response('http://127.0.0.1:18891/api/world/rooms/retailui0001?view=enterprise')),false);
});
