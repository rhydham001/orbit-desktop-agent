const $=id=>document.getElementById(id)
const field=$('instructionInput')
const key=location.hash.slice(1)||sessionStorage.orbit
if(key)sessionStorage.orbit=key
history.replaceState(null,'','/')
let s={},writing=false,frame=-1,url,events='',lastDraft=0,notice='',online=false
let drafts=['',''],version=0
const text=(id,value)=>{if($(id).textContent!==value)$(id).textContent=value}
const live=()=>s.live&&s.status==='Watching'
const listening=()=>!!s.mic&&s.mic!=='Off'
async function api(route,body={}){
  const response=await fetch('/'+route,{method:'POST',headers:{'X-Orbit':key,'Content-Type':'application/json'},body:JSON.stringify(body)})
  if(!response.ok)throw Error('Launch Orbit using Start.cmd.')
  return route==='frame'?response.blob():response.json()
}
function message(value){notice=value;text('notice',value)}
async function update(route,body={}){
  const id=++version
  try{
    const state=await api(route,body)
    if(id===version){online=true;render(state)}
  }catch{online=false;render({error:'Disconnected. Open Start.cmd to reconnect.'})}
}
function mode(value){
  drafts[+writing]=field.value
  writing=value
  field.value=drafts[+value]
  message('')
  render(s)
  field.focus()
}
function render(state){
  s=state
  const provider=s.provider||'Cloud'
  text('jevToggle',s.routing?provider+' deciding...':provider+(s.cloud?' · On':' · Off'))
  $('jevToggle').classList.toggle('enabled',!!s.cloud)
  text('privacy',s.cloud?'Cloud routing':'On this PC')
  const paused=s.status==='Paused', on=listening(),running=live(),armed=on&&s.armed&&running
  for(const [id,phrase] of s.drafts||[]){
    if(id<=lastDraft)continue
    lastDraft=id
    field.value=(field.value+' '+phrase).trim()
  }
  $('shareButton').disabled=!!s.live||!online
  $('stopShareButton').disabled=!s.live&&!on
  $('driver').disabled=!!s.live
  $('devices').disabled=on
  $('micButton').disabled=!online||s.mic==='Finishing'
  $('micButton').classList.toggle('listening',on)
  text('micLabel',on?s.mic==='Starting'?'Starting…':'Stop mic':'Voice')
  $('level').value=s.level||0
  text('partial',s.partial||'')
  $('partial').hidden=!s.partial
  for(const id of ['command','write']){
    $(id).setAttribute('aria-pressed',String((id==='write')===writing))
    $(id).disabled=on
  }
  text('screenMode',paused?'PAUSED':running?'LIVE':s.live?'STARTING':'OFFLINE')
  text('screenSubtitle',running?s.title||'Desktop':paused?'Desktop input paused':s.live?'Connecting…':'Screen capture is off')
  text('frameRate',running?s.fps:0)
  text('frameState',running?s.ocr?'OCR ERROR':s.ready?'OCR READY':'READING':paused?'PAUSED':'OFF')
  text('topStatus',s.delay?'Switch apps · '+s.delay+'s':on?s.mic:running?'Agent active':'Ready')
  text('agentStatus',s.routing?'Matching with '+provider+'...':s.pending?'Awaiting confirmation':s.busy?'Working…':armed?'Voice commands active':on?'Dictating into your draft':'Ready for your input')
  text('coverTitle',paused?'Desktop control paused':s.live?'Connecting…':'Your screen is private')
  text('coverNote',paused?'Resume in the DeskDive HUD or stop this session. Drafting still works.':'Start the agent to share this display and control apps.')
  text('tip',s.cloud&&!writing&&running?'Unmatched commands go to '+provider+'. Switch to Write text for private dictation.':armed?'Speak a command. Say “stop listening” to turn off voice.':on?'Speak freely. Stop the mic to finish your draft.':writing?'Dictate or type, then copy your text or review it for another app.':running?'Voice runs recognized commands. Use Write text for dictation.':'Voice fills the editor. Start the agent to run commands.')
  text('notice',s.delay?'Switch to your destination and focus its text field · '+s.delay+'s':s.micError||s.error||notice)
  $('copy').hidden=!writing
  $('switchLabel').hidden=writing
  field.placeholder=writing?'Type here or start dictating…':'Try “Open Notepad”'
  $('sendButton').disabled=!online||!!s.busy||paused||!!s.pending
  text('sendButton',!s.live?'Start agent':writing?'Review ↗':'Run ↗')
  $('approval').hidden=!s.live||!s.pending
  text('confirmNote',s.switch?'Send "'+s.proposed+'"? Switch to the destination field within 4 seconds after confirmation.':'Confirm only in the original window. Use the switch delay to return to it.')
  text('yes',s.switch?'Confirm & switch':'Confirm')
  const log=s.live?s.events:[]
  if(events!==JSON.stringify(log)){
    events=JSON.stringify(log)
    $('welcomeState').hidden=log.length>0
    $('activityList').replaceChildren(...log.map(([cmd,msg,ms])=>{
      const div=document.createElement('div'),b=document.createElement('b')
      div.className='activity-entry'
      b.textContent=cmd+(ms===null?'':' · '+ms+' ms')
      div.append(b,document.createTextNode(msg))
      return div
    }))
    $('activityArea').scrollTop=$('activityArea').scrollHeight
  }
  const times=s.live?s.times:[]
  text('headlineLatency',times.length?times.at(-1)+' ms':'—')
  const sorted=[...times].sort((a,b)=>a-b)
  for(const [id,p] of [['median',.5],['p95',.95]])text(id,times.length?sorted[Math.ceil(times.length*p)-1]+' ms':'—')
  const samples=s.live?s.voiceTimes||[]:[]
  const latest=samples.at(-1)
  const below=samples.filter(v=>v.ms<1000).length
  const voiceP95=group=>group.length?Math.ceil(group.map(v=>v.ms).sort((a,b)=>a-b)[Math.ceil(group.length*.95)-1])+' ms':'--'
  text('voiceLatest',latest?latest.route+' / '+latest.ms+' ms':'Waiting for speech')
  text('voiceRatio',samples.length?below+' / '+samples.length+' under 1s':'Target < 1s')
  text('voiceLocal','Local P95 '+voiceP95(samples.filter(v=>v.route==='Local')))
  text('voiceCloud','Cloud P95 '+voiceP95(samples.filter(v=>v.route!=='Local')))
  $('voiceGoal').value=samples.length?below/samples.length:0
  $('voiceGoal').classList.toggle('miss',!!latest&&latest.ms>=1000)
  if(!running){
    frame=-1
    $('preview').hidden=true
    $('preview').removeAttribute('src')
    $('cover').hidden=false
    if(url)URL.revokeObjectURL(url)
  }
}
async function refresh(){
  const id=version
  try{
    const state=await api('state')
    if(id!==version)return
    online=true
    render(state)
    if(live()&&s.frames&&s.frames!==frame){
      const blob=await api('frame')
      if(id===version&&live()&&blob.type.startsWith('image/')){
        if(url)URL.revokeObjectURL(url)
        $('preview').src=url=URL.createObjectURL(blob)
        $('preview').hidden=false
        $('cover').hidden=true
        frame=s.frames
      }
    }
  }catch{online=false;render({error:'Disconnected. Open Start.cmd to reconnect.'})}
  finally{setTimeout(refresh,150)}
}
function start(){message('');return update('start',{driver:$('driver').value})}
async function send(){
  if(!s.live)return start()
  const value=field.value.trim()
  if(!value)return message('Enter a command or start the microphone.')
  if(!live())return message('Wait until desktop control is live.')
  if(onDraft())return message('Stop the microphone to finish your draft first.')
  if(value.length>1450||/[\r\n]/.test(value))return message('Use Copy for long or multiline text. Direct typing supports one line up to 1,450 characters.')
  message('')
  await update('run',{text:writing?'type '+value:value,delay:!writing&&$('delay').checked})
}
function onDraft(){return listening()&&!(s.armed&&live())}
$('shareButton').onclick=start
$('stopShareButton').onclick=()=>{message('');update('stop')}
$('command').onclick=()=>mode(false)
$('write').onclick=()=>mode(true)
$('clearButton').onclick=()=>update('clear')
$('micButton').onclick=()=>{
  message('')
  update('mic',{on:!listening(),commands:!writing&&live(),device:$('devices').value?Number($('devices').value):null})
}
$('sendButton').onclick=send
$('yes').onclick=()=>update('run',{text:'confirm action',delay:!s.switch&&$('delay').checked})
$('no').onclick=()=>update('run',{text:'cancel action'})
$('copy').onclick=async()=>{
  if(!field.value)return message('Enter some text first.')
  try{await navigator.clipboard.writeText(field.value);message('Copied. Paste with Ctrl+V.')}
  catch{field.select();message('Press Ctrl+C to copy the selection.')}
}
field.oninput=()=>{message('');if(s.switch&&s.pending)update('run',{text:'cancel action'})}
field.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing&&(!writing||e.ctrlKey)){e.preventDefault();$('sendButton').click()}}
$('help').onclick=()=>$('guide').showModal()
$('close').onclick=()=>$('guide').close()
document.querySelectorAll('[data-prompt]').forEach(b=>b.onclick=()=>{
  if(listening())return message('Stop the microphone first.')
  if(writing)mode(false)
  field.value=b.dataset.prompt
  field.focus()
})
window.addEventListener('pagehide',()=>{if(s.live||listening())fetch('/stop',{method:'POST',headers:{'X-Orbit':key,'Content-Type':'application/json'},body:'{}',keepalive:true})})
api('devices').then(list=>list.forEach(([id,label])=>$('devices').add(new Option(label,id)))).catch(()=>{})
refresh()

