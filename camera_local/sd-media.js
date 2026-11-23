'use strict';
// One explicit selection at a time. Media lives in a revocable browser Blob.
globalThis.CameraSdMedia = class CameraSdMedia {
  constructor({root, request, getToken, getCamera, isActive}) {
    Object.assign(this, {root, request, getToken, getCamera, isActive});
    this.generation = 0;
    this.job = null;
    this.url = null;
    this.timer = null;
    this.controller = null;
    this.video = root.querySelector('video');
    this.status = root.querySelector('[role="status"]');
    this.progress = root.querySelector('progress');
    this.link = root.querySelector('a');
    root.querySelector('button').addEventListener('click', () => this.clear());
    this.video.addEventListener('error', () => {
      if (this.url) this.status.textContent = 'O navegador não conseguiu reproduzir este formato. Você pode baixar o MP4 e abri-lo em outro reprodutor.';
    });
    addEventListener('pagehide', () => this.clear());
  }
  key() {
    const c = this.getCamera();
    return c ? `${c.id}/${c.host}/${c.yoosee_id || ''}/${!!c.yoosee_paired}` : '';
  }
  refresh() {
    if (!this.isActive() || (this.cameraKey && this.cameraKey !== this.key())) this.clear();
  }
  clear() {
    this.generation++;
    clearTimeout(this.timer);
    this.controller?.abort();
    this.controller = null;
    const cancellation = this.job ? this.request({action:'cancel', ...this.job}).catch(() => {}) : Promise.resolve();
    const pending = this.startRequest;
    this.job = null;
    this.video.onloadedmetadata = null;
    this.video.pause();
    this.video.removeAttribute('src');
    this.video.load();
    this.link.removeAttribute('href');
    if (this.url) URL.revokeObjectURL(this.url);
    this.url = null;
    this.root.hidden = true;
    return Promise.all([cancellation, pending?.catch(() => {})]);
  }
  async start(entry, mode = 'play', offset = 0) {
    const cleared = this.clear();
    const generation = this.generation;
    await cleared;
    if (generation !== this.generation || !this.isActive() || !this.getCamera()?.yoosee_paired || !entry.recording_id) return;
    const id = this.getCamera().id;
    this.cameraKey = this.key();
    this.root.hidden = false;
    this.video.hidden = true;
    this.link.hidden = true;
    this.progress.hidden = false;
    this.progress.removeAttribute('value');
    this.root.querySelector('button').textContent = 'Cancelar transferência';
    this.root.querySelector('h3').textContent = `Gravação de ${new Date(entry.start_ms + offset * 1000).toLocaleString('pt-BR')}`;
    this.status.textContent = 'Obtendo o MP4 do cartão SD…';
    this.root.scrollIntoView({block:'nearest'});
    try {
      const pending = this.request({action:'start', id, recording_id:entry.recording_id}).then(async result => {
        if (generation !== this.generation && result.job) await this.request({action:'cancel', id, job:result.job});
        return result;
      });
      this.startRequest = pending;
      const result = await pending;
      if (this.startRequest === pending) this.startRequest = null;
      if (generation !== this.generation) return;
      if (!/^[A-Za-z0-9_-]{32}$/.test(result.job) || result.id !== id) throw new Error('Resposta de transferência inválida.');
      this.job = {id, job:result.job};
      this.deadline = Date.now() + 130000;
      await this.poll(generation, mode, result, offset);
    } catch (error) { this.fail(generation, error); }
  }
  fail(generation, error) {
    if (generation !== this.generation) return;
    if (this.job) this.request({action:'cancel', ...this.job}).catch(() => {});
    this.job = null;
    this.progress.hidden = true;
    this.status.textContent = error.message || 'Falha ao obter a gravação.';
    this.root.querySelector('button').textContent = 'Fechar';
  }
  async poll(generation, mode, result, offset) {
    if (generation !== this.generation) return;
    if (result.state === 'ready') return this.receive(generation, mode, result, offset);
    if (result.state !== 'loading') throw new Error(result.error || 'A transferência foi cancelada. Selecione a gravação novamente.');
    if (Date.now() > this.deadline) throw new Error('A transferência excedeu o tempo limite. Tente novamente.');
    if (result.total > 0) {
      this.progress.max = result.total;
      this.progress.value = result.received;
      this.status.textContent = `Obtendo o MP4: ${Math.round(result.received / result.total * 100)}% (${(result.total / 1048576).toFixed(1)} MB).`;
    }
    this.timer = setTimeout(async () => {
      try {
        const state = await this.request({action:'status', ...this.job});
        if (generation === this.generation) await this.poll(generation, mode, state, offset);
      } catch (error) { this.fail(generation, error); }
    }, 500);
  }
  async receive(generation, mode, result, offset) {
    const job = {...this.job};
    const controller = new AbortController();
    this.controller = controller;
    const timeout = setTimeout(() => controller.abort(), 15000);
    let blob;
    try {
      const response = await fetch('/api/sd-file/' + job.job, {
        headers:{'X-Camera-Token':this.getToken()}, signal:controller.signal, cache:'no-store'
      });
      const length = Number(response.headers.get('Content-Length'));
      if (!response.ok || !Number.isSafeInteger(length) || length < 24 || length > 67108864 || length !== result.bytes) throw new Error('O arquivo não está disponível ou excede 64 MB.');
      blob = await response.blob();
      if (blob.size !== length) throw new Error('O arquivo recebido está incompleto.');
    } finally { clearTimeout(timeout); }
    if (generation !== this.generation) return;
    this.controller = null;
    // Release the server cache only after receiving the complete file.
    await this.request({action:'release', ...job});
    if (generation !== this.generation) return;
    this.job = null;
    this.url = URL.createObjectURL(blob);
    this.link.href = this.url;
    this.link.download = result.filename;
    this.link.hidden = false;
    this.progress.hidden = true;
    this.root.querySelector('button').textContent = 'Fechar gravação';
    this.status.textContent = result.browser_compatible ? 'MP4 pronto. Use os controles para reproduzir ou salve uma cópia.' : 'MP4 pronto para baixar. O formato pode exigir outro reprodutor.';
    if (mode === 'play') {
      this.video.hidden = false;
      if (offset > 0) {
        this.video.onloadedmetadata = () => {
          this.video.onloadedmetadata = null;
          if (generation !== this.generation) return;
          if (offset >= this.video.duration) {
            this.status.textContent = 'O MP4 recebido termina antes do horário selecionado.';
            return;
          }
          this.video.currentTime = offset;
          this.video.play().catch(() => {});
        };
      }
      this.video.src = this.url;
      if (offset === 0) this.video.play().catch(() => {});
    } else {
      this.link.click();
      this.status.textContent = 'MP4 preparado. Se o download não iniciou, clique em “Salvar MP4”.';
    }
  }
};
