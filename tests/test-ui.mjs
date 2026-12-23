import {JSDOM} from 'jsdom';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import assert from 'node:assert/strict';
const html = readFileSync(new URL('../camera_local/index.html', import.meta.url), 'utf8');
const script = readFileSync(new URL('../camera_local/app.js', import.meta.url), 'utf8').replaceAll('__VIDEO_ORIGIN__', 'http://127.0.0.1:1984');
const sdBrowser = readFileSync(new URL('../camera_local/sd-browser.js', import.meta.url), 'utf8');
const defaults = {host:'192.168.50.20', username:'admin',name:'Entrada',id:'camera',identity:'',rtsp_port:554,onvif_port:5000,main_path:'/onvif1',sub_path:'/onvif2',ptz_enabled:false,ptz_path:'/onvif/deviceio_service',profile:'IPCProfilesToken1',step_seconds:.8,firmware:'fixture'};
async function tick() { for (let n=0;n<4;n++) await new Promise(resolve => setTimeout(resolve, 0)); }
async function setup(cameras = [], fixtures = {}) {
  const dom = new JSDOM(html, {url:fixtures.url || 'http://127.0.0.1:1985/', runScripts:'outside-only'});
  const w = dom.window, calls = [];
  let poll;
  const interval = w.setInterval.bind(w);
  w.setInterval = (callback, delay) => { if (delay === 30000) poll = callback; return interval(callback, delay); };
  let catalog = {cameras,revision:0,networks:[{name:'eth0',network:'192.168.50.0/24'}],discovery_interface:'',auto_discovery:false,discovered:[],...fixtures.catalog};
  w.HTMLElement.prototype.scrollIntoView = () => {};
  w.AbortSignal = globalThis.AbortSignal;
  w.confirm = () => false;
  w.fetch = async (path, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    calls.push({path, body});
    let result = {ok:true};
    if(path === '/api/status') result = {csrf:'test-token'};
    if(path === '/api/catalog') result = catalog;
    if(path === '/api/spotlight' && fixtures.spotlight) return fixtures.spotlight(body);
    if(path === '/api/sd-list' && fixtures.sd) return fixtures.sd(body);
    if(path === '/api/discover') {
      if (fixtures.discover) return fixtures.discover(body, structuredClone(catalog));
      result = {catalog};
    }
    if(path === '/api/rebind') {
      if (fixtures.rebind) return fixtures.rebind(body);
      const found = catalog.discovered.find(r=>r.discovery_id===body.discovery_id);
      catalog = {...catalog,revision:catalog.revision+1,cameras:catalog.cameras.map(c=>c.id===body.id?{...c,host:found?.host || body.host,identity:found?.identity || '',yoosee_id:found?.yoosee_id || ''}:c)};
      result = {catalog,camera_id:body.id};
    }
    if(path === '/api/save') {
      const camera = {...defaults,...body.camera,id:body.id || 'cam_new'}; delete camera.password;
      catalog = {...catalog,revision:catalog.revision+1,cameras:body.id ? catalog.cameras.map(c=>c.id===body.id?camera:c) : [...catalog.cameras,camera]};
      result = {catalog, camera_id:camera.id};
    }
    return {ok:true,json:async()=>structuredClone(result)};
  };
  if (fixtures.media) w.CameraSdMedia = class { clear() {} refresh() {} start(...args) { fixtures.media(...args); } };
  if (fixtures.saved) w.localStorage.setItem('camera-local-video-camera', fixtures.saved);
  w.eval(sdBrowser);
  w.eval(script); await tick();
  return {w,calls,dom,setCatalog(value){catalog={...catalog,...value};},async poll(){await poll();await tick();},$:(s)=>w.document.querySelector(s)};
}

test('spotlight requires a confirmed state and clears it after a failed write', async () => {
  let fail = false;
  let resolveStatus;
  const t = await setup([{...defaults,yoosee_id:'123',spotlight_paired:true}], {
    spotlight: body => body.action === 'status'
      ? new Promise(resolve => { resolveStatus = enabled => resolve({ok:true,json:async()=>({id:body.id,enabled})}); })
      : Promise.resolve({ok:!fail,json:async()=>fail ? {error:'Sem confirmação'} : {id:body.id,enabled:body.enabled}})
  });
  try {
    const lightCalls = () => t.calls.filter(c => c.path === '/api/spotlight').map(c => c.body);
    assert.deepEqual(lightCalls(), [{id:'camera',action:'status'}]);
    assert.equal(t.$('#spotlight-toggle').disabled,true);
    resolveStatus(false); await tick();
    assert.equal(t.$('#spotlight-toggle').disabled,false);
    assert.equal(t.$('#spotlight-toggle').textContent,'Ligar luz');
    assert.equal(t.$('#spotlight-availability').textContent,'Desligada');
    await t.poll();
    assert.equal(lightCalls().length,1);
    t.$('#spotlight-toggle').click(); await tick();
    assert.deepEqual(lightCalls().at(-1),{id:'camera',action:'set',enabled:true});
    assert.equal(t.$('#spotlight-toggle').textContent,'Desligar luz');
    fail=true;t.$('#spotlight-toggle').click();await tick();
    assert.equal(t.$('#spotlight-toggle').disabled,true);
    assert.equal(t.$('#spotlight-availability').textContent,'A verificar');
    assert.match(t.$('#spotlight-status').textContent,/Sem confirmação/);
    t.$('#spotlight-refresh').click(); await tick();
    resolveStatus(true); await tick();
    assert.equal(t.$('#spotlight-toggle').textContent,'Desligar luz');
  } finally {t.dom.window.close();}
});

