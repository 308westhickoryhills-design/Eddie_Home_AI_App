const $=s=>document.querySelector(s), root=$('article'),notice=$('#notice')
let page='Setup',state,c,inv,selectedRoom=''
const pages=['Overview','Setup','AI settings','Voice satellites','Permissions','Phrases','Room Manager','Energy','Usage','Diagnostics']
const steps=['Welcome','Connect Gemini','Choose a model','Connect Assist','Voice satellites','Permissions','Test Eddie']
function el(parent,tag,text,cls){
 const n=document.createElement(tag); if(text!=null)n.textContent=text
 if(cls)n.className=cls;parent.append(n);return n
}
function card(title,desc,parent=root){
 const n=el(parent,'section'); el(n,'h2',title);if(desc)el(n,'p',desc);return n
}
function field(p,label,value='',type='text'){
 const l=el(p,'label',label),n=el(l,Array.isArray(type)?'select':type==='textarea'?'textarea':'input')
 if(Array.isArray(type))for(const x of type)n.add(new Option(x,x))
 else if(type==='textarea')n.rows=4
 else n.type=type
 if(type==='checkbox')n.checked=value;else n.value=value
 n.autocomplete='off';return n
}
function button(p,label,fn,primary=false){
 const b=el(p,'button',label,primary?'primary':'')
 b.onclick=async()=>{b.disabled=true;notice.textContent=''
 try{await fn()}catch(e){notice.textContent=e.message}finally{b.disabled=false}}
 return b
}
async function api(op,data={}){
 const r=await fetch('admin',{method:'POST',headers:{'Content-Type':'application/json','X-Eddie':'1'},body:JSON.stringify({op,...data})})
 if(r.status===403)throw Error('Open Eddie through Home Assistant Ingress as administrator.')
 const x=await r.json();if(!r.ok)throw Error(x.error||'Request failed');return x
}
async function refresh(op='state',data={}){
 state=await api(op,data);c=state.config;inv=state.inventory;render()
 if(op!=='state'&&op!=='step')notice.textContent='Saved. Device updates may take up to 25 seconds.'
}
function go(p){page=p;notice.textContent='';render();window.scrollTo(0,0)}
const entries=o=>Object.entries(o||{})
const money=n=>'$'+(n/1e6).toFixed(4)
function overview(){
 const grid=el(root,'div',null,'grid')
 const sum=k=>state.stats.reduce((n,r)=>n+r[k],0)
 const percent=c.budget?100*sum('cost')/1e6/c.budget:100
 for(const [label,value] of [['Today',sum('daily')+' requests'],['Today · estimate',money(sum('daily_cost'))],['Month · UTC',sum('requests')+' requests'],['Month · estimate',money(sum('cost'))],['Satellites online',state.online?entries(inv.sats).filter(([,s])=>s.online).length:'—'],['Last request',state.recent.length?state.recent[0].total_ms+' ms':'—']])el(card(label,'',grid),'span',value,'stat')
 const box=card('Monthly budget · $'+c.budget,'Estimates include unfinished requests. Google billing can differ.')
 el(box,'progress').value=Math.min(1,percent/100)
 const warning=[100,90,75,50].find(x=>percent>=x)
 if(warning)el(box,'b',warning===100?'Cutoff active':warning+'% warning')
 el(box,'p',(c.model||'No model selected')+' · '+(c.checked?'Discovery succeeded '+new Date(c.checked*1000).toLocaleString():'Credentials unverified'))
 for(const r of state.stats)el(box,'p',r.model+' · '+r.input+' in / '+r.output+' out / '+r.thinking+' thinking · '+money(r.cost))
 el(box,'small',state.recent.filter(r=>r.status==='interrupted').length+' interrupted among recent requests')
}
function connect(){
 const p=card('Paid Gemini API','Verify billing in Google AI Studio first. Eddie cannot verify your plan. Questions and recent context go to Google. Keys stay in private app data after submission.')
 const key=field(p,'API key · leave blank to refresh stored key','','password')
 const paid=field(p,'I verified this project has paid billing enabled ',false,'checkbox')
 button(p,'Validate & discover',async()=>{const value=key.value.trim();key.value='';await refresh('discover',{key:value,paid:paid.checked});notice.textContent=entries(c.models).length+' compatible models found.'},true)
}
function settings(){
 const models=Object.keys(c.models),p=card('Conversation','Choose explicitly. Eddie never switches models on its own.')
 if(!models.length){el(p,'p','No compatible models found. Validate a paid key first.');return}
 const model=field(p,'Model',c.model||(models.includes(state.default)?state.default:''),['',...models])
 const detail=el(p,'small')
 model.onchange=()=>{const limits=c.models[model.value];detail.textContent=limits?'Provider limits · '+(limits[0]||'unknown')+' input / '+(limits[1]||'unknown')+' output tokens':''};model.onchange()
 const level=field(p,'Thinking',c.level,['minimal','medium','high'])
 const persona=field(p,'Personality',c.persona,'textarea')
 button(p,'Use updated default personality',()=>{persona.value=state.default_persona;notice.textContent='Review the prompt, then Save settings.'})
 const limit=field(p,'Response token limit',c.limit,'number')
 const budget=field(p,'Monthly limit · whole USD',c.budget,'number'),daily=field(p,'Daily request limit',c.daily,'number')
 button(p,'Save settings',()=>refresh('save',{model:model.value,level:level.value,persona:persona.value,limit:+limit.value,budget:+budget.value,daily:+daily.value}),true)
}
function pairing(){
 const p=card('Pair Home Assistant','Install the companion folder, restart Home Assistant and add Eddie Home AI under Devices & services. Paste the pairing token into the integration. Never share it.')
 button(p,'Reveal pairing token',async()=>{const n=el(p,'pre',(await api('pair')).token);setTimeout(()=>n.remove(),30000)})
 button(p,'Refresh connection',()=>refresh())
 if(!state.online)return
 const a=card('Eddie pipeline · '+inv.pipeline,'Uses your existing speech services. The preferred assistant stays unchanged.')
 if(inv.pipeline!=='Ready'&&inv.stt.length&&inv.tts.length){
 const stt=field(a,'Speech to text',inv.stt[0],inv.stt),tts=field(a,'Text to speech',inv.tts[0],inv.tts)
 button(a,'Request Eddie pipeline',()=>refresh('pipeline',{stt:stt.value,tts:tts.value}),true).disabled=inv.pipeline!=='Not configured'
 }else if(inv.pipeline!=='Ready')el(a,'p','In Settings → Voice assistants, add Eddie with the Eddie agent and turn off “Prefer handling commands locally”. Verify speech services there.')
}
function satellites(){
 const p=card('Assist satellites','Primary assistant only. If no selector appears, choose Eddie on the device page in Home Assistant. Opt out stops automation. Restore first to switch back.')
 const auto=field(p,'Enroll newly discovered satellites ',c.auto,'checkbox')
 button(p,'Save enrollment preference',()=>refresh('voice',{items:{},auto:auto.checked})).disabled=!state.online
 const checks=[]
 for(const [id,s] of entries(inv.sats)){
 const r=el(p,'div',null,'row'),box=field(r,s.name+' · '+s.area+' ',false,'checkbox');checks.push([id,box,s])
 el(r,'p',[s.platform,s.online?'Online':'Offline',s.current||'Manual assignment',c.policy[id]||'Unmanaged'].join(' · '))
 el(r,'small','Options: '+s.options.join(', ')+' · Feature flags '+s.features)
 for(const [label,v] of [['Assign','assign'],['Restore','restore'],['Opt out','off']])button(r,label,()=>refresh('voice',{items:{[id]:v}})).disabled=(!s.selector&&v==='assign')||(v==='restore'&&!c.previous[id])
 }
 if(!checks.length)el(p,'p','No registered satellites reported.')
 for(const all of [false,true])button(p,all?'Assign all compatible':'Assign selected',()=>refresh('voice',{items:Object.fromEntries(checks.filter(([id,b,s])=>s.selector&&(all?c.policy[id]!=='off'&&s.options.includes('Eddie'):b.checked)).map(([id])=>[id,'assign']))})).disabled=!checks.length
}
function permissions(){
 const p=card('Household access','Shared speakers have equal access. Approve only safe devices. Inspect each scene and fan before allowing control. Home Assistant exposure is also required.')
 const items=entries(inv.entities),q=field(p,'Search'),area=field(p,'Room','',['',...new Set(items.map(([,i])=>i.area).filter(Boolean))]),domain=field(p,'Domain','',['',...new Set(items.map(([,i])=>i.id.split('.')[0]))])
 const list=el(p,'div'),changes={}
 function draw(){
 list.replaceChildren()
 const visible=items.filter(([,i])=>(!area.value||area.value===i.area)&&(!domain.value||i.id.startsWith(domain.value+'.'))&&(i.name+' '+i.id).toLowerCase().includes(q.value.toLowerCase()))
 button(list,'Mark visible exposed devices read-only',()=>{for(const [id,i] of visible)if(i.exposed)changes[id]='read';draw()})
 for(const [id,i] of visible){
 const f=field(list,i.name+' · '+i.area+' · '+i.id+(i.exposed?'':' · not exposed'),changes[id]||c.access[id]||'off',i.exposed?(i.control?['off','read','control']:['off','read']):['off'])
 f.onchange=()=>changes[id]=f.value
 }}
 q.oninput=area.onchange=domain.onchange=draw;draw()
 button(p,'Save permissions',()=>refresh('permissions',{items:changes}),true)
}
function phrases(){
 const p=card('Phrase Manager','Exact spoken shortcuts, no AI calls or restart after saving. Select a predefined action; devices still need Home Assistant exposure and Eddie permission. Shortcuts never override unrelated built-in commands.')
 if(!inv.phrase_support)el(p,'p','Update the companion integration to 0.1.5 or newer and wait for Assist synchronization before testing shortcuts.')
 const actions=state.phrase_actions||[], labels=Object.fromEntries(actions.map(a=>[a.id,a.label]))
 const phrase=field(p,'Spoken phrase');phrase.placeholder='e.g. cut the tunes'
 const action=field(p,'Local action','',[]);action.add(new Option('Choose an action',''))
 for(const a of actions)action.add(new Option(a.label,a.id))
 button(p,'Add phrase',()=>refresh('phrase_add',{phrase:phrase.value,action:action.value}),true)
 button(p,'Restore missing default phrases',()=>refresh('phrase_defaults'))
 const all=Object.entries(c.phrases||{}).sort((a,b)=>a[0].localeCompare(b[0]))
 const list=card('Saved phrases','Remove a shortcut to customize the list. The ordinary built-in commands still work.')
 const search=field(list,'Filter phrases'),count=el(list,'p'),rows=el(list,'div')
 function draw(){
  rows.replaceChildren()
  const q=search.value.toLowerCase().trim()
  const visible=all.filter(([k,v])=>(k+' '+(labels[v]||v)).toLowerCase().includes(q))
  count.textContent=visible.length+' of '+all.length+' phrases'
  for(const [k,v] of visible){const row=el(rows,'div',null,'row');el(row,'b',k);el(row,'p',labels[v]||v);button(row,'Remove '+k,()=>refresh('phrase_remove',{phrase:k}))}
 }
 search.oninput=draw;draw()
}
const roomDefaults={enabled:false,satellite:'',pause:false,pause_players:[],presence:[],noise:'',noise_threshold:-45,quiet_minutes:10,mode:'monitor',shutdown:[],quiet_start:'22:00',quiet_end:'07:00',snooze_until:0}
function roomManager(){
 const p=card('Room Manager','Set up one room at a time. Devices must already be exposed to Assist and approved in Permissions. New rooms start disabled and in monitor-only mode; saving does not grant additional access. Only a Home Assistant administrator can change these settings.')
 const rooms=c.rooms||{},allSats=entries(inv.sats),items=entries(inv.entities)
 const found={}
 for(const [id,i] of [...allSats,...items])if(i.area_id)found[i.area_id]=i.area||i.area_id
 for(const id of Object.keys(rooms))if(!found[id])found[id]=id+' (not currently reported)'
 const area=field(p,'Choose a room','',[]);area.add(new Option('Select a room',''))
 for(const [id,label] of entries(found).sort((a,b)=>a[1].localeCompare(b[1])))area.add(new Option(label,id))
 if(!found[selectedRoom])selectedRoom=''
 area.value=selectedRoom
 area.onchange=()=>{selectedRoom=area.value;render()}
 if(!state.online||!inv.room_support)el(p,'p','Room setup is unavailable until the current Eddie companion integration has connected. Existing rooms can still be disabled or removed.')
 if(!selectedRoom)return
 const id=selectedRoom,saved=rooms[id],r={...roomDefaults,...saved},online=state.online&&inv.room_support===true
 const availableSats=allSats.filter(([,i])=>i.area_id===id)
 const status=inv.room_status?.[id]?.status
 el(p,'p',online?(status||'No room status reported yet.'):'Status unavailable while Assist is disconnected.')
 if(saved){
  button(p,'Disable room now',()=>refresh('room_disable',{area:id})).disabled=!r.enabled
  button(p,'Snooze vacancy for 60 minutes',()=>refresh('room_snooze',{area:id,minutes:60}))
  button(p,'Clear snooze',()=>refresh('room_snooze',{area:id,minutes:0})).disabled=!(r.snooze_until*1000>Date.now())
  if(r.snooze_until*1000>Date.now())el(p,'p','Vacancy snoozed until '+new Date(r.snooze_until*1000).toLocaleString())
  button(p,'Remove room settings',()=>{if(confirm('Remove this room profile? Other rooms will not change.'))return refresh('room_remove',{area:id})})
 }
 if(!online)return
 const setup=card('1. Voice satellite','Choose the voice assistant in this area. Only actions from the selected room satellite will trigger voice priority.')
 const enabled=field(setup,'Enable room manager ',r.enabled,'checkbox')
 const sat=field(setup,'Voice satellite','',[]);sat.add(new Option('Select a satellite',''))
 for(const [key,i] of availableSats)sat.add(new Option(i.name,key))
 if(r.satellite&&!availableSats.some(([key])=>key===r.satellite))sat.add(new Option('Previously selected satellite (unavailable)',r.satellite))
 sat.value=r.satellite
 const voice=card('2. Media pausing','Pause only selected players while the room assistant is listening. Already-paused or stopped players are left alone. Choose players in this room that support both pause and resume.')
 const pause=field(voice,'Enable voice-priority pausing ',r.pause,'checkbox')
 const pauseList=el(voice,'div')
 const detect=card('3. Presence and quiet detection','Select sensors that report on when occupied and off when absent. Bed sensors are valuable in bedrooms. Ambient noise is supporting evidence only, never proof that a room is empty.')
 const presence=el(detect,'div')
 const noise=field(detect,'Optional noise sensor','',[]);noise.add(new Option('None',''))
 const same=items.filter(([,i])=>i.area_id===id&&i.exposed)
 const read=same.filter(([k])=>c.access[k]==='read')
 for(const [key,i] of read.filter(([,i])=>i.id.startsWith('sensor.')&&/^dbfs$/i.test(i.unit||'')))noise.add(new Option(i.name+' ('+i.unit+')',key))
 if(r.noise&&!Array.from(noise.options).some(o=>o.value===r.noise))noise.add(new Option('Previously selected sensor (no longer approved)',r.noise))
 noise.value=r.noise
 const threshold=field(detect,'Quiet noise threshold (dBFS: -120 to 0)',r.noise_threshold,'number');threshold.min=-120;threshold.max=0;threshold.step=1
 const minutes=field(detect,'Minutes without occupancy before check-in',r.quiet_minutes,'number');minutes.min=1;minutes.max=120;minutes.step=1
 const start=field(detect,'Quiet hours start',r.quiet_start,'time'),end=field(detect,'Quiet hours end',r.quiet_end,'time')
 el(detect,'small','During quiet hours, the room will not prompt or turn off devices. Identical start/end times disable quiet hours.')
 const shut=card('4. Vacancy behavior','Choose what may be turned off and how. Monitor only shows what would happen. Ask first requires an affirmative reply. Automatic off requires independently verified absence and a continuous occupancy/presence sensor (such as mmWave); motion alone is not enough. Silence alone or no answer does not authorize shutdown.')
 const mode=field(shut,'Vacancy mode','',[])
 for(const [k,label] of [['monitor','Monitor only'],['ask','Ask before turning off'],['auto','Auto-off after verified vacancy']])mode.add(new Option(label,k))
 mode.value=r.mode
 const shutdownList=el(shut,'div')
 const selected={pause:new Set(r.pause_players),presence:new Set(r.presence),shutdown:new Set(r.shutdown)}
 const safe=i=>i.control===true&&i.group!==true&&i.platform!=='group'&&!/pump|garage|gate|inverter|alarm|lock|heater|furnace|boiler|motor|valve|door|relay|charger|outlet|breaker|siren/i.test(i.id+' '+i.name)
 function list(p,heading,key,candidates){
  p.replaceChildren();el(p,'h3',heading)
  if(!candidates.length)el(p,'p','No eligible devices. Check their room, capabilities and Permissions.')
  for(const [k,i] of candidates){
   const f=field(p,i.name+' ('+i.id+') ',selected[key].has(k),'checkbox')
   f.onchange=()=>f.checked?selected[key].add(k):selected[key].delete(k)
  }
  for(const k of selected[key])if(!candidates.some(([x])=>x===k)){
   const f=field(p,(inv.entities?.[k]?.name||'Previously selected device')+' — no longer eligible (uncheck to remove) ',true,'checkbox')
   f.onchange=()=>{if(!f.checked){selected[key].delete(k);f.parentElement.remove()}}
  }
 }
 function choices(){
  const satelliteDevices=new Set(allSats.map(([,i])=>i.device))
  const controls=same.filter(([k,i])=>c.access[k]==='control'&&safe(i))
  const media=controls.filter(([,i])=>i.id.startsWith('media_player.')&&i.group===false&&i.device&&!satelliteDevices.has(i.device))
  list(pauseList,'Media players','pause',media.filter(([,i])=>Number.isInteger(i.features)&&(i.features&16385)===16385))
  list(shutdownList,'Shutdown devices','shutdown',[...controls.filter(([,i])=>i.id.startsWith('light.')),...media.filter(([,i])=>Number.isInteger(i.features)&&(i.features&256)===256)])
 }
 list(presence,'Presence sensors','presence',read.filter(([,i])=>i.id.startsWith('binary_sensor.')&&['','occupancy','motion','presence'].includes(i.kind||'')))
 sat.onchange=choices;choices()
 button(shut,'Save room settings',()=>refresh('room_save',{area:id,profile:{enabled:enabled.checked,satellite:sat.value,pause:pause.checked,pause_players:[...selected.pause],presence:[...selected.presence],noise:noise.value,noise_threshold:+threshold.value,quiet_minutes:+minutes.value,mode:mode.value,shutdown:[...selected.shutdown],quiet_start:start.value,quiet_end:end.value,snooze_until:r.snooze_until}}),true)
}
function energy(){
 const p=card('Read-only sources','Select approved read-only sensors. Values reflect the last synchronization. Verify units and device names before interpreting readings.')
 const items=entries(inv.entities).filter(([k,i])=>c.access[k]==='read'&&/^(sensor|climate|binary_sensor)\./.test(i.id))
 const capacity=field(p,'Usable battery capacity in kWh · 0 disables runtime estimate. Use a discharge-positive power sensor.',c.capacity,'number')
 const mapping={}
 for(const label of ['Solar','Home demand','Battery charge','Battery power','Grid','HVAC','Temperature','Humidity','Freezer']){
 const f=field(p,label,'',[]);f.add(new Option('Unmapped',''))
 const hints={'Solar':/solar|pv |photovoltaic/i,'Home demand':/load|consumption|demand/i,'Battery charge':/soc|state of charge|battery level/i,'Battery power':/battery.*power|discharge/i,'Grid':/grid|import|export/i,'HVAC':/climate/i,'Temperature':/temperature/i,'Humidity':/humidity/i,'Freezer':/freezer/i}
 const score=i=>Number(hints[label].test([i.name,i.id,i.kind,i.model].join(' ')))
 for(const [id,i] of [...items].sort((a,b)=>score(b[1])-score(a[1])))f.add(new Option([score(i)?'Suggested':'',i.name,i.model,i.kind,i.unit].filter(Boolean).join(' · '),id))
 f.value=c.mapping[label]||'';mapping[label]=f
 const v=el(p,'small');f.onchange=()=>v.textContent=state.online?(inv.entities[f.value]?.value||'No reading'):'Disconnected';f.onchange()
 }
 button(p,'Save sources',()=>refresh('monitor',{capacity:+capacity.value,mapping:Object.fromEntries(entries(mapping).map(([k,f])=>[k,f.value]))}),true)
}
function test(){
 const p=card('Conversation test','Each run uses the selected paid model. This test cannot operate devices.')
 const q=field(p,'Prompt','In one short sentence, what is a kilowatt-hour?')
 const out=el(p,'p')
 button(p,'Ask Eddie',async()=>{out.textContent='Waiting…';out.textContent=(await api('test',{text:q.value})).text},true)
 button(p,'Benchmark · 3 paid calls',async()=>{out.replaceChildren();for(const text of ['Define humidity briefly.','How many Wh is 2 kWh?','Give two tips for keeping a freezer cold.']){const t=performance.now();await api('test',{text});el(out,'span',text+' '+Math.round(performance.now()-t)+' ms. ')}})
}
function diagnostics(){
 pairing()
 const p=card('Request log · '+state.version,'No prompts or secrets recorded. If Assist disconnects, verify the app hostname and reconfigure the pairing token. Restore satellite assignments before uninstalling.')
 for(const r of state.recent)el(p,'p',[r.day,r.model,r.status,r.first_ms+' ms first token',r.total_ms+' ms total',money(r.cost)].join(' · '))
 button(p,'Export settings',()=>{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify({...c,persona:undefined},null,2)]));a.download='eddie-settings.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)})
 button(p,'Issue private app token',async()=>{const n=el(p,'pre',(await api('issue')).token);setTimeout(()=>n.remove(),30000)})
 button(p,'Revoke all private app tokens',()=>{if(confirm('Disconnect all Synapse clients?'))return refresh('revoke')})
}
function render(){
 $('#health').textContent=state.online?'Assist connected':'App online · Assist pending'
 const nav=$('nav');nav.replaceChildren();for(const p of pages)button(nav,p,()=>go(p),p===page)
 root.replaceChildren();el(root,'h1',page)
 if(!state.online&&['Voice satellites','Permissions','Room Manager','Energy'].includes(page))el(root,'p','Assist disconnected. Inventory may be stale. Check Diagnostics.')
 if(page==='Setup'){
 const i=c.step;el(root,'small','STEP '+(i+1)+' OF 7 · '+steps[i]);el(root,'progress').value=(i+1)/7
 const welcome=()=>card('Welcome home','The app and settings database are responding. Connect paid Gemini, then pair Assist. You can return to any step. Nothing is assigned by default.')
 ;[welcome,connect,settings,pairing,satellites,permissions,test][i]()
 if(i===6)el(root,'small',c.model?'Saved model · '+c.model+' · '+(state.online?'Assist connected':'Assist pending'):'Save a model before testing.')
 if(i)button(root,'Back',()=>refresh('step',{value:i-1}))
 button(root,i===6?'Open dashboard':'Continue',()=>i===6?go('Overview'):refresh('step',{value:i+1}),true)
 }else ({Overview:overview,'AI settings':()=>{connect();settings();test()},'Voice satellites':satellites,Permissions:permissions,Phrases:phrases,'Room Manager':roomManager,Energy:energy,Usage:()=>{overview();settings()},Diagnostics:diagnostics})[page]()
 button(root,'Refresh',()=>refresh())
}
refresh().catch(e=>notice.textContent=e.message)
setInterval(()=>{if(['Overview','Voice satellites'].includes(page)&&!$('article .row input:checked')&&!$('article :focus'))refresh().catch(e=>notice.textContent=e.message)},30000)
