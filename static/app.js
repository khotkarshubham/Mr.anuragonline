
const $=id=>document.getElementById(id);let cur=null,busy=false;
async function api(url,opt){const r=await fetch(url,opt);if(!r.ok){const e=await r.json().catch(()=>({}));throw new Error(e.detail||"Request failed")}return r}
function bubble(role,text){const d=document.createElement("div");d.className="m "+role;d.textContent=text;$("log").append(d);$("log").scrollTop=1e9;return d}
const hello=()=>bubble("assistant","Upload a chat or profile screenshot and tell me what you want: a reply, an opener, or a read on the tone.");
async function list(){const chats=await(await api("/api/chats")).json();$("chats").replaceChildren(...chats.map(c=>{
const row=document.createElement("div");row.className="row"+(c.id===cur?" on":"");
const t=document.createElement("button");t.className="t";t.textContent=c.title;t.onclick=()=>open(c.id);
const x=document.createElement("button");x.textContent="✕";x.setAttribute("aria-label","Delete chat");
x.onclick=async()=>{if(busy||!confirm("Delete this chat?"))return;await api("/api/chats/"+c.id,{method:"DELETE"});if(c.id===cur){cur=null;$("log").replaceChildren();hello()}list()};
row.append(t,x);return row}))}
async function open(id){if(busy)return;cur=id;$("log").replaceChildren();for(const m of await(await api(`/api/chats/${id}/messages`)).json())bubble(m.role,m.content);list()}
$("new").onclick=()=>{if(busy)return;cur=null;$("log").replaceChildren();hello();list()};
async function send(){const text=$("text").value.trim(),files=[...$("files").files];if(busy||!(text||files.length))return;
busy=true;$("send").disabled=true;let out;
try{if(!cur)cur=(await(await api("/api/chats",{method:"POST"})).json()).id;
const fd=new FormData();fd.append("text",text);files.forEach(f=>fd.append("images",f));
bubble("user",(text||"Help me reply to this.")+(files.length?`\n📎 ${files.length} screenshot(s)`:""));
out=bubble("assistant",files.length?"Reading your screenshot…":"Thinking…");
const rd=(await api(`/api/chats/${cur}/messages`,{method:"POST",body:fd})).body.getReader(),dec=new TextDecoder();
$("text").value="";$("files").value="";let got="";
for(;;){const{done,value}=await rd.read();if(done){got+=dec.decode();out.textContent=got;break;}got+=dec.decode(value,{stream:true});out.textContent=got;$("log").scrollTop=1e9}
}catch(e){(out||bubble("assistant","")).textContent=e.message}
busy=false;$("send").disabled=false;list().catch(()=>{})}
$("send").onclick=send;$("text").onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();send()}};
hello();list().catch(()=>$('login').hidden=false);
$('loginform').onsubmit=async e=>{e.preventDefault();try{await api('/api/login',{method:'POST',body:new FormData(e.target)});$('login').hidden=true;e.target.reset();await list()}catch(err){$('loginerror').textContent=err.message}};
$('logout').onclick=async()=>{if(busy)return;await api('/api/logout',{method:'POST'});location.reload()};
