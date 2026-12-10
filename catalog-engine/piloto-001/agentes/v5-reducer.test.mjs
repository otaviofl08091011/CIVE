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

import {applyDecision,root} from './closed-loop-runtime.mjs';
const shaN='a'.repeat(40),shaV='b'.repeat(40),asset='c'.repeat(64);
const src='https://example.invalid/product',pic='https://example.invalid/image.jpg',ev=[{url:src,publisher_group:'fixture',fact:'synthetic test',observed_at:now}];
const npath=root+'/ciclos/'+g+'/NOMEN/r0001.json',vpath=root+'/ciclos/'+g+'/VISUS/r0001.json';
const nr={sha:shaN,body:{gtin:g,role:'NOMEN',ticket:'r0001',proposed_title:'synthetic title',quality_gate:audit.gates.NOMEN,evidence:ev}};
const vr={sha:shaV,body:{gtin:g,role:'VISUS',ticket:'r0001',execution_mode:'cloud-v5-staging',image_reference:pic,source_page:src,image_sha256:asset,quality_gate:audit.gates.VISUS,evidence:ev,rights:{policy_id:'CIVE-PROVAO-023',permission:'owner_attested_permission_obtained',independent_license_verified:false,gtin:g,asset_sha256:asset,origin:src,source_url:'https://github.com/otaviofl08091011/CIVE/blob/catalogo-cerebro-v5/catalog-engine/piloto-001/agentes/supervisao/autorizacao-global-v5.json'}}};
const proposal={...audit,independentEvidence:ev,peer_report_revision:{NOMEN:{path:npath,sha:shaN},VISUS:{path:vpath,sha:shaV}}};
const read=p=>p===npath?nr:vr;
assert.equal(applyDecision({...item,due:now},proposal,read,now).approved,true);
for(const patch of [{asset_sha256:'d'.repeat(64)},{origin:'https://other.invalid'},{independent_license_verified:true},{gtin:'0000000000000'}]){
 const bad={...vr,body:{...vr.body,rights:{...vr.body.rights,...patch}}};
 assert.equal(applyDecision({...item,due:now},proposal,p=>p===npath?nr:bad,now).approved,false);
}
console.log('V5 owner authorization + exact-asset reducer integration: 5 synthetic cases passed');
