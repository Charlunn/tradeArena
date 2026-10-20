// Execute exact HTTP-delivered HTML/scripts in a small DOM adapter. Not visual acceptance.
const vm=require('node:vm'),assert=require('node:assert/strict');
function environment(bundle){
  const ids=new Map(),all=[],calls=[],intervals=[],errors=[],blobs=[],clock={now:Date.now()};
  class PageDate extends Date{static now(){return clock.now;}}
  class Element {
    constructor(tag='div',attrs={}){
      this.tagName=tag.toUpperCase();this.attrs=attrs;this.id=attrs.id||'';this.children=[];this.parentElement=null;this.dataset={};this.handlers=new Map();this.style={};this.disabled='disabled'in attrs;this.hidden='hidden'in attrs;this.open='open'in attrs;this._value=attrs.value;this.textContent='';this.isConnected=true;
      this.classes=new Set((attrs.class||'').split(/\s+/).filter(Boolean));
      this.classList={add:(...names)=>names.forEach(n=>this.classes.add(n)),remove:(...names)=>names.forEach(n=>this.classes.delete(n)),contains:n=>this.classes.has(n),toggle:(n,on)=>{const enabled=on??!this.classes.has(n);if(enabled)this.classes.add(n);else this.classes.delete(n);return enabled;}};
      for(const [key,value] of Object.entries(attrs))if(key.startsWith('data-'))this.dataset[key.slice(5).replace(/-([a-z])/g,(_m,c)=>c.toUpperCase())]=value;
      all.push(this);if(this.id)ids.set(this.id,this);
    }
    append(...nodes){nodes.forEach(n=>{n.parentElement=this;this.children.push(n);});}
    prepend(...nodes){nodes.forEach(n=>{n.parentElement=this;});this.children.unshift(...nodes);}
    replaceChildren(...nodes){this.children=[];this.append(...nodes);}
    setAttribute(k,v){this.attrs[k]=String(v);}
    hasAttribute(k){return k in this.attrs;}
    removeAttribute(k){delete this.attrs[k];}
    addEventListener(type,fn){this.handlers.set(type,fn);}
    dispatchEvent(event){this.handlers.get(event.type)?.(event);this['on'+event.type]?.(event);}
    querySelectorAll(selector){return all.filter(n=>n!==this&&this.contains(n)&&matches(n,selector));}
    querySelector(selector){return this.querySelectorAll(selector)[0]||null;}
    matches(selector){return matches(this,selector);}
    closest(selector){for(let n=this;n;n=n.parentElement)if(matches(n,selector))return n;return null;}
    contains(n){for(;n;n=n.parentElement)if(n===this)return true;return false;}
    get options(){return this.children.filter(n=>n.tagName==='OPTION');}
    get value(){return this._value??this.options.find(n=>'selected'in n.attrs)?.value??this.options[0]?.value??'';}
    set value(v){this._value=String(v);}
    get selectedOptions(){return this.options.filter(n=>n.value===this.value);}
    set innerHTML(value){this.raw=value;this.children=[];parse(value,this);}
    get innerHTML(){return this.raw||'';}
    insertAdjacentHTML(_where,value){parse(value,this);}
    before(n){this.parentElement?.append(n);}
    after(n){this.parentElement?.append(n);}
    focus(){}
    click(){}
    remove(){this.isConnected=false;if(this.id)ids.delete(this.id);}
  }
  function simple(n,selector){
    const no=selector.match(/:not\(([^)]+)\)/);if(no&&simple(n,no[1]))return false;
    selector=selector.replace(/:not\([^)]+\)/g,'');
    if(selector.includes(':disabled')&&!n.disabled)return false;selector=selector.replace(':disabled','');
    const tag=selector.match(/^\w+/)?.[0];if(tag&&n.tagName!==tag.toUpperCase())return false;
    for(const [,id] of selector.matchAll(/#([\w-]+)/g))if(n.id!==id)return false;
    for(const [,c] of selector.matchAll(/\.([\w-]+)/g))if(!n.classes.has(c))return false;
    for(const [,key,value] of selector.matchAll(/\[([\w-]+)(?:=["']?([^\]"']+)["']?)?\]/g))if(!(key in n.attrs)||value!=null&&n.attrs[key]!==value)return false;
    return true;
  }
  function matches(n,selector){return selector.split(',').some(part=>{const tokens=part.trim().split(/\s+/);if(!simple(n,tokens.pop()))return false;for(const token of tokens.reverse()){let p=n.parentElement;while(p&&!simple(p,token))p=p.parentElement;if(!p)return false;n=p;}return true;});}
  function parse(html,parent){
    const stack=[parent],voids=new Set(['meta','link','input','br','hr','img','col']);
    for(const [,close,tag,raw] of html.matchAll(/<(\/?)([a-z][\w-]*)\b([^>]*)>/gi)){
      if(close){while(stack.length>1){const n=stack.pop();if(n.tagName===tag.toUpperCase())break;}continue;}
      const attrs={};for(const [,k,a,b] of raw.matchAll(/([\w-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'))?/g))attrs[k]=a??b??'';
      const n=new Element(tag,attrs);stack.at(-1).append(n);if(!voids.has(tag)&&!raw.endsWith('/'))stack.push(n);
    }
  }
  const root=new Element('document');parse(bundle.html,root);
  const doc={body:all.find(n=>n.tagName==='BODY'),hidden:false,activeElement:null,getElementById:id=>ids.get(id)||null,createElement:tag=>new Element(tag),addEventListener(){},querySelectorAll:s=>all.filter(n=>matches(n,s)),querySelector:s=>all.find(n=>matches(n,s))||null};
  doc.activeElement=doc.body;
  const store=()=>{const map=new Map([['arena-management-token','synthetic-token'],['arena-management-username','synthetic-user']]);return {getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)};};
  class Downloads extends URL{static createObjectURL(blob){blobs.push(blob);return 'blob:synthetic-download';}static revokeObjectURL(){}}
  const ctx={window:{addEventListener(){},scrollTo(){}},document:doc,sessionStorage:store(),localStorage:store(),URL:Downloads,URLSearchParams,TextEncoder,TextDecoder,AbortController,Event,Blob,Date:PageDate,performance:{now:()=>clock.now},
    location:{href:'http://127.0.0.1:18769'+bundle.route+'?room=synthetic-room&hour=0&delivery_day=2026-10-14',search:'?room=synthetic-room&hour=0&delivery_day=2026-10-14',hash:'',replace(path){throw Error('unexpected navigation '+path);}},history:{replaceState(){}},
    ResizeObserver:class {observe(){} unobserve(){} disconnect(){}},
    requestAnimationFrame:()=>1,cancelAnimationFrame(){},
    setTimeout:()=>1,clearTimeout(){},setInterval:fn=>{intervals.push(fn);return intervals.length;},clearInterval(){},
    console:{log(){},warn:(...v)=>errors.push(v),error:(...v)=>errors.push(v)},
    fetch:async(path,options={})=>{assert.ok(!options.method||options.method==='GET','initialization must not send business POSTs');calls.push(path);
      if(path.includes('/events'))return {ok:true,status:200,headers:{get:()=> 'text/event-stream'},body:{getReader:()=>({read:()=>new Promise(()=>{})})}};
      const success=bundle.worldPayload&&path.startsWith('/api/world?')?bundle.worldPayload:bundle.managePayload&&path.startsWith('/api/manage/overview')?bundle.managePayload:null;
      const payload=success||(path==='/api/meta'?{default_start_day:'2026-10-12'}:path==='/api/manage/bootstrap'?{required:false}:{error:'synthetic read failure'});
      return {ok:!!success||['/api/meta','/api/manage/bootstrap'].includes(path),status:success||['/api/meta','/api/manage/bootstrap'].includes(path)?200:503,json:async()=>payload};}};
  vm.createContext(ctx);return {ctx,ids,calls,errors,blobs,tick:async ms=>{clock.now+=ms;intervals.forEach(fn=>fn());await new Promise(setImmediate);}};
}
async function boot(bundle){
  const env=environment(bundle);
  for(const [,attrs,inline] of bundle.html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)){
    const path=attrs.match(/\bsrc="([^"]+)"/)?.[1];
    if(path)assert.equal(typeof bundle.scripts[path],'string','every page-declared script must be fetched');
    vm.runInContext(path?bundle.scripts[path]:inline,env.ctx,{filename:path||bundle.route+':inline'});
  }
  await new Promise(setImmediate);
  for(const name of ['isLeaving','logout','request','consumeLogoutFeedback'])assert.equal(typeof env.ctx.window.TrainingOperation?.[name],'function',bundle.route+': '+name);
  const expected=bundle.route==='/login'?'/api/manage/bootstrap':bundle.route==='/manage'?'/api/manage/overview':['/room','/world/trade'].includes(bundle.route)?'/api/manage/overview?room_id=':'/api/world?';
  assert.ok(env.calls.some(path=>path.startsWith(expected)),bundle.route+' initialization GET');assert.equal(env.errors.length,0);
  return env;
}
module.exports={boot,environment};
if(require.main===module){
  let input='';process.stdin.setEncoding('utf8');process.stdin.on('data',part=>{input+=part;});
  process.stdin.on('end',async()=>{try{for(const bundle of JSON.parse(input)){await boot(bundle);process.stdout.write('production script initialization OK: '+bundle.route+'\n');}}catch(error){process.stderr.write(error.stack+'\n');process.exitCode=1;}});
}
