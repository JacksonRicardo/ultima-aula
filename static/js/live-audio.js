/* Original instrumental score, synthesized locally: no external audio requests. */
(() => {
  'use strict';
  class LiveSoundtrack {
    constructor() {
      this.context = null;
      this.volume = .45;
      this.muted = false;
      this.mode = 'quiet';
      this.step = 0;
      this.nextBeat = 0;
    }

    async start() {
      const AudioContext = window.AudioContext || window.webkitAudioContext;
      if (!AudioContext) return false;
      if (!this.context) {
        const ctx = this.context = new AudioContext();
        this.master = ctx.createGain();
        this.master.gain.value = this.muted ? 0 : this.volume;
        const limiter = ctx.createDynamicsCompressor();
        limiter.threshold.value = -18;
        limiter.knee.value = 18;
        limiter.ratio.value = 5;
        limiter.attack.value = .005;
        limiter.release.value = .2;
        this.music = ctx.createGain();
        this.music.gain.value = 0;
        this.effects = ctx.createGain();
        this.effects.gain.value = .55;
        this.music.connect(this.master);
        this.effects.connect(this.master);
        this.master.connect(limiter);
        limiter.connect(ctx.destination);
        this.noise = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate);
        const channel = this.noise.getChannelData(0);
        for (let i = 0; i < channel.length; i++) channel[i] = Math.random() * 2 - 1;
        this.nextBeat = ctx.currentTime + .08;
        this.timer = window.setInterval(() => this.schedule(), 80);
      }
      await this.context.resume();
      return this.context.state === 'running';
    }

    setVolume(value) {
      this.volume = Math.max(0, Math.min(1, value));
      this.applyVolume();
    }

    setMuted(value) {
      this.muted = value;
      this.applyVolume();
    }

    applyVolume() {
      if (this.context) this.master.gain.setTargetAtTime(this.muted ? 0 : this.volume, this.context.currentTime, .04);
    }

    setMode(mode) {
      this.mode = mode;
      if (!this.context) return;
      this.music.gain.setTargetAtTime(mode === 'waiting' ? .4 : 0, this.context.currentTime, .18);
      if (mode === 'waiting') this.nextBeat = Math.max(this.nextBeat, this.context.currentTime + .05);
    }

    tone(midi, time, duration, gain, type = 'sine', output = this.music) {
      const ctx = this.context;
      if (!ctx || this.muted) return;
      const oscillator = ctx.createOscillator();
      const envelope = ctx.createGain();
      oscillator.type = type;
      oscillator.frequency.value = 440 * 2 ** ((midi - 69) / 12);
      envelope.gain.setValueAtTime(0, time);
      envelope.gain.linearRampToValueAtTime(gain, time + .015);
      envelope.gain.exponentialRampToValueAtTime(.0001, time + duration);
      oscillator.connect(envelope);
      envelope.connect(output);
      oscillator.start(time);
      oscillator.stop(time + duration + .03);
      oscillator.onended = () => { oscillator.disconnect(); envelope.disconnect(); };
    }

    percussion(time, kind, gain, output = this.music) {
      const ctx = this.context;
      if (!ctx || this.muted) return;
      if (kind === 'kick') {
        const oscillator = ctx.createOscillator();
        const envelope = ctx.createGain();
        oscillator.frequency.setValueAtTime(135, time);
        oscillator.frequency.exponentialRampToValueAtTime(42, time + .18);
        envelope.gain.setValueAtTime(gain, time);
        envelope.gain.exponentialRampToValueAtTime(.0001, time + .28);
        oscillator.connect(envelope);
        envelope.connect(output);
        oscillator.start(time);
        oscillator.stop(time + .3);
        oscillator.onended = () => { oscillator.disconnect(); envelope.disconnect(); };
        return;
      }
      const source = ctx.createBufferSource();
      source.buffer = this.noise;
      const filter = ctx.createBiquadFilter();
      filter.type = kind === 'hat' ? 'highpass' : 'bandpass';
      filter.frequency.value = kind === 'hat' ? 7500 : 1800;
      filter.Q.value = .7;
      const envelope = ctx.createGain();
      const duration = kind === 'hat' ? .07 : .19;
      envelope.gain.setValueAtTime(gain, time);
      envelope.gain.exponentialRampToValueAtTime(.0001, time + duration);
      source.connect(filter);
      filter.connect(envelope);
      envelope.connect(output);
      source.start(time);
      source.stop(time + duration);
      source.onended = () => { source.disconnect(); filter.disconnect(); envelope.disconnect(); };
    }

    schedule() {
      if (!this.context || this.context.state !== 'running') return;
      if (this.mode !== 'waiting') { this.nextBeat = this.context.currentTime + .08; return; }
      const stepLength = 60 / 112 / 4;
      if (this.nextBeat < this.context.currentTime) this.nextBeat = this.context.currentTime + .04;
      const chords = [[60, 64, 67, 71], [57, 60, 64, 67], [53, 57, 60, 64], [55, 59, 62, 67]];
      while (this.nextBeat < this.context.currentTime + .22) {
        const time = this.nextBeat;
        const beat = this.step % 16;
        const chord = chords[Math.floor(this.step / 32) % chords.length];
        if ([0, 8, 10].includes(beat)) this.percussion(time, 'kick', .7);
        if ([4, 12].includes(beat)) this.percussion(time, 'snare', .16);
        if (beat % 2 === 0) this.percussion(time, 'hat', beat % 4 === 0 ? .075 : .04);
        if ([0, 6, 8, 14].includes(beat)) this.tone(chord[0] - 24, time, .3, .35, 'triangle');
        if ([0, 3, 6, 10, 12, 14].includes(beat)) this.tone(chord[[0, 2, 1, 3, 2, 1][[0, 3, 6, 10, 12, 14].indexOf(beat)]] + 12, time, .4, .1, 'sine');
        if (this.step % 32 === 0) chord.forEach(note => this.tone(note, time, stepLength * 30, .06, 'triangle'));
        this.step++;
        this.nextBeat += stepLength;
      }
    }

    suspense(duration = 6) {
      this.setMode('drawing');
      if (!this.context) return;
      const start = this.context.currentTime + .04;
      for (let i = 0; i < 22; i++) {
        const fraction = i / 22;
        const time = start + duration * .92 * (1 - (1 - fraction) ** 1.5);
        this.tone(60 + Math.floor(i / 4) * 2, time, .12, .14 + fraction * .08, 'triangle', this.effects);
        this.percussion(time, 'snare', .025 + fraction * .04, this.effects);
      }
    }

    victory() {
      this.setMode('winner');
      if (!this.context) return;
      const start = this.context.currentTime + .03;
      [72, 76, 79, 84, 79, 84, 88].forEach((note, index) => {
        this.tone(note, start + index * .145, index === 6 ? 1.7 : .42, .25, 'triangle', this.effects);
        this.tone(note + 12, start + index * .145, .5, .055, 'sine', this.effects);
      });
      [[48, 60, 64, 67], [53, 65, 69, 72], [55, 67, 71, 74], [48, 60, 64, 67, 72]].forEach((chord, index) => {
        chord.forEach(note => this.tone(note, start + index * .55, 1.6, .11, 'triangle', this.effects));
      });
      this.percussion(start, 'kick', .65, this.effects);
      this.percussion(start + .88, 'snare', .2, this.effects);
      this.percussion(start + 1.65, 'kick', .55, this.effects);
    }

    destroy() {
      window.clearInterval(this.timer);
      if (this.context && this.context.state !== 'closed') this.context.close();
    }
  }
  window.LiveSoundtrack = LiveSoundtrack;
})();