test('spotlight discards a late response after the selected camera changes', async () => {
  const pending = new Map();
  const t = await setup([{...defaults,spotlight_paired:true}, {...defaults,id:'other',spotlight_paired:true}, {...defaults,id:'unpaired'}], {
    spotlight: body => new Promise(resolve => {
      pending.set(body.id, enabled => resolve({ok:true,json:async()=>({id:body.id,enabled})}));
    })
  });
  try {
    assert.equal(t.$('#camera-select').disabled,false);
    t.$('#camera-select').value='other';t.$('#camera-select').dispatchEvent(new t.w.Event('change'));
    pending.get('camera')(true); await tick();
    assert.equal(t.$('#spotlight-toggle').disabled,true);
    assert.equal(t.$('#spotlight-availability').textContent,'A verificar');
    assert.equal(pending.has('other'),true);
    pending.get('other')(false); await tick();
    assert.equal(t.$('#spotlight-availability').textContent,'Desligada');
    t.$('#camera-select').value='unpaired';t.$('#camera-select').dispatchEvent(new t.w.Event('change'));
    assert.equal(t.$('#spotlight-section').hidden,true);
    assert.equal(t.$('#light-capability').textContent,'Sem vínculo local');
    assert.equal(pending.has('unpaired'),false);
  } finally {t.dom.window.close();}
});

test('SD pagination uses explicit pages, safe text and clears results on date change', async () => {
  const t = await setup([{...defaults,yoosee_paired:true,spotlight_paired:true}], {sd:async body=>({ok:true,json:async()=>({
    ok:true,id:body.id,page:body.page,pages:3,count:1,entries:[{start_ms:body.start_ms,duration_ms:65979,type:'<img src=x>'}]
  })})});
  try {
    assert.equal(t.calls.some(c=>c.path==='/api/sd-list'),false);
    t.w.location.hash='recordings'; await tick();
    assert.equal(t.$('#sd-section').hidden,false);
    assert.equal(t.$('#video').getAttribute('src'),'about:blank');
    t.$('#sd-date').value='2026-11-14';t.$('#sd-files').click();await tick();
    assert.equal(t.$('#sd-rows img'),null);
    assert.equal(t.$('#sd-rows td:nth-child(3)').textContent,'<img src=x>');
    assert.equal(t.$('#sd-prev').disabled,true);
    t.$('#sd-next').click();await tick();
    assert.equal(t.calls.filter(c=>c.path==='/api/sd-list').at(-1).body.page,1);
    assert.match(t.$('#sd-page').textContent,/2 de 3/);
    t.$('#sd-date').value='2026-11-13';t.$('#sd-date').dispatchEvent(new t.w.Event('change')); await tick();
    assert.equal(t.$('#sd-results').hidden,true);
    assert.equal(t.$('#sd-next').disabled,true);
  } finally {t.dom.window.close();}
});

test('SD failure clears old entries and releases camera and light controls', async () => {
  let fail=false;
  const t = await setup([{...defaults,yoosee_paired:true,spotlight_paired:true}], {sd:async body=>({ok:!fail,json:async()=>fail ? {error:'SD indisponível'} : {
    id:body.id,page:0,pages:2,entries:[{start_ms:body.start_ms,duration_ms:10,type:'allday'}]
  }})});
  try {
    t.w.location.hash='recordings'; await tick();
    t.$('#sd-files').click();await tick();fail=true;
    t.$('#sd-next').click();await tick();
    assert.equal(t.$('#sd-results').hidden,true);
    assert.equal(t.$('#sd-rows').children.length,0);
    assert.match(t.$('#sd-status').textContent,/SD indisponível/);
    assert.equal(t.$('#camera-select').disabled,false);
    t.w.location.hash='home'; await tick();
    assert.equal(t.$('#spotlight-refresh').disabled,false);
  } finally {t.dom.window.close();}
});

