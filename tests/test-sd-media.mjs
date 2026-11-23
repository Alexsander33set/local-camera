import {JSDOM} from 'jsdom';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import assert from 'node:assert/strict';
const html = readFileSync(new URL('../camera_local/index.html', import.meta.url), 'utf8');
const script = readFileSync(new URL('../camera_local/sd-media.js', import.meta.url), 'utf8');
const job = 'a'.repeat(32), entry = {recording_id:'b'.repeat(32), start_ms:1000};
const ready = {id:'camera',job,state:'ready',bytes:100,filename:'gravacao-fixture.mp4',browser_compatible:true};
const tick = () => new Promise(resolve => setTimeout(resolve, 0));
function setup(request) {
  const dom = new JSDOM(html, {url:'http://127.0.0.1:1985', runScripts:'outside-only'}), w = dom.window;
  const calls = [], revoked = [], fetches = [], downloads = [];
  let camera = {id:'camera',host:'192.168.50.20',yoosee_id:'789',yoosee_paired:true}, home = true;
  w.HTMLElement.prototype.scrollIntoView = () => {};
  w.HTMLMediaElement.prototype.pause = () => {};
  w.HTMLMediaElement.prototype.load = () => {};
  w.HTMLMediaElement.prototype.play = async () => {};
  w.HTMLAnchorElement.prototype.click = function() {downloads.push(this.download);};
  w.URL.createObjectURL = () => 'blob:synthetic';
  w.URL.revokeObjectURL = url => revoked.push(url);
  w.fetch = async (path, options) => {fetches.push({path,options});return {ok:true,headers:{get:()=> '100'},blob:async()=>({size:100})};};
  w.eval(script);
  const root = w.document.querySelector('#sd-media');
  const media = new w.CameraSdMedia({root, getToken:()=> 'fixture-token', getCamera:()=>camera, isActive:()=>home,
    request:async body => {calls.push(body);return request ? request(body) : body.action === 'start' ? ready : {ok:true};}});
  return {dom,w,root,media,calls,revoked,fetches,downloads,setCamera:value=>{camera=value;},away:()=>{home=false;media.refresh();}};
}

test('explicit playback fetches authenticated full MP4 then releases cache and revokes on close', async () => {
  const t = setup();
  try {
    assert.equal(t.calls.length,0);
    await t.media.start(entry);
    assert.equal(t.root.querySelector('video').getAttribute('src'),'blob:synthetic');
    assert.equal(t.root.querySelector('video').hidden,false);
    assert.equal(t.fetches[0].options.headers['X-Camera-Token'],'fixture-token');
    assert.equal(t.calls.at(-1).action,'release');
    assert.equal(t.downloads.length,0);
    await t.media.clear();
    assert.deepEqual(t.revoked,['blob:synthetic']);
    assert.equal(t.root.hidden,true);
  } finally {t.dom.window.close();}
});

test('download mode starts a save and retains an explicit fallback link', async () => {
  const t = setup();
  try {
    await t.media.start(entry,'download');
    assert.deepEqual(t.downloads,['gravacao-fixture.mp4']);
    assert.equal(t.root.querySelector('a').hidden,false);
    assert.equal(t.root.querySelector('video').hidden,true);
    t.away();assert.equal(t.revoked.length,1);
  } finally {t.dom.window.close();}
});

test('continuous playback prefetches one file, advances at the end, and reports a gap', async () => {
  const next = {recording_id:'c'.repeat(32),start_ms:60000};
  const t = setup(body => body.action === 'start' ? {...ready,filename:body.recording_id === next.recording_id ? 'next.mp4' : 'first.mp4'} : {ok:true});
  try {
    const video = t.root.querySelector('video');
    const following = async previous => previous === entry ? {entry:next,offset:0} : {reason:'Fim do trecho contínuo.'};
    await t.media.start(entry,'play',0,following);
    video.dispatchEvent(new t.w.Event('playing'));
    await tick();
    assert.equal(t.calls.filter(call=>call.action==='start').length,2);
    assert.equal(t.root.querySelector('a').download,'first.mp4');
    video.dispatchEvent(new t.w.Event('ended'));
    assert.equal(t.root.querySelector('a').download,'next.mp4');
    video.dispatchEvent(new t.w.Event('playing'));
    await tick();
    video.dispatchEvent(new t.w.Event('ended'));
    assert.equal(t.root.querySelector('[role="status"]').textContent,'Fim do trecho contínuo.');
  } finally {t.dom.window.close();}
});

