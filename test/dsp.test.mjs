// Confronto con l'implementazione Python di riferimento (soundscope/*.py): stessi segnali, stessi numeri.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as D from "../dsp.js";
import { SoundLevelMeter } from "../meter.js";

const ref = JSON.parse(readFileSync(new URL("./reference.json", import.meta.url)));
const close = (a, b, tol, msg) => assert.ok(Math.abs(a - b) <= tol, `${msg}: ${a} vs ${b} (tol ${tol})`);

function signalX(fs = 48000) {
  const x = new Float32Array(fs * 6);
  for (let i = 0; i < x.length; i++) {
    const t = i / fs;
    x[i] = 0.1 * Math.sin(2 * Math.PI * 1000 * t) + 0.03 * Math.sin(2 * Math.PI * 250 * t + 0.3) +
      0.02 * Math.sin(2 * Math.PI * 5000 * t) + (t > 3 ? 0.05 * Math.sin(2 * Math.PI * 50 * t) : 0);
  }
  return x;
}

test("filtri A/C identici a scipy", () => {
  for (const fs of [48000, 44100]) for (const w of ["A", "C"]) {
    const secs = D.weightingSections(fs, w);
    const r = ref["w" + fs][w];
    r.f.forEach((f, i) => close(D.cascadeResponseDb(secs, f, fs), r.db[i], 1e-6, `${w} ${fs} ${f} Hz`));
  }
});

test("filtro A vicino alla curva analitica IEC", () => {
  const secs = D.weightingSections(48000, "A");
  for (const f of [100, 1000, 4000]) close(D.cascadeResponseDb(secs, f, 48000), D.aWeightingDb(f), 0.3, "A " + f);
  close(D.aWeightingDb(1000), 0, 0.01, "A(1k)"); close(D.cWeightingDb(1000), 0, 0.01, "C(1k)");
});

test("fonometro: stessi livelli del Python", () => {
  const fs = 48000, x = signalX(fs), m = new SoundLevelMeter(fs);
  for (let i = 0; i < x.length; i += 1024) m.process(x.subarray(i, i + 1024));
  for (const w of "ACZ") for (const tw of "FS") {
    const r = m.reading(w, tw, 2), e = ref.meter[w + tw];
    for (const [k, ek] of [["level", "level"], ["leq", "leq"], ["leqWindow", "leqw"], ["lmax", "lmax"], ["lmin", "lmin"], ["peak", "peak"]])
      close(r[k], e[ek], 0.01, `${w}${tw} ${k}`);
  }
});

test("sinusoide a fondo scala = -3.01 dBFS e calibrazione a 94 dB", () => {
  const fs = 48000, m = new SoundLevelMeter(fs), x = new Float32Array(fs * 5);
  for (let i = 0; i < x.length; i++) x[i] = Math.sin(2 * Math.PI * 1000 * i / fs);
  for (let i = 0; i < x.length; i += 1024) m.process(x.subarray(i, i + 1024));
  close(m.reading("Z").leq, -3.01, 0.02, "FS sine");
  m.calibrate(94);
  close(m.reading("A").leq, 94, 0.05, "A leq dopo calibrazione");
  assert.ok(m.calibrated);
  assert.throws(() => new SoundLevelMeter(fs).calibrate(94), /insufficienti/);
});

test("spettro di potenza, picco, THD, finestre", () => {
  const fs = 48000, n = 8192, x = signalX(fs).subarray(-n);
  const ms = D.powerSpectrum(x, "hann");
  for (const [k, v] of Object.entries(ref.spec.bins)) close(10 * Math.log10(ms[k] + 1e-30), 10 * Math.log10(v + 1e-30), 1e-6, "bin " + k);
  const pk = D.dominantPeak(ms, fs, n);
  close(pk.freq, ref.spec.freq, 1e-6, "freq"); close(pk.power, ref.spec.power, ref.spec.power * 1e-9, "potenza");
  close(D.toneProminenceDb(ms, pk.freq, fs, n), ref.spec.prom, 1e-6, "prominenza");
  close(D.thd(ms, fs, n, pk.freq), ref.spec.thd, 1e-9, "thd");
  let s = 0; for (const v of ms) s += v;
  close(s, ref.spec.sum, 1e-9, "Parseval");
  for (const nm of ["blackmanharris", "flattop"]) {
    const m2 = D.powerSpectrum(x, nm);
    [171, 172, 173, 854].forEach((k, i) => close(10 * Math.log10(m2[k]), 10 * Math.log10(ref["spec_" + nm][i]), 1e-5, nm + " " + k));
  }
});