test('SD calendar highlights recordings and a timeline click resolves a fresh file at the chosen offset', async () => {
  const played = [];
  const testDate = '2026-11-22';
  const clipStart = new Date(2026,10,22,11,59,43).getTime();
  const clip = {start_ms:clipStart,end_ms:clipStart+60000,duration_ms:60000,type:'allday'};
  const t = await setup([{...defaults,yoosee_paired:true}], {
    media: (...args) => played.push(args),
    sd: async body => ({ok:true,json:async()=>({
      id:body.id,page:0,pages:1,entries:body.kind === 'calendar'
        ? [{start_ms:new Date(2026,10,22).getTime()}]
        : [{...clip,...(body.kind === 'files' ? {recording_id:'fresh'} : {})}]
    })})
  });
  try {
    t.w.location.hash='recordings'; await tick();
    t.$('#sd-date').value=testDate;
    t.$('#sd-date').dispatchEvent(new t.w.Event('change'));
    await tick();
    const day=t.$('#sd-days [data-date="2026-11-22"]');
    assert.match(day.getAttribute('aria-label'),/com gravações/);
    assert.equal(day.classList.contains('has-recordings'),true);
    day.focus();
    day.dispatchEvent(new t.w.KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));
    assert.equal(t.w.document.activeElement.dataset.date,'2026-11-23');
    assert.equal(t.$('#sd-days button[tabindex="0"]').dataset.date,'2026-11-23');
    day.click(); await tick();
    assert.equal(t.$('#sd-timeline').hidden,false);
    assert.ok(t.$('#sd-coverage').getAttribute('d').length);

    const track=t.$('#sd-track');
    track.getBoundingClientRect=()=>({left:10,width:1000});
    track.dispatchEvent(new t.w.MouseEvent('click',{clientX:260,detail:1}));
    assert.match(t.$('#sd-time-status').textContent,/Nenhuma gravação/);
    assert.equal(played.length,0);
    track.dispatchEvent(new t.w.MouseEvent('click',{clientX:510,detail:1}));
    await tick();
    assert.equal(t.$('#sd-time').value,'12:00:00');
    assert.deepEqual(t.calls.filter(c=>c.path==='/api/sd-list').at(-1).body,
      {id:'camera',kind:'files',start_ms:clipStart,end_ms:clipStart+999,page:0});
    assert.equal(played.length,1);
    assert.equal(played[0][0].recording_id,'fresh');
    assert.equal(played[0][2],17);
  } finally {t.dom.window.close();}
});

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
    assert.equal(new URL(t.$('#video').src).searchParams.get('src'),'cam_new');
    assert.equal(t.w.localStorage.length,0);
  } finally {t.dom.window.close();}
});

