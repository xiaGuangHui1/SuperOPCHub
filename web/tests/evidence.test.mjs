// node --experimental-strip-types --test tests/evidence.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { expansionCard, findWithEvidence } from "../src/lib/evidence.ts";

const goal = {target:"找一起参加黑客松的伙伴", keywords:["参赛","路演"]};
const strong = "我参加了黑客松，负责路演";
const person = (id, text) => ({id, url:"https://"+id, facts:[text], verdict:"match"});
const batch = (source, ...candidates) => ({source, candidates, trace_id:source+"-receipt"});
const local = (...rows) => batch("local", ...rows);
const web = (...rows) => batch("web", ...rows);
const run = (a,b,card=goal) => findWithEvidence(card,a,async()=>b,()=>{});
const noWeb = () => { throw Error("offline"); };

test("八个无关网站也要补搜",async()=>{
  const a=local(...Array.from({length:8},(_,i)=>person(String(i),"我做过产品原型和开发")));
  const result=await run(a,web(person("team.example",strong)));
  assert.deepEqual(result.candidates.map(c=>c.id),["team.example"]);
});
test("新闻、否定、未来计划不能证明本人参赛",async()=>{
  const a=local(person("a","黑客松报名，欢迎大家参加"),person("b","我从未参加黑客松"),person("c","我计划参加黑客松"));
  const result=await run(a,web());
  assert.equal(result.candidates.length,3);
  assert.ok(result.candidates.every(c=>c.verdict==="uncertain" && c.gaps.length===2));
});
test("单有参赛经历要提示缺路演，补查后保留各自的反馈凭据",async()=>{
  const {candidates,trace_id}=await run(local(person("a","我参加了黑客松")),web(person("b",strong)));
  assert.equal(trace_id,undefined);
  assert.deepEqual(candidates.map(c=>c.receipt),["web-receipt","local-receipt"]);
  assert.match(candidates[1].gaps[0],/路演/);
});
test("同站不同协议只算一次，优先保留证据较强的结果",async()=>{
  const a=local(person("www.a.test",strong),person("a.test",strong));
  const r=await run(a,web({...person("a.test","黑客松介绍"),url:"http://a.test/blog"},person("b",strong)));
  assert.equal(r.candidates.length,2);
  assert.equal(r.candidates.find(c=>c.id==="www.a.test").receipt,"local-receipt");
});
test("两站证据充足时不调用外部服务",async()=>{
  let calls=0;
  const result=await findWithEvidence(goal,local(person("a",strong),person("b","We won a hackathon. I pitched at Demo Day.")),()=>{calls++;return web()},()=>{});
  assert.equal(calls,0);
  assert.equal(result.candidates.length,2);
});
test("外部服务失败保留线索，无可用结果时暴露错误",async()=>{
  const result=await findWithEvidence(goal,local(person("a",strong)),noWeb,()=>{});
  assert.match(result.note,/失败/);
  await assert.rejects(findWithEvidence(goal,local(),noWeb,()=>{}),/offline/);
});
test("普通需求的硬条件缺证据时也补搜",async()=>{
  const a=local(person("a","设计标志和品牌视觉"),person("b","品牌视觉及标志"));
  const card={target:"找设计师",keywords:["标志","品牌视觉"],must:[{value:"上海",checkable:true}]};
  const r=await run(a,web(person("c","上海设计师")),card);
  assert.equal(r.candidates.length,3);
  assert.match(r.candidates[1].gaps[0],/上海/);
});
test("补查结果不升级已有的不确定结论或复活被排除的结果",async()=>{
  const r=await run(null,web({...person("a",strong),verdict:"reject"},{...person("b",strong),verdict:"uncertain"}));
  assert.deepEqual(r.candidates.map(c=>c.verdict),["uncertain"]);
});
test("通用词不能靠嵌套重复计数提前停搜", async()=>{
  const card={target:"找设计师",keywords:["设计","品牌设计"]};
  const r=await run(local(person("a","品牌设计"),person("b","品牌设计")),web(person("c","有品牌设计案例")),card);
  assert.equal(r.candidates[0].origin,"web");
  assert.equal(r.candidates[1].verdict,"uncertain");
});
test("补查退回站内时明确显示来源", async()=>{
  const r=await run(local(),batch("pool",person("a",strong)));
  assert.equal(r.candidates[0].origin,"pool");
  assert.match(r.note,/站内/);
});
test("摘要提到赛事但没有明确参赛经历时，保留线索并指出证据缺口",async()=>{
  const r=await run(local(),web(person("a","2026 黑客松获奖团队名单")));
  assert.equal(r.candidates[0].verdict,"uncertain");
  assert.equal(r.candidates[0].gaps.length,2);
});
test("全网摘要命中但没读原站时不能判为证据充足",async()=>{
  const r=await run(null,web({...person("a",strong),pages_read:0}));
  assert.equal(r.candidates[0].verdict,"uncertain");
  assert.match(r.candidates[0].gaps[0],/原站/);
});
test("参赛补查只扩展对应赛事类型，不改原需求",()=>{
  assert.ok(expansionCard(goal).search_hints.some(s=>s.includes("portfolio")));
  assert.ok(!expansionCard(goal).search_hints.some(s=>s.includes("startup")));
  assert.equal(goal.search_hints,undefined);
  const job={target:"找开发者",keywords:["网站开发"]};
  assert.equal(expansionCard(job),job);
});
test("作品集支持参赛但缺少路演证据时仍需核实",async()=>{
  const r=await run(local(),web(person("a","自称 5 次黑客松获奖者，作品集列出五个参赛项目")));
  assert.equal(r.candidates[0].verdict,"uncertain");
  assert.equal(r.candidates[0].gaps.length,1);
  assert.match(r.candidates[0].gaps[0],/路演/);
});
test("GitHub 不同账号独立显示，同账号不同仓库去重",async()=>{
  const a=local(person("github.com/A/repo","Hackathon"),person("github.com/a","黑客松"),
                person("github.com/b","Hackathon"));
  const r=await run(a,web(),{target:"黑客松",keywords:["黑客松"]});
  assert.equal(r.candidates.length,2);
  assert.ok(r.candidates.every(c=>c.verdict==="uncertain"));
});

