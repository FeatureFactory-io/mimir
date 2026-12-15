const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const { test } = require("node:test");
const code = fs.readFileSync("infra/stacks/maintenance.js","utf8").replace("import cf from 'cloudfront';","");
function edge(value) {
  const box = {cf:{kvs:()=>({exists:async()=>value!==undefined,get:async()=>value})}};
  vm.runInNewContext(code,box);
  return (uri,method="GET")=>box.handler({request:{uri,method}});
}
test("normal and probe routes",async()=>{
  assert.equal((await edge("off")("/")).uri,"/");
  assert.equal((await edge("on")("/__cutover__/probe")).uri,"/__cutover__/probe");
});
test("edge serves static notice and machine-readable maintenance without origin",async()=>{
  const web=await edge("on")("/dashboard/");
  assert.equal(web.statusCode,503);
  assert.equal((await edge("unrecognized")("/")).statusCode,503);
  assert.match(web.body,/down for an update/);
  assert.equal(web.headers["retry-after"].value,"60");
  for (const uri of ["/mcp","/api/feedback/report/","/health/"]) {
    const api=await edge("on")(uri,"POST");
    assert.deepEqual(JSON.parse(api.body),{status:"maintenance"});
    assert.equal(api.headers["cache-control"].value,"no-store");
  }
});