test('selection scopes playback and movement to the selected camera', async () => {
  const t = await setup([{...defaults}, {...defaults,id:'cam_two',name:'Fundos',host:'192.168.50.21',ptz_enabled:true}]);
  try {
    t.$('#camera-select').value='cam_two';t.$('#camera-select').dispatchEvent(new t.w.Event('change'));
    t.$('#quality').value='camera_leve';t.$('#quality').dispatchEvent(new t.w.Event('change'));
    assert.equal(new URL(t.$('#video').src).searchParams.get('src'),'cam_two_leve');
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
  assert.equal(new URL(t.$('#video').src).searchParams.get('src'),'camera');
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

const identity = 'urn:uuid:12345678-1234-1234-1234-123456789012';
const discovered = (host, id, extra = {}) => ({host,identity,onvif_port:5000,matches:['camera'],discovery_id:id,ambiguous:false,...extra});
function choose(t, selector, value) {
  if (selector === '#rebind-results') {
    const input = value ? t.$(`${selector} input[value="${value}"]`) : t.$('#rebind-manual');
    input.click();
    return;
  }
  t.$(selector).value = value;
  t.$(selector).dispatchEvent(new t.w.Event('change'));
}

test('address recovery searches in place and only applies the selected IP after consent', async () => {
  const t = await setup([{...defaults,identity},{...defaults,id:'other',host:'192.168.50.21'}]);
  try {
    t.$('#connection-rebind').click();await tick();
    assert.equal(t.$('#rebind-panel').hidden,false);
    assert.equal(t.$('#rebind-network').value,'eth0');
    assert.equal(t.$('#apply-rebind').disabled,true);
    const found = [discovered('192.168.50.22','different',{identity:'other-identity',matches:[]}),discovered('192.168.50.98','duplicate',{ambiguous:true}),discovered('192.168.50.99','new-ip')];
    t.setCatalog({discovered:found});
    t.$('#rebind-discover').click();await tick();
    assert.deepEqual(t.calls.find(c=>c.path==='/api/discover').body,{interface:'eth0'});
    assert.equal(t.$('#rebind-panel').hidden,false);
    assert.match(t.$('#rebind-discovery-status').textContent,/3 dispositivo/);
    assert.match(t.$('#rebind-results input[value="new-ip"]').closest('label').textContent,/Possível novo endereço de Entrada/);
    assert.equal(t.$('#rebind-results input[value="different"]').disabled,true);
    assert.equal(t.$('#rebind-results input[value="duplicate"]').disabled,true);
    choose(t,'#rebind-results','new-ip');
    assert.equal(t.$('#rebind-host').value,'192.168.50.99');
    assert.equal(t.$('#rebind-host').readOnly,true);
    assert.equal(t.$('#rebind-confirm').checked,false);
    assert.equal(t.calls.some(c=>c.path==='/api/rebind'),false);
    t.$('#rebind-confirm').checked=true;
    t.$('#rebind-confirm').dispatchEvent(new t.w.Event('change'));
    t.$('#apply-rebind').click();await tick();
    const request = t.calls.find(c=>c.path==='/api/rebind');
    assert.deepEqual(request.body,{id:'camera',revision:0,discovery_id:'new-ip',host:'192.168.50.99',confirm_credentials:true});
    assert.equal(t.$('#camera-address').textContent,'192.168.50.99');
    assert.equal(t.w.location.hash,'#home');
    assert.match(t.$('#registered').textContent,/192\.168\.50\.21/);
  } finally {t.dom.window.close();}
});

test('cached suggestions and manual fallback reset consent when the destination changes', async () => {
  const t = await setup([{...defaults}],{catalog:{discovered:[discovered('192.168.50.98','first'),discovered('192.168.50.99','second')]}});
  try {
    t.$('#connection-rebind').click();await tick();
    assert.equal(t.$('#rebind-results').children.length,2);
    assert.equal(t.calls.some(c=>c.path==='/api/discover'),false);
    choose(t,'#rebind-results','first');
    t.$('#rebind-confirm').checked=true;
    choose(t,'#rebind-results','second');
    assert.equal(t.$('#rebind-confirm').checked,false);
    assert.equal(t.$('#rebind-host').value,'192.168.50.99');
    choose(t,'#rebind-results','');
    assert.equal(t.$('#rebind-host').readOnly,false);
    assert.equal(t.$('#rebind-host').value,'');
    t.$('#rebind-host').value='192.168.50.100';
    t.$('#rebind-confirm').checked=true;
    t.$('#rebind-host').dispatchEvent(new t.w.Event('input'));
    assert.equal(t.$('#rebind-confirm').checked,false);
    t.$('#rebind-confirm').checked=true;
    t.$('#rebind-confirm').dispatchEvent(new t.w.Event('change'));
    t.$('#apply-rebind').click();await tick();
    assert.equal(t.calls.find(c=>c.path==='/api/rebind').body.discovery_id,null);
    assert.equal(t.calls.find(c=>c.path==='/api/rebind').body.host,'192.168.50.100');
  } finally {t.dom.window.close();}
});

test('search loading and failure discard old selections and leave manual entry available', async () => {
  let finish;
  const t = await setup([{...defaults,identity}],{
    catalog:{discovered:[discovered('192.168.50.99','old')]},
    discover:()=>new Promise(resolve=>{finish=resolve;})
  });
  try {
    t.$('#connection-rebind').click();await tick();
    choose(t,'#rebind-results','old');
    t.$('#rebind-confirm').checked=true;
    t.$('#rebind-discover').click();await tick();
    assert.equal(t.$('#rebind-discover').disabled,true);
    assert.equal(t.$('#apply-rebind').disabled,true);
    assert.equal(t.$('#rebind-confirm').checked,false);
    assert.equal(t.$('#rebind-host').value,'');
    assert.match(t.$('#rebind-discovery-status').textContent,/Buscando/);
    finish({ok:false,json:async()=>({error:'Rede indisponível. Escolha uma interface local ativa.'})});await tick();
    assert.equal(t.$('#rebind-discover').disabled,false);
    assert.equal(t.$('#rebind-results').children.length,0);
    assert.equal(t.$('#rebind-host').readOnly,false);
    assert.match(t.$('#rebind-discovery-status').textContent,/Rede indisponível/);
    assert.equal(t.calls.some(c=>c.path==='/api/rebind'),false);
  } finally {t.dom.window.close();}
});

test('multiple networks require a choice and empty discovery explains manual recovery', async () => {
  const t = await setup([{...defaults}],{catalog:{networks:[{name:'eth0',network:'192.168.50.0/24'},{name:'wifi0',network:'192.168.60.0/24'}]}});
  try {
    t.$('#connection-rebind').click();await tick();
    assert.equal(t.$('#rebind-discover').disabled,true);
    choose(t,'#rebind-network','wifi0');
    t.$('#rebind-discover').click();await tick();
    assert.equal(t.calls.find(c=>c.path==='/api/discover').body.interface,'wifi0');
    assert.match(t.$('#rebind-discovery-status').textContent,/Nenhum dispositivo de vídeo encontrado/);
    assert.equal(t.$('#rebind-host').readOnly,false);
    assert.equal(t.$('#rebind-results').children.length,0);
    t.$('#rebind-manual').click();
    assert.equal(t.$('#rebind-manual-fields').hidden,false);
  } finally {t.dom.window.close();}
});

test('RTSP-only cameras can recover an ONVIF-linked entry with a clear destination review', async () => {
  const found = {host:'192.168.50.99',rtsp_port:554,identity:'',source:'rtsp',matches:[],discovery_id:'rtsp-only',ambiguous:false};
  const t = await setup([{...defaults,identity}],{catalog:{discovered:[found]}});
  try {
    t.$('#connection-rebind').click();await tick();
    assert.equal(t.$('#settings-intro').hidden,true);
    assert.equal(t.$('#settings-title').textContent,'Atualizar endereço');
    assert.equal(t.$('#rebind-review').hidden,true);
    const radio=t.$('#rebind-results input');
    assert.equal(radio.disabled,false);
    assert.match(radio.closest('label').textContent,/RTSP\/NVR disponível/);
    radio.click();
    assert.equal(t.$('#rebind-review').hidden,false);
    assert.equal(t.$('#rebind-old-host').textContent,defaults.host);
    assert.equal(t.$('#rebind-new-host').textContent,found.host);
    assert.match(t.$('#rebind-result-hint').textContent,/serviço de vídeo respondeu/);
    assert.match(t.$('#rebind-identity-hint').textContent,/vínculo ONVIF anterior será removido/);
    assert.equal(t.calls.some(c=>c.path==='/api/rebind'),false);
    t.$('#rebind-confirm').click();
    t.$('#apply-rebind').click();await tick();
    assert.equal(t.calls.find(c=>c.path==='/api/rebind').body.discovery_id,'rtsp-only');
    assert.equal(t.w.location.hash,'#home');
  } finally {t.dom.window.close();}
});

test('reloading or navigating back restores the action and camera from the route', async () => {
  const second = {...defaults,id:'cam_two',name:'Fundos',host:'192.168.50.21'};
  const cameras = [defaults, second];
  const t = await setup(cameras, {url:'http://127.0.0.1:1985/#cameras'});
  let reopened;
  try {
    t.w.document.querySelectorAll('#registered li')[1].querySelectorAll('button')[0].click();
    const editUrl = t.w.location.href;
    reopened = await setup(cameras, {url:editUrl});
    assert.equal(reopened.$('#camera-form').hidden,false);
    assert.equal(reopened.$('#camera-name').value,second.name);
    assert.equal(reopened.$('#camera-password').value,'');
    reopened.w.close();

    t.w.location.hash = 'cameras'; await tick();
    t.w.document.querySelectorAll('#registered li')[1].querySelectorAll('button')[1].click();
    t.$('#rebind-manual').click();
    t.$('#rebind-host').value = '192.168.50.99';
    t.$('#rebind-host').dispatchEvent(new t.w.Event('input'));
    t.$('#rebind-confirm').click();
    assert.equal(t.$('#apply-rebind').disabled,false);
    reopened = await setup(cameras, {url:t.w.location.href});
    assert.equal(reopened.$('#camera-form').hidden,true);
    assert.equal(reopened.$('#rebind-old-host').textContent,second.host);
    assert.equal(reopened.$('#rebind-host').value,'');
    assert.equal(reopened.$('#rebind-confirm').checked,false);
    assert.equal(reopened.$('#apply-rebind').disabled,true);
    assert.equal(reopened.$('#settings-title').textContent,'Atualizar endereço');

    t.w.history.go(-2); await tick();
    assert.equal(t.w.location.href,editUrl);
    assert.equal(t.$('#camera-name').value,second.name);
    assert.equal(t.$('#rebind-panel').hidden,true);
  } finally {t.w.close(); reopened?.w.close();}
});

test('old and missing camera routes return to the list without targeting another device', async () => {
  for (const route of ['cameras/edit','cameras/rebind/cam_removed']) {
    const t = await setup([defaults], {url:`http://127.0.0.1:1985/#${route}`});
    try {
      assert.equal(t.w.location.hash,'#cameras');
      assert.equal(t.$('#editor-screen').hidden,true);
      assert.match(t.$('#settings-status').textContent,/identificar a câmera/);
    } finally {t.w.close();}
  }
});

test('catalog refresh keeps the focused camera action and updates its data', async () => {
  const t = await setup([defaults], {url:'http://127.0.0.1:1985/#cameras'});
  try {
    const edit = t.$('#registered button');
    edit.focus();
    await t.poll();
    assert.equal(t.w.document.activeElement, edit);
    t.setCatalog({cameras:[{...defaults,name:'Portão'}],revision:1});
    await t.poll();
    assert.equal(t.w.document.activeElement, edit);
    assert.match(t.$('#registered').textContent,/Portão/);
    edit.click();
    assert.equal(t.$('#camera-name').value,'Portão');
    t.w.location.hash = 'cameras'; await tick();
    edit.focus();
    t.setCatalog({cameras:[],revision:2});
    await t.poll();
    assert.equal(t.w.document.activeElement,t.$('#open-discovery'));
    assert.equal(t.$('#registered-empty').hidden,false);
  } finally {t.w.close();}
});

test('a periodic catalog refresh keeps consent for an unchanged discovery result', async () => {
  const found = discovered('192.168.50.99','stable');
  const t=await setup([{...defaults}],{catalog:{discovered:[found],auto_discovery:true}});
  try {
    t.$('#connection-rebind').click();await tick();
    choose(t,'#rebind-results','stable');
    t.$('#rebind-confirm').click();
    await t.poll();
    assert.equal(t.$('#rebind-results input').checked,true);
    assert.equal(t.$('#rebind-confirm').checked,true);
    assert.equal(t.$('#apply-rebind').disabled,false);
    t.setCatalog({discovered:[]});
    await t.poll();
    assert.equal(t.$('#rebind-confirm').checked,false);
    assert.equal(t.$('#apply-rebind').disabled,true);
    assert.equal(t.$('#rebind-host').value,'');
  } finally {t.dom.window.close();}
});

test('Yoosee identity recovers a changed IP and contradictory identities stay blocked', async () => {
  const yoosee_id = '18446744073709551615';
  const items = [
    discovered('192.168.50.97','conflict',{yoosee_id:'42'}),
    discovered('192.168.50.98','duplicate',{identity:'',yoosee_id,ambiguous:true,matches:[]}),
    discovered('192.168.50.99','yoosee',{identity:'',yoosee_id,source:'yoosee'})
  ];
  const t = await setup([{...defaults,identity,yoosee_id}],{catalog:{discovered:items}});
  try {
    assert.match(t.$('#registered').textContent,/Yoosee: 18446744073709551615/);
    t.$('#connection-rebind').click();await tick();
    assert.equal(t.$('#rebind-results input[value="conflict"]').disabled,true);
    assert.equal(t.$('#rebind-results input[value="duplicate"]').disabled,true);
    assert.equal(t.$('#rebind-results input[value="yoosee"]').disabled,false);
    choose(t,'#rebind-results','yoosee');
    assert.equal(t.$('#apply-rebind').disabled,true);
    assert.equal(t.calls.some(c=>c.path==='/api/rebind'),false);
    t.$('#rebind-confirm').checked=true;
    t.$('#rebind-confirm').dispatchEvent(new t.w.Event('change'));
    t.$('#apply-rebind').click();await tick();
    assert.equal(t.calls.find(c=>c.path==='/api/rebind').body.discovery_id,'yoosee');
    assert.equal(t.$('#camera-address').textContent,'192.168.50.99');
    assert.match(t.$('#registered').textContent,/Yoosee: 18446744073709551615/);
  } finally {t.dom.window.close();}
});

const automatic = {auto_discovery:true,discovery_interface:'eth0'};
function playerMessage(t, data) {
  t.w.dispatchEvent(new t.w.MessageEvent('message', {origin:'http://127.0.0.1:1984',source:t.$('#video').contentWindow,data}));
}

test('offline monitor searches once and offers the matching new IP for review', async () => {
  const t = await setup([{...defaults,yoosee_id:'123'}], {catalog:automatic});
  try {
    const fail = code => playerMessage(t,{type:'camera-video-failure',code});
    fail('authentication');
    assert.equal(t.calls.some(c=>c.path==='/api/discover'),false);
    t.setCatalog({discovered:[discovered('192.168.50.99','new',{identity:'',yoosee_id:'123'})]});
    fail('unreachable'); fail('timeout'); await tick(); fail('timeout');
    assert.deepEqual(t.calls.filter(c=>c.path==='/api/discover').map(c=>c.body),[{interface:'eth0'}]);
    assert.match(t.$('#connection-suggestion').textContent,/Entrada.*192\.168\.50\.99/);
    assert.equal(t.$('#change-notice').hidden,true);
    t.$('#connection-rebind').click(); await tick();
    assert.equal(t.$('#rebind-host').value,'192.168.50.99');
    assert.equal(t.w.document.activeElement,t.$("#rebind-review-title"));
    assert.equal(t.$('#apply-rebind').disabled,true);
    assert.equal(t.calls.some(c=>c.path==='/api/rebind'),false);
  } finally { t.dom.window.close(); }
});

test('unidentified devices require selection and conflicting or expired results are not suggested', async () => {
  const t = await setup([{...defaults,identity}], {catalog:automatic});
  try {
    t.setCatalog({discovered:[discovered(defaults.host,'same'),discovered('192.168.50.90','conflict',{identity:'other'}),
      discovered('192.168.50.91','duplicate',{ambiguous:true})]});
    playerMessage(t,{type:'camera-video-failure',code:'timeout'}); await tick();
    assert.equal(t.$('#connection-suggestion').textContent,'');
    t.setCatalog({discovered:[discovered('192.168.50.99','new')]}); await t.poll();
    assert.match(t.$('#connection-suggestion').textContent,/192\.168\.50\.99/);
    t.setCatalog({discovered:[discovered('192.168.50.98','rtsp',{identity:'',matches:[],source:'rtsp'})]}); await t.poll();
    assert.equal(t.$('#accept-address').textContent,'Usar IP 192.168.50.98');
    assert.match(t.$('#connection-suggestion').textContent,/Identidade não confirmada.*ONVIF será removido/);
    assert.equal(t.$('#connection-rebind').textContent,'Outras opções');
    t.$('#connection-rebind').click();
    assert.equal(t.$('#rebind-host').value,'');
  } finally { t.dom.window.close(); }
});

test('late discovery cannot reopen the alert after playback or a camera switch', async () => {
  for (const switchCamera of [true,false]) {
    let finish;
    const t = await setup([defaults,{...defaults,id:'other',host:'192.168.50.21'}],{catalog:automatic,
      discover:(_,catalog)=>new Promise(resolve=>{finish=()=>resolve({ok:true,json:async()=>({catalog:{...catalog,discovered:[discovered('192.168.50.99','new')]}})});})});
    try {
      playerMessage(t,{type:'camera-video-failure',code:'timeout'});
      if (switchCamera) choose(t,'#camera-select','other');
      else playerMessage(t,{type:'camera-video-status',text:''});
      finish(); await tick();
      assert.equal(t.$('#connection-alert').hidden,true);
      assert.equal(t.$('#connection-suggestion').textContent,'');
    } finally { t.dom.window.close(); }
  }
});

test('an offline camera respects disabled automatic discovery even with a saved network', async () => {
  const t = await setup([defaults], {catalog:{discovery_interface:'eth0'}});
  try {
    playerMessage(t,{type:'camera-video-failure',code:'unreachable'}); await tick();
    assert.equal(t.calls.some(c=>c.path==='/api/discover'),false);
    assert.equal(t.$('#connection-rebind').textContent,'Atualizar endereço');
  } finally { t.dom.window.close(); }
});

test('one click authorizes the displayed IP and reloads the monitor without navigating', async () => {
  for (const known of [false,true]) {
    const found = discovered('192.168.50.99','new',{identity:'',yoosee_id:'12345',matches:known?['camera']:[]});
    const t = await setup([{...defaults,yoosee_id:known?'12345':''}],{catalog:automatic,url:'http://127.0.0.1:1985/#home'});
    try {
      t.setCatalog({discovered:[found]});
      const previous = t.$('#video').src;
      playerMessage(t,{type:'camera-video-failure',code:'unreachable'}); await tick();
      assert.match(t.$('#connection-suggestion').textContent,/Entrada.*192\.168\.50\.99/);
      assert.doesNotMatch(t.$('#connection-suggestion').textContent,/12345|Confira o ID/);
      assert.equal(t.$('#accept-address').hidden,false);
      assert.equal(t.calls.some(c=>c.path==='/api/rebind'),false);
      t.$('#accept-address').click(); t.$('#accept-address').click(); await tick();
      assert.deepEqual(t.calls.filter(c=>c.path==='/api/rebind').map(c=>c.body),
        [{id:'camera',revision:0,host:found.host,discovery_id:'new',confirm_credentials:true}]);
      assert.equal(t.w.location.hash,'#home');
      assert.equal(t.$('#camera-address').textContent,found.host);
      assert.notEqual(t.$('#video').src,previous);
      assert.equal(t.$('#connection-alert').hidden,true);
    } finally { t.dom.window.close(); }
  }
});

test('multiple unknown cameras require selection and expired suggestions cannot change the saved IP', async () => {
  const t = await setup([defaults],{catalog:automatic,rebind:async()=>({ok:false,json:async()=>({error:'Resultado expirado.'})})});
  try {
    const first = discovered('192.168.50.98','a',{matches:[]});
    t.setCatalog({discovered:[first,discovered('192.168.50.99','b',{matches:[]})]});
    playerMessage(t,{type:'camera-video-failure',code:'timeout'}); await tick();
    assert.equal(t.$('#accept-address').hidden,true);
    assert.equal(t.$('#connection-rebind').textContent,'Ver endereços');
    t.setCatalog({discovered:[first]}); await t.poll();
    t.$('#accept-address').click(); await tick();
    assert.match(t.$('#settings-status').textContent,/expirado/);
    assert.equal(t.$('#camera-address').textContent,defaults.host);
    assert.equal(t.$('#connection-rebind').disabled,false);
  } finally { t.dom.window.close(); }
});

test('automatic address changes reload the monitor without a confirmation request', async () => {
  const t = await setup([defaults], {catalog:{...automatic,auto_rebind:true},discover:async (body,catalog)=>({
    ok:true,json:async()=>({catalog:{...catalog,revision:1,cameras:[{...defaults,host:'192.168.50.99'}],updated_addresses:{camera:'192.168.50.99'}}})
  })});
  try {
    assert.equal(t.$('#auto-rebind').checked,true);
    const previous = t.$('#video').src;
    playerMessage(t,{type:'camera-video-failure',code:'unreachable'}); await tick();
    assert.deepEqual(t.calls.find(c=>c.path==='/api/discover').body,{interface:'eth0',automatic:true});
    assert.equal(t.calls.some(c=>c.path==='/api/rebind'),false);
    assert.equal(t.$('#camera-address').textContent,'192.168.50.99');
    assert.notEqual(t.$('#video').src,previous);
    assert.equal(t.$('#connection-alert').hidden,true);
  } finally { t.dom.window.close(); }
});

test('network failure and an empty network list allow retry and manual recovery',async()=>{
 for(const network_error of ['', 'Não foi possível listar as redes. Confira as permissões.']){
  const t=await setup([defaults],{catalog:{networks:[],network_error}});
  try{
   t.$('#connection-rebind').click();await tick();
   assert.match(t.$('#rebind-discovery-status').textContent,network_error?/permissões/:/Nenhuma rede/);
   assert.ok(t.$('#rebind-discover').disabled);
   t.$('#rebind-manual').click();
   assert.equal(t.$('#rebind-manual-fields').hidden,false);
   const retry=t.$('#rebind-panel .retry-networks');
   assert.equal(retry.hidden,false);
   t.setCatalog({networks:[{name:'if7',network:'192.168.50.0/24'}],network_error:''});
   retry.click();await tick();
   assert.ok(retry.hidden);
   assert.equal(t.$('#rebind-network').value,'if7');
   assert.equal(t.$('#rebind-discover').disabled,false);
  }finally{t.w.close();}
 }
});

test('only decoded attempts persist per camera and failed WebRTC returns to stable without rescanning',async()=>{
 const t=await setup([defaults,{...defaults,id:'cam_two',host:'192.168.50.21'}],{catalog:automatic});
 const frame=()=>playerMessage(t,{type:'camera-video-event',event:'first_frame',attempt:new URL(t.$('#video').src).searchParams.get('attempt')});
 try{
  choose(t,'#quality','camera_leve');choose(t,'#playback','fast');
  const old=new URL(t.$('#video').src).searchParams.get('attempt');
  frame();
  choose(t,'#camera-select','cam_two');
  assert.equal(t.$('#quality').value,'camera');
  assert.equal(t.$('#playback').value,'stable');
  choose(t,'#playback','webrtc');
  playerMessage(t,{type:'camera-video-event',event:'first_frame',attempt:old});
  playerMessage(t,{type:'camera-video-failure',code:'webrtc_failed'});
  assert.match(t.$('#connection-title').textContent,/WebRTC/);
  assert.ok(t.$('#connection-rebind').hidden);
  assert.equal(t.$('#use-stable').hidden,false);
  t.$('#use-stable').click();
  assert.equal(t.$('#playback').value,'stable');
  assert.equal(t.w.localStorage.getItem('camera-local-video-cam_two'),null);
  playerMessage(t,{type:'camera-video-failure',code:'denied'});
  assert.match(t.$('#connection-detail').textContent,/permissões/);
  assert.ok(!t.calls.some(c=>c.path==='/api/discover'));
  choose(t,'#camera-select','camera');
  assert.equal(t.$('#quality').value,'camera_leve');
  assert.equal(t.$('#playback').value,'fast');
  t.$('#reset-video').click();
  assert.equal(t.$('#quality').value,'camera');
  assert.equal(t.$('#playback').value,'stable');
  assert.equal(t.w.localStorage.getItem('camera-local-video-camera'),null);
  Object.defineProperty(t.w,'localStorage',{get(){throw Error('blocked');}});
  choose(t,'#camera-select','cam_two');frame();
  assert.equal(t.$('#playback').value,'stable');
 }finally{t.w.close();}
});

test('a fresh page restores the last working selection and drops an unsuccessful experimental mode',async()=>{
 const t=await setup([defaults],{saved:JSON.stringify({mode:'webrtc',quality:'leve'})});
 try{
  const query=new URL(t.$('#video').src).searchParams;
  assert.equal(query.get('quality'),'leve');
  assert.equal(query.get('mode'),'webrtc');
  playerMessage(t,{type:'camera-video-failure',code:'webrtc_failed'});
  assert.equal(t.w.localStorage.getItem('camera-local-video-camera'),null);
  t.$('#use-stable').click();
  assert.equal(new URL(t.$('#video').src).searchParams.get('mode'),'stable');
  choose(t,'#quality','camera');
  assert.equal(new URL(t.$('#video').src).searchParams.get('quality'),'principal');
 }finally{t.w.close();}
});
