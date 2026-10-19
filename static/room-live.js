/* Header-authenticated SSE. Events invalidate; authorized snapshots carry data. */
(()=>{'use strict';
 window.connectRoomLive=({session,refresh,blocked,onStale,onReady,url})=>{
  let stopped=false,controller=null,pending=false,pumping=false,retry=500;
  async function pump(){
   if(pumping||stopped)return;pumping=true;
   try{while(pending&&!stopped){if(blocked()){await new Promise(r=>setTimeout(r,80));continue;}pending=false;if(await refresh())onReady();else{pending=true;await new Promise(r=>setTimeout(r,1000));}}}finally{pumping=false;}
  }
  const changed=()=>{pending=true;pump();};
  async function loop(){while(!stopped){
   controller=new AbortController();let watchdog;
   const arm=(ms=20000)=>{clearTimeout(watchdog);watchdog=setTimeout(()=>controller.abort(),ms);};
   try{
    arm(90000);const r=await fetch(url||`/api/rooms/${encodeURIComponent(session.id)}/events`,{headers:{...window.ArenaUnit?.headers(),Authorization:'Bearer '+session.token},cache:'no-store',signal:controller.signal});
    if([401,403].includes(r.status)){onStale();stopped=true;break;}
    if(!r.ok||!r.body||!r.headers.get('content-type')?.includes('text/event-stream'))throw new Error('stream unavailable');
    const reader=r.body.getReader(),decoder=new TextDecoder();let buffer='';retry=500;
    while(!stopped){const {value,done}=await reader.read();if(done)break;arm();buffer+=decoder.decode(value,{stream:true});if(buffer.length>65536)throw new Error('stream frame too large');let cut;while((cut=buffer.indexOf('\n\n'))>=0){const frame=buffer.slice(0,cut);buffer=buffer.slice(cut+2);if(/^event: (changed|resync)$/m.test(frame))changed();}}
   }catch(e){if(!stopped)onStale();}finally{clearTimeout(watchdog);controller.abort();}
   if(!stopped){onStale();await new Promise(r=>setTimeout(r,retry));retry=Math.min(5000,retry*2);}
  }}
  loop();const visible=()=>{if(!document.hidden)changed();};document.addEventListener('visibilitychange',visible);
  return()=>{stopped=true;controller?.abort();document.removeEventListener('visibilitychange',visible);};
 };
})();