import { confirmedSearch, onsite } from "../src/lib/evidence.ts";
const wall = {target:"找会画壁画的人", keywords:["墙绘"], service_city:"上海"};
test("认证网站只供确认，不转发来源、摘录和个人身份",()=>{
  const c=confirmedSearch({...wall, requester_sites:[{host:"hidden.test",city_hint:"北京"}], requester_note:"个人",evidence_from_text:"原话"});
  assert.equal(c.service_city,"上海");
  assert.doesNotMatch(JSON.stringify(c),/hidden|北京|个人|原话/);
  assert.ok(onsite(wall));
  assert.equal(confirmedSearch({...wall,target:"写代码"}).service_city,undefined);
});
test("同一平台不同画师独立保留，案例地点不代表到场能力",async()=>{
  const artist=(id,text)=>({...person(id,text),url:"https://www.wallchina.cn/painter/"+id+".html",pages_read:1});
  const result=await run(null,web(artist("1","西安墙绘，上海案例"),artist("2","墙绘工作室位于上海"),
    artist("3","承接上海墙绘"),artist("2","墙绘工作室位于上海")),wall);
  assert.deepEqual(result.candidates.map(x=>x.id),["2","3","1"]);
  assert.equal(result.candidates[2].verdict,"uncertain");
  assert.match(result.note,/线索的候选 2/);
});
test("本地两条线索也继续寻找第三位画师",async()=>{
  let called=false;
  await findWithEvidence(wall,local(person('a','上海本地墙绘 施工'),person('b','常驻上海 墙绘 施工')),
    async()=>{called=true;return web()},()=>{});
  assert.equal(called,true);
});

test("服务范围优先于名称和旧案例，摘要不可将候选升级为已确认",async()=>{
  const result = await run(null,web(person('case','上海墙绘施工案例'),person('title','上海墙绘公司'),
    person('range','墙绘工作室，服务范围列出黄浦区、徐汇区等上海各区')),wall);
  assert.deepEqual(result.candidates.map(c=>c.id),['range','title','case']);
  assert.ok(result.candidates.every(c=>c.verdict==='uncertain'));
  assert.match(result.note,/另有 1 个/);
});

test("画师目录只保留确认城市的主页，异地案例不能替代常驻地，仍需确认档期",async()=>{
  const profile = (id,place)=>({...person(id,"墙绘画师 · 主页所在地为"+place+" · 作品 5 件"),url:"https://www.wallchina.cn/painter/"+id+".html"});
  const result = await run(local(profile('1','上海市'),profile('2','杭州市'),profile('3','上海市')),web(),{...wall,keywords:['壁画']});
  assert.deepEqual(result.candidates.map(c=>c.id),['1','3']);
  assert.ok(result.candidates.every(c=>c.verdict==='uncertain' && c.gaps.some(g=>g.includes('档期'))));
});