test("bande d'ottava e terzi", () => {
  const fs = 48000, n = 8192, ms = D.powerSpectrum(signalX(fs).subarray(-n), "hann");
  for (const [frac, key] of [[3, "bands3"], [1, "bands1"]]) {
    const { centers } = D.bandCenters(frac), got = D.bandLevels(ms, fs, n, centers, frac);
    ref[key].forEach((e, i) => {
      if (e === null) assert.ok(Number.isNaN(got[i]), `${key}[${i}] atteso NaN`);
      else close(got[i], e, Math.abs(e) * 1e-9 + 1e-15, `${key}[${i}]`);
    });
  }
});

test("FFT: un tono cade nel bin giusto e il tono e' riconosciuto, il rumore no", () => {
  const fs = 48000, n = 8192, x = new Float32Array(n);
  for (let i = 0; i < n; i++) x[i] = 0.5 * Math.sin(2 * Math.PI * 1000 * i / fs);
  let ms = D.powerSpectrum(x, "hann"), pk = D.dominantPeak(ms, fs, n);
  close(pk.freq, 1000, 1, "freq"); close(10 * Math.log10(pk.power), 10 * Math.log10(0.125), 0.05, "livello tono");
  assert.ok(D.toneProminenceDb(ms, pk.freq, fs, n) > D.TONE_MIN_PROMINENCE_DB);
  let seed = 1; const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) - 0.5;
  for (let i = 0; i < n; i++) x[i] = 0.2 * rnd();
  ms = D.powerSpectrum(x, "hann"); pk = D.dominantPeak(ms, fs, n);
  assert.ok(D.toneProminenceDb(ms, pk.freq, fs, n) < D.TONE_MIN_PROMINENCE_DB, "rumore scambiato per tono");
});

// ------------------------------------------------------------------ note musicali
test("nota piu' vicina e centesimi", () => {
  const eq = (f, label, cents, a4 = 440, style = "it") => {
    const n = D.noteFromFreq(f, a4, style);
    assert.equal(n.label, label, `${f} Hz`);
    close(n.cents, cents, 0.2, `${f} Hz cent`);
  };
  eq(440, "La4", 0); eq(261.6256, "Do4", 0); eq(466.1638, "La#4", 0); eq(415.3047, "Sol#4", 0);
  eq(1000, "Si5", 21.3); eq(27.5, "La0", 0); eq(880, "A5", 0, 440, "en"); eq(82.4069, "Mi2", 0);
  eq(440, "La4", -7.85, 442); eq(442, "La4", 0, 442);
  eq(450, "La4", 38.9);                                   // quasi un quarto di tono sopra
  assert.equal(D.noteFromFreq(NaN), null); assert.equal(D.noteFromFreq(-5), null);
  close(D.noteFromFreq(440).exactHz, 440, 1e-9, "exactHz");
});

function harmonics(f0, amps, n = 16384, fs = 48000, extra = null) {
  const x = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    let v = 0;
    amps.forEach((a, k) => { v += a * Math.sin(2 * Math.PI * f0 * (k + 1) * i / fs + k); });
    if (extra) v += extra(i / fs);
    x[i] = v;
  }
  return x;
}
function analyse(x, fs = 48000, win = "hann") {
  const n = x.length, ms = D.powerSpectrum(x, win), pk = D.dominantPeak(ms, fs, n, 20, win);
  return { pk, fund: D.estimateFundamental(ms, fs, n, pk.freq, win), prom: D.toneProminenceDb(ms, pk.freq, fs, n, win) };
}

