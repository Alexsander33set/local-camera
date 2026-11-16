import {JSDOM} from 'jsdom';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import assert from 'node:assert/strict';
const script = readFileSync(new URL('../camera_local/web/player.js',import.meta.url),'utf8')
  .replace('await import(', 'await window.importPlayer(');
async function player(query) {
 const dom = new JSDOM('<div id="message"></div>',{url:'http://127.0.0.1:1984/player.html?'+query,runScripts:'outside-only'});
 const w = dom.window;let imported,clock=0,interval;const messages=[];
 w.performance.now=()=>clock;
 w.setInterval=callback=>{interval=callback;return 1;};
 class TestRTC extends w.HTMLElement {
  constructor(){super();this.video=w.document.createElement('video');this.wsState=3;this.plays=0;this.connections=0;}
  onopen(){return true;}
  ondisconnect(){this.ws=null;}
  onconnect(){this.connections++;return true;}
  play(){this.plays++;}
 }
 w.importPlayer=async path=>{imported=path;return {VideoRTC:TestRTC};};
 w.postMessage=message=>messages.push(message);
 await w.eval('(async()=>{'+script+'})()');
 return {dom,w,messages,imported,element:w.document.querySelector('camera-video'),async advance(ms){clock+=ms;await interval();}};
}
test('actual player preserves each camera source, including its substream',async()=>{
 for(const src of ['camera','cam_abc123','cam_abc123_leve']){
  const p=await player('mode=stable&src='+src);
  try{assert.equal(new URL(p.element.src).searchParams.get('src'),src);assert.equal(p.imported.split('?')[0],'./video-rtc-stable.js');}
  finally{p.w.close();}
 }
});
test('original mode uses original buffer implementation but shares status reporting',async()=>{
 const p=await player('mode=fast&src=cam_test');
 try{assert.equal(p.imported.split('?')[0],'./video-rtc.js');assert.equal(p.element.mode,'mse');}
 finally{p.w.close();}
});
test('player returns to buffered live edge on panel command',async()=>{
 const p=await player('mode=stable&src=camera');
 try{
  assert.equal(p.element.media,'video,audio');
  Object.defineProperty(p.element.video,'buffered',{value:{length:1,start:()=>0,end:()=>10}});
  p.w.dispatchEvent(new p.w.MessageEvent('message',{origin:'__PANEL_ORIGIN__',source:p.w.parent,data:{type:'camera-video-live'}}));
  assert.equal(p.element.video.currentTime,8);
  assert.equal(p.element.plays,1);
 }finally{p.w.close();}
});
test('server error is classified without exposing raw credentials to the alert',async()=>{
 const p=await player('src=cam_test');
 try{
  let listener;p.element.ws={addEventListener:(name,fn)=>listener=fn};p.element.onopen();
  listener({data:JSON.stringify({type:'error',value:'401 Unauthorized rtsp://user:private-password@192.168.50.20/onvif1'})});
  assert.deepEqual(JSON.parse(JSON.stringify(p.messages.findLast(m=>m.type==='camera-video-failure'))),{type:'camera-video-failure',code:'authentication'});
  assert.ok(!p.element.lastError.includes('private-password'));
 }finally{p.w.close();}
});

test('startup recovery also runs when a stalled media pipeline is paused',async()=>{
 const p=await player('mode=stable&src=camera');
 try{
  assert.equal(p.element.video.paused,true);
  await p.advance(21000);
  assert.equal(p.element.connections,1);
  assert.ok(p.messages.some(m=>m.event==='recovery_attempt'&&m.data.reason==='startup'));
  await p.advance(1000);
  assert.equal(p.element.connections,1,'Do not reconnect every watchdog tick');
  await p.advance(2*60*60*1000);
  assert.equal(p.element.connections,2,'A long-running page can still recover without reloading');
 }finally{p.w.close();}
});

test('intentional pause is preserved even after two hours',async()=>{
 const p=await player('mode=stable&src=camera');
 try{
  Object.defineProperty(p.element.video,'readyState',{value:4});
  p.element.video.dispatchEvent(new p.w.Event('playing'));
  p.element.video.dispatchEvent(new p.w.Event('pause'));
  await p.advance(2*60*60*1000);
  assert.equal(p.element.connections,0);
 }finally{p.w.close();}
});

test('upstream timeouts are logged as stream failures rather than proof of a changed IP',async()=>{
 const p=await player('src=camera');
 try{
  const listeners={};p.element.ws={addEventListener:(name,fn)=>listeners[name]=fn};p.element.onopen();
  listeners.message({data:JSON.stringify({type:'error',value:'read tcp: i/o timeout rtsp://private:fixture-secret@192.168.50.20/onvif1'})});
  assert.ok(p.messages.some(m=>m.type==='camera-video-failure'&&m.code==='timeout'));
  assert.ok(p.messages.some(m=>m.event==='upstream_failure'&&m.data.code==='timeout'));
  assert.ok(!JSON.stringify(p.messages).includes('fixture-secret'));
  await p.advance(21000);
  assert.equal(p.element.connections,1);
 }finally{p.w.close();}
});
