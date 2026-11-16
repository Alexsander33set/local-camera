'use strict';
const $ = selector => document.querySelector(selector);
let token = null, catalog = null, selected = '', editId = null, editRevision = 0, discoveryId = null;
let busy = false, settingsBusy = false, scanBusy = false, rebind = null, rebindManual = false;
let diagnosticSession = null, sessionStarting = null, attemptId = '', streamCamera = '';
let sessionDisabled = false;
let lightBusy = false, lightState = null, lightCameraKey = '';
let sdBusy = false, sdCameraKey = '', sdPage = null, sdPages = 0;
const talk = globalThis.CameraTalk ? new CameraTalk({button: $('#talk-toggle'), status: $('#talk-status'),
  getCamera: camera, isHome: () => page() === 'home', request: body => command('talk', body)}) : null;
const sdMedia = globalThis.CameraSdMedia ? new CameraSdMedia({root: $('#sd-media'),
  request: body => command('sd-media', body), getToken: () => token, getCamera: camera, isHome: () => page() === 'home'}) : null;
async function ensureSession() {
  if (diagnosticSession || sessionDisabled || !token) return diagnosticSession;
  if (!sessionStarting) sessionStarting = command('session').then(result => {
    diagnosticSession = result.session_id || null;
    sessionDisabled = !diagnosticSession;
    if (result.logging_available === false) message('#diagnostics-status', 'Não foi possível gravar os registros. Confira o espaço e as permissões da pasta de instalação.', true);
    return diagnosticSession;
  }).finally(() => { sessionStarting = null; });
  return sessionStarting;
}
async function diagnosticEvent(event, data = {}) {
  const camera_id = streamCamera, attempt_id = attemptId;
  try {
    const session = await ensureSession();
    if (!session) return;
    const result = await command('events', {session_id: session, camera_id, attempt_id, event,
      data: {elapsed_ms: Math.round(performance.now()), ...data}});
    if (result.session_expired) diagnosticSession = null;
  } catch {}
}
const moveButtons = [...document.querySelectorAll('.move')];
function message(selector, text, error = false) {
  $(selector).textContent = text;
  if (selector === '#settings-status') $(selector).hidden = !text;
  $(selector).classList.toggle('error', error);
}
async function command(action, data = {}) {
  const response = await fetch('/api/' + action, {
    method: 'POST', headers: {'Content-Type': 'application/json', 'X-Camera-Token': token},
    body: JSON.stringify(data), signal: AbortSignal.timeout(action === 'talk' ? (data.action === 'start' ? 10000 : data.action === 'stop' ? 4000 : 1500) : 30000), keepalive: action === 'events' || (action === 'sd-media' && ['cancel','release'].includes(data.action)) || (action === 'talk' && data.action === 'stop')
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Não foi possível concluir.');
  return result;
}
function camera() { return catalog?.cameras.find(c => c.id === selected); }
function setBusy(value) {
  busy = value;
  moveButtons.forEach(b => b.disabled = value || !token || !camera()?.ptz_enabled);
  $('#camera-select').disabled = value || lightBusy || sdBusy || !catalog?.cameras.length;
  $('#stop').disabled = !token || !camera()?.ptz_enabled;
}
function lightKey() { const c = camera(); return c ? `${c.id}/${c.host}/${c.yoosee_id || ''}/${!!c.spotlight_paired}` : ''; }
function renderLight() {
  const ready = !!camera()?.spotlight_paired;
  if (lightCameraKey !== lightKey()) {
    lightCameraKey = lightKey(); lightState = null;
    message('#spotlight-status', ready ? 'Consulte o estado para controlar a luz.' : 'O controle de luz desta câmera ainda não está disponível.');
  }
  $('#spotlight-actions').hidden = !ready;
  $('#spotlight-availability').textContent = ready ? 'Local' : 'Indisponível';
  $('#spotlight-refresh').disabled = !ready || !token || lightBusy || sdBusy;
  $('#spotlight-toggle').disabled = !ready || !token || lightBusy || sdBusy || lightState === null;
  $('#spotlight-toggle').textContent = lightState === true ? 'Desligar' : 'Ligar';
}
async function spotlight(action) {
  if (lightBusy || sdBusy || !token || !camera()?.spotlight_paired || (action === 'set' && lightState === null)) return;
  const id = selected, key = lightKey(), enabled = !lightState;
  lightBusy = true; renderLight(); renderSd(); setBusy(busy);
  message('#spotlight-status', action === 'status' ? 'Consultando a luz…' : 'Aguardando confirmação da câmera…');
  try {
    const result = await command('spotlight', {id, action, ...(action === 'set' ? {enabled} : {})});
    if (id !== selected || key !== lightKey()) return;
    if (typeof result.enabled !== 'boolean') throw new Error('A câmera não informou o estado da luz.');
    lightState = result.enabled;
    message('#spotlight-status', lightState ? 'Spotlight ligado.' : 'Spotlight desligado.');
  } catch (error) {
    if (id === selected && key === lightKey()) {
      lightState = null;
      message('#spotlight-status', error.message, true);
    }
  } finally { lightBusy = false; renderLight(); renderSd(); setBusy(busy); }
}
$('#spotlight-refresh').addEventListener('click', () => spotlight('status'));
$('#spotlight-toggle').addEventListener('click', () => spotlight('set'));

function clearSd() {
  sdMedia?.clear();
  sdPage = null; sdPages = 0;
  $('#sd-rows').replaceChildren(); $('#sd-days').replaceChildren(); $('#sd-results').hidden = true;
}
function renderSd() {
  const ready = !!camera()?.yoosee_paired;
  if (sdCameraKey !== lightKey()) {
    sdCameraKey = lightKey(); clearSd();
    message('#sd-status', 'Escolha uma data para consultar o cartão.');
  }
  $('#sd-section').hidden = !ready;
  for (const id of ['sd-date','sd-dates','sd-files']) $( '#' + id).disabled = !ready || !token || sdBusy || lightBusy;
  $('#sd-prev').disabled = sdBusy || lightBusy || sdPage === null || sdPage <= 0;
  $('#sd-next').disabled = sdBusy || lightBusy || sdPage === null || sdPage + 1 >= sdPages;
}
function dateText(date) { return `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`; }
$('#sd-date').value = dateText(new Date());
$('#sd-timezone').textContent = `Horários das gravações no fuso do navegador: ${Intl.DateTimeFormat().resolvedOptions().timeZone}.`;
async function querySd(kind, pageIndex = 0) {
  if (sdBusy || lightBusy || !token || !camera()?.yoosee_paired) return;
  const date = $('#sd-date').value;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) { message('#sd-status','Escolha uma data válida.',true); return; }
  const [y,m,d] = date.split('-').map(Number), id = selected, key = lightKey();
  const start = kind === 'dates' ? Date.UTC(y,m-1,1) : new Date(y,m-1,d).getTime();
  const end = (kind === 'dates' ? Date.UTC(y,m,1) : new Date(y,m-1,d+1).getTime()) - 1;
  sdBusy = true; clearSd(); renderSd(); renderLight(); setBusy(busy);
  message('#sd-status','Consultando o cartão SD…');
  try {
    const result = await command('sd-list',{id,kind,start_ms:start,end_ms:end,page:pageIndex});
    if (id !== selected || key !== lightKey() || date !== $('#sd-date').value) return;
    if (result.id !== id || !Array.isArray(result.entries) || !Number.isInteger(result.page) || !Number.isInteger(result.pages)) throw new Error('Resposta SD inválida.');
    if (kind === 'dates') {
      for (const entry of result.entries) {
        const value = new Date(entry.start_ms).toISOString().slice(0,10);
        const button = document.createElement('button'); button.type = 'button'; button.textContent = value.split('-').reverse().join('/');
        button.addEventListener('click',()=>{ if (sdBusy || lightBusy) return; $('#sd-date').value=value; querySd('files'); });
        $('#sd-days').append(button);
      }
      message('#sd-status',result.entries.length ? `${result.entries.length} dias com gravações no mês consultado. Escolha um dia para listar.` : 'Nenhum dia retornado para este mês.');
    } else {
      for (const entry of result.entries) {
        const row = document.createElement('tr');
        for (const value of [new Date(entry.start_ms).toLocaleString('pt-BR'),`${(entry.duration_ms/1000).toFixed(1)} s`,entry.type]) {
          const cell = document.createElement('td'); cell.textContent = value; row.append(cell);
        }
        const actions = document.createElement('td'); actions.className = 'sd-actions';
        for (const [label, mode] of [['Reproduzir','play'], ['Baixar MP4','download']]) {
          const button = document.createElement('button'); button.type = 'button'; button.textContent = label;
          button.disabled = !sdMedia || !entry.recording_id;
          button.addEventListener('click', () => sdMedia?.start(entry, mode));
          actions.append(button);
        }
        row.append(actions);
        $('#sd-rows').append(row);
      }
      sdPage = result.page; sdPages = result.pages;
      $('#sd-results').hidden = false;
      $('#sd-page').textContent = `Página ${sdPage+1} de ${Math.max(1,sdPages)}`;
      message('#sd-status',result.entries.length ? `${result.entries.length} gravações nesta página.` : 'Nenhuma gravação retornada para este intervalo.');
    }
  } catch (error) {
    if (id === selected && key === lightKey()) { clearSd(); message('#sd-status',error.message,true); }
  } finally { sdBusy = false; renderSd(); renderLight(); setBusy(busy); }
}
$('#sd-date').addEventListener('change',()=>{ clearSd(); message('#sd-status','Data alterada. Consulte novamente.'); renderSd(); });
$('#sd-dates').addEventListener('click',()=>querySd('dates'));
$('#sd-files').addEventListener('click',()=>querySd('files'));
$('#sd-prev').addEventListener('click',()=>querySd('files',sdPage-1));
$('#sd-next').addEventListener('click',()=>querySd('files',sdPage+1));
let connectionTimer = null;
function connection(title, detail, severity='warning') {
  $('#connection-title').textContent = title;
  $('#connection-detail').textContent = detail;
  $('#connection-alert').dataset.severity = severity;
  $('#connection-alert').hidden = page() !== 'home' || !camera();
}
function videoFailure(code) {
  const messages = {
    authentication:['A câmera recusou as credenciais','Confira o usuário e a senha RTSP/NVR nas configurações desta câmera.'],
    path:['O fluxo de vídeo não foi encontrado','Confira os caminhos Principal e Leve nas configurações avançadas.'],
    refused:['A câmera recusou a conexão','Verifique se RTSP/NVR está habilitado e se a porta configurada está correta.'],
    timeout:['A transmissão parou de responder','A conexão de vídeo excedeu o tempo de resposta. O reprodutor tentará reconectar; isso não confirma uma mudança de IP.'],
    unreachable:['Não foi possível alcançar a câmera','A rede informou uma falha de acesso. Use Verificar conexão para conferir o endereço salvo.'],
    codec:['O formato do vídeo não foi aceito','Experimente outra qualidade ou modo de reprodução e confira o suporte H.264 do navegador.'],
    unknown:['A transmissão não pôde iniciar','A causa ainda não foi identificada. Verifique a conexão e as configurações desta câmera.']
  };
  clearTimeout(connectionTimer);
  connection(...(typeof code === 'string' && Object.hasOwn(messages, code) ? messages[code] : messages.unknown), 'error');
}
$('#diagnose').addEventListener('click', async event => {
  if (!camera()) return;
  const id = selected, host = camera().host, el = event.currentTarget;
  el.disabled = true; connection('Verificando conexão','Consultando somente a porta da câmera cadastrada…');
  try {
    const result = await command('diagnose',{id});
    if (id === selected && host === camera()?.host) connection(result.code === 'port_open' ? 'A porta da câmera está acessível' : 'A câmera não está acessível', result.message, result.code === 'port_open' ? 'info' : 'error');
  } catch { connection('Não foi possível verificar','O painel não respondeu. Abra novamente pelo atalho.','error'); }
  finally { el.disabled = false; }
});
$('#connection-rebind').addEventListener('click', () => { if (camera()) startRebind(camera()); });
function reloadVideo() {
  const current = camera();
  clearTimeout(connectionTimer);
  if (page() !== 'home' || !current) { if (streamCamera) diagnosticEvent('player_stop'); streamCamera = ''; $('#video').src = 'about:blank'; return; }
  streamCamera = current.id;
  attemptId = globalThis.crypto?.randomUUID?.() || String(Date.now());
  diagnosticEvent('player_start', {mode: $('#playback').value});
  connection('Conectando à câmera', 'Aguardando o primeiro quadro de vídeo.');
  connectionTimer = setTimeout(() => connection('Ainda sem vídeo', 'Não houve confirmação de reprodução. Verifique a conexão, as credenciais e o endereço da câmera.'), 15000);
  const source = current.id + ($('#quality').value === 'camera_leve' ? '_leve' : '');
  const mode = $('#playback').value;
  $('#video').src = '__VIDEO_ORIGIN__/player.html?mode=' + mode + '&src=' + encodeURIComponent(source) + '&attempt=' + encodeURIComponent(attemptId) + '&v=__ASSET_VERSION__';
  message('#video-status', mode === 'stable' ? 'Preparando reserva de vídeo…' : 'Conectando ao vídeo…');
}
function showCamera(reload = true) {
  const current = camera();
  $('#camera-view').hidden = !current || page() !== 'home';
  $('#empty-state').hidden = !!current || page() !== 'home';
  $('#camera-address').textContent = current?.host || '';
  $('#camera-firmware').textContent = current?.firmware || '';
  message('#status', current?.ptz_enabled ? 'Controles prontos. Esc também envia uma parada.' : 'Movimento desativado para esta câmera.');
  setBusy(busy);
  renderLight();
  renderSd();
  talk?.refresh();
  sdMedia?.refresh();
  if (reload) reloadVideo();
}
function editorRoute() {
  return /^#cameras\/(add|edit|rebind)(?:\/([\w-]+))?$/.exec(location.hash);
}
function page() {
  const target = location.hash.slice(1);
  if (editorRoute()) return 'cameras/edit';
  return ['home','cameras','cameras/discover','preferences'].includes(target) ? target : 'home';
}
function navigate(target, found) {
  if (location.hash !== '#' + target) history.pushState(null, '', '#' + target);
  route(found);
}
function settings(open) { navigate(open ? 'cameras' : 'home'); }
function route(found) {
  const current = page();
  if (current === 'cameras/edit') {
    if (!catalog) return;
    const [, action, id] = editorRoute();
    const target = catalog.cameras.find(c => c.id === id);
    const discovery = action === 'add' && id ? catalog.discovered.find(c => c.discovery_id === id && !c.ambiguous) : null;
    if ((action !== 'add' && !target) || (action === 'add' && id && !discovery)) {
      history.replaceState(null, '', '#cameras');
      route();
      message('#settings-status', action === 'add' ? 'Resultado da busca indisponível. Busque novamente para adicionar a câmera.' : 'Não foi possível identificar a câmera. Escolha uma na lista.', true);
      return;
    }
    if (action === 'rebind') prepareRebind(target, found);
    else prepareEditor(action === 'edit' ? target : null, discovery);
  } else {
    editId = null;
    rebind = null;
    $('#camera-password').value = '';
  }
  diagnosticEvent('page_view', {page: current});
  document.title = current === 'home' ? 'Câmera local' : (current === 'preferences' ? 'Preferências' : 'Câmeras') + ' · Câmera local';
  $('#settings-panel').hidden = !current.startsWith('cameras');
  $('#preferences-panel').hidden = current !== 'preferences';
  $('.camera-bar').hidden = current !== 'home';
  $('#camera-list-screen').hidden = current !== 'cameras';
  $('#discovery-screen').hidden = current !== 'cameras/discover';
  $('#editor-screen').hidden = current !== 'cameras/edit';
  const titles = {'home':'', 'cameras':'Câmeras', 'cameras/discover':'Buscar na rede', 'cameras/edit':'Configurar câmera', 'preferences':'Preferências'};
  $('#breadcrumb-current').textContent = current === 'home' ? '' : ' / ' + titles[current];
  $('#breadcrumb-section').hidden = !current.startsWith('cameras/');
  $('#settings-title').textContent = titles[current] || 'Câmeras';
  const rebinding = current === 'cameras/edit' && rebind;
  $('#settings-intro').hidden = !!rebinding;
  $('#editor-screen').setAttribute('aria-labelledby', rebinding ? 'rebind-title' : 'form-title');
  if (rebinding) {
    $('#settings-title').textContent = 'Atualizar endereço';
    $('#breadcrumb-current').textContent = ' / Atualizar endereço';
  }
  document.querySelectorAll('[data-page]').forEach(link => {
    if (current === link.dataset.page || current.startsWith(link.dataset.page + '/')) link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  });
  $('#manage').setAttribute('aria-expanded', String(current.startsWith('cameras')));
  showCamera();
  $('#connection-alert').hidden = current !== 'home' || !camera();
  const focusTarget = current === 'cameras/edit' ? (rebinding ? $('#rebind-title') : $('#camera-name')) : current === 'preferences' ? $('#preferences-title') : current.startsWith('cameras') ? $('#settings-title') : $('#camera-select');
  if (focusTarget) { if (/^H[1-6]$/.test(focusTarget.tagName)) focusTarget.tabIndex = -1; focusTarget.focus({preventScroll:true}); }
}
window.addEventListener('hashchange', () => route());
const mediaTheme = window.matchMedia?.('(prefers-color-scheme: dark)');
function applyTheme() {
  document.documentElement.dataset.theme = $('#theme').value === 'system' ? (mediaTheme?.matches ? 'dark' : 'light') : $('#theme').value;
}
try { const saved = localStorage.getItem('camera-local-theme'); if (['light','dark','system'].includes(saved)) $('#theme').value = saved; } catch {}
applyTheme();
$('#theme').addEventListener('change', () => { applyTheme(); try { localStorage.setItem('camera-local-theme', $('#theme').value); } catch {} });
mediaTheme?.addEventListener('change', applyTheme);
function option(label, value) { const el = document.createElement('option'); el.textContent = label; el.value = value; return el; }
function button(label, callback) { const el = document.createElement('button'); el.type = 'button'; el.textContent = label; el.addEventListener('click', callback); return el; }
function paragraph(text) { const el = document.createElement('p'); el.textContent = text; return el; }
function renderRegistered() {
  const list = $('#registered');
  const focused = list.contains(document.activeElement) ? document.activeElement : null;
  const rows = new Map([...list.children].map(row => [row.dataset.cameraId, row]));
  catalog.cameras.forEach((camera, index) => {
    const id = camera.id;
    let row = rows.get(id);
    if (!row) {
      row = document.createElement('li');
      row.dataset.cameraId = id;
      row.append(paragraph(''), paragraph(''),
        button('Editar configurações', () => editCamera(id)),
        button('Atualizar endereço', () => startRebind(catalog.cameras.find(c => c.id === id))),
        button('Remover câmera', () => remove(catalog.cameras.find(c => c.id === id))));
    }
    const [label, identity] = row.children;
    const nameAndHost = `${camera.name} · ${camera.host}`;
    const identityText = identification(camera) ? `Identificador: ${identification(camera)}` : 'Sem identificador vinculado. Use a busca para reconhecer futuras mudanças.';
    if (label.textContent !== nameAndHost) label.textContent = nameAndHost;
    if (identity.textContent !== identityText) identity.textContent = identityText;
    if (list.children[index] !== row) list.insertBefore(row, list.children[index] || null);
    rows.delete(id);
  });
  rows.forEach(row => row.remove());
  $('#registered-empty').hidden = catalog.cameras.length > 0;
  if (focused && focused !== document.activeElement) {
    (focused.isConnected ? focused : $('#open-discovery')).focus({preventScroll: true});
  }
}
function identification(item) {
  return [item?.identity ? `ONVIF: ${item.identity}` : '', item?.yoosee_id ? `Yoosee: ${item.yoosee_id}` : ''].filter(Boolean).join(' · ');
}
function identityConflict(current, found) {
  return ['identity', 'yoosee_id'].some(key => current?.[key] && found[key] && current[key] !== found[key]);
}
function render(data, reload = false) {
  const previous = camera();
  catalog = data;
  if (!camera()) selected = data.cameras[0]?.id || '';
  $('#camera-select').replaceChildren(...data.cameras.map(c => option(c.name, c.id)));
  if (!data.cameras.length) $('#camera-select').append(option('Nenhuma câmera cadastrada', ''));
  $('#camera-select').value = selected;
  const network = $('#network').value || data.discovery_interface;
  $('#network').replaceChildren(option('Escolha a rede…', ''), ...data.networks.map(n => option(`${n.name} · ${n.network}`, n.name)));
  $('#network').value = network;
  const preferenceNetwork = $('#preference-network').value || data.discovery_interface;
  $('#preference-network').replaceChildren(option('Escolha a rede…', ''), ...data.networks.map(n => option(`${n.name} · ${n.network}`, n.name)));
  $('#preference-network').value = preferenceNetwork;
  renderRegistered();
  const results = $('#discoveries'); results.replaceChildren();
  let changes = 0, videoCandidates = 0;
  for (const found of data.discovered) {
    const li = document.createElement('li');
    li.append(paragraph(`${found.source === 'rtsp' ? 'Vídeo RTSP/NVR disponível' : 'Câmera encontrada'} em ${found.host}`), paragraph(identification(found) || 'Sem identificação do aparelho. Confira se é a câmera que você quer cadastrar.'));
    if (found.source === 'rtsp' && !data.cameras.some(c => c.host === found.host)) videoCandidates++;
    if (found.ambiguous) {
      li.append(paragraph('Identificador repetido na rede. Confira o aparelho e use cadastro manual.'));
    } else {
      const choices = document.createElement('select'); choices.setAttribute('aria-label', `Cadastrar ou vincular ${found.host}`);
      choices.append(option('Adicionar como nova câmera', ''));
      for (const c of data.cameras.filter(c => !identityConflict(c, found))) choices.append(option(`Vincular a ${c.name}`, c.id));
      const match = data.cameras.find(c => found.matches.includes(c.id)) || data.cameras.find(c => c.host === found.host);
      if (match && [...choices.options].some(o => o.value === match.id)) choices.value = match.id;
      if (match && match.host !== found.host) { changes++; li.append(paragraph(`Possível novo endereço de ${match.name}. Confirme antes de reutilizar a senha.`)); }
      li.append(choices, button('Usar este resultado', () => {
        const existing = data.cameras.find(c => c.id === choices.value);
        if (existing) startRebind(existing, found); else navigate('cameras/add/' + found.discovery_id);
      }));
    }
    results.append(li);
  }
  message('#change-notice', changes ? `${changes} possível(is) mudança(s) de endereço. Abra Gerenciar câmeras.` : videoCandidates ? 'Há dispositivos de vídeo em outros endereços. Abra Gerenciar câmeras para conferir.' : '');
  if (data.discovery_error) message('#discovery-status', data.discovery_error, true);
  renderRebind();
  showCamera(reload || previous?.id !== camera()?.id || previous?.host !== camera()?.host);
}
function editCamera(id) { navigate('cameras/edit/' + id); }
function prepareEditor(current, found) {
  editId = current?.id || null; editRevision = catalog.revision; discoveryId = found?.discovery_id || null;
  const form = $('#camera-form'); form.hidden = false; $('#form-title').hidden = false; form.reset();
  $('#rebind-panel').hidden = true; rebind = null;
  $('#form-title').textContent = current ? `Editar ${current.name}` : 'Adicionar câmera';
  if (current) for (const element of form.elements) {
    if (!element.name || element.name === 'password') continue;
    if (element.type === 'checkbox') element.checked = !!current[element.name];
    else if (current[element.name] !== undefined) element.value = current[element.name];
  }
  if (found) {
    $('#camera-host').value = found.host;
    if (found.onvif_port) $('#onvif-port').value = found.onvif_port;
    if (found.rtsp_port) $('#rtsp-port').value = found.rtsp_port;
  }
  $('#camera-host').readOnly = !!current || !!found;
  $('#camera-password').value = ''; $('#camera-password').required = !current;
  $('#password-hint').textContent = current ? 'Deixe em branco para manter a senha salva. Para trocar o IP, use Atualizar endereço.' : 'Use a senha RTSP/NVR de acesso local da câmera.';
  message('#identity-hint', identification(found) ? `Identificador anunciado: ${identification(found)}` : (identification(current) || 'Cadastro manual: a identificação poderá ser vinculada depois pela busca.'));
  message('#settings-status', '');
}
async function mutation(buttonEl, task) {
  if (settingsBusy) return;
  settingsBusy = true; buttonEl.disabled = true;
  message('#settings-status', 'Aplicando configuração…');
  try {
    const result = await task();
    $('#camera-password').value = '';
    if (result.camera_id) selected = result.camera_id;
    render(result.catalog, true);
    if (result.camera_id && buttonEl.id === 'apply-rebind') { rebind = null; navigate('home'); }
    else if (result.camera_id) editCamera(result.camera_id);
    message('#settings-status', result.warning || 'Configuração salva.');
    editRevision = catalog.revision;
  } catch (error) { message('#settings-status', error.name === 'TimeoutError' ? 'A operação demorou. Atualize a lista para conferir se foi salva antes de repetir.' : error.message, true); }
  finally { settingsBusy = false; buttonEl.disabled = false; updateRebindControls(); }
}
$('#camera-form').addEventListener('submit', event => {
  event.preventDefault();
  const values = {};
  for (const element of event.currentTarget.elements) if (element.name) values[element.name] = element.type === 'checkbox' ? element.checked : element.type === 'number' ? Number(element.value) : element.value;
  mutation(event.submitter, () => command('save', {id: editId, revision: editRevision, discovery_id: discoveryId, camera: values, confirm_credentials: $('#confirm-credentials').checked}));
});
function startRebind(current, found = null) {
  navigate('cameras/rebind/' + current.id, found);
}
function prepareRebind(current, found) {
  rebind = {id: current.id, revision: catalog.revision, discovery_id: null};
  $('#camera-password').value = '';
  $('#camera-form').hidden = true; $('#form-title').hidden = true;
  $('#rebind-panel').hidden = false;
  $('#rebind-title').textContent = `Câmera: ${current.name}`;
  $('#rebind-description').textContent = `O último endereço salvo é ${current.host}. Busque o aparelho na rede e escolha onde ele está agora.`;
  $('#rebind-old-host').textContent = current.host;
  $('#rebind-host').value = ''; $('#rebind-host').readOnly = false;
  rebindManual = false;
  $('#rebind-confirm').checked = false;
  message('#settings-status', '');
  message('#rebind-discovery-status', catalog.discovered.length ? 'Resultados da última busca. Você pode buscar novamente para atualizar.' : 'Clique em Buscar câmeras para localizar os endereços disponíveis.');
  message('#rebind-result-hint', 'Escolha o dispositivo que você reconhece como sua câmera. A seleção ainda não altera o cadastro.');
  message('#rebind-identity-hint', 'Os identificadores ONVIF e Yoosee são anunciados pelo aparelho e não comprovam sua identidade. A busca de vídeo RTSP/NVR verifica o serviço sem autenticar. Confira o aparelho antes de reutilizar sua senha.');
  renderRebind();
  if (found) selectRebindResult(found.discovery_id);
}
function rebindBlocked(found) {
  const current = catalog.cameras.find(c => c.id === rebind?.id);
  return found.ambiguous || identityConflict(current, found);
}
function updateRebindControls() {
  $('#apply-rebind').disabled = !rebind || settingsBusy || scanBusy || !$('#rebind-confirm').checked || !$('#rebind-host').value.trim();
  $('#rebind-discover').disabled = scanBusy || !$('#rebind-network').value;
  $('#rebind-network').disabled = scanBusy;
  document.querySelectorAll('#rebind-results input').forEach(input => input.disabled = scanBusy || input.dataset.blocked === 'true');
  $('#rebind-manual').checked = rebindManual;
  $('#rebind-manual-fields').hidden = !rebindManual;
  const host = $('#rebind-host').value.trim();
  $('#rebind-review').hidden = !rebind || !host;
  $('#rebind-new-host').textContent = host;
  $('#rebind-consent-text').textContent = `Reconheço esta câmera em ${host} e autorizo usar a senha salva neste endereço.`;
}
function selectRebindResult(id) {
  if (!rebind) return;
  const found = catalog.discovered.find(r => r.discovery_id === id);
  if (id && (!found || rebindBlocked(found))) return;
  rebind.discovery_id = found?.discovery_id || null;
  rebindManual = !found;
  document.querySelectorAll('#rebind-results input').forEach(input => input.checked = input.value === rebind.discovery_id);
  if (found || $('#rebind-host').readOnly) $('#rebind-host').value = found?.host || '';
  $('#rebind-host').readOnly = !!found;
  $('#rebind-confirm').checked = false;
  message('#rebind-result-hint', found?.source === 'rtsp' ? 'O serviço de vídeo respondeu neste IP. Confira se este aparelho é sua câmera antes de usar a senha salva.' : found ? 'A câmera respondeu à busca da rede. Confira o novo endereço abaixo antes de salvar.' : 'Informe o endereço atual mostrado no aplicativo da câmera ou no roteador.');
  message('#rebind-identity-hint', identification(found) ? `Identificador anunciado: ${identification(found)}. Esses anúncios podem ser imitados e não comprovam a identidade do aparelho. Vínculos não observados nesta busca serão removidos.` : 'Este endereço não tem identidade ONVIF confirmada. A busca não enviou sua senha. Ao salvar, um vínculo ONVIF anterior será removido, assim como um vínculo Yoosee não observado.');
  updateRebindControls();
}
function renderRebind() {
  if (!rebind) return;
  const network = $('#rebind-network').value || $('#network').value || catalog.discovery_interface || (catalog.networks.length === 1 ? catalog.networks[0].name : '');
  $('#rebind-network').replaceChildren(option('Escolha a rede…', ''), ...catalog.networks.map(n => option(`${n.name} · ${n.network}`, n.name)));
  $('#rebind-network').value = network;
  const results = $('#rebind-results');
  const focused = results.contains(document.activeElement) ? document.activeElement.value : null;
  results.replaceChildren();
  const current = catalog.cameras.find(c => c.id === rebind.id);
  const foundResults = [...catalog.discovered].sort((a, b) => Number(b.matches.includes(rebind.id)) - Number(a.matches.includes(rebind.id)));
  for (const found of foundResults) {
    const detail = found.ambiguous ? 'Identificador repetido. Confira o aparelho e informe o IP manualmente.' : rebindBlocked(found) ? 'Identificador diferente do cadastro. Este resultado não pode ser vinculado.' : found.host === current?.host ? 'Este é o endereço que já está salvo.' : found.matches.includes(rebind.id) ? `Possível novo endereço de ${current.name}. Identificador correspondente.` : found.source === 'rtsp' ? 'Vídeo RTSP/NVR disponível. Sem identidade confirmada.' : 'Câmera encontrada na rede. Confira se é seu aparelho.';
    const choice = document.createElement('label'); choice.className = 'rebind-choice';
    const input = document.createElement('input'); input.type = 'radio'; input.name = 'rebind-candidate'; input.value = found.discovery_id;
    input.dataset.blocked = String(!!rebindBlocked(found));
    input.checked = rebind.discovery_id === found.discovery_id;
    const text = document.createElement('span'), host = document.createElement('strong'), hint = document.createElement('small');
    host.textContent = found.host; hint.textContent = detail; text.append(host, hint); choice.append(input, text);
    results.append(choice);
    if (focused === input.value) input.focus({preventScroll: true});
  }
  if (rebind.discovery_id && !catalog.discovered.some(r => r.discovery_id === rebind.discovery_id && !rebindBlocked(r))) {
    selectRebindResult('');
    message('#rebind-discovery-status', 'Os resultados mudaram. Selecione novamente a câmera ou refaça a busca.');
  }
  updateRebindControls();
}
$('#rebind-results').addEventListener('change', event => { if (event.target.matches('input[type=radio]')) selectRebindResult(event.target.value); });
$('#rebind-manual').addEventListener('change', () => { selectRebindResult(''); $('#rebind-host').focus(); });
$('#rebind-network').addEventListener('change', updateRebindControls);
$('#rebind-host').addEventListener('input', () => { $('#rebind-confirm').checked = false; updateRebindControls(); });
$('#rebind-confirm').addEventListener('change', updateRebindControls);
$('#apply-rebind').addEventListener('click', event => {
  if (!rebind || event.currentTarget.disabled) return;
  mutation(event.currentTarget, () => command('rebind', {...rebind, host: $('#rebind-host').value, confirm_credentials: $('#rebind-confirm').checked}));
});
async function remove(current) {
  if (!window.confirm(`Remover “${current.name}” e suas credenciais deste cadastro? O aparelho não será alterado.`)) return;
  await mutation($('#add-manual'), () => command('remove', {id: current.id, revision: catalog.revision, confirm_remove: true}));
}
async function scan(network, status) {
  if (scanBusy) return;
  scanBusy = true; $('#discover').disabled = true; updateRebindControls();
  const context = rebind;
  // An explicit new search clears the pending choice and requires consent again.
  render({...catalog, discovered: []});
  message(status, 'Buscando câmeras nesta rede, sem enviar senhas…');
  try {
    const result = await command('discover', {interface: network});
    render(result.catalog);
    if (status !== '#rebind-discovery-status' || context === rebind) message(status, catalog.discovered.length ? `${catalog.discovered.length === 1 ? '1 dispositivo encontrado' : catalog.discovered.length + ' dispositivos encontrados'}. Escolha abaixo o endereço da sua câmera.` : 'Nenhum dispositivo de vídeo encontrado nesta rede. Confira se o computador e a câmera estão na mesma rede, ou informe o IP manualmente.');
  } catch (error) {
    if (status !== '#rebind-discovery-status' || context === rebind) message(status, error.message, true);
  } finally { scanBusy = false; $('#discover').disabled = false; updateRebindControls(); }
}
$('#discover').addEventListener('click', () => scan($('#network').value, '#discovery-status'));
$('#rebind-discover').addEventListener('click', () => scan($('#rebind-network').value, '#rebind-discovery-status'));
$('#save-preferences').addEventListener('click', event => mutation(event.currentTarget, () => command('preferences', {revision: catalog.revision, auto_discovery: $('#auto-discovery').checked, interface: $('#preference-network').value})));
$('#cancel-rebind').addEventListener('click', () => { rebind = null; navigate('cameras'); });
$('#add-manual').addEventListener('click', () => navigate('cameras/add'));
$('#cancel-edit').addEventListener('click', () => route());
$('#manage').addEventListener('click', () => navigate('cameras'));
$('#open-discovery').addEventListener('click', () => navigate('cameras/discover'));
$('#close-settings').addEventListener('click', () => settings(false));
$('#camera-select').addEventListener('change', () => { selected = $('#camera-select').value; showCamera(); });
for (const selector of ['#quality', '#playback']) $(selector).addEventListener('change', reloadVideo);
$('#reload').addEventListener('click', () => { diagnosticEvent('manual_reload'); reloadVideo(); });
window.addEventListener('online', () => diagnosticEvent('online', {online: true}));
window.addEventListener('offline', () => diagnosticEvent('offline', {online: false}));
document.addEventListener('visibilitychange', () => diagnosticEvent('visibility', {visibility: document.visibilityState}));
window.addEventListener('pagehide', () => diagnosticEvent('page_hide'));
$('#download-diagnostics').addEventListener('click', async event => {
  const button = event.currentTarget; button.disabled = true;
  try {
    const response = await fetch('/api/logs/export', {headers: {'X-Camera-Token': token}});
    if (!response.ok) throw new Error('Não foi possível exportar os registros.');
    const url = URL.createObjectURL(await response.blob()), link = document.createElement('a');
    link.href = url; link.download = 'camera-local-diagnostico.zip'; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    message('#diagnostics-status', 'Diagnóstico baixado. O arquivo fica no seu computador.');
  } catch (error) { message('#diagnostics-status', error.message, true); }
  finally { button.disabled = false; }
});
$('#live').addEventListener('click', () => {
  if (page() === 'home' && camera()) $('#video').contentWindow.postMessage({type:'camera-video-live'}, '__VIDEO_ORIGIN__');
});
moveButtons.forEach(el => el.addEventListener('click', async () => {
  if (busy || !camera()) return;
  const id = selected; setBusy(true); message('#status', 'Enviando movimento…');
  try { await command('move', {id, direction: el.dataset.direction}); message('#status', 'Passo enviado. Confira o enquadramento no vídeo.'); }
  catch (error) { message('#status', error.message, true); }
  finally { setBusy(false); }
}));
$('#stop').addEventListener('click', async () => {
  if (!camera()) return;
  try { const result = await command('stop', {id: selected}); message('#status', result.acknowledged ? 'Parada confirmada.' : 'Parada enviada. Confira o vídeo; este firmware não retorna confirmação.'); }
  catch (error) { message('#status', 'Não foi possível enviar a parada. Confira a conexão com a câmera.', true); }
});
window.addEventListener('keydown', event => { if (event.key === 'Escape' && page() === 'home' && !event.target.closest('#settings-panel')) { event.preventDefault(); $('#stop').click(); } });
window.addEventListener('message', event => {
  if (event.origin !== '__VIDEO_ORIGIN__' || event.source !== $('#video').contentWindow) return;
  if (event.data?.attempt && event.data.attempt !== attemptId) return;
  if (event.data?.type === 'camera-video-failure') videoFailure(event.data.code);
  if (event.data?.type === 'camera-video-event') diagnosticEvent(event.data.event, event.data.data);
  if (event.data?.type === 'camera-video-metrics' && token) ensureSession().then(session => command('playback', {
    ...event.data.stats, session_id: session, camera_id: streamCamera, attempt_id: attemptId
  })).then(result => { if (result.session_expired) diagnosticSession = null; }).catch(() => {});
  if (event.data?.type === 'camera-video-status' && typeof event.data.text === 'string') {
    message('#video-status', event.data.text);
    if (!event.data.text) { clearTimeout(connectionTimer); $('#connection-alert').hidden = true; }
    else if (event.data.text === 'Aguardando vídeo…') {
      clearTimeout(connectionTimer);
      connectionTimer = setTimeout(() => connection('O vídeo está demorando a continuar', 'A transmissão ficou sem novos quadros. Verifique a conexão ou tente Reconectar vídeo.'), 8000);
    }
    else if (event.data.text === 'Vídeo pausado') { clearTimeout(connectionTimer); connection('Vídeo pausado', 'Use o controle de reprodução no vídeo para continuar.', 'info'); }
  }
});
async function refresh() {
  const response = await fetch('/api/catalog', {headers: {'X-Camera-Token': token}, signal: AbortSignal.timeout(8000)});
  if (!response.ok) throw new Error('Não foi possível ler o cadastro. Recarregue a página.');
  return response.json();
}
(async () => {
  try {
    const response = await fetch('/api/status'); if (!response.ok) throw new Error('Servidor indisponível.');
    token = (await response.json()).csrf;
    const data = await refresh(); render(data, true); editRevision = data.revision;
    $('#auto-discovery').checked = data.auto_discovery;
    if (!data.cameras.length && page() === 'home') navigate('cameras');
    else route();
    setInterval(async () => { if (!settingsBusy && !busy) try { render(await refresh()); } catch { message('#change-notice', 'Conexão com o painel perdida. Recarregue a página.'); } }, 30000);
  } catch (error) { settings(true); message('#settings-status', 'Não foi possível conectar ao painel. Abra novamente pelo atalho Câmera local.', true); }
})();
