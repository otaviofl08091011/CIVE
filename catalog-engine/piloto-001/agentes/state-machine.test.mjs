import {transition} from './state-machine.mjs';
// Explicitly synthetic data: never used as real catalog evidence.
function testSuite(){
 const gtin="0000000000000",now="2026-12-03T13:00:00Z",base={state:"em_auditoria",audit_round:0,tasks:{NOMEN:{ticket:"r0001",status:"pending",attempt:1},VISUS:{ticket:"r0001",status:"pending",attempt:1}},approved:false};
 const audit={gtin,round:1,ref:{path:"synthetic/audit",sha:"synthetic-a"},independentEvidence:[{synthetic:true}],reports:{NOMEN:{gtin,ticket:"r0001",path:"synthetic/n",sha:"synthetic-n",evidence:[1]},VISUS:{gtin,ticket:"r0001",path:"synthetic/v",sha:"synthetic-v",evidence:[1]}},verdicts:{NOMEN:"confirm",VISUS:"confirm"},gates:{NOMEN:{brand_confirmed:true,identity_confirmed:true,presentation_confirmed:true,normalized_title:true},VISUS:{identity_confirmed:true,actual_visual_inspection:true,all_visual_checks_pass:true,dimensions_verified:true,rights_verified:true}},classification_confirmed:true,market_status_documented:true,audit_confirmed:true,blockers:[]};
 const clone=x=>JSON.parse(JSON.stringify(x));let results=[];
 function check(name,fn){try{if(!fn())throw Error("assertion");results.push({name,pass:true})}catch(e){results.push({name,pass:false,error:String(e)})}}
 function throws(fn){try{fn();return false}catch{return true}}
 check("all_gates_resolve",()=>transition(base,audit,now).state==="resolvido");
 check("reject_image_requeues",()=>{let a=clone(audit);a.verdicts.VISUS="reject";let n=transition(base,a,now);return n.state==="correcao_visus"&&n.tasks.VISUS.ticket==="r0002"&&!n.approved});
 check("reject_title_requeues",()=>{let a=clone(audit);a.verdicts.NOMEN="reject";return transition(base,a,now).state==="correcao_nomen"});
 check("reject_both_requeues",()=>{let a=clone(audit);a.verdicts={NOMEN:"reject",VISUS:"reject"};return transition(base,a,now).state==="correcao_ambos"});
 check("no_license_never_resolves",()=>{let a=clone(audit);a.gates.VISUS.rights_verified=false;return !transition(base,a,now).approved});
 check("no_visual_never_resolves",()=>{let a=clone(audit);a.gates.VISUS.actual_visual_inspection=false;return !transition(base,a,now).approved});
 check("absolution_requires_evidence",()=>{let a=clone(audit);a.verdicts.VISUS="absolve";return !transition(base,a,now).approved});
 check("supported_absolution_resolves",()=>{let a=clone(audit);a.verdicts.VISUS="absolve";a.absolutionEvidence={VISUS:[1]};return transition(base,a,now).approved});
 check("stale_ticket_rejected",()=>{let a=clone(audit);a.reports.VISUS.ticket="old";return throws(()=>transition(base,a,now))});
 check("wrong_gtin_rejected",()=>{let a=clone(audit);a.reports.VISUS.gtin="other";return throws(()=>transition(base,a,now))});
 check("stale_round_rejected",()=>{let a=clone(audit);a.round=0;return throws(()=>transition(base,a,now))});
 check("missing_independent_evidence_rejected",()=>{let a=clone(audit);a.independentEvidence=[];return throws(()=>transition(base,a,now))});
 check("classification_and_market_not_catalog_gates",()=>{let a=clone(audit);a.classification_confirmed=false;a.market_status_documented=false;return transition(base,a,now).approved});
 check("recognizability_still_required",()=>{let a=clone(audit);a.gates.VISUS.all_visual_checks_pass=false;return !transition(base,a,now).approved});
 check("three_attempts_cooldown_not_closed",()=>{let a=clone(audit),b=clone(base);b.tasks.VISUS.attempt=3;a.verdicts.VISUS="unresolved";let n=transition(b,a,now);return n.state==="aguardando_evidencia"&&n.due==="2026-12-04T13:00:00.000Z"&&!n.approved});
 check("six_attempts_cooldown_not_closed",()=>{let a=clone(audit),b=clone(base);b.tasks.VISUS.attempt=6;a.verdicts.VISUS="reject";let n=transition(b,a,now);return n.state==="aguardando_evidencia"&&n.due==="2026-12-10T13:00:00.000Z"&&!n.approved});
 check("second_cycle_can_resolve",()=>{let a=clone(audit);a.verdicts.VISUS="reject";let n=transition(base,a,now);let z=clone(audit);z.round=2;z.reports.VISUS.ticket=n.tasks.VISUS.ticket;z.reports.VISUS.sha="synthetic-new-v";return transition(n,z,now).approved});
 check("no_in_place_mutation",()=>{let a=clone(base);transition(a,audit,now);return JSON.stringify(a)===JSON.stringify(base)});
 check("unrouted_blocker_rejected",()=>{let a=clone(audit);a.blockers=[{reason:"unknown"}];return throws(()=>transition(base,a,now))});
 return results;
}
const results=testSuite();console.log(JSON.stringify(results,null,2));if(results.some(x=>!x.pass))process.exitCode=1;
