'use strict';

const SD_MP4_LIMIT = 64 * 1024 * 1024;

globalThis.CameraSdMedia = class CameraSdMedia {
  constructor({root, request, getToken, getCamera, isActive}) {
    Object.assign(this, {root, request, getToken, getCamera, isActive});
    this.generation = 0;
    this.video = root.querySelector('video');
    this.status = root.querySelector('[role="status"]');
    this.progress = root.querySelector('progress');
    this.link = root.querySelector('a');
    this.close = root.querySelector('button');
    this.close.addEventListener('click', () => this.clear());
    this.video.addEventListener('playing', () => this.prefetch());
    this.video.addEventListener('ended', () => this.advance());
    this.video.addEventListener('error', () => {
      if (!this.url) return;
      this.sequence = null;
      this.status.textContent = 'O navegador não conseguiu reproduzir este formato. Você pode salvar o MP4.';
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
    this.sequence = null;
    clearTimeout(this.timer);
    this.controller?.abort();
    this.controller = null;
    const pending = this.startRequest;
    const cancellation = this.cancelJob();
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

  cancelJob() {
    if (!this.job) return this.cancellation || Promise.resolve();
    const job = this.job;
    this.job = null;
    const cancellation = this.request({action:'cancel', ...job}).catch(() => {}).finally(() => {
      if (this.cancellation === cancellation) this.cancellation = null;
    });
    return this.cancellation = cancellation;
  }

  start(entry, mode = 'play', offset = 0, following) {
    if (!entry.recording_id) return;
    return this.open({action:'start', recording_id:entry.recording_id}, {entry, offset, mode, following});
  }

  exportRange(start, end) {
    const title = `Trecho de ${new Date(start).toLocaleString('pt-BR')} a ${new Date(end).toLocaleString('pt-BR')}`;
    return this.open({action:'export', start_ms:start, end_ms:end}, {mode:'download', title, exporting:true});
  }

  async open(body, selection) {
    const cleared = this.clear();
    const generation = this.generation;
    await cleared;
    if (generation !== this.generation || !this.isActive() || !this.getCamera()?.yoosee_paired) return;
    const id = this.getCamera().id;
    this.cameraKey = this.key();
    this.sequence = selection.following ? {following:selection.following, entry:selection.entry} : null;
    this.root.hidden = false;
    this.video.hidden = true;
    this.link.hidden = true;
    this.progress.hidden = false;
    this.progress.removeAttribute('value');
    this.close.textContent = 'Cancelar transferência';
    this.title(selection);
    this.status.textContent = selection.exporting ? 'Consultando os arquivos do intervalo…' : 'Obtendo o MP4 do cartão SD…';
    this.root.scrollIntoView({block:'nearest'});
    await this.transfer(generation, {id, ...body}, selection);
  }

  title({entry, offset, title}) {
    this.root.querySelector('h3').textContent = title || `Gravação de ${new Date(entry.start_ms + offset * 1000).toLocaleString('pt-BR')}`;
  }

  async transfer(generation, body, selection) {
    try {
      const pending = this.request(body).then(async result => {
        if (generation !== this.generation && result.job) await this.request({action:'cancel', id:body.id, job:result.job});
        return result;
      });
      this.startRequest = pending;
      let result;
      try { result = await pending; }
      finally { if (this.startRequest === pending) this.startRequest = null; }
      if (generation !== this.generation) return;
      if (!/^[A-Za-z0-9_-]{32}$/.test(result.job) || result.id !== body.id) throw new Error('Resposta de transferência inválida.');
      this.job = {id:body.id, job:result.job};
      this.deadline = Date.now() + (selection.exporting ? 420000 : 130000);
      await this.poll(generation, result, selection);
    } catch (error) { this.fail(generation, error, selection); }
  }

  fail(generation, error, selection) {
    if (generation !== this.generation) return;
    this.cancelJob();
    const message = error.message || 'Falha ao obter a gravação.';
    if (selection.mode === 'preload') {
      if (this.sequence) {
        this.sequence.terminal = message;
        if (this.sequence.ended) this.advance();
      }
      return;
    }
    this.sequence = null;
    this.progress.hidden = true;
    this.status.textContent = message;
    this.close.textContent = 'Fechar';
  }

  showProgress(result, selection) {
    if (selection.mode === 'preload') return;
    if (selection.exporting) {
      if (result.phase === 'index') return;
      if (result.phase === 'encode') {
        this.progress.removeAttribute('value');
        this.status.textContent = 'Recortando e unindo os arquivos…';
        return;
      }
      this.progress.max = result.files_total || 1;
      this.progress.value = result.files_done || 0;
      this.status.textContent = `Arquivos recebidos: ${result.files_done} de ${result.files_total}.`;
    } else if (result.total > 0) {
      this.progress.max = result.total;
      this.progress.value = result.received;
      this.status.textContent = `Obtendo o MP4: ${Math.round(result.received / result.total * 100)}% (${(result.total / 1048576).toFixed(1)} MB).`;
    }
  }

  async poll(generation, result, selection) {
    if (generation !== this.generation) return;
    if (result.state === 'ready') return this.receive(generation, result, selection);
    if (result.state !== 'loading') throw new Error(result.error || 'A transferência foi cancelada. Selecione a gravação novamente.');
    if (Date.now() > this.deadline) throw new Error('A transferência excedeu o tempo limite. Tente novamente.');
    this.showProgress(result, selection);
    this.timer = setTimeout(async () => {
      try {
        const state = await this.request({action:'status', ...this.job});
        if (generation === this.generation) await this.poll(generation, state, selection);
      } catch (error) { this.fail(generation, error, selection); }
    },500);
  }

  async receive(generation, result, selection) {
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
      if (!response.ok || !Number.isSafeInteger(length) || length < 24 || length > SD_MP4_LIMIT || length !== result.bytes) {
        throw new Error('O arquivo não está disponível ou excede 64 MB.');
      }
      blob = await response.blob();
      if (blob.size !== length) throw new Error('O arquivo recebido está incompleto.');
    } finally { clearTimeout(timeout); }
    if (generation !== this.generation) return;
    this.controller = null;
    await this.request({action:'release', ...job});
    if (generation !== this.generation) return;
    this.job = null;
    if (selection.mode === 'preload') {
      if (!this.sequence) return;
      this.sequence.ready = {blob, result, selection};
      if (this.sequence.ended) this.advance();
    } else this.present(generation, blob, result, selection);
  }

  present(generation, blob, result, selection) {
    if (this.url) URL.revokeObjectURL(this.url);
    this.url = URL.createObjectURL(blob);
    this.link.href = this.url;
    this.link.download = result.filename;
    this.link.hidden = false;
    this.progress.hidden = true;
    this.close.textContent = 'Fechar gravação';
    this.title(selection);
    if (selection.mode === 'download') {
      this.link.click();
      this.status.textContent = 'MP4 preparado. Se o download não iniciou, clique em “Salvar MP4”.';
      return;
    }
    const video = this.video, offset = selection.offset || 0;
    this.status.textContent = !result.browser_compatible ? 'O formato pode exigir outro reprodutor. Você pode salvar o MP4.' :
      this.sequence ? 'Reprodução em sequência.' : 'MP4 pronto. Use os controles para reproduzir ou salve uma cópia.';
    video.hidden = false;
    if (offset > 0) {
      video.onloadedmetadata = () => {
        video.onloadedmetadata = null;
        if (generation !== this.generation) return;
        if (offset >= video.duration) {
          this.sequence = null;
          this.status.textContent = 'O MP4 recebido termina antes do horário selecionado.';
          return;
        }
        video.currentTime = offset;
        video.play().catch(() => {});
      };
    }
    video.src = this.url;
    if (offset === 0) video.play().catch(() => {});
  }

  async prefetch() {
    const sequence = this.sequence, generation = this.generation, id = this.getCamera()?.id;
    if (!sequence || sequence.pending || this.job || !id) return;
    sequence.pending = true;
    try {
      const next = await sequence.following(sequence.entry, id);
      if (generation !== this.generation || this.sequence !== sequence) return;
      if (!next.entry) {
        sequence.terminal = next.reason;
        if (sequence.ended) this.advance();
        return;
      }
      await this.transfer(generation, {action:'start', id, recording_id:next.entry.recording_id},
        {...next, mode:'preload'});
    } catch (error) { this.fail(generation, error, {mode:'preload'}); }
  }

  advance() {
    const sequence = this.sequence;
    if (!sequence) return;
    sequence.ended = true;
    if (sequence.ready) {
      const {blob, result, selection} = sequence.ready;
      this.sequence = {following:sequence.following, entry:selection.entry};
      this.present(this.generation, blob, result, selection);
    } else if (sequence.terminal) {
      this.status.textContent = sequence.terminal;
      this.sequence = null;
    } else {
      this.status.textContent = 'Carregando o próximo arquivo…';
    }
  }
};
