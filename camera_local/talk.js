'use strict';
// Microphone access starts only after a click; all buffers remain in memory.
globalThis.CameraTalk = class CameraTalk {
  constructor({button, status, getCamera, isHome, request}) {
    Object.assign(this, {button, status, getCamera, isHome, request});
    this.active = null;
    this.key = '';
    button.addEventListener('click', () => this.active ? this.stop() : this.start());
    document.addEventListener('visibilitychange', () => { if (document.hidden) this.stop(); });
    window.addEventListener('pagehide', () => this.stop());
    window.addEventListener('blur', () => { if (this.active?.session) this.stop(); });
    document.addEventListener('keydown', event => { if (event.key === 'Escape') this.stop(); });
  }
  identity() { const c = this.getCamera(); return c ? `${c.id}/${c.host}/${c.yoosee_id || ''}` : ''; }
  say(text, error = false) { this.status.textContent = text; this.status.classList.toggle('error', error); }
  refresh() {
    if (this.active && (this.active.key !== this.identity() || !this.isHome())) this.stop();
    if (this.key !== this.identity()) {
      this.key = this.identity();
      if (!this.active) this.say(this.getCamera()?.talk_available ? 'Clique para falar. O navegador pedirá acesso ao microfone.' : 'O interfone desta câmera ainda não está disponível.');
    }
    this.button.disabled = !this.active && !this.getCamera()?.talk_available;
    this.button.textContent = this.active ? 'Parar de falar' : 'Falar pela câmera';
    this.button.setAttribute('aria-pressed', String(!!this.active));
  }
  async start() {
    if (this.active || !this.isHome() || !this.getCamera()?.talk_available) return;
    if (!navigator.mediaDevices?.getUserMedia || !globalThis.AudioContext || !globalThis.AudioWorkletNode) {
      this.say('Este navegador não disponibilizou o microfone necessário ao interfone.', true); return;
    }
    const state = {id: this.getCamera().id, key: this.identity(), queue: [], sequence: 0};
    this.active = state; this.refresh(); this.say('Aguardando acesso ao microfone…');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true}, video: false});
      state.stream = stream;
      if (this.active !== state) { stream.getTracks().forEach(t => t.stop()); return; }
      stream.getTracks().forEach(track => track.addEventListener('ended', () => { if (this.active === state) this.stop('O microfone foi desconectado.', true); }));
      state.context = new AudioContext({sampleRate: 16000});
      if (state.context.sampleRate !== 16000) throw new Error('Taxa de áudio não disponível.');
      await state.context.audioWorklet.addModule('/audio-capture.js');
      if (this.active !== state) return;
      await state.context.resume();
      if (this.active !== state) return;
      this.say('Abrindo o interfone na câmera…');
      const result = await this.request({id: state.id, action: 'start'});
      state.session = result.session;
      if (this.active !== state) { await this.request({id: state.id, action: 'stop', session: state.session}).catch(() => {}); return; }
      if (result.sample_rate !== 16000 || result.chunk_samples !== 1120 || typeof result.session !== 'string') throw new Error('Formato de interfone incompatível.');
      state.node = new AudioWorkletNode(state.context, 'camera-capture');
      state.source = state.context.createMediaStreamSource(stream);
      state.gain = state.context.createGain(); state.gain.gain.value = 0;
      state.node.port.onmessage = event => {
        if (this.active !== state) return;
        if (!(event.data instanceof ArrayBuffer) || event.data.byteLength !== 2240 || state.queue.length >= 3) {
          this.stop('A conexão ficou atrasada. Inicie novamente para falar.', true); return;
        }
        state.queue.push({data: event.data, created: performance.now()});
        this.drain(state);
      };
      state.source.connect(state.node); state.node.connect(state.gain); state.gain.connect(state.context.destination);
      state.timer = setTimeout(() => this.stop('Limite de 15 segundos atingido. Clique para falar novamente.'), 15000);
      this.say('Microfone ativo. Sua voz está sendo enviada à câmera.');
    } catch (error) {
      if (this.active === state) this.stop(error.name === 'NotAllowedError' ? 'Acesso ao microfone não autorizado pelo navegador.' : 'Não foi possível iniciar o interfone. Confira a conexão e o microfone.', true);
    }
  }
  async drain(state) {
    if (state.sending) return;
    state.sending = true;
    try {
      while (this.active === state && state.queue.length) {
        const chunk = state.queue.shift();
        if (performance.now() - chunk.created > 250) throw new Error('Atraso no áudio.');
        const pcm = btoa(String.fromCharCode(...new Uint8Array(chunk.data)));
        await this.request({id: state.id, action: 'chunk', session: state.session, sequence: state.sequence++, pcm});
      }
    } catch {
      if (this.active === state) this.stop('O envio de áudio foi interrompido. Inicie novamente para falar.', true);
    } finally { state.sending = false; }
  }
  async stop(text = 'Microfone desligado.', error = false) {
    const state = this.active;
    if (!state) return;
    this.active = null;
    clearTimeout(state.timer);
    state.queue.length = 0;
    if (state.node) { state.node.port.onmessage = null; state.node.disconnect(); }
    state.source?.disconnect(); state.gain?.disconnect();
    state.stream?.getTracks().forEach(track => track.stop());
    state.context?.close().catch(() => {});
    this.refresh(); this.say(text, error);
    if (state.session) {
      try {
        const result = await this.request({id: state.id, action: 'stop', session: state.session});
        if (!this.active && this.identity() === state.key && (!result.stopped || !result.close_acknowledged)) this.say('Microfone desligado. A câmera não confirmou o encerramento.', true);
      } catch {
        if (!this.active && this.identity() === state.key) this.say('Microfone desligado. Sem confirmação de encerramento da câmera.', true);
      }
    }
  }
};