function setupProvider(){
  const name=$('provider').value
  const env=name==='OpenRouter'?'OPENROUTER_API_KEY':'TYPESAFE_API_KEY'
  $('keyLink').href=name==='OpenRouter'?'https://openrouter.ai/settings/keys':'https://console.typesafe.ai/'
  text('jevSource',s.envProviders?.includes(name)?'Leave blank to use '+env+'.':'Only a verified key can be saved in Windows Credential Manager.')
  $('jevSetup').hidden=!!s.cloud
  text('jevSave',s.cloud?(s.saved?'Disable & forget key':'Disable '+name):'Test & enable')
}
$('provider').onchange=()=>{
  $('jevKey').value=''
  text('jevFeedback','')
  setupProvider()
}
$('jevToggle').onclick=()=>{
  $('provider').value=s.provider||'OpenRouter'
  setupProvider()
  text('jevFeedback',s.cloud?s.provider+' is enabled. Try "Make this page bigger".':'')
  $('jevDialog').showModal()
}
$('jevClose').onclick=()=>$('jevDialog').close()
$('jevDialog').onclose=()=>{$('jevKey').value='';$('jevRemember').checked=false}
$('jevSave').onclick=async()=>{
  const enable=!s.cloud
  const provider=$('provider').value
  const secret=$('jevKey').value.trim()
  if(enable&&!secret&&!s.envProviders?.includes(provider))return text('jevFeedback','Enter your '+provider+' key first.')
  $('jevKey').value=''
  $('jevSave').disabled=$('provider').disabled=true
  text('jevFeedback',enable?'Checking '+provider+' with a sample command...':'Disabling...')
  try{
    const result=await api('routing',{provider,enable,key:secret,remember:$('jevRemember').checked})
    await update('state')
    setupProvider()
    text('jevFeedback',result.error||(result.enabled?'Test passed. '+provider+' is ready.':provider+' is off. Commands stay local.'))
  }catch{text('jevFeedback','Could not contact Orbit. Check the launcher.')}
  finally{$('jevSave').disabled=$('provider').disabled=false}
}

