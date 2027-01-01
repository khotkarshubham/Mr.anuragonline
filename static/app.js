"use strict";
const $=id=>document.getElementById(id);
let chats=[],cur=null,busy=false,images=[],newName=false,loadId=0,authenticated=false,profileChat=null;
const log=$("log"), text=$("text");
async function api(url,opt={}){const r=await fetch(url,opt);if(!r.ok){const e=await r.json().catch(()=>({}));if(r.status===401&&authenticated){authenticated=false;$("login").hidden=false}throw new Error(typeof e.detail==="string"?e.detail:"Request failed ("+r.status+")")}return r}
function notice(msg=""){ $("notice").textContent=msg;$("notice").hidden=!msg; }
function scroll(){log.scrollTop=log.scrollHeight}
function message(role,value,importId){const d=document.createElement("article"),meta=document.createElement("div"),content=document.createElement("div");d.className="m "+(["user","assistant","import","error"].includes(role)?role:"assistant");meta.className="meta";meta.textContent=({user:"You",assistant:"mr.anuragonline",import:"Imported transcript",error:"Request issue"})[role]||"Assistant";content.className="content";content.textContent=value;d.append(meta,content);if(role==="assistant"||role==="import"){const copy=document.createElement("button");copy.className="copy";const replyText=()=>role==="assistant"?(content.textContent.match(/(?:^|\n)Reply:\s*\n?([\s\S]+)$/i)?.[1]?.trim()||content.textContent):content.textContent;const copyLabel=()=>importId?"Copy preview":role==="assistant"&&replyText()!==content.textContent?"Copy reply":"Copy";copy.textContent=copyLabel();copy.onclick=async()=>{try{await navigator.clipboard.writeText(replyText());copy.textContent="Copied";setTimeout(()=>copy.textContent=copyLabel(),1400)}catch{notice("Clipboard unavailable; select and copy the reply.")}};meta.append(copy)}if(importId){const view=document.createElement("button");view.className="copy";view.textContent="Read full chat";view.onclick=()=>showTranscript(cur,importId);meta.append(view)}log.append(d);scroll();return {d,content,meta}}
function empty(){log.replaceChildren();const el=document.createElement("div");el.className="empty";const a=document.createElement("div");a.className="avatar";a.textContent="A";const h=document.createElement("h2");h.textContent="Your digital wingman";const p=document.createElement("p");p.textContent="Tell me the situation, share your chat, or attach screenshots. I’ll read the tone and help you respond in your own voice.";const buttons=document.createElement("div");buttons.className="suggestions";["Help me reply naturally","Analyze overall chat dynamics","Suggest a friendly opener","Help me make a plan"].forEach(value=>{const b=document.createElement("button");b.textContent=value;b.onclick=()=>{text.value=value;text.focus();fit()};buttons.append(b)});const context=document.createElement("button");context.textContent="Set coaching context";context.onclick=openProfile;buttons.prepend(context);el.append(a,h,p,buttons);log.append(el)}
function heading(){const chat=chats.find(x=>x.id===cur);$("chatname").textContent=chat?.title||"New conversation";$("rename").disabled=!cur||busy;$("delete").disabled=!cur||busy;$("new").disabled=busy;$("send").disabled=busy;$("attach").disabled=busy;$("import").disabled=busy;$("profile").disabled=busy;$("dynamics").disabled=busy}
function renderList(){const q=$("search").value.trim().toLowerCase();$("chats").replaceChildren();for(const c of chats.filter(x=>x.title.toLowerCase().includes(q))){const b=document.createElement("button");b.className="chatitem"+(c.id===cur?" active":"");b.setAttribute("role","listitem");const a=document.createElement("span");a.className="avatar";a.textContent=(Array.from(c.title)[0]||"A").toUpperCase();const label=document.createElement("span");label.className="label";label.textContent=c.title;b.append(a,label);b.onclick=()=>open(c.id);$("chats").append(b)}heading()}
async function refresh(){chats=await(await api("/api/chats")).json();renderList()}
async function open(id){if(busy)return;const seq=++loadId;cur=id;notice();renderList();$("sidebar").classList.remove("open");try{const items=await(await api("/api/chats/"+id+"/messages")).json();if(seq!==loadId)return;log.replaceChildren();if(!items.length)empty();else items.forEach(x=>message(x.role,x.content,x.import_id));scroll()}catch(e){notice(e.message)}}
function setBusy(v){busy=v;heading()}
function fit(){text.style.height="auto";text.style.height=Math.min(text.scrollHeight,160)+"px"}
function renderFiles(){const el=$("attachments");el.replaceChildren();images.forEach((f,i)=>{const chip=document.createElement("div");chip.className="chip";const name=document.createElement("span");name.textContent=f.name;const remove=document.createElement("button");remove.textContent="×";remove.setAttribute("aria-label","Remove "+f.name);remove.onclick=()=>{if(!busy){images.splice(i,1);renderFiles()}};chip.append(name,remove);el.append(chip)});el.hidden=!images.length}
async function ensureChat(title=""){if(cur)return cur;const fd=new FormData();if(title)fd.append("title",title);const c=await(await api("/api/chats",{method:"POST",body:fd})).json();cur=c.id;await refresh();return cur}
$("new").onclick=()=>{if(busy)return;newName=true;$("dialogtitle").textContent="Create a conversation";$("titleinput").value="";$("nameDialog").showModal();$("titleinput").focus()};
$("rename").onclick=()=>{if(!cur||busy)return;newName=false;$("dialogtitle").textContent="Rename conversation";$("titleinput").value=chats.find(x=>x.id===cur)?.title||"";$("nameDialog").showModal();$("titleinput").select()};
$("cancelname").onclick=()=>$("nameDialog").close();
$("nameform").onsubmit=async e=>{e.preventDefault();const name=$("titleinput").value.trim();if(!name)return;try{if(newName){cur=null;await ensureChat(name);log.replaceChildren();empty();$("sidebar").classList.remove("open")}else{const fd=new FormData();fd.append("title",name);await api("/api/chats/"+cur,{method:"PATCH",body:fd});await refresh()}$("nameDialog").close();notice()}catch(err){notice(err.message);$("nameDialog").close()}};
$("delete").onclick=async()=>{if(!cur||busy||!confirm("Delete this conversation and its imported chats?"))return;try{await api("/api/chats/"+cur,{method:"DELETE"});cur=null;++loadId;empty();await refresh()}catch(e){notice(e.message)}};
const profileForm=$("profileForm");
function profileError(msg=""){$("profileError").textContent=msg;$("profileError").hidden=!msg}
async function openProfile(){
 if(busy)return;profileChat=cur;profileForm.reset();profileError();$("saveProfile").disabled=false;$("clearProfile").disabled=false;$("profileDialog").showModal();
 if(!profileChat)return;
 $("saveProfile").disabled=true;$("clearProfile").disabled=true;
 try{const p=await(await api("/api/chats/"+profileChat+"/profile")).json();
 if(!$("profileDialog").open||profileChat!==cur)return;
 for(const [k,v] of Object.entries(p)){const input=profileForm.elements.namedItem(k);if(input)input.value=v}
 }catch(e){profileError(e.message);$("saveProfile").disabled=true;return}
 finally{$("clearProfile").disabled=false}
 $("saveProfile").disabled=false;
}
$("profile").onclick=openProfile;
$("cancelProfile").onclick=()=>$("profileDialog").close();
$("clearProfile").onclick=()=>{profileForm.reset();profileError();$("saveProfile").disabled=false};
profileForm.onsubmit=async e=>{
 e.preventDefault();if(busy||profileChat!==cur)return;
 const settings=Object.fromEntries(new FormData(profileForm));setBusy(true);$("saveProfile").disabled=true;profileError();
 try{const id=await ensureChat();profileChat=id;await api("/api/chats/"+id+"/profile",{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify(settings)});$("profileDialog").close();notice("Coaching context saved for this conversation.")}
 catch(err){profileError(err.message)}
 finally{setBusy(false);$("saveProfile").disabled=false}
};
$("search").oninput=renderList;
$("menu").onclick=()=>$("sidebar").classList.toggle("open");
$("attach").onclick=()=>$("files").click();
$("files").onchange=()=>{const next=[...$("files").files];if(images.length+next.length>4||next.some(f=>f.size>8*1024*1024)){notice("Choose up to 4 images, each under 8 MB.");$("files").value="";return}images.push(...next);$("files").value="";renderFiles();notice()};
$("import").onclick=()=>$("importfile").click();
async function uploadFile(id,file,index,count){
  let uploadId=null;
  const base="/api/chats/"+id+"/uploads";
  try{
    const fd=new FormData();fd.append("filename",file.name);fd.append("size",String(file.size));
    const opened=await(await api(base,{method:"POST",body:fd})).json();
    uploadId=opened.id;
    let offset=0;
    while(offset<file.size){
      const end=Math.min(file.size,offset+opened.chunk_bytes);
      const part=new FormData();part.append("offset",String(offset));part.append("file",file.slice(offset,end),"chunk");
      let result;
      for(let attempt=0;attempt<3;attempt++){
        try{result=await(await api(base+"/"+uploadId+"/chunk",{method:"POST",body:part})).json();break}
        catch(err){if(attempt===2)throw err;await new Promise(resolve=>setTimeout(resolve,700*(attempt+1)))}
      }
      if(!result||result.received<=offset||result.received>file.size)throw new Error("Upload progress could not be verified.");
      offset=result.received;
      notice("Uploading "+(index+1)+"/"+count+" · "+file.name+" · "+Math.floor(offset/file.size*100)+"%");
    }
    notice("Reading and indexing "+file.name+" locally…");
    return await(await api(base+"/"+uploadId+"/finish",{method:"POST"})).json();
  }catch(e){
    if(uploadId)await api(base+"/"+uploadId,{method:"DELETE"}).catch(()=>{});
    throw e;
  }
}
$("importfile").onchange=async()=>{
 const files=[...$("importfile").files];$("importfile").value="";
 if(!files.length||busy)return;
 setBusy(true);let total=0,completed=0,error="";
 try{
   await ensureChat(files[0].name.replace(/\.(txt|json|html?)$/i,"").slice(0,80)||"Imported chat");
   for(let i=0;i<files.length;i++){
     const result=await uploadFile(cur,files[i],i,files.length);
     total+=result.characters;completed++;
   }
 }catch(e){error=e.message}
 finally{setBusy(false);if(cur)await open(cur);notice(error?(completed?completed+" file(s) saved. ":"")+error:"Imported "+completed+" file(s), "+total.toLocaleString()+" characters. Ask the AI about this chat.");text.focus()}
};
let transcriptView=null;
async function loadTranscript(){
 const state=transcriptView;if(!state)return;
 $("moreTranscript").disabled=true;
 try{
   const r=await(await api("/api/chats/"+state.chat+"/imports/"+state.id+"/segments?after="+state.after)).json();
   if(state!==transcriptView)return;
   $("transcriptTitle").textContent=r.filename+" · "+r.characters.toLocaleString()+" characters";
   // Page replacement keeps the mobile DOM bounded, even for enormous histories.
   $("transcriptText").textContent=r.parts.map(p=>p.text).join("");
   $("transcriptText").scrollTop=0;
   state.after=r.next;
   $("moreTranscript").hidden=r.next===null;
 }catch(e){$("transcriptText").textContent=e.message}
 finally{$("moreTranscript").disabled=false}
}
function showTranscript(chat,id){
 transcriptView={chat,id,after:-1};
 $("transcriptText").textContent="Loading…";
 $("moreTranscript").hidden=false;
 $("transcriptDialog").showModal();
 loadTranscript();
}
$("closeTranscript").onclick=()=>{$("transcriptDialog").close();transcriptView=null};
$("transcriptDialog").onclose=()=>{transcriptView=null};
$("moreTranscript").onclick=loadTranscript;
async function send(){const draft=text.value.trim(),files=[...images];if(busy||!(draft||files.length))return;
if(draft.length>8000){
 setBusy(true);
 try{
   await ensureChat("Pasted conversation");
   const file=new File([draft],"pasted-chat.txt",{type:"text/plain"});
   const result=await uploadFile(cur,file,0,1);
   text.value="";fit();setBusy(false);await open(cur);
   notice("Saved "+result.characters.toLocaleString()+" characters. Ask me what you want to know about this conversation.");
 }catch(e){notice(e.message)}finally{setBusy(false)}
 return;
}
setBusy(true);notice();let out;
try{const id=await ensureChat();++loadId;log.querySelector(".empty")?.remove();const fd=new FormData();fd.append("text",draft);files.forEach(f=>fd.append("images",f));message("user",(draft||"Help me reply to this.")+(files.length?"\n"+files.length+" screenshot(s)":""));out=message("assistant",files.length?"Reading screenshots and tone…":"Analyzing conversation and tone…");const response=await api("/api/chats/"+id+"/messages",{method:"POST",body:fd});const rd=response.body.getReader(),dec=new TextDecoder();let got="";for(;;){const {done,value}=await rd.read();if(done){got+=dec.decode();break}got+=dec.decode(value,{stream:true});out.content.textContent=got;scroll()}out.content.textContent=got||"No reply received.";if(/(?:^|\n)Reply:\s*\S/i.test(got))out.meta.querySelector(".copy").textContent="Copy reply";if(!got||got.includes("[AI reply unavailable or incomplete.")||got.includes("[Another reply is in progress.")||got.includes("[Reply incomplete.")){out.d.classList.add("error");notice("Reply failed. Your draft is still here; retry when ready.")}else{text.value="";images=[];renderFiles();fit()}await refresh()}catch(e){if(out){out.d.classList.add("error");out.content.textContent=e.message}else notice(e.message)}finally{setBusy(false);scroll();text.focus()}}
$("dynamics").onclick=()=>{if(busy)return;text.value="Analyze the overall chat dynamics and relationship potential across the complete available history.";fit();text.focus()};$("send").onclick=send;text.oninput=fit;text.onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();send()}};
async function updateStatus(){if(!authenticated)return;try{const s=await(await api("/api/status")).json();const status={ready:"Knowledge ready",local:"Local knowledge",indexing:"Indexing knowledge…",starting:"Starting knowledge…"}[s.knowledge]||"Knowledge unavailable";$("knowledge").className="knowledge "+(s.knowledge==="ready"?"ready":"");$("knowledge").lastElementChild.textContent=status+(s.chunks?" · "+s.chunks:"")}catch{}}
async function start(){try{await refresh();authenticated=true;$("login").hidden=true;await updateStatus();if(chats.length)await open(chats[0].id);else empty()}catch(e){$("login").hidden=false;$("password").focus()}}
$("loginform").onsubmit=async e=>{e.preventDefault();$("loginerror").textContent="";try{await api("/api/login",{method:"POST",body:new FormData(e.target)});e.target.reset();await start()}catch(err){$("loginerror").textContent=err.message}};
$("logout").onclick=async()=>{if(busy)return;try{await api("/api/logout",{method:"POST"});location.reload()}catch(e){notice(e.message)}};
empty();heading();start();setInterval(updateStatus,15000);
