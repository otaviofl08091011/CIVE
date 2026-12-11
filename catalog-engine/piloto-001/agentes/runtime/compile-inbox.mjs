import fs from 'node:fs';
import {attachCheckpoint} from './checkpoint.mjs';
import path from 'node:path';
import {createHash} from 'node:crypto';
const expected={"protocol":"5b647f402d902d61d20347cf193444e131f6abb6","criteria":"4139649a04da59db55cb968f4b1c7b082e27cb28","decisions":"3b984484b09a68dc2b28aa5cdf58bcf1b519f8bf"};
const policyDigest=[
  {
    "case_id": "CIVE-PROVAO-001",
    "rule": "Título: omitir fabricante/marca secundária e embalagem redundantes, somente se não distinguem identidade/SKU/uso; manter metadados."
  },
  {
    "case_id": "CIVE-PROVAO-002",
    "rule": "Equivalência sal/base: só com substância e equivalência oficial verificadas; não tolerar doses distintas nem dispensar gates visuais."
  },
  {
    "case_id": "CIVE-PROVAO-003",
    "rule": "Catálogo: controlar validade do lote fechado; não exigir pós-abertura nem inserir no título. Não contradizer bula ou segurança."
  },
  {
    "case_id": "CIVE-PROVAO-004",
    "rule": "Foto estrangeira/ângulo alto não rejeita por si só se equivalência exata brasileira e legibilidade/integridade comprovadas; demais gates intactos."
  },
  {
    "case_id": "CIVE-PROVAO-005",
    "rule": "Inspecionar foto real. Divergência de código: preservar ambos com fontes; só vincular após identidade exata comprovada."
  },
  {
    "case_id": "CIVE-PROVAO-006",
    "rule": "Título: nome, concentração, forma e quantidade. Via/acessório detalhado pode ser omitido se não distingue; preservar metadados; não fundir SC/IV."
  },
  {
    "case_id": "CIVE-PROVAO-007",
    "rule": "Múltiplos GTINs para um cadastro/foto apenas quando mesma apresentação comprovada; separar doses; direitos e identidade ainda obrigatórios."
  },
  {
    "case_id": "CIVE-PROVAO-008",
    "rule": "Quantidade divergente: cadastros separados. Após 5–6 buscas distintas sem sucesso, referência ilustrativa da mesma marca/formulação/dose/forma pode permanecer até exata; nunca marcar exata; implementação de fallback pendente, direitos/inspeção/resolução intactos."
  },
  {
    "case_id": "CIVE-PROVAO-009",
    "rule": "Manter 120 mL comprovados, não criar SKU por anúncio divergente de 130 mL. Acessório dosador comprovado pode constar, não é exigência geral."
  },
  {
    "case_id": "CIVE-PROVAO-010",
    "rule": "Não usar foto de concentração diferente. Contribuição autorizada de loja deve alimentar catálogo global; implementação ainda pendente."
  },
  {
    "case_id": "CIVE-PROVAO-011",
    "rule": "Foto de loja: mão/prateleira não rejeitam se íntegra, identificável; rejeitar dano; autorização/privacidade obrigatórias."
  },
  {
    "case_id": "CIVE-PROVAO-012",
    "rule": "Foto externa autorizada: fundo de prateleira/outros produtos não rejeita por si só; preservar inspeção, legibilidade, integridade e identidade. Se protocolo vigente conflitar, escalar; não alterar gate."
  },
  {
    "case_id": "CIVE-PROVAO-013",
    "rule": "Cadastro textual aprovado pode ser disponibilizado sem foto, pendência de imagem continua. Implementação redutor/app pendente; não declarar produto resolvido ou publicar."
  },
  {
    "case_id": "CIVE-PROVAO-014",
    "rule": "Desabastecimento temporário não impede cadastro com requisitos confirmados; não afirmar estoque físico."
  },
  {
    "case_id": "CIVE-PROVAO-015",
    "rule": "Descontinuado elegível ao catálogo para estoque residual; documentar internamente; não exigir estoque atual nem autorizar venda/recolhimento."
  },
  {
    "case_id": "CIVE-PROVAO-016",
    "rule": "Perecível CIVE = validade declarada (inclusive prazo após fabricação). Vencimento impresso ou calculado só com prazo e fabricação comprovados; cálculo é proposta técnica, não mudança de produção. Desconhecido ≠ não perecível; não inferir vencimento nem garantia de segurança."
  },
  {
    "case_id": "CIVE-PROVAO-017",
    "rule": "Conservação só para comprovar existência/prazo de validade desde fabricação; não exigir temperatura, umidade, refrigeração ou deterioração como gates."
  },
  {
    "case_id": "CIVE-PROVAO-018",
    "rule": "Nomes diferentes para mesma identidade comprovada: título fiscal aceitável. GTINs distintos recebem título correspondente; conflito real/inconclusivo de identidade: bloquear e encaminhar manualmente. Anúncio isolado não prova colisão."
  },
  {
    "case_id": "CIVE-PROVAO-019",
    "rule": "Concentração líquida por 1 mL se equivalência matemática exata e identidade comprovada; preservar expressão original/alias; não arredondar ou converter unidades incompatíveis, nem alterar dados clínicos."
  },
  {
    "case_id": "CIVE-PROVAO-020",
    "rule": "Categoria regulatória similar/genérico/referência não é requisito comercial com identidade e demais gates confirmados. Preservar divergência; restrições sanitárias/identidade exigem tratamento separado."
  },
  {
    "case_id": "CIVE-PROVAO-021",
    "rule": "Omitir capacidade de acessório dosador no título comercial (alternativa A); manter acessório comprovado, capacidade em metadados/evidência e volume do medicamento explícito. Não fundir GTINs; se títulos indistinguíveis gerarem dúvida de identidade, encaminhar sem inventar exceção. Demais gates intactos."
  },
  {
    "case_id": "CIVE-PROVAO-022",
    "rule": "Catálogo global: identificar GTIN/produto por título e imagem suficiente para reconhecimento. Foto real inspecionada, legível para identificar a apresentação; fundo, ângulo, mãos e estética não são gates. Sem mínimo fixo de pixels; dimensões reais positivas quando conhecidas, nunca inventar. Não exigir pesquisa de validade, perecibilidade, conservação ou situação de mercado para aprovar identidade. Data de vencimento é registrada pelo cliente na prateleira/unidade/lote a partir da embalagem. Preservar autorização, evidências, distinção entre apresentações e auditoria. Não inferir validade nem declarar estoque."
  },
  {"case_id":"CIVE-PROVAO-023","rule":"CIVE-PROVAO-023: autorização global declarada pelo proprietário para o catálogo em staging; não pesquisar licença individual nem limitar a coorte. Registrar origem, hash da imagem e declaração. Restrições expressas conhecidas e controles de acesso permanecem; não alegar licença independente. Identidade, inspeção real, rastreabilidade e auditoria continuam obrigatórias."},
  {"case_id":"CIVE-PROVAO-024","rule":"CIVE-PROVAO-024: após cinco ciclos VISUS documentados, com buscas efetivas em vários sites e nenhuma foto correta utilizável, o produto pode ser integralmente aprovado sem fotografia, desde que NOMEN e auditoria independente confirmem identidade e apresentação sem conflito. Não contar falha técnica isolada, tentativa nominal ou repetição sem pesquisa nova. Nunca inventar imagem ou marcar inspeção/licença como realizadas; registrar produto sem foto, disponível para inclusão manual pelo cliente no aplicativo ao cadastrar o produto. Não agendar novas buscas automáticas nem devolver o produto aprovado à fila VISUS. Uma foto disponível continua sujeita aos gates anteriores."},
  {"case_id":"CIVE-PROVAO-025","rule":"CIVE-PROVAO-025: aceitar contribuições de qualquer GTIN válido, inclusive fora da CMED. Título comercial validado e padronizado pelo NOMEN e confirmado pelo VERITAS é obrigatório em todo produto aprovado. Fotografia opcional somente pela exceção 024. Cliente contribui apenas com campos globais ausentes, nunca substitui título ou foto aprovados; bloquear também no servidor, inclusive concorrência. NOMEN pesquisa e normaliza título, VISUS inspeciona a foto enviada (mãos, fundo, ângulo e estética permitidos; produto e apresentação reconhecíveis e embalagem em boas condições), VERITAS confirma identidade e correspondência, NEXUS coordena. Cadastro privado provisório não depende da aprovação global. Sem nova pesquisa automática de foto de produto já aprovado sem foto; apenas contribuição manual. Não publicar dados privados, foto pessoal ou contribuição não validada; não exigir dados de estoque, lote ou validade. Manter segregação de clientes e não alterar produção."},
  {"case_id":"CIVE-PROVAO-026","rule":"CIVE-PROVAO-026: NEXUS aplica código determinístico primeiro, modelo econômico por padrão e no máximo uma escalada por tarefa quando fontes recuperadas e independentes sustentam análise adicional. Não escalar ausência de evidência, incompatibilidade inequívoca, erro HTTP, indisponibilidade ou cota. Limites por execução e tarefa; 429/403 interrompem geração, sem fallback para serviços pagos. Pesquisa externa autenticada e opcional, com descoberta textual e visual, consultas variadas, cache temporário e histórico de relatórios. Resultados de busca são pistas, nunca prova; recuperar páginas e imagens com regras de acesso, grupos independentes e verificação real. Nenhum gate 023/024/025 é relaxado. Não reabrir produtos aprovados sem foto. Ativação somente com verificação do operador das cotas e custos; não presumir gratuidade."}
];
function validGTIN(g){return typeof g==="string"&&/^\d{13}$/.test(g)&&[...g].reduce((a,n,i)=>a+Number(n)*(i%2?3:1),0)%10===0}
function buildInbox({dispatch,queue,queueLines,sourceLines,revisions,expected,policyDigest,role,now}){
 const root="catalog-engine/piloto-001/agentes";
 if(!["NOMEN","VISUS","VERITAS"].includes(role)||!Array.isArray(dispatch.worklist?.[role])||!queue.campaign||dispatch.campaign!==queue.campaign.id||revisions.csv!==queue.campaign.source_sha||!Number.isFinite(Date.parse(now)))throw Error("invalid campaign");
 for(const k of ["dispatch","queue","csv","protocol","criteria","decisions"])if(!/^[a-f0-9]{40}$/.test(revisions[k]??""))throw Error("invalid revision "+k);
 const active=Object.keys(expected).every(k=>revisions[k]===expected[k]);
 const ts=dispatch.worklist[role];if(ts.length>3||new Set(ts.map(t=>t.gtin)).size!==ts.length)throw Error("invalid worklist");
 const task=ts.map(t=>{
  const g=t.gtin,item=queue.items[g];
  if(!validGTIN(g)||!Number.isInteger(t.source_line)||t.source_line<2||!item||item.state==="resolvido"||!Number.isFinite(Date.parse(item.due))||Date.parse(item.due)>Date.parse(now)||item.due!==t.due)throw Error("stale task "+g);
  const row=sourceLines[t.source_line-1];if(!row||row.match(/^"\d{13}","(\d{13})",/)?.[1]!==g)throw Error("source mismatch "+g);
  const index=queueLines.findIndex(l=>l.startsWith('"'+g+'":'));
  if(index<0)throw Error("queue line missing "+g);
  const qitem=JSON.parse("{"+queueLines[index].replace(/,\s*$/,"")+"}")[g];
  if(JSON.stringify(qitem)!==JSON.stringify(item))throw Error("queue line mismatch "+g);
  if(role==="VERITAS"){
   if(t.round!==item.audit_round+1)throw Error("stale round "+g);
   for(const r of ["NOMEN","VISUS"]){
    const x=item.tasks[r],ref=t.peer_report_revision?.[r];const candidate=root+"/ciclos/"+g+"/"+r+"/"+x.ticket+".json",legacy=root+"/"+r+"/"+g+".json";
    if(!ref||!["pending","confirmed"].includes(x.status)||!/^r\d{4,}$|^legacy$/.test(x.ticket)||!(/^[a-f0-9]{40}$/.test(ref.sha))||(x.status==="pending"?ref.path!==candidate:(ref.path!==x.previous?.path||ref.sha!==x.previous?.sha||![candidate,legacy].includes(ref.path))))throw Error("stale peer "+g+" "+r);
   }
  }else{
   const x=item.tasks[role];if(x.status!=="pending"||!/^r\d{4,}$/.test(x.ticket)||t.ticket!==x.ticket||t.attempt!==x.attempt||t.report_path!==root+"/ciclos/"+g+"/"+role+"/"+x.ticket+".json")throw Error("stale report "+g);
  }
  return {gtin:g,source_line:t.source_line,queue_line:index+1,source_row:row,due:t.due,retry:t.retry,ticket:t.ticket,attempt:t.attempt,report_path:t.report_path,round:t.round,peer_report_revision:t.peer_report_revision,tasks:item.tasks,last_audit:item.last_audit,blockers:item.blockers};
 });
 return {version:"inbox-001",role,campaign:dispatch.campaign,generated_at:dispatch.generated_at,revisions,policy_status:active?"matched":"changed_read_original",guard:"Derived only: source rows are candidates, policy summary is not evidence. Verify current queue line, absent report/current peer SHAs and pending audit batches before writing. If policy changed, read current protocol, criteria, decisions. Preserve all existing gates, independent research, immutable reports and reducer authority. Never use this inbox if stale.",policy:active?policyDigest:null,tasks:task};
}
export {buildInbox,validGTIN,expected,policyDigest};
const root='catalog-engine/piloto-001/agentes';
function main(){
 const read=p=>fs.readFileSync(p);const sha=b=>createHash('sha1').update(Buffer.from('blob '+b.length+'\0')).update(b).digest('hex');
 const p={dispatch:root+'/despacho-1000.json',queue:root+'/fila-v2.json',csv:'catalog-engine/piloto-001/cmed-candidatos.csv',protocol:root+'/protocolo.json',criteria:root+'/treinamento/criterios.json',decisions:root+'/treinamento/decisoes.json'};
 const raw=Object.fromEntries(Object.entries(p).map(([k,v])=>[k,read(v)]));
 const text=k=>raw[k].toString('utf8').replace(/^\uFEFF/,'');const json=k=>JSON.parse(text(k));
 const revisions=Object.fromEntries(Object.entries(raw).map(([k,v])=>[k,sha(v)]));
 const input={dispatch:json('dispatch'),queue:json('queue'),queueLines:text('queue').split(/\r?\n/),sourceLines:text('csv').split(/\r?\n/),revisions,expected,policyDigest,now:new Date().toISOString()};
 const packets=['NOMEN','VISUS','VERITAS'].map(role=>buildInbox({...input,role}));
 // Verify no current report already exists; peers are immutable blobs and must match exact hash.
 for(const packet of packets)for(const t of packet.tasks){
  if(packet.role==='VERITAS'){for(const r of ['NOMEN','VISUS']){const ref=t.peer_report_revision[r],buf=read(ref.path);if(sha(buf)!==ref.sha)throw Error('peer changed '+t.gtin);const body=JSON.parse(buf.toString('utf8'));if(body.gtin!==t.gtin||body.role!==r||(t.tasks[r].ticket!=='legacy'&&body.ticket!==t.tasks[r].ticket))throw Error('peer identity '+t.gtin);}}
  else if(fs.existsSync(t.report_path))throw Error('report already exists '+t.gtin);
 }
 for(const packet of packets)for(const t of packet.tasks)t.checkpoint=attachCheckpoint(packet,t,root);
 const out=path.resolve(root+'/runtime-inbox');fs.mkdirSync(out,{recursive:true});
 for(const packet of packets){const target=path.join(out,packet.role+'.json'),temp=target+'.tmp';fs.writeFileSync(temp,JSON.stringify(packet)+'\n');fs.renameSync(temp,target);}
 console.log(JSON.stringify(packets.map(p=>({role:p.role,tickets:p.tasks.length,bytes:Buffer.byteLength(JSON.stringify(p)),policy:p.policy_status}))));
}
if(process.argv[1]&&path.resolve(process.argv[1])===path.resolve(new URL(import.meta.url).pathname))main();
