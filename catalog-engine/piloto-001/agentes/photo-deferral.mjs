// PROVAO-024. No fabricated image or gate. Verify immutable search reports.
const root='catalog-engine/piloto-001/agentes';
export const MIN_SEARCH_ROUNDS=5;
export function photoSearchHistory(gtin,current,read){
 const prefix=root+'/ciclos/'+gtin+'/VISUS/';
 const seen=new Set(),rounds=[];let x=current,previousNumber=Infinity;
 for(let i=0;x&&i<64;i++){
  const b=x.body,ticket=b?.ticket,m=/^r(\d{4,})$/.exec(ticket||'');
  if(!m||b.gtin!==gtin||b.role!=='VISUS'||seen.has(ticket)||Number(m[1])>=previousNumber)break;
  seen.add(ticket);previousNumber=Number(m[1]);
  const s=b.search_round;
  if(b.execution_mode==='cloud-v5-staging'&&b.image_reference===null&&s?.policy_id==='CIVE-PROVAO-024'&&s.outcome==='no_usable_image'&&s.completed===true&&Array.isArray(s.pages)&&s.pages.length<=20){
   const pages=[];
   for(const p of s.pages)try{
    const u=new URL(p.url);
    if(u.protocol==='https:'&&!u.username&&!u.password&&typeof p.publisher_group==='string'&&p.publisher_group.trim()&&/^[a-f0-9]{64}$/.test(p.text_sha256||'')&&Number.isFinite(Date.parse(p.observed_at)))pages.push({url:u.origin+u.pathname,host:u.hostname.replace(/^www\./,'')});
   }catch{}
   if(pages.length)rounds.push({ticket,pages});
  }
  const p=b.previous_report;
  if(!p||!/^([a-f0-9]{40})$/.test(p.sha||'')||!p.path?.startsWith(prefix)||!/^r\d{4,}\.json$/.test(p.path.slice(prefix.length)))break;
  try{x=read(p.path);if(x.sha!==p.sha||p.path!==prefix+x.body?.ticket+'.json')break;}catch{break;}
 }
 const urls=new Set(),hosts=new Set(),qualifying=[];
 for(const r of rounds.reverse()){
  if(!r.pages.some(p=>!urls.has(p.url)))continue;
  qualifying.push(r.ticket);for(const p of r.pages){urls.add(p.url);hosts.add(p.host);}
 }
 return {rounds:qualifying.length,sites:hosts.size,tickets:qualifying,eligible:qualifying.length>=MIN_SEARCH_ROUNDS&&hosts.size>=3};
}
