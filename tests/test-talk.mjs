import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {JSDOM} from 'jsdom';
const script = readFileSync(new URL('../camera_local/talk.js', import.meta.url), 'utf8');
const tick = () => new Promise(resolve => setTimeout(resolve, 0));
function setup({permission, request} = {}) {
  const dom = new JSDOM('<button></button><p></p>', {url:'http://127.0.0.1:1985',runScripts:'outside-only'});
  const w = dom.window, calls = [], tracks = [{stopped:false, stop(){this.stopped=true;},addEventListener(){}}];
  const stream = {getTracks:()=>tracks};
  Object.defineProperty(w.navigator, 'mediaDevices', {value:{getUserMedia:permission || (async()=>stream)}});
  class Context {
    sampleRate=16000; audioWorklet={addModule:async()=>{}}; destination={};
    async resume(){} async close(){this.closed=true;} createMediaStreamSource(){return {connect(){},disconnect(){}};} createGain(){return {gain:{},connect(){},disconnect(){}};}
  }
  w.AudioContext=Context;
  w.AudioWorkletNode=class {constructor(){this.port={};} connect(){} disconnect(){}};
  w.eval(script);
  let camera={id:'camera',host:'192.168.1.2',talk_available:true}, home=true;
  const talk = new w.CameraTalk({button:w.document.querySelector('button'),status:w.document.querySelector('p'),getCamera:()=>camera,isHome:()=>home,
    request:async body=>{calls.push(body);if(request)return request(body);return body.action==='start'?{session:'fixture',sample_rate:16000,chunk_samples:1120}:{ok:true,stopped:true,close_acknowledged:true};}});
  talk.refresh();
  return {dom,w,talk,calls,tracks,stream,change(){camera={...camera,id:'other'};talk.refresh();},leave(){home=false;talk.refresh();}};
}

test('microphone is idle until explicit start and is stopped when leaving the camera',async()=>{
  const t=setup();try{
    assert.equal(t.calls.length,0);
    await t.talk.start();assert.equal(t.calls[0].action,'start');assert.equal(t.talk.button.textContent,'Parar de falar');
    t.change();await tick();assert.ok(t.tracks[0].stopped);assert.equal(t.calls.at(-1).action,'stop');assert.equal(t.talk.active,null);
  }finally{t.dom.window.close();}
});
test('denied or cancelled permission never opens a camera session',async()=>{
  const denied=setup({permission:async()=>{throw Object.assign(new Error(),{name:'NotAllowedError'});}});
  try{await denied.talk.start();assert.equal(denied.calls.length,0);assert.match(denied.talk.status.textContent,/não autorizado/);}finally{denied.dom.window.close();}
  let grant;const t=setup({permission:()=>new Promise(r=>grant=r)});
  try{const pending=t.talk.start();await t.talk.stop();grant(t.stream);await pending;assert.ok(t.tracks[0].stopped);assert.equal(t.calls.length,0);}finally{t.dom.window.close();}
});
test('late camera start is closed and never reconnects microphone after navigation',async()=>{
  let accept;const t=setup({request:body=>body.action==='start'?new Promise(r=>accept=r):{ok:true,stopped:true,close_acknowledged:true}});
  try{const pending=t.talk.start();await tick();t.leave();accept({session:'late',sample_rate:16000,chunk_samples:1120});await pending;assert.ok(t.tracks[0].stopped);assert.equal(t.calls.at(-1).action,'stop');assert.equal(t.talk.active,null);}finally{t.dom.window.close();}
});
test('failed audio upload releases the microphone and sends stop',async()=>{
  const t=setup({request:body=>{if(body.action==='start')return {session:'fixture',sample_rate:16000,chunk_samples:1120};if(body.action==='chunk')throw new Error();return {ok:true,stopped:true,close_acknowledged:true};}});
  try{await t.talk.start();t.talk.active.node.port.onmessage({data:new t.w.ArrayBuffer(2240)});await tick();assert.ok(t.tracks[0].stopped);assert.equal(t.calls.at(-1).action,'stop');assert.match(t.talk.status.textContent,/interrompido/);}finally{t.dom.window.close();}
});
test('audio worklet produces bounded little-endian PCM without audible output',()=>{
  let Processor;const sent=[];
  class Base {port={postMessage:data=>sent.push(data)};}
  vm.runInNewContext(readFileSync(new URL('../camera_local/audio-capture.js',import.meta.url),'utf8'),{AudioWorkletProcessor:Base,registerProcessor:(_,value)=>{Processor=value;},ArrayBuffer,DataView,Math});
  const processor=new Processor();processor.process([[new Float32Array(1120).fill(.5)]]);
  assert.equal(sent.length,1);assert.equal(sent[0].byteLength,2240);assert.equal(new DataView(sent[0]).getInt16(0,true),16384);
  processor.process([[new Float32Array(1120).fill(-1)]]);assert.equal(sent.length,2);assert.equal(new DataView(sent[1]).getInt16(0,true),-32767);
});
