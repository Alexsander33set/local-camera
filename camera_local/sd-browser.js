'use strict';

const SD_HOUR_MS = 3_600_000;

globalThis.CameraSdBrowser = class CameraSdBrowser {
  constructor({root, getCamera, isActive, canQuery, request, onBusyChange, media}) {
    Object.assign(this, {root, getCamera, isActive, canQuery, request, onBusyChange, media});
    const find = id => root.querySelector('#sd-' + id);
    this.ui = Object.fromEntries([
      'date', 'dates', 'files', 'days', 'month', 'month-back', 'month-next', 'month-status',
      'month-progress', 'day-progress', 'timezone', 'status', 'timeline', 'day-title', 'track', 'coverage', 'marker',
      'grid', 'division', 'full-day', 'single-hour', 'hour-controls', 'hour-back', 'hour-next', 'hour-label',
      'ticks', 'time', 'play-time', 'time-status', 'results', 'rows', 'prev', 'next', 'page',
      'continuous', 'export-form', 'export-start', 'export-end', 'export-submit', 'export-status', 'export-hint',
      'mark-start', 'mark-end'
    ].map(id => [id, find(id)]));
    const ui = this.ui;
    this.today = this.dateText(new Date());
    ui.date.value = this.today;
    this.month = this.today.slice(0, 7);
    this.cameraKey = '';
    this.days = new Set();
    this.busy = false;
    this.initialMonth = true;
    this.page = null;
    this.pages = 0;
    this.entries = [];
    this.hourStart = null;
    this.selectedTime = null;
    ui.timezone.textContent = `Horários no fuso ${Intl.DateTimeFormat().resolvedOptions().timeZone}.`;
    ui['month-back'].addEventListener('click', () => this.stepMonth(-1));
    ui['month-next'].addEventListener('click', () => this.stepMonth(1));
    ui.dates.addEventListener('click', () => this.loadMonth());
    ui.days.addEventListener('click', event => {
      const day = event.target.closest('button[data-date]')?.dataset.date;
      if (day) this.selectDay(day);
    });
    ui.days.addEventListener('keydown', event => this.moveDayFocus(event));
    ui.date.addEventListener('change', () => this.selectDay(ui.date.value, false));
    ui.files.addEventListener('click', () => this.loadDay());
    ui.prev.addEventListener('click', () => this.loadFiles(this.page - 1));
    ui.next.addEventListener('click', () => this.loadFiles(this.page + 1));
    ui['full-day'].addEventListener('click', () => this.scaleToHour(false));
    ui['single-hour'].addEventListener('click', () => this.scaleToHour(true));
    ui['hour-back'].addEventListener('click', () => this.stepHour(-1));
    ui['hour-next'].addEventListener('click', () => this.stepHour(1));
    ui.track.addEventListener('click', event => {
      if (event.detail === 0) return this.playInputTime();
      const track = ui.track.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (event.clientX - track.left) / track.width));
      this.playTime(Math.min(this.viewEnd - 1, this.viewStart + Math.floor(ratio * (this.viewEnd - this.viewStart))));
    });
    ui['play-time'].addEventListener('click', () => this.playInputTime());
    ui.time.addEventListener('keydown', event => {
      if (event.key === 'Enter') this.playInputTime();
    });
    for (const edge of ['start','end']) ui['mark-' + edge].addEventListener('click', () => this.markRange(edge));
    ui['export-form'].addEventListener('submit', event => {
      event.preventDefault();
      this.exportRange();
    });
    this.renderCalendar();
  }

  dateText(date) {
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
  }

  dateBounds(date) {
    const [year, month, day] = date.split('-').map(Number);
    return [new Date(year, month - 1, day).getTime(), new Date(year, month - 1, day + 1).getTime()];
  }

  say(key, text, error = false) {
    const node = this.ui[key];
    node.textContent = text;
    node.classList.toggle('error', error);
  }

  get available() {
    return this.isActive() && this.getCamera()?.yoosee_paired && this.canQuery() && !this.busy;
  }

  refresh() {
    const camera = this.getCamera();
    const key = camera ? `${camera.id}/${camera.host}/${camera.yoosee_id || ''}/${!!camera.yoosee_paired}` : '';
    if (this.cameraKey !== key) {
      this.cameraKey = key;
      this.initialMonth = true;
      this.days.clear();
      this.clearDay();
      this.ui['export-start'].value = this.ui['export-end'].value = '';
      this.say('export-status', '');
      this.renderCalendar();
      this.say('month-status', '');
      this.say('status', 'Escolha um dia no calendário.');
    }
    this.root.hidden = !this.isActive() || !camera?.yoosee_paired;
    this.renderControls();
    if (this.initialMonth && this.available) void this.loadMonth();
  }

  renderControls() {
    const ui = this.ui;
    const disabled = !this.available;
    [...ui.days.querySelectorAll('button'), ui.dates, ui.files, ui.date, ui['month-back'], ui['month-next']]
      .forEach(control => { control.disabled = disabled; });
    ui.prev.disabled = disabled || this.page === null || this.page <= 0;
    ui.next.disabled = disabled || this.page === null || this.page + 1 >= this.pages;
    ui.track.disabled = disabled || !this.media || !this.entries.length;
    ui['play-time'].disabled = ui.track.disabled;
    ui['full-day'].disabled = ui['single-hour'].disabled = disabled;
    ui['hour-back'].disabled = disabled || this.hourStart === null || this.viewStart <= this.start;
    ui['hour-next'].disabled = disabled || this.hourStart === null || this.viewEnd >= this.end;
    const canExport = !!this.media?.exportRange && !!this.getCamera()?.sd_export_available;
    ui['export-submit'].disabled = disabled || !canExport;
    ui['mark-start'].disabled = ui['mark-end'].disabled = disabled || this.selectedTime === null;
    ui['export-hint'].textContent = canExport
      ? 'Escolha até 10 minutos sem lacunas no fuso do navegador.'
      : 'A exportação por horário requer o pacote FFmpeg no computador.';
  }

  renderCalendar() {
    const [year, month] = this.month.split('-').map(Number);
    const first = new Date(year, month - 1, 1, 12);
    const total = new Date(year, month, 0, 12).getDate();
    const {ui} = this;
    const focused = ui.days.contains(document.activeElement) ? document.activeElement.dataset.date : null;
    ui.month.textContent = first.toLocaleDateString('pt-BR', {month:'long', year:'numeric'});
    ui.days.replaceChildren();
    const items = document.createDocumentFragment();
    for (let i = 0; i < first.getDay(); i++) items.append(document.createElement('span'));
    for (let day = 1; day <= total; day++) {
      const button = document.createElement('button');
      const date = `${this.month}-${String(day).padStart(2, '0')}`;
      const hasFiles = this.days.has(date);
      const fullDate = new Date(year, month - 1, day, 12).toLocaleDateString('pt-BR', {dateStyle:'long'});
      button.type = 'button';
      button.dataset.date = date;
      button.textContent = day;
      button.setAttribute('aria-pressed', String(ui.date.value === date));
      button.setAttribute('aria-label', fullDate + (hasFiles ? ', com gravações' : ''));
      if (hasFiles) button.className = 'has-recordings';
      if (date === this.today) button.setAttribute('aria-current', 'date');
      items.append(button);
    }
    ui.days.append(items);
    const tabStop = ui.days.querySelector('[aria-pressed="true"]') || ui.days.querySelector('.has-recordings') || ui.days.querySelector('button');
    this.setDayTabStop(focused ? [...ui.days.querySelectorAll('button')].find(button => button.dataset.date === focused) || tabStop : tabStop);
    if (focused) ui.days.querySelector('button[tabindex="0"]')?.focus({preventScroll:true});
    this.renderControls();
  }

  setDayTabStop(day) {
    for (const button of this.ui.days.querySelectorAll('button')) button.tabIndex = button === day ? 0 : -1;
  }

  moveDayFocus(event) {
    const steps = {ArrowLeft:-1, ArrowRight:1, ArrowUp:-7, ArrowDown:7};
    if (!Object.hasOwn(steps, event.key) || !this.available) return;
    const days = [...this.ui.days.querySelectorAll('button')];
    const index = days.indexOf(event.target);
    if (index < 0) return;
    event.preventDefault();
    const day = days[Math.max(0, Math.min(days.length - 1, index + steps[event.key]))];
    this.setDayTabStop(day);
    day.focus();
  }

  async run(phase, task) {
    if (!this.available) return;
    const id = this.getCamera().id, key = this.cameraKey;
    const current = () => this.isActive() && this.cameraKey === key;
    const focused = this.root.contains(document.activeElement) ? document.activeElement : null;
    this.busy = true;
    this.ui['month-progress'].hidden = phase !== 'month';
    this.ui['day-progress'].hidden = phase === 'month';
    if (phase === 'month') this.ui.days.setAttribute('aria-busy', 'true');
    this.renderControls();
    this.onBusyChange();
    const query = async (kind, fields) => {
      const result = await this.request({id, kind, ...fields});
      if (result.id !== id || !Array.isArray(result.entries)) throw new Error('Resposta do cartão SD inválida.');
      return result;
    };
    try {
      await task(query, current);
    } finally {
      this.busy = false;
      this.ui['month-progress'].hidden = true;
      this.ui['day-progress'].hidden = true;
      this.ui.days.removeAttribute('aria-busy');
      this.renderControls();
      this.onBusyChange();
      if (current() && focused?.isConnected && !focused.disabled && document.activeElement === document.body) {
        focused.focus({preventScroll:true});
      }
    }
  }

  stepMonth(step) {
    if (!this.available) return;
    const [year, month] = this.month.split('-').map(Number);
    const date = new Date(year, month - 1 + step, 1, 12);
    if (date.getFullYear() < 1970 || date.getFullYear() > 9999) return;
    this.month = this.dateText(date).slice(0, 7);
    void this.loadMonth();
  }

  loadMonth() {
    if (!this.available) return;
    const cameraKey = this.cameraKey;
    this.initialMonth = false;
    const [year, month] = this.month.split('-').map(Number);
    const days = new Date(year, month, 0, 12).getDate();
    const day_starts = Array.from({length:days + 1}, (_, index) => new Date(year, month - 1, index + 1).getTime());
    this.days.clear();
    this.renderCalendar();
    this.say('month-status', 'Consultando os dias do mês…');
    return this.run('month', async (query, current) => {
      try {
        const result = await query('calendar', {day_starts:[...new Set(day_starts)]});
        if (!current()) {
          if (this.cameraKey === cameraKey) this.initialMonth = true;
          return;
        }
        this.days = new Set(result.entries
          .filter(entry => day_starts.includes(entry.start_ms) && entry.start_ms < day_starts.at(-1))
          .map(entry => this.dateText(new Date(entry.start_ms))));
        this.renderCalendar();
        this.say('month-status', this.days.size ? `${this.days.size} dias com gravações` : 'Nenhuma data retornada neste mês.');
      } catch (error) {
        if (current()) this.say('month-status', error.message, true);
        else if (this.cameraKey === cameraKey) this.initialMonth = true;
      }
    });
  }

  selectDay(date, load = true) {
    if (!date || !this.available) return;
    this.ui.date.value = date;
    const month = date.slice(0, 7);
    if (month !== this.month) {
      this.month = month;
      this.days.clear();
      this.initialMonth = true;
      this.say('month-status', '');
    }
    this.renderCalendar();
    if (load) {
      const selected = [...this.ui.days.children].find(button => button.dataset.date === date);
      this.setDayTabStop(selected);
      selected?.focus({preventScroll:true});
      void this.loadDay();
    }
    else {
      this.clearDay();
      this.say('status', 'Use Ver dia para consultar esta data.');
      this.refresh();
    }
  }

  clearDay() {
    this.media?.clear();
    this.entries = [];
    this.selectedTime = null;
    this.page = null;
    this.pages = 0;
    this.ui.timeline.hidden = true;
    this.ui.results.hidden = true;
    this.ui.rows.replaceChildren();
    this.say('time-status', '');
  }

  async loadDay() {
    if (!this.available) return;
    const date = this.ui.date.value;
    const [start, end] = this.dateBounds(date);
    if (!Number.isFinite(start) || start < 0 || !(end > start)) {
      this.say('status', 'Escolha um dia válido.', true);
      return;
    }
    this.clearDay();
    this.say('status', 'Buscando os trechos gravados neste dia…');
    await this.run('day', async (query, current) => {
      try {
        const index = await query('timeline', {start_ms:start, end_ms:end - 1});
        if (current()) this.renderTimeline(start, end, index.entries);
      } catch (error) {
        if (current()) this.say('status', error.message, true);
      }
      if (current()) await this.fetchFiles(query, current, 0, start, end);
      else this.say('status', 'Escolha um dia no calendário.');
    });
    this.refresh();
  }

  loadFiles(page) {
    if (this.page === null || page < 0 || page >= this.pages) return;
    const [start, end] = this.dateBounds(this.ui.date.value);
    return this.run('day', (query, current) => this.fetchFiles(query, current, page, start, end));
  }

  async fetchFiles(query, current, page, start, end) {
    const {ui} = this;
    try {
      const result = await query('files', {start_ms:start, end_ms:end - 1, page});
      if (!current()) return;
      if (!Number.isInteger(result.page) || !Number.isInteger(result.pages)) throw new Error('Página de gravações inválida.');
      this.page = result.page;
      this.pages = result.pages;
      ui.rows.replaceChildren();
      for (const entry of result.entries) {
        const row = document.createElement('tr');
        const type = entry.type === 'allday' ? 'Contínua' : entry.type || 'Não informado';
        for (const value of [new Date(entry.start_ms).toLocaleTimeString('pt-BR'), `${(entry.duration_ms/1000).toFixed(1)} s`, type]) {
          const cell = document.createElement('td');
          cell.textContent = value;
          row.append(cell);
        }
        const actions = document.createElement('td');
        actions.className = 'sd-actions';
        for (const [label, mode] of [['Reproduzir','play'], ['Baixar MP4','download']]) {
          const button = document.createElement('button');
          button.type = 'button';
          button.textContent = label;
          button.disabled = !this.media || !entry.recording_id;
          button.addEventListener('click', () => {
            if (mode === 'play') this.startPlayback(entry, 0);
            else this.media?.start(entry, mode);
          });
          actions.append(button);
        }
        row.append(actions);
        ui.rows.append(row);
      }
      ui.results.hidden = !result.entries.length;
      ui.page.textContent = `Página ${this.page + 1} de ${Math.max(1, this.pages)}`;
    } catch (error) {
      if (!current()) return;
      ui.results.hidden = true;
      ui.rows.replaceChildren();
      this.page = null;
      this.say('time-status', error.message, true);
      if (ui.timeline.hidden) this.say('status', error.message, true);
    }
  }

  renderTimeline(start, end, entries) {
    this.start = start;
    this.end = end;
    this.entries = entries.filter(entry => Number.isSafeInteger(entry.start_ms) && Number.isSafeInteger(entry.end_ms)
      && entry.start_ms < end && entry.end_ms > Math.max(start, entry.start_ms));
    this.hourStart = null;
    this.selectedTime = null;
    const {ui} = this;
    if (!this.entries.length) {
      this.say('status', 'Nenhum trecho gravado neste dia.');
      return;
    }
    ui.time.value = '';
    ui['day-title'].textContent = new Date(start).toLocaleDateString('pt-BR', {dateStyle:'long'});
    this.renderTrack();
    ui.timeline.hidden = false;
    this.say('status', '');
  }

  alignHour(time) {
    return this.start + Math.floor((Math.max(this.start, Math.min(this.end - 1, time)) - this.start) / SD_HOUR_MS) * SD_HOUR_MS;
  }

  scaleToHour(hourly) {
    if (!this.available || !this.entries.length) return;
    this.hourStart = hourly ? this.hourStart ?? this.alignHour(this.selectedTime ?? this.entries[0].start_ms) : null;
    this.renderTrack();
  }

  stepHour(step) {
    if (!this.available || this.hourStart === null) return;
    this.hourStart = this.alignHour(this.hourStart + step * SD_HOUR_MS);
    this.renderTrack();
  }

  renderTrack() {
    const {ui} = this;
    const hourly = this.hourStart !== null;
    this.viewStart = this.hourStart ?? this.start;
    this.viewEnd = hourly ? Math.min(this.end, this.viewStart + SD_HOUR_MS) : this.end;
    const start = this.viewStart, end = this.viewEnd;
    const path = [], boundaries = [], rules = [];
    for (const entry of this.entries) {
      if (entry.start_ms >= end || entry.end_ms <= start) continue;
      const left = this.position(Math.max(start, entry.start_ms));
      const width = this.position(Math.min(end, entry.end_ms)) - left;
      path.push(`M${left} 4h${width}v12h${-width}Z`);
      if (hourly && entry.start_ms > start) boundaries.push(`M${left} 4v12`);
    }
    for (let time = start; time < end; time += hourly ? SD_HOUR_MS / 12 : SD_HOUR_MS) {
      rules.push(`M${this.position(time)} 1v18`);
    }
    ui.coverage.setAttribute('d', path.join(' '));
    ui.division.setAttribute('d', boundaries.join(' '));
    ui.grid.setAttribute('d', rules.join(' '));
    ui['full-day'].setAttribute('aria-pressed', String(!hourly));
    ui['single-hour'].setAttribute('aria-pressed', String(hourly));
    ui['hour-controls'].hidden = !hourly;
    const label = time => new Date(time).toLocaleTimeString('pt-BR', {hour:'2-digit', minute:'2-digit', hour12:false});
    ui['hour-label'].textContent = hourly ? `${label(start)}–${label(end)}` : '';
    const ticks = [];
    if (hourly) {
      for (let time = start; time < end; time += SD_HOUR_MS / 4) ticks.push(time);
    } else {
      ticks.push(start);
      for (const hour of [6, 12, 18]) {
        const time = new Date(start).setHours(hour, 0, 0, 0);
        if (time > start && time < end) ticks.push(time);
      }
    }
    ticks.push(end);
    ui.ticks.replaceChildren(...ticks.map(time => {
      const tick = document.createElement('span');
      tick.style.insetInlineStart = `${this.position(time) / 10}%`;
      tick.textContent = !hourly && time === end ? '24h' : hourly ? label(time) : `${label(time).slice(0, 2)}h`;
      return tick;
    }));
    this.renderMarker();
    this.renderControls();
  }

  position(time) {
    return 1000 * (time - this.viewStart) / (this.viewEnd - this.viewStart);
  }

  renderMarker() {
    const visible = this.selectedTime !== null && this.selectedTime >= this.viewStart && this.selectedTime < this.viewEnd;
    const marker = this.ui.marker;
    marker.setAttribute('visibility', visible ? 'visible' : 'hidden');
    if (visible) {
      const position = this.position(this.selectedTime);
      marker.setAttribute('x1', position);
      marker.setAttribute('x2', position);
    }
  }

  playInputTime() {
    const time = new Date(`${this.ui.date.value}T${this.ui.time.value}`).getTime();
    if (!Number.isFinite(time)) {
      this.say('time-status', 'Informe o horário que deseja reproduzir.', true);
      this.ui.time.focus();
      return;
    }
    void this.playTime(time);
  }

  markRange(edge) {
    if (this.selectedTime === null) return;
    const time = new Date(this.selectedTime);
    this.ui['export-' + edge].value = `${this.dateText(time)}T${time.toLocaleTimeString('pt-BR', {hour12:false})}`;
    this.say('export-status', '');
  }

  exportRange() {
    if (this.ui['export-submit'].disabled) return;
    const start = new Date(this.ui['export-start'].value).getTime();
    const end = new Date(this.ui['export-end'].value).getTime();
    if (!(end > start)) return this.say('export-status', 'Escolha um fim posterior ao início.', true);
    if (end - start > 600000) return this.say('export-status', 'Escolha um trecho de até 10 minutos.', true);
    this.say('export-status', '');
    void this.media.exportRange(start, end);
  }

  startPlayback(entry, offset) {
    if (!this.media) return;
    const following = this.ui.continuous.checked
      ? (previous, id) => this.findFollowing(previous, id)
      : undefined;
    void this.media.start(entry, 'play', offset, following);
  }

  async findFollowing(previous, id) {
    const start = previous.end_ms;
    const matches = entry => entry.start_ms > previous.start_ms && entry.end_ms > start;
    const indexed = this.entries.find(matches);
    if (indexed && indexed.start_ms > start + 250) {
      const clock = new Date(indexed.start_ms).toLocaleTimeString('pt-BR');
      return {reason:`Fim do trecho contínuo. A próxima gravação começa às ${clock}.`};
    }
    // Refresh the selection token and also cover transitions past midnight.
    const result = await this.request({
      id, kind:'files', page:0,
      start_ms:indexed?.start_ms ?? Math.max(previous.start_ms + 1, start - 60000),
      end_ms:indexed ? indexed.start_ms + 999 : start + 250
    });
    if (result.id !== id || !Array.isArray(result.entries)) throw new Error('Resposta do cartão SD inválida.');
    const entry = result.entries
      .filter(item => matches(item) && item.start_ms <= start + 250 && item.recording_id)
      .sort((a,b) => a.start_ms - b.start_ms)[0];
    return entry
      ? {entry, offset:Math.max(0, start - entry.start_ms) / 1000}
      : {reason:'Fim do trecho contínuo. Escolha outro horário na linha do tempo.'};
  }

  playTime(time) {
    if (!this.available || !this.media) return;
    const {ui} = this;
    const clock = new Date(time).toLocaleTimeString('pt-BR', {hour12:false});
    ui.time.value = clock;
    this.selectedTime = time;
    if (this.hourStart !== null && (time < this.viewStart || time >= this.viewEnd)) {
      this.hourStart = this.alignHour(time);
      this.renderTrack();
    } else this.renderMarker();
    const entry = this.entries.findLast(item => item.start_ms <= time && time < item.end_ms);
    if (!entry) {
      this.renderControls();
      this.say('time-status', `Nenhuma gravação cobre ${clock}.`, true);
      return;
    }
    this.say('time-status', `Localizando a gravação de ${clock}…`);
    return this.run('day', async (query, current) => {
      try {
        // Resolve the selected recording again so older timeline entries never use expired IDs.
        const files = await query('files', {start_ms:entry.start_ms, end_ms:entry.start_ms + 999, page:0});
        if (!current()) return;
        const file = files.entries.find(item => item.start_ms === entry.start_ms && item.type === entry.type && item.recording_id);
        if (!file) throw new Error('A gravação não está mais disponível. Consulte o dia novamente.');
        this.say('time-status', `Horário selecionado: ${clock}.`);
        this.startPlayback(file, (time - entry.start_ms) / 1000);
      } catch (error) {
        if (current()) this.say('time-status', error.message, true);
      }
    });
  }
};