test("fondamentale: sinusoide pura resta se stessa", () => {
  for (const f of [220, 440, 1000, 3135.96]) {
    const r = analyse(harmonics(f, [0.3]));
    assert.equal(r.fund.divisor, 1, "f=" + f); close(r.fund.freq, f, f * 0.002, "freq " + f);
  }
});

test("fondamentale: armonica dominante (voce, strumento) -> nota giusta", () => {
  const r = analyse(harmonics(220, [0.25, 1, 0.5, 0.3, 0.2]));        // la seconda armonica e' la piu' forte
  close(r.pk.freq, 440, 1, "picco");
  assert.equal(r.fund.divisor, 2); close(r.fund.freq, 220, 0.5, "f0");
  assert.equal(D.noteFromFreq(r.fund.freq).label, "La3");
  const r3 = analyse(harmonics(196, [0.2, 0.4, 1, 0.6, 0.3]));        // terza armonica dominante (Sol3)
  assert.equal(r3.fund.divisor, 3); assert.equal(D.noteFromFreq(r3.fund.freq).label, "Sol3");
  const rs = analyse(harmonics(330, [1, 0.5, 0.3, 0.2]));              // fondamentale gia' dominante
  assert.equal(rs.fund.divisor, 1); assert.equal(D.noteFromFreq(rs.fund.freq).label, "Mi4");
});

test("fondamentale: ronzio di rete e rumore non vengono scambiati per fondamentale", () => {
  const hum = (t) => 0.05 * Math.sin(2 * Math.PI * 50 * t) + 0.03 * Math.sin(2 * Math.PI * 100 * t) + 0.02 * Math.sin(2 * Math.PI * 150 * t);
  for (const f of [400, 300, 1000]) {
    const r = analyse(harmonics(f, [0.3], 16384, 48000, hum));
    assert.equal(r.fund.divisor, 1, "f=" + f); close(r.fund.freq, f, f * 0.003, "freq " + f);
  }
  let seed = 7; const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) - 0.5;
  const r = analyse(harmonics(500, [0.3], 16384, 48000, () => 0.02 * rnd()));
  assert.equal(r.fund.divisor, 1);
});

test("bande a 1/6 d'ottava: centri, etichette, potenza proporzionale alla larghezza", () => {
  const c6 = D.bandCenters(6), c3 = D.bandCenters(3);
  assert.equal(c6.centers.length, 59); assert.equal(c6.labels.length, 59);
  close(c6.centers[0], 25.12, 0.05, "primo centro"); assert.ok(c6.centers[58] < 21000 && c6.centers[58] > 19000);
  for (let i = 0; i < c3.centers.length; i++) {            // i centri pari dei sesti coincidono con i terzi, e hanno la stessa etichetta
    close(c6.centers[2 * i], c3.centers[i], c3.centers[i] * 1e-9, "centro " + i);
    assert.equal(c6.labels[2 * i], c3.labels[i]); if (2 * i + 1 < c6.labels.length) assert.equal(c6.labels[2 * i + 1], "");
  }
  const fs = 48000, n = 32768, ms = new Float64Array(n / 2 + 1).fill(1);          // spettro piatto: potenza ∝ larghezza di banda
  const p6 = D.bandLevels(ms, fs, n, c6.centers, 6), p3 = D.bandLevels(ms, fs, n, c3.centers, 3);
  for (const i of [20, 24, 28]) close(p6[2 * i] / p3[i], 0.5, 0.01, "rapporto sesto/terzo " + c3.centers[i].toFixed(0));
  const x = new Float32Array(n);                                                  // tono a 1 kHz: cade nella banda centrata a 1 kHz
  for (let i = 0; i < n; i++) x[i] = 0.5 * Math.sin(2 * Math.PI * 1000 * i / fs);
  const q = D.bandLevels(D.powerSpectrum(x, "hann"), fs, n, c6.centers, 6), kmax = q.indexOf(Math.max(...q));
  close(c6.centers[kmax], 1000, 1, "banda del tono"); close(10 * Math.log10(q[kmax]), 10 * Math.log10(0.125), 0.1, "livello del tono");
  assert.throws(() => D.bandCenters(2), /1, 3 o 6/);
});
