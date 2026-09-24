import {JSDOM} from 'jsdom';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import assert from 'node:assert/strict';
const html = readFileSync(new URL('../camera_local/index.html', import.meta.url), 'utf8');
const script = readFileSync(new URL('../camera_local/app.js', import.meta.url), 'utf8').replaceAll('__VIDEO_ORIGIN__', 'http://127.0.0.1:1984');
const defaults = {host:'192.168.50.20', username:'admin',name:'Entrada',id:'camera',identity:'',rtsp_port:554,onvif_port:5000,main_path:'/onvif1',sub_path:'/onvif2',ptz_enabled:false,ptz_path:'/onvif/deviceio_service',profile:'IPCProfilesToken1',step_seconds:.8,firmware:'fixture'};
async function tick() { for (let n=0;n<4;n++) await new Promise(resolve => setTimeout(resolve, 0)); }
async function setup(cameras = []) {
  const dom = new JSDOM(html, {url:'http://127.0.0.1:1985/', runScripts:'outside-only'});
  const w = dom.window, calls = [];
  let catalog = {cameras,revision:0,networks:[{name:'eth0',network:'192.168.50.0/24'}],discovery_interface:'',auto_discovery:false,discovered:[]};
  w.HTMLElement.prototype.scrollIntoView = () => {};
  w.AbortSignal = globalThis.AbortSignal;
  w.confirm = () => false;
  w.fetch = async (path, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    calls.push({path, body});
    let result = {ok:true};
    if(path === '/api/status') result = {csrf:'test-token'};
    if(path === '/api/catalog') result = catalog;
    if(path === '/api/discover') result = {catalog};
    if(path === '/api/save') {
      const camera = {...defaults,...body.camera,id:body.id || 'cam_new'}; delete camera.password;
      catalog = {...catalog,revision:catalog.revision+1,cameras:body.id ? catalog.cameras.map(c=>c.id===body.id?camera:c) : [...catalog.cameras,camera]};
      result = {catalog, camera_id:camera.id};
    }
    return {ok:true,json:async()=>structuredClone(result)};
  };
  w.eval(script); await tick();
  return {w,calls,dom,setCatalog(value){catalog={...catalog,...value};},$:(s)=>w.document.querySelector(s)};
}

test('first run opens setup without starting a stream; saving clears the password', async () => {
  const t = await setup();
  try {
    assert.equal(t.$('#settings-panel').hidden,false);
    assert.equal(t.$('#camera-view').hidden,true);
    assert.equal(t.$('#video').getAttribute('src'),'about:blank');
    t.$('#add-manual').click();await tick();
    t.$('#camera-name').value = 'Entrada';t.$('#camera-host').value='192.168.50.20';
    t.$('#camera-password').value='fixture-password';t.$('#confirm-credentials').checked=true;
    t.$('#camera-form').requestSubmit(t.$('button[type=submit]')); await tick();
    const request = t.calls.find(c=>c.path==='/api/save');
    assert.equal(request.body.confirm_credentials,true);
    assert.equal(request.body.camera.password,'fixture-password');
    assert.equal(t.$('#camera-password').value,'');
    assert.equal(t.$('#camera-select').value,'cam_new');
    assert.equal(t.$('#video').src,'about:blank');
    t.w.location.hash='home';await tick();
    assert.match(t.$('#video').src,/src=cam_new$/);
    assert.equal(t.w.localStorage.length,0);
  } finally {t.dom.window.close();}
});

test('selection scopes playback and movement to the selected camera', async () => {
  const t = await setup([{...defaults}, {...defaults,id:'cam_two',name:'Fundos',host:'192.168.50.21',ptz_enabled:true}]);
  try {
    t.$('#camera-select').value='cam_two';t.$('#camera-select').dispatchEvent(new t.w.Event('change'));
    t.$('#quality').value='camera_leve';t.$('#quality').dispatchEvent(new t.w.Event('change'));
    assert.match(t.$('#video').src,/src=cam_two_leve$/);
    t.$('.up').click();await tick();
    assert.equal(t.calls.find(c=>c.path==='/api/move').body.id,'cam_two');
  } finally {t.dom.window.close();}
});

