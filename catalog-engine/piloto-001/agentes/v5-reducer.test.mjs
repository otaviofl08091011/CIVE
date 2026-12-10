import assert from 'node:assert/strict';
import {transition} from './state-machine.mjs';
const g='7896382708480',now='2026-12-10T04:00:00Z';
const item={state:'em_auditoria',audit_round:0,tasks:{NOMEN:{ticket:'r0001',attempt:1,status:'pending'},VISUS:{ticket:'r0001',attempt:1,status:'pending'}},approved:false};
const report=r=>({gtin:g,ticket:'r0001',path:r,sha:r,evidence:[1]});
const audit={gtin:g,round:1,ref:{path:'audit',sha:'a'},independentEvidence:[1],reports:{NOMEN:report('n'),VISUS:report('v')},verdicts:{NOMEN:'confirm',VISUS:'confirm'},gates:{NOMEN:{brand_confirmed:true,identity_confirmed:true,presentation_confirmed:true,normalized_title:true},VISUS:{identity_confirmed:true,actual_visual_inspection:true,all_visual_checks_pass:true,rights_verified:true}},audit_confirmed:true,blockers:[]};
assert.equal(transition(item,audit,now).state,'resolvido');
const retry=transition(item,{...audit,audit_confirmed:false,blockers:[{owner:'VERITAS',reason:'audit retry'}]},now);
assert.equal(retry.state,'em_auditoria');assert.equal(retry.tasks.NOMEN.status,'confirmed');assert.equal(retry.tasks.VISUS.status,'confirmed');assert.equal(retry.approved,false);
for(const gate of ['identity_confirmed','actual_visual_inspection','all_visual_checks_pass','rights_verified']){const a=structuredClone(audit);a.gates.VISUS[gate]=false;assert.equal(transition(item,a,now).approved,false);}
assert.throws(()=>transition(item,{...audit,round:2},now));console.log('V5 reducer: 10 synthetic assertions passed');
