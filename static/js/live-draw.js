(() => {
  'use strict';
  const root = document.getElementById('broadcast');
  if (!root) return;
  const element = id => document.getElementById(id);
  const stage = element('stage');
  const title = element('stage-title');
  const drawButton = element('draw-button');
  const prepareButton = element('prepare-button');
  const error = element('stage-error');
  const participantPanel = element('participant-panel');
  const actionDialog = element('action-dialog');
  const soundtrack = new window.LiveSoundtrack();
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  let state = JSON.parse(element('live-state').textContent);
  let activeRound = state.draws.length ? state.draws[state.draws.length - 1].number : 1;
  let started = false;
  let drawing = false;
  let disposed = false;
  let animationFrame = 0;
  let pollTimer;
  let celebratingTimer;
  let syncInFlight = false;
  let fullscreenHint = '';
  let audioHint = '';
  let mutationBusy = false;
  let stateEpoch = 0;
  let pendingAction = null;
  const delay = ms => new Promise(resolve => window.setTimeout(resolve, ms));
  const pad = number => String(number).padStart(2, '0');

  class Fireworks {
    constructor(canvas) {
      this.canvas = canvas;
      this.context = canvas.getContext('2d');
      this.particles = [];
      this.frame = 0;
      this.resize = this.resize.bind(this);
      window.addEventListener('resize', this.resize);
      this.resize();
    }

    resize() {
      const bounds = root.getBoundingClientRect();
      this.width = bounds.width;
      this.height = bounds.height;
      const scale = Math.min(window.devicePixelRatio || 1, 2);
      this.canvas.width = Math.round(this.width * scale);
      this.canvas.height = Math.round(this.height * scale);
      if (this.context) this.context.setTransform(scale, 0, 0, scale, 0, 0);
    }

    burst() {
      const x = this.width * (.08 + Math.random() * .84);
      const y = this.height * (.08 + Math.random() * .5);
      const colors = ['#ffaa00', '#ffd782', '#ffffff', '#aab9ff', '#f5c762'];
      const color = colors[Math.floor(Math.random() * colors.length)];
      const count = this.width < 600 ? 45 : 78;
      for (let i = 0; i < count && this.particles.length < 1100; i++) {
        const angle = Math.PI * 2 * i / count;
        const speed = (40 + Math.random() * 155) * Math.min(1, this.width / 850 + .4);
        this.particles.push({x, y, px:x, py:y, vx:Math.cos(angle) * speed, vy:Math.sin(angle) * speed,
          life:1.4 + Math.random() * 1.2, age:0, color, size:Math.random() * 1.5 + .7});
      }
    }

    start() {
      this.stop();
      if (!this.context || reducedMotion.matches) return;
      this.resize();
      this.end = performance.now() + 7200;
      this.nextBurst = 0;
      this.previous = performance.now();
      const render = now => {
        const dt = Math.min((now - this.previous) / 1000, .035);
        this.previous = now;
        this.context.clearRect(0, 0, this.width, this.height);
        if (now < this.end && now >= this.nextBurst) {
          this.burst();
          this.nextBurst = now + 260 + Math.random() * 220;
        }
        this.context.globalCompositeOperation = 'lighter';
        for (const particle of this.particles) {
          particle.age += dt;
          particle.px = particle.x;
          particle.py = particle.y;
          particle.x += particle.vx * dt;
          particle.y += particle.vy * dt;
          particle.vx *= Math.exp(-.8 * dt);
          particle.vy = particle.vy * Math.exp(-.5 * dt) + 42 * dt;
          this.context.globalAlpha = Math.max(0, (1 - particle.age / particle.life) * .85);
          this.context.strokeStyle = particle.color;
          this.context.lineWidth = particle.size;
          this.context.lineCap = 'round';
          this.context.beginPath();
          this.context.moveTo(particle.px - particle.vx * .025, particle.py - particle.vy * .025);
          this.context.lineTo(particle.x, particle.y);
          this.context.stroke();
        }
        this.context.globalAlpha = 1;
        this.particles = this.particles.filter(particle => particle.age < particle.life);
        if (now < this.end || this.particles.length) this.frame = window.requestAnimationFrame(render);
        else this.stop();
      };
      this.frame = window.requestAnimationFrame(render);
    }

    stop() {
      window.cancelAnimationFrame(this.frame);
      this.particles = [];
      if (this.context) this.context.clearRect(0, 0, this.width, this.height);
    }

    destroy() { this.stop(); window.removeEventListener('resize', this.resize); }
  }
  const fireworks = new Fireworks(element('fireworks'));

  function notify(message) { element('announcer').textContent = message; }
  function clearError() { error.hidden = true; error.textContent = ''; delete error.dataset.source; }
  function showError(message) { error.textContent = message; error.hidden = false; notify(message); fitWinnerName(); }

  function updateProgress() {
    document.querySelectorAll('[data-round]').forEach(button => {
      const number = Number(button.dataset.round);
      const complete = state.draws.some(draw => draw.number === number);
      button.disabled = drawing || !complete;
      button.classList.toggle('is-current', number === activeRound);
      button.classList.toggle('is-complete', complete);
      if (number === activeRound) button.setAttribute('aria-current', 'step');
      else button.removeAttribute('aria-current');
    });
    element('round-label').textContent = `${activeRound}º SORTEIO`;
  }

  function fitRollingName() {
    const name = element('rolling-name');
    name.style.fontSize = '';
    const limit = document.querySelector('.rolling-name-window').clientHeight * .9;
    let size = parseFloat(window.getComputedStyle(name).fontSize);
    while (name.offsetHeight > limit && size > 20) {
      size -= 2;
      name.style.fontSize = `${size}px`;
    }
  }

  function fitWinnerName() {
    const layout = element('stage-layout');
    layout.style.setProperty('--stage-scale', '1');
    title.style.fontSize = '';
    if (stage.dataset.phase === 'drawing') fitRollingName();
    if (stage.dataset.phase === 'winner') {
      const limit = Math.max(100, Math.min(stage.clientHeight * .5, 310));
      let size = parseFloat(window.getComputedStyle(title).fontSize);
      while (title.offsetHeight > limit && size > 27) {
        size -= 2;
        title.style.fontSize = `${size}px`;
      }
    }
    const style = window.getComputedStyle(stage);
    const available = stage.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
    const scale = Math.min(1, Math.max(0, available) / Math.max(1, layout.offsetHeight));
    layout.style.setProperty('--stage-scale', String(scale));
  }

  function render() {
    updateProgress();
    if (drawing) return;
    const winner = state.draws.find(draw => draw.number === activeRound);
    stage.dataset.phase = winner ? 'winner' : 'waiting';
    stage.setAttribute('aria-busy', 'false');
    element('rolling-names').hidden = true;
    element('stage-hint').textContent = '';
    element('stage-hint').hidden = true;
    element('winner-details').hidden = !winner;
    element('stage-description').hidden = Boolean(winner);
    element('completed-note').hidden = !winner || state.draws.length < 2;
    prepareButton.hidden = !winner || state.draws.length >= 2;
    drawButton.hidden = Boolean(winner);
    drawButton.disabled = mutationBusy || !state.ready || !state.next_number;
    element('draw-button-label').textContent = 'Iniciar sorteio';
    element('reset-button').disabled = mutationBusy || drawing || !state.draws.length;
    element('panel-reset-button').disabled = mutationBusy || drawing || !state.draws.length;
    element('panel-start-button').disabled = mutationBusy || drawing || !state.ready || !state.next_number;
    element('panel-start-button').textContent = state.next_number ? `Iniciar ${state.next_number}º sorteio →` : 'Sorteios concluídos';
    if (winner) {
      element('stage-eyebrow').textContent = 'O PALCO É SEU. PARABÉNS!';
      title.textContent = winner.winner.name;
      element('winner-ticket').textContent = `INSCRIÇÃO Nº ${pad(winner.winner.slot)}`;
    } else {
      element('stage-eyebrow').textContent = activeRound === 2 ? 'MAIS UMA HISTÓRIA PARA CELEBRAR.' : 'UMA TURMA. MUITAS HISTÓRIAS.';
      title.replaceChildren(document.createTextNode('O próximo nome'), document.createElement('br'), document.createTextNode('pode ser '));
      const emphasis = document.createElement('em');
      emphasis.textContent = 'o seu.';
      title.append(emphasis);
      title.style.fontSize = '';
      element('stage-description').textContent = activeRound === 2
        ? 'Uma nova pessoa. A mesma emoção de fazer parte dessa turma.'
        : 'Grandes memórias merecem um último momento especial.';
      element('stage-hint').textContent = !state.ready
        ? `Aguardando pelo menos ${state.minimum} inscritos. A lista é atualizada automaticamente.`
        : [fullscreenHint, audioHint].filter(Boolean).join(' ');
      element('stage-hint').hidden = !element('stage-hint').textContent;
    }
    fitWinnerName();
    renderRoster();
  }

  function applyState(updated) {
    if (updated.generation !== state.generation) {
      activeRound = updated.draws.length ? updated.draws[updated.draws.length - 1].number : 1;
      fireworks.stop();
      stage.classList.remove('winner-reveal');
    }
    state = updated;
    render();
    if (started) soundtrack.setMode(stage.dataset.phase === 'waiting' ? 'waiting' : 'winner');
  }

  function renderRoster() {
    element('panel-total').textContent = `(${state.total})`;
    const fold = value => value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('pt-BR');
    const search = fold(element('participant-search').value.trim());
    const matches = state.participants.filter(participant => fold(participant.name).includes(search));
    const list = element('participant-roster');
    list.replaceChildren();
    for (const participant of matches) {
      const winner = state.draws.find(draw => draw.winner.slot === participant.slot);
      const row = document.createElement('li');
      const slot = document.createElement('span');
      slot.className = 'roster-slot';
      slot.textContent = pad(participant.slot);
      const identity = document.createElement('div');
      const name = document.createElement('strong');
      name.textContent = participant.name;
      const status = document.createElement('span');
      status.textContent = winner ? `${winner.number}º sorteado` : 'Confirmado';
      identity.append(name, status);
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'roster-delete';
      remove.textContent = 'Excluir';
      remove.dataset.participantId = participant.id;
      remove.setAttribute('aria-label', `Excluir ${participant.name}`);
      remove.disabled = drawing || mutationBusy || Boolean(winner);
      if (winner) remove.title = 'Reinicie os sorteios antes de excluir um ganhador';
      row.append(slot, identity, remove);
      list.append(row);
    }
    if (!matches.length) {
      const empty = document.createElement('li');
      empty.className = 'roster-empty';
      empty.textContent = search ? 'Nenhum participante encontrado.' : 'Cadastre os primeiros participantes para começar.';
      list.append(empty);
    }
    element('add-participant-button').disabled = mutationBusy || drawing;
  }

  function openParticipants() {
    renderRoster();
    participantPanel.showModal();
    element('participants-button').setAttribute('aria-expanded', 'true');
  }

  function participantFeedback(message, failed = false) {
    const feedback = element('participant-feedback');
    feedback.hidden = false;
    feedback.classList.toggle('is-error', failed);
    feedback.textContent = message;
  }

  async function managementRequest(url, body, generation) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 35000);
    try {
      const response = await fetch(url, {method:'POST', credentials:'same-origin', body,
        headers:{Accept:'application/json', 'X-CSRFToken':element('csrf-form').querySelector('[name=csrfmiddlewaretoken]').value,
          'X-Draw-Generation':generation}, signal:controller.signal});
      if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('Entre novamente como organizador para continuar.');
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Não foi possível concluir esta ação. Atualize a lista e tente novamente.');
      return result;
    } catch (failure) {
      if (failure.name === 'AbortError' || failure instanceof TypeError) throw new Error('Não foi possível confirmar a ação. Confira a lista atualizada antes de tentar novamente.');
      throw failure;
    } finally { window.clearTimeout(timeout); }
  }

  function confirmAction(action) {
    if (drawing || mutationBusy) return;
    pendingAction = {...action, generation:state.generation};
    element('action-feedback').hidden = true;
    element('action-title').textContent = action.type === 'reset' ? 'Reiniciar os sorteios?' : 'Excluir participante?';
    element('action-description').textContent = action.type === 'reset'
      ? 'Os dois resultados atuais serão apagados. Todos os participantes serão mantidos e poderão concorrer novamente.'
      : `${action.name} será removido da lista e deixará de participar dos próximos sorteios. A vaga ficará disponível novamente.`;
    element('confirm-action').textContent = action.type === 'reset' ? 'Reiniciar sorteios' : 'Excluir participante';
    actionDialog.showModal();
    element('cancel-action').focus();
  }

  element('participants-button').addEventListener('click', openParticipants);
  element('close-participants').addEventListener('click', () => participantPanel.close());
  participantPanel.addEventListener('close', () => {
    element('participants-button').setAttribute('aria-expanded', 'false');
  });
  element('participant-search').addEventListener('input', renderRoster);
  element('participant-roster').addEventListener('click', event => {
    const button = event.target.closest('[data-participant-id]');
    if (!button || button.disabled) return;
    const participant = state.participants.find(person => person.id === Number(button.dataset.participantId));
    if (participant) confirmAction({type:'delete', id:participant.id, name:participant.name});
  });
  element('reset-button').addEventListener('click', () => confirmAction({type:'reset'}));
  element('panel-reset-button').addEventListener('click', () => confirmAction({type:'reset'}));
  element('cancel-action').addEventListener('click', () => { if (!mutationBusy) actionDialog.close(); });
  actionDialog.addEventListener('cancel', event => { if (mutationBusy) event.preventDefault(); });
  element('confirm-action').addEventListener('click', async () => {
    if (mutationBusy || drawing || !pendingAction) return;
    const action = pendingAction;
    mutationBusy = true;
    stateEpoch++;
    element('confirm-action').disabled = true;
    element('cancel-action').disabled = true;
    render();
    try {
      const url = action.type === 'reset' ? root.dataset.resetUrl : root.dataset.deleteUrl.replace('/0/', `/${action.id}/`);
      const result = await managementRequest(url, undefined, action.generation);
      applyState(result.state);
      clearError();
      actionDialog.close();
      participantFeedback(result.message);
      notify(result.message);
    } catch (failure) {
      let changed = false;
      try {
        const updated = await getState();
        changed = updated.generation !== action.generation;
        applyState(updated);
      } catch (_) { /* Keep the last confirmed list. */ }
      if (changed) {
        pendingAction = null;
        actionDialog.close();
        participantFeedback(failure.message, true);
        showError(failure.message);
      } else {
        element('action-feedback').textContent = failure.message;
        element('action-feedback').hidden = false;
      }
    } finally {
      mutationBusy = false;
      element('confirm-action').disabled = false;
      element('cancel-action').disabled = false;
      render();
    }
  });
  element('participant-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (drawing || mutationBusy) return;
    mutationBusy = true;
    stateEpoch++;
    render();
    try {
      const result = await managementRequest(root.dataset.addUrl, new FormData(event.currentTarget), state.generation);
      applyState(result.state);
      element('participant-form').reset();
      participantFeedback(result.message);
      element('participant-cpf').focus();
    } catch (failure) {
      try { applyState(await getState()); } catch (_) { /* Keep the last confirmed list. */ }
      participantFeedback(failure.message, true);
    } finally { mutationBusy = false; render(); }
  });
  element('panel-start-button').addEventListener('click', () => {
    if (drawing || mutationBusy || !state.ready || !state.next_number) return;
    activeRound = state.next_number;
    participantPanel.close();
    clearError();
    render();
    startDraw();
  });

  async function getState() {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch(root.dataset.stateUrl, {headers:{Accept:'application/json'}, cache:'no-store', signal:controller.signal});
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) {
        throw new Error('Não foi possível atualizar a lista. Confira a conexão e o acesso de organizador.');
      }
      return await response.json();
    } catch (failure) {
      if (failure.name === 'AbortError' || failure instanceof TypeError) {
        throw new Error('Não foi possível atualizar a lista. Confira a conexão. A atualização será tentada novamente.');
      }
      throw failure;
    } finally { window.clearTimeout(timeout); }
  }

  async function syncState() {
    if (drawing || mutationBusy || disposed || syncInFlight) return;
    const epoch = stateEpoch;
    syncInFlight = true;
    try {
      const updated = await getState();
      if (drawing || mutationBusy || disposed || epoch !== stateEpoch) return;
      const previous = JSON.stringify(state);
      if (previous !== JSON.stringify(updated)) {
        applyState(updated);
      }
      if (error.dataset.source === 'sync') clearError();
    } catch (failure) {
      if (!drawing && !disposed) { error.dataset.source = 'sync'; showError(failure.message); }
    } finally { syncInFlight = false; }
  }

  async function toggleFullscreen() {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else if (root.requestFullscreen) await root.requestFullscreen();
      else throw new Error('unavailable');
      fullscreenHint = '';
    } catch (_) {
      fullscreenHint = 'Para ampliar a apresentação, use F11 no computador.';
      notify(fullscreenHint);
    }
    if (!drawing) render();
  }

  function updateFullscreenControl() {
    const full = Boolean(document.fullscreenElement);
    element('fullscreen-button').setAttribute('aria-pressed', String(full));
    element('fullscreen-label').textContent = full ? 'Sair da tela cheia' : 'Tela cheia';
    fitWinnerName();
  }

  function updateSoundControl() {
    const audible = soundtrack.context?.state === 'running' && !soundtrack.muted && soundtrack.volume > 0;
    element('sound-button').setAttribute('aria-pressed', String(audible));
    element('sound-button').querySelector('span').textContent = !soundtrack.context ? 'Ativar som' : audible ? 'Som ligado' : 'Som desligado';
  }

  async function enterPresentation() {
    element('enter-button').disabled = true;
    // Both browser capabilities must be requested from this user gesture.
    const fullscreen = toggleFullscreen();
    const audio = soundtrack.start().catch(() => false);
    const audioReady = await audio;
    await fullscreen;
    audioHint = audioReady ? '' : 'Áudio indisponível neste navegador. A apresentação visual continua disponível.';
    started = true;
    element('enter-button').hidden = true;
    render();
    updateSoundControl();
    soundtrack.setMode(stage.dataset.phase === 'waiting' ? 'waiting' : 'winner');
    (drawButton.hidden ? element('fullscreen-button') : drawButton).focus({preventScroll:true});
    syncState();
  }

  function animateSuspense() {
    const duration = reducedMotion.matches ? 1100 : 6100;
    const start = performance.now();
    let lastChange = 0;
    let previous = -1;
    const eligibleSlots = new Set(state.eligible_slots);
    const participants = state.participants.filter(participant => eligibleSlots.has(participant.slot));
    const name = element('rolling-name');
    const showNextName = () => {
      const count = participants.length;
      const index = previous < 0 ? Math.floor(Math.random() * count)
        : count > 1 ? (previous + 1 + Math.floor(Math.random() * (count - 1))) % count : 0;
      previous = index;
      const nextName = participants[index]?.name || 'Preparando a revelação…';
      if (name.textContent === nextName) return;
      name.textContent = nextName;
      fitRollingName();
    };
    showNextName();
    lastChange = start;
    fitWinnerName();
    const tick = now => {
      const elapsed = now - start;
      const gap = 40 + Math.pow(elapsed / duration, 10) * 100;
      if (now - lastChange >= gap) {
        showNextName();
        lastChange = now;
      }
      const caption = elapsed < duration * .7 ? 'O GRANDE MOMENTO ESTÁ CHEGANDO' : 'QUEM SERÁ O PRÓXIMO NOME?';
      if (element('rolling-caption').textContent !== caption) {
        element('rolling-caption').textContent = caption;
        fitWinnerName();
      }
      if (elapsed < duration) animationFrame = window.requestAnimationFrame(tick);
    };
    if (!reducedMotion.matches) animationFrame = window.requestAnimationFrame(tick);
    return delay(duration);
  }

  async function requestDraw(number, generation) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 35000);
    try {
      const url = root.dataset.drawUrl.replace(/\/1\/$/, `/${number}/`);
      const response = await fetch(url, {
        method:'POST', headers:{Accept:'application/json', 'X-CSRFToken':element('csrf-form').querySelector('[name=csrfmiddlewaretoken]').value, 'X-Draw-Generation':generation},
        credentials:'same-origin', signal:controller.signal,
      });
      if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('Sua sessão pode ter expirado. Volte ao painel e entre novamente.');
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Não foi possível confirmar o resultado. Tente novamente.');
      return result;
    } catch (failure) {
      if (failure instanceof TypeError) throw new Error('A conexão falhou. Confira a internet antes de tentar novamente. Um resultado já salvo será preservado.');
      throw failure;
    } finally { window.clearTimeout(timeout); }
  }

  async function performDraw() {
    if (!started || drawing || mutationBusy || !state.ready || !state.next_number || drawButton.hidden) return;
    stateEpoch++;
    const generation = state.generation;
    const number = state.next_number;
    activeRound = number;
    drawing = true;
    clearError();
    delete error.dataset.source;
    fireworks.stop();
    window.clearTimeout(celebratingTimer);
    stage.classList.remove('winner-reveal');
    stage.dataset.phase = 'drawing';
    stage.setAttribute('aria-busy', 'true');
    title.style.fontSize = '';
    title.textContent = 'Uma turma inteira na torcida.';
    element('stage-eyebrow').textContent = '';
    element('winner-details').hidden = true;
    element('rolling-name').textContent = '';
    element('rolling-names').hidden = false;
    element('completed-note').hidden = true;
    drawButton.disabled = true;
    drawButton.hidden = true;
    prepareButton.hidden = true;
    element('stage-hint').hidden = true;
    updateProgress();
    element('reset-button').disabled = true;
    element('panel-reset-button').disabled = true;
    element('panel-start-button').disabled = true;
    renderRoster();
    fitWinnerName();
    notify(`${number}º sorteio em andamento.`);
    soundtrack.suspense(reducedMotion.matches ? 1 : 6);
    // Start the real draw once; animation only presents its persisted result.
    const pending = requestDraw(number, generation).then(result => ({result}), failure => ({failure}));
    await animateSuspense();
    element('rolling-caption').textContent = 'CONFIRMANDO O RESULTADO';
    fitWinnerName();
    const {result, failure} = await pending;
    let draw = result?.draw;
    if (disposed) return;
    try {
      const updated = await getState();
      if (updated.generation !== generation) {
        drawing = false;
        window.cancelAnimationFrame(animationFrame);
        applyState(updated);
        showError('Os sorteios foram reiniciados em outra tela. A lista foi atualizada.');
        return;
      }
      state = updated;
      draw = state.draws.find(saved => saved.number === number) || draw;
    } catch (_) { /* A later poll can recover a saved result after a network failure. */ }
    drawing = false;
    window.cancelAnimationFrame(animationFrame);
    if (draw) {
      if (!state.draws.some(result => result.number === number)) state.draws.push(draw);
      state.draws.sort((a, b) => a.number - b.number);
      state.next_number = state.draws.length < 2 ? 2 : null;
      state.eligible_slots = state.eligible_slots.filter(slot => slot !== draw.winner.slot);
      activeRound = number;
      render();
      stage.classList.add('winner-reveal');
      soundtrack.victory();
      fireworks.start();
      notify(`${number}º sorteado: ${draw.winner.name}. Inscrição número ${draw.winner.slot}. Parabéns!`);
      title.tabIndex = -1;
      title.focus({preventScroll:true});
      celebratingTimer = window.setTimeout(() => stage.classList.remove('winner-reveal'), 1800);
    } else {
      render();
      soundtrack.setMode('waiting');
      const message = failure?.name === 'AbortError'
        ? 'A confirmação demorou mais que o esperado. Confira a conexão. Se o resultado já foi salvo, ele será recuperado automaticamente.'
        : failure?.message || 'Não foi possível confirmar o resultado. Confira a conexão antes de tentar novamente.';
      showError(message);
      drawButton.focus({preventScroll:true});
    }
  }

  prepareButton.addEventListener('click', () => {
    if (drawing || state.draws.length !== 1) return;
    activeRound = 2;
    fireworks.stop();
    stage.classList.remove('winner-reveal');
    clearError();
    render();
    soundtrack.setMode('waiting');
    notify('Segundo sorteio preparado.');
    drawButton.focus({preventScroll:true});
  });
  document.querySelectorAll('[data-round]').forEach(button => button.addEventListener('click', () => {
    if (drawing) return;
    activeRound = Number(button.dataset.round);
    fireworks.stop();
    stage.classList.remove('winner-reveal');
    clearError();
    render();
    soundtrack.setMode('winner');
    notify(`${activeRound}º sorteado: ${state.draws.find(result => result.number === activeRound).winner.name}.`);
  }));
  async function startDraw() {
    if (drawing || mutationBusy || !state.ready || !state.next_number) return;
    drawButton.disabled = true;
    if (!started) await enterPresentation();
    performDraw();
  }
  element('enter-button').addEventListener('click', enterPresentation);
  drawButton.addEventListener('click', startDraw);
  element('fullscreen-button').addEventListener('click', toggleFullscreen);
  document.addEventListener('fullscreenchange', updateFullscreenControl);
  element('sound-button').addEventListener('click', async () => {
    soundtrack.setMuted(soundtrack.context ? !soundtrack.muted : false);
    if (!soundtrack.muted) await soundtrack.start().catch(() => false);
    soundtrack.setMode(stage.dataset.phase === 'waiting' ? 'waiting' : 'winner');
    updateSoundControl();
  });
  element('volume').addEventListener('input', event => {
    soundtrack.setVolume(Number(event.target.value) / 100);
    updateSoundControl();
  });
  window.addEventListener('resize', fitWinnerName);
  const presentationObserver = new ResizeObserver(fitWinnerName);
  [stage, document.querySelector('.broadcast-header'), document.querySelector('.broadcast-footer'), document.querySelector('.presentation-controls')]
    .forEach(node => presentationObserver.observe(node));
  window.addEventListener('pagehide', () => {
    disposed = true;
    window.clearInterval(pollTimer);
    window.clearTimeout(celebratingTimer);
    window.cancelAnimationFrame(animationFrame);
    fireworks.destroy();
    presentationObserver.disconnect();
    soundtrack.destroy();
  });
  window.addEventListener('pageshow', event => { if (event.persisted) window.location.reload(); });
  render();
  updateSoundControl();
  pollTimer = window.setInterval(syncState, 8000);
})();