test('editing never fills stored passwords and renders device names as text', async () => {
  const t = await setup([{...defaults,name:'<img src=x onerror=alert(1)>'}]);
  try {
    t.$('#registered button').click();
    assert.equal(t.$('#camera-password').value,'');
    assert.equal(t.$('#camera-password').required,false);
    assert.equal(t.$('#camera-host').readOnly,true);
    assert.equal(t.$('#registered img'),null);
    t.$('#confirm-credentials').checked=true;
    t.$('#camera-form').requestSubmit(t.$('button[type=submit]'));await tick();
    assert.equal(t.calls.find(c=>c.path==='/api/save').body.camera.password,'');
  } finally {t.dom.window.close();}
});

test('discovery suggests a changed address but does not reuse credentials automatically', async () => {
  const t = await setup([{...defaults,identity:'urn:uuid:12345678-1234-1234-1234-123456789012'}]);
  try {
    t.setCatalog({discovered:[{host:'192.168.50.99',identity:'urn:uuid:12345678-1234-1234-1234-123456789012',onvif_port:5000,matches:['camera'],discovery_id:'result',ambiguous:false}]});
    t.$('#network').value='eth0';t.$('#discover').click();await tick();
    assert.match(t.$('#change-notice').textContent,/mudança/);
    assert.equal(t.calls.some(c=>c.path==='/api/rebind'),false);
    t.$('#discoveries button').click();
    assert.equal(t.$('#rebind-host').value,'192.168.50.99');
    assert.equal(t.$('#rebind-confirm').checked,false);
    assert.equal(t.calls.some(c=>c.path==='/api/rebind'),false);
  } finally {t.dom.window.close();}
});

test('navigation separates cameras and preferences; breadcrumb returns home', async () => {
 const t = await setup([{...defaults}]);
 try {
  t.w.location.hash='preferences';await tick();
  assert.equal(t.$('#preferences-panel').hidden,false);
  assert.equal(t.$('#settings-panel').hidden,true);
  assert.equal(t.$('#camera-view').hidden,true);
  assert.equal(t.$('#video').src,'about:blank');
  t.w.location.hash='cameras';await tick();
  assert.equal(t.$('#camera-list-screen').hidden,false);
  assert.equal(t.$('#editor-screen').hidden,true);
  t.$('#open-discovery').click();await tick();
  assert.equal(t.$('#discovery-screen').hidden,false);
  assert.equal(t.$('#breadcrumb-section').hidden,false);
  t.$('.breadcrumbs a').click();await tick();
  assert.equal(t.$('#camera-view').hidden,false);
  assert.match(t.$('#video').src,/src=camera$/);
 } finally {t.dom.window.close();}
});

test('theme persists only appearance; classified errors show no raw server data', async () => {
 const t = await setup([{...defaults}]);
 try {
  t.$('#theme').value='dark';t.$('#theme').dispatchEvent(new t.w.Event('change'));
  assert.equal(t.w.document.documentElement.dataset.theme,'dark');
  assert.equal(t.w.localStorage.getItem('camera-local-theme'),'dark');
  t.w.dispatchEvent(new t.w.MessageEvent('message',{origin:'http://127.0.0.1:1984',source:t.$('#video').contentWindow,data:{type:'camera-video-failure',code:'authentication'}}));
  assert.equal(t.$('#connection-alert').hidden,false);
  assert.match(t.$('#connection-title').textContent,/credenciais/);
  t.w.dispatchEvent(new t.w.MessageEvent('message',{origin:'https://evil.invalid',source:t.$('#video').contentWindow,data:{type:'camera-video-failure',code:'path'}}));
  assert.match(t.$('#connection-title').textContent,/credenciais/);
  t.w.dispatchEvent(new t.w.MessageEvent('message',{origin:'http://127.0.0.1:1984',source:t.$('#video').contentWindow,data:{type:'camera-video-failure',code:'__proto__'}}));
  assert.match(t.$('#connection-detail').textContent,/não foi identificada/);
 } finally {t.dom.window.close();}
});
