import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {applyDecision,admit,validateBatch,root,roundTicket} from './closed-loop-runtime.mjs';
import {enrollAll,queueText,dispatch} from './campaign-1000.mjs';
import {recover} from './recovery-v5.mjs';
const readFile=p=>fs.readFileSync(p);
function gitBlob(buf){return createHash('sha1').update(Buffer.from('blob '+buf.length+'\0')).update(buf).digest('hex')}
function load(p){const b=readFile(p);return {body:JSON.parse(b.toString('utf8').replace(/^\uFEFF/,'')),sha:gitBlob(b)}}
function writeNew(p,body){fs.mkdirSync(path.dirname(p),{recursive:true});fs.writeFileSync(p,JSON.stringify(body,null,2)+'\n',{flag:'wx'})}
const queuePath=root+'/fila-v2.json',batchDir=root+'/decisoes',receiptDir=root+'/execucoes';
if(!fs.existsSync(batchDir))fs.mkdirSync(batchDir,{recursive:true});
const pending=fs.readdirSync(batchDir).filter(n=>/^batch-[A-Za-z0-9-]{8,100}\.json$/.test(n)&&!fs.existsSync(receiptDir+'/'+n)).sort().slice(0,20);
const campaignPath=root+'/campanha-1000.json';
const campaign=fs.existsSync(campaignPath)?load(campaignPath).body:null;
if(!pending.length&&!campaign){console.log('No pending decision batches');process.exit(0)}
const source=readFile('catalog-engine/piloto-001/cmed-candidatos.csv').toString('utf8').replace(/^\uFEFF/,'').trimEnd().split(/\r?\n/).slice(1).map(l=>{const m=l.match(/^"\d{13}","(\d{13})",/);if(!m)throw Error('Invalid source CSV row');return m[1]});
let q=load(queuePath).body;
if(campaign){
 const x=enrollAll(q,source,gitBlob(readFile('catalog-engine/piloto-001/cmed-candidatos.csv')),campaign,new Date().toISOString());
 q=x.queue;
 if(x.admitted.length){q.updated_at=new Date().toISOString();console.log(JSON.stringify({campaign:campaign.id,newly_enrolled:x.admitted.length,total:Object.keys(q.items).length}));}
}
// Explicit, single-use staging recovery request. No worker writes the queue.
const recoveryPath=root+'/supervisao/recovery-v5-aglucose-r6-20261211.json';
const recoveryReceipt=receiptDir+'/recovery-v5-aglucose-r6-20261211.json';
if(campaign&&fs.existsSync(recoveryPath)&&!fs.existsSync(recoveryReceipt)){
 const req=load(recoveryPath),now=new Date().toISOString();
 const before=q.items[req.body.gtin];
 const next=recover(before,req.body,load,now);
 q.items[req.body.gtin]=next;q.updated_at=now;
 writeNew(recoveryReceipt,{request_sha:req.sha,request:req.body,executed_at:now,before,after:next,approved:false});
 console.log(JSON.stringify({recovery:req.body.id,gtin:req.body.gtin,approved:false}));
}
for(const name of pending){
 const now=new Date().toISOString(), batchRef=load(batchDir+'/'+name),batch=batchRef.body;
 const result={version:'0.4.1',batch:name,batch_sha:batchRef.sha,executed_at:now,applied:[],rejected:[],admitted:[]};
 try{validateBatch(batch)}catch(e){result.rejected.push({reason:String(e.message)});writeNew(receiptDir+'/'+name,result);continue}
 for(const p of batch.audits){
  const auditPath=root+'/ciclos/'+p.gtin+'/VERITAS/'+roundTicket(p.round)+'.json';
  try{
   // Build the immutable audit before transition; calculate exact Git blob SHA from bytes.
   const auditBody={...p,role:'VERITAS',ticket:roundTicket(p.round),execution_mode:'github-actions-reducer',batch_ref:{path:batchDir+'/'+name,sha:batchRef.sha}};
   const bytes=Buffer.from(JSON.stringify(auditBody,null,2)+'\n');
   const ref={path:auditPath,sha:gitBlob(bytes)};
   if(fs.existsSync(auditPath))throw Error('audit path already exists; never overwrite');
   const next=applyDecision(q.items[p.gtin],{...p,ref},load,now);
   writeNew(auditPath,auditBody);
   q.items[p.gtin]=next;
   result.applied.push({gtin:p.gtin,state:next.state,approved:next.approved,photo_status:next.photo_status||null,audit:ref,tickets:Object.fromEntries(Object.entries(next.tasks).map(([r,t])=>[r,t.ticket]))});
  }catch(e){result.rejected.push({gtin:p.gtin,reason:String(e.message)})}
 }
 if(batch.request_admission===true&&!campaign){const a=admit(q,source,now);q=a.queue;result.admitted=a.admitted}
 q.updated_at=now;
 if(!campaign)fs.writeFileSync(queuePath,JSON.stringify(q,null,2)+'\n');
 writeNew(receiptDir+'/'+name,result);
 console.log(JSON.stringify(result));
}

if(campaign){
 const now=new Date().toISOString();
 const snapshot=dispatch(q,source,now,p=>{try{return load(p)}catch(e){if(e.code==='ENOENT')return null;throw e}});
 const progress={campaign:campaign.id,generated_at:now,source_sha:campaign.source_sha,measurement:'Unique GTINs with recorded agent reports; all_three means all 3 have recorded a pass, not necessarily approved. resolved requires all gates.',...snapshot.stats};
 fs.writeFileSync(queuePath,queueText(q));
 fs.writeFileSync(root+'/progresso-1000.json',JSON.stringify(progress,null,2)+'\n');
 fs.writeFileSync(root+'/despacho-1000.json',JSON.stringify({campaign:campaign.id,generated_at:now,worklist:snapshot.worklist},null,2)+'\n');
 console.log(JSON.stringify(progress));
}
