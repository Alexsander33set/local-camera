'use strict';
const $ = selector => document.querySelector(selector);
let token = null, catalog = null, selected = '', editId = null, editRevision = 0, discoveryId = null;
let busy = false, settingsBusy = false, rebind = null;
const moveButtons = [...document.querySelectorAll('.move')];
function message(selector, text, error = false) {
  $(selector).textContent = text;
  if (selector === '#settings-status') $(selector).hidden = !text;
  $(selector).classList.toggle('error', error);
}
async function command(action, data = {}) {
  const response = await fetch('/api/' + action, {
    method: 'POST', headers: {'Content-Type': 'application/json', 'X-Camera-Token': token},
    body: JSON.stringify(data), signal: AbortSignal.timeout(30000)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Não foi possível concluir.');
  return result;
}
function camera() { return catalog?.cameras.find(c => c.id === selected); }
function setBusy(value) {
  busy = value;
  moveButtons.forEach(b => b.disabled = value || !token || !camera()?.ptz_enabled);
  $('#camera-select').disabled = value || !catalog?.cameras.length;
  $('#stop').disabled = !token || !camera()?.ptz_enabled;
}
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
    unreachable:['Não foi possível alcançar a câmera','Ela pode estar desligada, isolada da rede ou com outro IP. Use Verificar conexão ou Atualizar endereço.'],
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
  if (page() !== 'home' || !current) { $('#video').src = 'about:blank'; return; }
  connection('Conectando à câmera', 'Aguardando o primeiro quadro de vídeo.');
  connectionTimer = setTimeout(() => connection('Ainda sem vídeo', 'Não houve confirmação de reprodução. Verifique a conexão, as credenciais e o endereço da câmera.'), 15000);
  const source = current.id + ($('#quality').value === 'camera_leve' ? '_leve' : '');
  const mode = $('#playback').value;
  $('#video').src = '__VIDEO_ORIGIN__/player.html?mode=' + mode + '&src=' + encodeURIComponent(source);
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
  if (reload) reloadVideo();
}
function page() { return ['home','cameras','cameras/discover','cameras/edit','preferences'].includes(location.hash.slice(1)) ? location.hash.slice(1) : 'home'; }
function navigate(target) { if (page() === target) route(); else location.hash = target; }
function settings(open) { navigate(open ? 'cameras' : 'home'); }
function route() {
  const current = page();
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
  document.querySelectorAll('[data-page]').forEach(link => {
    if (current === link.dataset.page || current.startsWith(link.dataset.page + '/')) link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  });
  $('#manage').setAttribute('aria-expanded', String(current.startsWith('cameras')));
  if (current !== 'cameras/edit') $('#camera-password').value = '';
  showCamera();
  $('#connection-alert').hidden = current !== 'home' || !camera();
  const focusTarget = current === 'cameras/edit' ? ($('#rebind-panel').hidden ? $('#camera-name') : $('#rebind-host')) : current === 'preferences' ? $('#preferences-title') : current.startsWith('cameras') ? $('#settings-title') : $('#camera-select');
  if (focusTarget) { if (/^H[1-6]$/.test(focusTarget.tagName)) focusTarget.tabIndex = -1; focusTarget.focus({preventScroll:true}); }
}
window.addEventListener('hashchange', route);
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
  const registered = $('#registered'); registered.replaceChildren();
  for (const c of data.cameras) {
    const li = document.createElement('li');
    li.append(paragraph(`${c.name} · ${c.host}`), paragraph(c.identity ? `Identificador: ${c.identity}` : 'Sem identificador vinculado. Use a busca para reconhecer futuras mudanças.'));
    li.append(button('Editar configurações', () => edit(c)), button('Atualizar endereço', () => startRebind(c)), button('Remover câmera', () => remove(c)));
    registered.append(li);
  }
  if (!data.cameras.length) registered.append(paragraph('Você ainda não cadastrou uma câmera.'));
  const results = $('#discoveries'); results.replaceChildren();
  let changes = 0;
  for (const found of data.discovered) {
    const li = document.createElement('li');
    li.append(paragraph(`Câmera encontrada em ${found.host}`), paragraph(found.identity || 'Sem identificador ONVIF utilizável.'));
    if (found.ambiguous) {
      li.append(paragraph('Identificador repetido na rede. Confira o aparelho e use cadastro manual.'));
    } else {
      const choices = document.createElement('select'); choices.setAttribute('aria-label', `Cadastrar ou vincular ${found.host}`);
      choices.append(option('Adicionar como nova câmera', ''));
      for (const c of data.cameras.filter(c => !c.identity || c.identity === found.identity)) choices.append(option(`Vincular a ${c.name}`, c.id));
      const match = data.cameras.find(c => found.matches.includes(c.id)) || data.cameras.find(c => c.host === found.host);
      if (match && [...choices.options].some(o => o.value === match.id)) choices.value = match.id;
      if (match && match.host !== found.host) { changes++; li.append(paragraph(`Possível novo endereço de ${match.name}. Confirme antes de reutilizar a senha.`)); }
      li.append(choices, button('Usar este resultado', () => {
        const existing = data.cameras.find(c => c.id === choices.value);
        if (existing) startRebind(existing, found); else edit(null, found);
      }));
    }
    results.append(li);
  }
  message('#change-notice', changes ? `${changes} possível(is) mudança(s) de endereço. Abra Gerenciar câmeras.` : '');
  if (data.discovery_error) message('#discovery-status', data.discovery_error, true);
  showCamera(reload || previous?.id !== camera()?.id || previous?.host !== camera()?.host);
}
function edit(current = null, found = null) {
  editId = current?.id || null; editRevision = catalog.revision; discoveryId = found?.discovery_id || null;
  const form = $('#camera-form'); form.hidden = false; $('#form-title').hidden = false; form.reset();
  $('#rebind-panel').hidden = true; rebind = null;
  $('#form-title').textContent = current ? `Editar ${current.name}` : 'Adicionar câmera';
  if (current) for (const element of form.elements) {
    if (!element.name || element.name === 'password') continue;
    if (element.type === 'checkbox') element.checked = !!current[element.name];
    else if (current[element.name] !== undefined) element.value = current[element.name];
  }
  if (found) { $('#camera-host').value = found.host; $('#onvif-port').value = found.onvif_port; }
  $('#camera-host').readOnly = !!current || !!found;
  $('#camera-password').value = ''; $('#camera-password').required = !current;
  $('#password-hint').textContent = current ? 'Deixe em branco para manter a senha salva. Para trocar o IP, use Atualizar endereço.' : 'Use a senha RTSP/NVR de acesso local da câmera.';
  message('#identity-hint', found?.identity ? `Identificador anunciado: ${found.identity}` : (current?.identity || 'Cadastro manual: a identificação poderá ser vinculada depois pela busca.'));
  message('#settings-status', '');
  navigate('cameras/edit'); $('#camera-name').focus();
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
    if (result.camera_id) edit(camera());
    message('#settings-status', result.warning || 'Configuração salva.');
    editRevision = catalog.revision;
  } catch (error) { message('#settings-status', error.name === 'TimeoutError' ? 'A operação demorou. Atualize a lista para conferir se foi salva antes de repetir.' : error.message, true); }
  finally { settingsBusy = false; buttonEl.disabled = false; }
}
$('#camera-form').addEventListener('submit', event => {
  event.preventDefault();
  const values = {};
  for (const element of event.currentTarget.elements) if (element.name) values[element.name] = element.type === 'checkbox' ? element.checked : element.type === 'number' ? Number(element.value) : element.value;
  mutation(event.submitter, () => command('save', {id: editId, revision: editRevision, discovery_id: discoveryId, camera: values, confirm_credentials: $('#confirm-credentials').checked}));
});
function startRebind(current, found = null) {
  rebind = {id: current.id, revision: catalog.revision, discovery_id: found?.discovery_id || null};
  $('#camera-password').value = '';
  $('#camera-form').hidden = true; $('#form-title').hidden = true;
  $('#rebind-panel').hidden = false;
  $('#rebind-description').textContent = `${current.name}: endereço salvo ${current.host}. ${found?.identity ? 'Identificador anunciado: ' + found.identity : 'Confirme o novo endereço diretamente no aparelho ou no roteador.'}`;
  $('#rebind-host').value = found?.host || ''; $('#rebind-host').readOnly = !!found;
  $('#rebind-confirm').checked = false;
  navigate('cameras/edit'); $('#rebind-host').focus(); $('#rebind-panel').scrollIntoView({block: 'nearest'});
}
$('#apply-rebind').addEventListener('click', event => {
  if (!rebind) return;
  mutation(event.currentTarget, () => command('rebind', {...rebind, host: $('#rebind-host').value, confirm_credentials: $('#rebind-confirm').checked}));
});
async function remove(current) {
  if (!window.confirm(`Remover “${current.name}” e suas credenciais deste cadastro? O aparelho não será alterado.`)) return;
  await mutation($('#add-manual'), () => command('remove', {id: current.id, revision: catalog.revision, confirm_remove: true}));
  if (editId === current.id) edit();
}
$('#discover').addEventListener('click', async event => {
  const el = event.currentTarget; el.disabled = true; message('#discovery-status', 'Buscando câmeras nesta rede…');
  try { const result = await command('discover', {interface: $('#network').value}); render(result.catalog); message('#discovery-status', catalog.discovered.length ? `${catalog.discovered.length} dispositivo(s) encontrado(s), incluindo os já cadastrados. Nenhuma senha foi enviada.` : 'Nenhuma câmera respondeu à busca ONVIF nesta tentativa, inclusive as já cadastradas. Você ainda pode cadastrar pelo IP.'); }
  catch (error) { message('#discovery-status', error.message, true); }
  finally { el.disabled = false; }
});
$('#save-preferences').addEventListener('click', event => mutation(event.currentTarget, () => command('preferences', {revision: catalog.revision, auto_discovery: $('#auto-discovery').checked, interface: $('#preference-network').value})));
$('#cancel-rebind').addEventListener('click', () => edit());
$('#add-manual').addEventListener('click', () => edit());
$('#cancel-edit').addEventListener('click', () => edit());
$('#manage').addEventListener('click', () => navigate('cameras'));
$('#open-discovery').addEventListener('click', () => navigate('cameras/discover'));
$('#close-settings').addEventListener('click', () => settings(false));
$('#camera-select').addEventListener('change', () => { selected = $('#camera-select').value; showCamera(); });
for (const selector of ['#quality', '#playback']) $(selector).addEventListener('change', reloadVideo);
$('#reload').addEventListener('click', reloadVideo);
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
  if (event.data?.type === 'camera-video-failure') videoFailure(event.data.code);
  if (event.data?.type === 'camera-video-metrics' && token) command('playback', event.data.stats).catch(() => {});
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
    route();
    setInterval(async () => { if (!settingsBusy && !busy) try { render(await refresh()); } catch { message('#change-notice', 'Conexão com o painel perdida. Recarregue a página.'); } }, 30000);
  } catch (error) { settings(true); message('#settings-status', 'Não foi possível conectar ao painel. Abra novamente pelo atalho Câmera local.', true); }
})();
