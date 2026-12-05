import fs from 'node:fs';
import {createHash} from 'node:crypto';
function checkpointContext(packet,t){
 const role=packet.role, revision=Object.fromEntries(["csv","protocol","criteria","decisions"].map(k=>[k,packet.revisions[k]]));
 const ticket=role==="VERITAS"?"r"+String(t.round).padStart(4,"0"):t.ticket;
 return {campaign:packet.campaign,role,gtin:t.gtin,ticket,due:t.due,attempt:t.attempt??null,source_line:t.source_line,revision,task:t.tasks[role]??null,peer_report_revision:t.peer_report_revision??null,last_audit:t.last_audit??null};
}
function validateCheckpoint(body,ctx,key){
 const fail=m=>{throw Error(m)};
 if(!body||body.version!=="checkpoint-001"||body.stage!=="research"||body.approved!==false||body.context_key!==key||body.campaign!==ctx.campaign||body.role!==ctx.role||body.gtin!==ctx.gtin||body.ticket!==ctx.ticket)fail("checkpoint identity");
 if(!/^\d{13}$/.test(ctx.gtin)||!/^r\d{4,}$/.test(ctx.ticket)||!["NOMEN","VISUS","VERITAS"].includes(ctx.role)||!/^[a-f0-9]{64}$/.test(key))fail("checkpoint key");
 if(!Number.isFinite(Date.parse(body.observed_at))||!Array.isArray(body.evidence)||!body.evidence.length||body.evidence.length>12||body.evidence.some(e=>!e||!/^https?:\/\/[^/\s]+/.test(e.url??"")||typeof e.publisher_group!=="string"||!e.publisher_group.trim()||typeof e.fact!=="string"||!e.fact.trim()||!Number.isFinite(Date.parse(e.observed_at))))fail("checkpoint evidence");
 if(!Array.isArray(body.unresolved)||!body.unresolved.every(x=>typeof x==="string"&&x.trim())||typeof body.next_action!=="string"||!body.next_action.trim())fail("checkpoint next action");
 if(Object.hasOwn(body,"quality_gate")||Object.hasOwn(body,"gates")||Object.hasOwn(body,"verdicts")||Object.hasOwn(body,"audit_confirmed")||Object.hasOwn(body,"proposal")||Object.hasOwn(body,"image_bytes"))fail("checkpoint must not approve");
 if(JSON.stringify(body).length>12000)fail("checkpoint too large");
 return {version:body.version,stage:body.stage,approved:false,context_key:key,campaign:ctx.campaign,role:ctx.role,gtin:ctx.gtin,ticket:ctx.ticket,observed_at:body.observed_at,evidence:body.evidence,unresolved:body.unresolved,next_action:body.next_action};
}
export {checkpointContext,validateCheckpoint};
export function attachCheckpoint(packet,t,root){
 const ctx=checkpointContext(packet,t);
 const key=createHash('sha256').update(JSON.stringify(ctx)).digest('hex');
 const file=root+'/runtime-checkpoints/'+ctx.role+'/'+ctx.gtin+'/'+ctx.ticket+'/'+key+'/research.json';
 const meta={path:file,context_key:key,ticket:ctx.ticket,stage:'not_started'};
 try{const raw=fs.readFileSync(file,'utf8');const body=validateCheckpoint(JSON.parse(raw),ctx,key);return {...meta,stage:'research_saved',body};}catch(e){if(e.code==='ENOENT')return meta;return {...meta,stage:'invalid_checkpoint',reason:String(e.message).slice(0,160)};}
}
