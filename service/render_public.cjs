// Standalone application renderer. Only the new, disposable Edge instance is addressed.
"use strict";
const {spawn} = require("node:child_process");
const {readFile} = require("node:fs/promises");
const {join} = require("node:path");
const {setTimeout: sleep} = require("node:timers/promises");
const [exe, profile, target] = process.argv.slice(2);
if (!/^https:\/\/daker\.ai\/public\/hackathons\/[a-z0-9-]{1,120}$/.test(target) ||
    typeof WebSocket === "undefined") process.exit(2);

const edge = spawn(exe, [
  "--headless", "--disable-gpu", "--disable-extensions", "--no-first-run",
  "--disable-background-networking", "--disable-sync", "--no-default-browser-check",
  "--disable-breakpad", "--disable-crashpad-for-testing", "--disable-quic",
  "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE daker.ai, EXCLUDE *.daker.ai",
  "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0", "--user-data-dir="+profile,
  "about:blank"
], {windowsHide:true, stdio:"ignore"});
const watchdog = setTimeout(()=>{ edge.kill(); process.exit(3); }, 26000);
let socket, next = 0;
const pending = new Map();
function command(method, params={}, sessionId) {
  return new Promise((resolve,reject)=>{
    const id = ++next;
    pending.set(id, {resolve,reject});
    socket.send(JSON.stringify({id,method,params,sessionId}));
  });
}
function handle(event) {
  const msg = JSON.parse(event.data);
  if (msg.method === "Fetch.requestPaused") {
    const {requestId,request,resourceType} = msg.params;
    const url = new URL(request.url);
    const allowed = url.protocol==="https:" && !url.port && !url.username && !url.password &&
      /(^|\.)daker\.ai$/.test(url.hostname) && ["GET","HEAD","OPTIONS"].includes(request.method) &&
      (resourceType!=="Document" || request.url===target) &&
      !["Image","Media","Font","Ping"].includes(resourceType);
    const reply = allowed ? command("Fetch.continueRequest",{requestId},msg.sessionId)
      : command("Fetch.failRequest",{requestId,errorReason:"BlockedByClient"},msg.sessionId);
    reply.catch(()=>{});
  } else if (pending.has(msg.id)) {
    const p = pending.get(msg.id);
    pending.delete(msg.id);
    if (msg.error) p.reject(Error("renderer command"));
    else p.resolve(msg.result);
  }
}
async function read() {
  let endpoint;
  for(let i=0;i<70;i++){
    try {
      const [port,path] = (await readFile(join(profile,"DevToolsActivePort"),"utf8")).trim().split(/\r?\n/);
      if (/^\d+$/.test(port) && /^\/devtools\/browser\/[a-f0-9-]+$/.test(path)) {
        endpoint = "ws://127.0.0.1:"+port+path;
        break;
      }
    } catch {}
    await sleep(100);
  }
  if (!endpoint) throw Error("edge startup");
  socket = new WebSocket(endpoint);
  socket.onmessage = handle;
  await new Promise((resolve,reject)=>{socket.onopen=resolve;socket.onerror=reject;});
  const {targetId} = await command("Target.createTarget",{url:"about:blank"});
  const {sessionId} = await command("Target.attachToTarget",{targetId,flatten:true});
  await command("Fetch.enable",{patterns:[{urlPattern:"*"}]},sessionId);
  await command("Page.navigate",{url:target},sessionId);
  let prev = "";
  for (let i=0;i<26;i++){
    await sleep(550);
    const {result} = await command("Runtime.evaluate",{
      expression:'[location.href, document.body?.innerText?.slice(0,60000)]',returnByValue:true
    },sessionId);
    const [page,text] = result.value || [];
    if (page===target && text?.length>=200 && /참가|신청|접수/.test(text)) {
      if (text===prev) return text;
      prev=text;
    }
  }
  throw Error("body");
}
read().then(text=>process.stdout.write(text)).catch(()=>{process.exitCode=4;}).finally(async()=>{
  if (socket?.readyState===1) {
    await Promise.race([command("Browser.close").catch(()=>{}),sleep(500)]);
    socket.close();
  }
  if(edge.exitCode==null) edge.kill();
  clearTimeout(watchdog);
});
