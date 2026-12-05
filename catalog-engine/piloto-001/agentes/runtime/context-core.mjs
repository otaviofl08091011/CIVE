function validGTIN(g){return typeof g==="string"&&/^\d{13}$/.test(g)&&[...g].reduce((s,n,i)=>s+Number(n)*(i%2?3:1),0)%10===0}

function selectDecisions(decisions,role){
 const ids={NOMEN:[1,2,3,6,7,9,13,14,15,16,17,18,19,20],VISUS:[2,4,5,7,8,10,11,12,13,16,18],VERITAS:[1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20]};
 if(!ids[role])throw Error("Invalid role");
 const mapped=new Set(ids[role].map(n=>"CIVE-PROVAO-"+String(n).padStart(3,"0")));
 if(!Array.isArray(decisions)||new Set(decisions.map(d=>d.case_id)).size!==decisions.length)throw Error("Invalid decisions");
 // Unknown future cases must not be silently excluded; review all until indexed.
 return decisions.filter(d=>mapped.has(d.case_id)||!/^CIVE-PROVAO-0(?:0[1-9]|1[0-9]|20)$/.test(d.case_id)).map(d=>{
 if(!d.case_id||!d.decision||!Array.isArray(d.derived_guidance)||typeof d.limits!=="string")throw Error("Incomplete owner decision");
 return {case_id:d.case_id,role:d.role,scope:d.scope,gtin:d.gtin,decision:d.decision,guidance:d.derived_guidance,limits:d.limits,addenda:d.addenda??[]};
 });
}

function compilePacket({role,protocol,criteria,decisions,dispatch,queue,sourceLines,sourceSha,revisions,now}){
 if(!["NOMEN","VISUS","VERITAS"].includes(role)||protocol.batch_limit!==3||!Array.isArray(dispatch.worklist?.[role]))throw Error("Invalid protocol or dispatch");
 if(dispatch.campaign!==queue.campaign?.id||sourceSha!==queue.campaign?.source_sha)throw Error("Source/campaign mismatch");
 if(!revisions||Object.values(revisions).some(x=>!/^[a-f0-9]{40}$/.test(x)))throw Error("Invalid revision");
 const tasks=dispatch.worklist[role];if(tasks.length>3||new Set(tasks.map(t=>t.gtin)).size!==tasks.length)throw Error("Invalid worklist");
 const items=tasks.map(t=>{
  if(!validGTIN(t.gtin)||!Number.isInteger(t.source_line)||t.source_line<2)throw Error("Invalid ticket");
  const row=sourceLines[t.source_line-1];
  if(!row||row.match(/^"\d{13}","(\d{13})",/)?.[1]!==t.gtin)throw Error("CSV mismatch");
  const item=queue.items[t.gtin];
  if(!item||item.state==="resolvido"||!Number.isFinite(Date.parse(item.due))||Date.parse(item.due)>Date.parse(now)||item.due!==t.due)throw Error("Stale ticket");
  if(role==="VERITAS"){
   if(t.round!==item.audit_round+1)throw Error("Stale audit round");
   for(const r of ["NOMEN","VISUS"]){const ref=t.peer_report_revision?.[r],current=item.tasks[r];const expected=current.status==="confirmed"?current.previous?.path:"catalog-engine/piloto-001/agentes/ciclos/"+t.gtin+"/"+r+"/"+current.ticket+".json";if(!ref||ref.path!==expected||!/^[a-f0-9]{40}$/.test(ref.sha)||(current.status==="confirmed"&&ref.sha!==current.previous?.sha))throw Error("Stale peer reference");}
  }else{const current=item.tasks[role];if(current.status!=="pending"||current.ticket!==t.ticket||current.attempt!==t.attempt||t.report_path!=="catalog-engine/piloto-001/agentes/ciclos/"+t.gtin+"/"+role+"/"+t.ticket+".json")throw Error("Stale report ticket");}
  return {dispatch:t,source_row:row,queue_item:item};
 });
 return {version:"context-shadow-001",role,campaign:dispatch.campaign,generated_at:dispatch.generated_at,compiled_at:now,revisions,source_sha:sourceSha,guard:"Derived only. Verify current queue/ticket, report absence and peer hashes before write. Owner decisions never replace evidence or gates. Unknown/new cases require review.",rules:{approval:protocol.approval,source_rules:protocol.source_rules,budget:protocol.budget,rules:protocol.rules,quality_gate:role==="NOMEN"?protocol.quality_gate.title:role==="VISUS"?protocol.quality_gate.image:protocol.quality_gate,report_fields:protocol.report_fields,executor:role==="VERITAS"?protocol.executor: {report_validation:protocol.executor.report_validation},fairness:protocol.fairness,campaign:protocol.campaign,calibration:criteria.rules},decisions:selectDecisions(decisions,role),items};
}
export {validGTIN,selectDecisions,compilePacket};