test('range export sends both timestamps and saves the completed MP4', async () => {
  const t = setup(body => body.action === 'export' ? {...ready,filename:'trecho-fixture.mp4'} : {ok:true});
  try {
    await t.media.exportRange(1000,65000);
    assert.deepEqual(JSON.parse(JSON.stringify(t.calls[0])), {action:'export',id:'camera',start_ms:1000,end_ms:65000});
    assert.deepEqual(t.downloads,['trecho-fixture.mp4']);
    assert.equal(t.root.querySelector('video').hidden,true);
  } finally {t.dom.window.close();}
});

test('timeline playback seeks after metadata and starts at the requested offset', async () => {
  const t = setup();
  try {
    const video = t.root.querySelector('video');
    Object.defineProperty(video, 'duration', {value:60});
    const starts = [];
    video.play = async () => { starts.push(video.currentTime); };
    await t.media.start(entry,'play',17.5);
    assert.deepEqual(starts,[]);
    video.dispatchEvent(new t.w.Event('loadedmetadata'));
    assert.deepEqual(starts,[17.5]);
    await t.media.start(entry,'play',70);
    video.dispatchEvent(new t.w.Event('loadedmetadata'));
    assert.match(t.root.querySelector('[role="status"]').textContent,/termina antes/);
    assert.deepEqual(starts,[17.5]);
  } finally {t.dom.window.close();}
});
test('late start after navigation is cancelled without fetching or playing', async () => {
  let resolve;
  const t = setup(body=>body.action==='start' ? new Promise(r=>{resolve=r;}) : {ok:true});
  try {
    const pending=t.media.start(entry);await tick();t.away();resolve(ready);await pending;
    assert.equal(t.root.hidden,true);assert.equal(t.fetches.length,0);
    assert.equal(t.calls.at(-1).action,'cancel');
  } finally {t.dom.window.close();}
});

test('new selection waits for outstanding start cancellation before starting another job', async () => {
  let resolve, first=true;
  const t=setup(body=>{
    if (body.action==='start' && first) {first=false;return new Promise(r=>{resolve=r;});}
    return body.action==='start'?ready:{ok:true};
  });
  try {
    const old=t.media.start(entry);await tick();const next=t.media.start(entry,'download');await tick();
    assert.equal(t.calls.length,1);resolve(ready);await old;await next;
    assert.deepEqual(t.calls.map(c=>c.action),['start','cancel','start','release']);
    assert.equal(t.downloads.length,1);
  } finally {t.dom.window.close();}
});

test('loading progress polls until ready and camera/IP changes cancel immediately', async () => {
  let poll;
  const t=setup(body=>body.action==='start'?{...ready,state:'loading',received:50,total:100}:ready);
  const original=t.w.setTimeout;t.w.setTimeout=(cb,delay)=>{if(delay===500){poll=cb;return 1;}return original(cb,delay);};
  try {
    await t.media.start(entry);assert.equal(t.root.querySelector('progress').value,50);
    await poll();assert.equal(t.calls.at(-1).action,'release');
    t.setCamera({id:'camera',host:'192.168.50.21',yoosee_paired:true});t.media.refresh();
    assert.equal(t.root.hidden,true);assert.equal(t.revoked.length,1);
  } finally {t.dom.window.close();}
});

test('failed or incomplete transfer never exposes a playable or downloadable URL', async () => {
  for(const failure of ['status','size','body']) {
    const t=setup(body=>body.action==='start'?{...ready,...(failure==='status'?{state:'error',error:'Falha de teste'}:{})}:{ok:true});
    t.w.fetch=async()=>({ok:true,headers:{get:()=>failure==='size'?'67108865':'100'},blob:async()=>({size:99})});
    try {
      await t.media.start(entry);assert.equal(t.media.url,null);
      assert.equal(t.root.querySelector('a').hidden,true);
      assert.equal(t.calls.at(-1).action,'cancel');
      assert.equal(t.root.querySelector('progress').hidden,true);
    } finally {t.dom.window.close();}
  }
});
