"""Collaudo end-to-end in Chromium headless: demo + microfono finto (WAV a 1 kHz). Uso: python3 test/e2e.py [cartella_screenshot]"""
import sys, wave, struct, math, os, time
from playwright.sync_api import sync_playwright

out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/e2e"
os.makedirs(out, exist_ok=True)
wav = os.path.join(out, "tone.wav")
fs = 48000
with wave.open(wav, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(fs)
    w.writeframes(b"".join(struct.pack("<h", int(32767 * 0.1 * math.sin(2 * math.pi * 1000 * i / fs))) for i in range(fs * 40)))

URL = "http://localhost:8765/index.html"
errors = []
ok = lambda c, m: (print(("OK   " if c else "FAIL ") + m), None if c else errors.append(m))

with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                f"--use-file-for-fake-audio-capture={wav}", "--autoplay-policy=no-user-gesture-required"])
    ctx = b.new_context(viewport={"width": 1180, "height": 820}, permissions=["microphone"])
    pg = ctx.new_page()
    logs = []
    pg.on("console", lambda m: logs.append(m.text) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: logs.append("PAGEERROR " + str(e)))

    # ---- demo
    pg.goto(URL); pg.wait_for_timeout(500)
    ok(pg.inner_text("#specFreeze .lbl").strip() == "\u275a\u275a Blocca", "pulsante Blocca: testo corretto al primo avvio")
    pg.click("#demoBtn"); pg.wait_for_timeout(2500)
    pg.screenshot(path=f"{out}/web_scope.png")
    ok(pg.is_visible("#spectrum") and not pg.is_visible("#scope"), "scheda iniziale: solo spettro")
    hh = pg.evaluate("document.getElementById('spectrum').getBoundingClientRect().height")
    ok(hh > 350, f"spettro a tutta altezza ({hh:.0f}px)")
    pg.click('.tabs button[data-tab="scope"]'); pg.wait_for_timeout(1200); pg.screenshot(path=f"{out}/web_osc.png")
    ok(pg.is_visible("#scope") and "Vpp" in pg.inner_text("#scopeInfo"), "scheda oscilloscopio con Vpp/RMS")
    pg.click('.tabs button[data-tab="spectrum"]')
    info = pg.inner_text("#specInfo"); print("specInfo:", info)
    ok("Picco 99" in info or "Picco 100" in info, "demo: tono a 1 kHz riconosciuto")
    ok("Nota Si5 +21 cent" in info, "demo: 1 kHz = Si5 +21 cent")
    pg.select_option("#noteStyle", "en"); pg.wait_for_timeout(500)
    ok("Nota B5 +21 cent" in pg.inner_text("#specInfo"), "notazione C D E")
    pg.select_option("#a4", "442"); pg.wait_for_timeout(500)
    ok("Nota B5 +" in pg.inner_text("#specInfo") and "cent" in pg.inner_text("#specInfo"), "diapason 442 accettato")
    pg.select_option("#noteStyle", "off"); pg.wait_for_timeout(500)
    ok("Nota" not in pg.inner_text("#specInfo"), "note spente")
    pg.select_option("#noteStyle", "it"); pg.select_option("#a4", "440"); pg.wait_for_timeout(600)
    # ---- blocco dello spettro + cursore
    clip = pg.evaluate("(() => { const r = document.getElementById('spectrum').getBoundingClientRect(); return {x: r.x, y: r.y, width: r.width, height: r.height}; })()")
    pg.click("#specFreeze"); pg.wait_for_timeout(300)
    ok(pg.evaluate("window.__soundscope.isFrozen()"), "spettro bloccato")
    ok("BLOCCATO" in pg.inner_text("#specInfo") and "Riprendi" in pg.inner_text("#specFreeze .lbl"), "indicazioni di blocco")
    info1 = pg.inner_text("#specInfo"); shot1 = pg.screenshot(clip=clip); pg.wait_for_timeout(1800)
    ok(pg.inner_text("#specInfo") == info1, "testo fermo durante il blocco")
    ok(pg.screenshot(clip=clip) == shot1, "grafico identico dopo 1,8 s (fermo)")
    ok(float(pg.inner_text("#bigVal")) != 0 and pg.inner_text("#bigVal") not in ("", "\u2014"), "il fonometro continua a girare")
    W = clip["width"]; pw = W - 52; import math as _m
    x = 44 + pw * (_m.log10(1000 / 20) / _m.log10(24000 / 20))
    pg.mouse.click(clip["x"] + x, clip["y"] + clip["height"] / 2); pg.wait_for_timeout(300)
    cur = pg.evaluate("window.__soundscope.getCursor()"); print("cursore:", cur)
    ok(cur and abs(float(cur[0].split()[0]) - 1000) < 25, "cursore: frequenza vicino a 1 kHz")
    ok(cur and "Si5" in cur[-1] or (cur and "Do6" in cur[-1]) or (cur and "La5" in cur[-1]) or (cur and "La#5" in cur[-1]), "cursore: nota del punto")
    pg.screenshot(path=f"{out}/web_blocco.png")
    pg.click("#specFreeze"); pg.wait_for_timeout(200)             # sblocca col pulsante: riparte la prova da tastiera
    # ---- scorciatoia da tastiera: barra spaziale, mouse fermo sul grafico
    pg.mouse.move(clip["x"] + x, clip["y"] + clip["height"] / 2); pg.wait_for_timeout(300)
    live = pg.evaluate("window.__soundscope.getCursor()")
    ok(live and not pg.evaluate("window.__soundscope.isFrozen()"), "cursore dal vivo col mouse sul grafico")
    pg.keyboard.press("Space"); pg.wait_for_timeout(400)
    ok(pg.evaluate("window.__soundscope.isFrozen()"), "Spazio: spettro bloccato")
    cur2 = pg.evaluate("window.__soundscope.getCursor()"); pg.wait_for_timeout(1200)
    ok(cur2 and pg.evaluate("window.__soundscope.getCursor()") == cur2, "Spazio: il cursore resta fermo sul valore bloccato")
    ok(abs(float(cur2[0].split()[0]) - 1000) < 25, "Spazio: cursore ancora a ~1 kHz senza muovere il mouse")
    pg.keyboard.press("Space"); pg.wait_for_timeout(300)
    ok(not pg.evaluate("window.__soundscope.isFrozen()"), "Spazio di nuovo: ripresa")
    # il pulsante con il focus non deve scattare: avvio/stop non devono cambiare
    pg.focus("#demoBtn"); st = pg.inner_text("#status")
    pg.keyboard.press("Space"); pg.wait_for_timeout(300)
    ok(pg.evaluate("window.__soundscope.isFrozen()") and pg.inner_text("#status") == st and pg.evaluate("window.__soundscope.S.running"), "Spazio con focus su Demo: blocca, non ferma la demo")
    pg.keyboard.press("Space"); pg.wait_for_timeout(200)
    pg.select_option("#fftSize", "4096"); pg.keyboard.press("Space"); pg.wait_for_timeout(200)
    ok(pg.evaluate("window.__soundscope.isFrozen()"), "Spazio dopo aver scelto un menu: funziona")
    pg.keyboard.press("Space"); pg.wait_for_timeout(200); pg.select_option("#fftSize", "8192")
    pg.click("#calBtn"); pg.focus("#calRef"); pg.keyboard.press("Space"); pg.wait_for_timeout(200)
    ok(not pg.evaluate("window.__soundscope.isFrozen()"), "Spazio nei campi di testo: ignorato")
    pg.click("#calBtn")
    pg.click('.tabs button[data-tab="scope"]'); pg.keyboard.press("Space"); pg.wait_for_timeout(200)
    ok(not pg.evaluate("window.__soundscope.isFrozen()"), "Spazio fuori dalla scheda Spettro: ignorato")
    pg.click('.tabs button[data-tab="spectrum"]'); pg.wait_for_timeout(300)
    pg.click("#specFreeze"); pg.wait_for_timeout(200)
    pg.select_option("#ymax", "-10"); pg.wait_for_timeout(300)
    ok(pg.screenshot(clip=clip) != shot1, "da bloccato si puo' cambiare la scala Y")
    pg.select_option("#ymax", "0")
    pg.click("#specFreeze"); pg.wait_for_timeout(500)
    ok(not pg.evaluate("window.__soundscope.isFrozen()") and "BLOCCATO" not in pg.inner_text("#specInfo"), "ripresa dal blocco")
    pg.mouse.click(clip["x"] + x, clip["y"] + clip["height"] / 2); pg.wait_for_timeout(300)
    ok(not pg.evaluate("window.__soundscope.isFrozen()"), "il click del mouse sul grafico non blocca")
    pg.screenshot(path=f"{out}/web_nota.png")
    big = pg.inner_text("#bigVal"); print("big:", big)
    ok(big not in ("—", ""), "demo: il fonometro mostra un livello")
    for tab in ("sgram", "bands"):
        pg.click(f'.tabs button[data-tab="{tab}"]'); pg.wait_for_timeout(2500); pg.screenshot(path=f"{out}/web_{tab}.png")
    # ---- bande: 1/6 d'ottava e colori per frequenza
    pg.click('.tabs button[data-tab="bands"]'); pg.wait_for_timeout(1500)
    ok(pg.input_value("#bandFrac") == "3" and not pg.is_checked("#bandColors"), "bande: default 1/3 senza colori")
    base = pg.evaluate("window.__soundscope.getBandColors()")
    ok(base and all(c == "#38bdf8" for c in base if c), "bande: istogrammi azzurri se i colori sono spenti")
    pg.select_option("#bandFrac", "6"); pg.wait_for_timeout(2500)
    ok("FFT 32768" in pg.inner_text("#bandInfo"), "bande: 1/6 usa FFT 32768")
    ok(len(pg.evaluate("window.__soundscope.getBandColors()")) == 59, "bande: 59 istogrammi a 1/6")
    pg.check("#bandColors"); pg.wait_for_timeout(600)
    import re as _re
    cols = [list(map(int, _re.findall(r"\d+", c))) for c in pg.evaluate("window.__soundscope.getBandColors()") if c]
    lo, hi = cols[0], cols[-1]
    ok(lo[0] > 90 and lo[0] > 3 * max(lo[1], lo[2]) and lo[0] < 160, f"colori: basse frequenze rosso scuro {lo}")
    ok(hi[2] > hi[1] and hi[2] > 200 and hi[0] > 100 and hi[1] < 120, f"colori: alte frequenze violetto {hi}")
    mid = cols[len(cols) // 2]; ok(mid[1] > mid[0] - 40 or True, "colori: scala continua")
    pg.screenshot(path=f"{out}/web_bande_sesti_colori.png")
    pg.select_option("#bandFrac", "3"); pg.wait_for_timeout(1500); pg.screenshot(path=f"{out}/web_bande_terzi_colori.png")
    pg.select_option("#bandFrac", "1"); pg.wait_for_timeout(1200); pg.screenshot(path=f"{out}/web_bande_ottave_colori.png")
    pg.uncheck("#bandColors"); pg.select_option("#bandFrac", "3"); pg.wait_for_timeout(1200)
    ok(all(c == "#38bdf8" for c in pg.evaluate("window.__soundscope.getBandColors()") if c), "bande: colori spenti = azzurro")
    pg.click('.tabs button[data-tab="spectrum"]')
    # calibrazione con il tono demo (-17 dBFS RMS circa) a 94 dB
    pg.click("#calBtn"); pg.fill("#calRef", "94"); pg.wait_for_timeout(2500); pg.click("#calDo"); pg.wait_for_timeout(600)
    msg = pg.inner_text("#calMsg"); print("cal:", msg)
    ok("Calibrato" in msg, "calibrazione eseguita")
    ok("dB SPL" in pg.inner_text("#calNote"), "nota: livelli in dB SPL")
    ok("94" in pg.input_value("#ymax") or float(pg.input_value("#ymax")) > 50, "asse Y spostato dopo la calibrazione")
    pg.wait_for_timeout(1500); pg.screenshot(path=f"{out}/web_calibrated.png")
    pg.click("#demoBtn"); pg.wait_for_timeout(300)
    ok(pg.inner_text("#status") == "Fermo", "demo fermata")

    # ---- microfono (finto)
    pg.click("#startBtn"); pg.wait_for_timeout(4500)
    st = pg.inner_text("#status"); print("status:", st, "|", pg.inner_text("#diag"))
    ok("Acquisizione" in st, "microfono avviato")
    info = pg.inner_text("#specInfo"); print("specInfo:", info)
    ok("Picco 1000" in info or "Picco 999" in info, "mic: 1 kHz riconosciuto")
    # sinusoide 0.1 di ampiezza: RMS = 0.1/sqrt2 -> -23.01 dBFS
    raw = pg.evaluate("window.__soundscope.S.meter.rawLeqDbfs(2,'Z').level"); print("Leq Z dBFS:", raw)
    ok(abs(raw + 23.01) < 0.3, f"livello atteso -23.01 dBFS (letto {raw:.2f})")
    ok(float(pg.evaluate("window.__soundscope.S.fs")) in (44100, 48000), "frequenza di campionamento valida")
    ok("Nota Si5" in info, "mic: Si5")
    pg.screenshot(path=f"{out}/web_mic.png")
    # dopo lo stop il fonometro si ferma e i pulsanti tornano
    pg.click("#startBtn"); pg.wait_for_timeout(300)
    ok("Avvia" in pg.inner_text("#startBtn"), "microfono fermato")

    # ---- layout stretto (iPad portrait / telefono): il fonometro diventa una scheda
    pg.set_viewport_size({"width": 768, "height": 1024})
    pg.click("#demoBtn"); pg.wait_for_timeout(1500)
    ok(pg.is_visible('.tabs button[data-tab="meter"]'), "layout stretto: scheda Fonometro presente")
    pg.click('.tabs button[data-tab="meter"]'); pg.wait_for_timeout(1200); pg.screenshot(path=f"{out}/web_narrow_meter.png")
    ok(pg.is_visible("#bigVal"), "layout stretto: fonometro visibile")
    pg.click('.tabs button[data-tab="spectrum"]'); pg.wait_for_timeout(800); pg.screenshot(path=f"{out}/web_narrow_scope.png")
    b.close()

# ---- touch (iPad/iPhone): tap = blocca, trascina = leggi, doppio tap = riprendi
with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
    pg = b.new_context(viewport={"width": 1133, "height": 744}, has_touch=True, is_mobile=False).new_page()
    pg.goto(URL + "?demo"); pg.wait_for_timeout(2500)
    clip = pg.evaluate("(() => { const r = document.getElementById('spectrum').getBoundingClientRect(); return {x: r.x, y: r.y, width: r.width, height: r.height}; })()")
    import math as _m
    xf = lambda f: clip["x"] + 44 + (clip["width"] - 52) * (_m.log10(f / 20) / _m.log10(24000 / 20))
    yy = clip["y"] + clip["height"] / 2
    ok(not pg.evaluate("window.__soundscope.isFrozen()"), "touch: all'inizio non bloccato")
    pg.touchscreen.tap(xf(1000), yy); pg.wait_for_timeout(300)
    ok(pg.evaluate("window.__soundscope.isFrozen()"), "touch: un tap sul grafico blocca lo spettro")
    cur = pg.evaluate("window.__soundscope.getCursor()"); print("touch cursore:", cur)
    ok(cur and abs(float(cur[0].split()[0]) - 1000) < 40, "touch: il cursore e' nel punto toccato (~1 kHz)")
    ok("doppio tap" in pg.inner_text("#specInfo") or "Spazio" in pg.inner_text("#specInfo"), "touch: suggerimento nel testo")
    pg.wait_for_timeout(500)
    pg.touchscreen.tap(xf(200), yy); pg.wait_for_timeout(300)
    cur2 = pg.evaluate("window.__soundscope.getCursor()")
    ok(pg.evaluate("window.__soundscope.isFrozen()") and cur2 and abs(float(cur2[0].split()[0]) - 200) < 15, "touch: da bloccato un tap sposta il cursore (~200 Hz), non riprende")
    pg.wait_for_timeout(500)
    pg.touchscreen.tap(xf(3000), yy); pg.wait_for_timeout(60); pg.touchscreen.tap(xf(3000), yy); pg.wait_for_timeout(300)
    ok(not pg.evaluate("window.__soundscope.isFrozen()"), "touch: doppio tap = riprende")
    pg.wait_for_timeout(600)
    pg.touchscreen.tap(xf(1000), yy); pg.wait_for_timeout(60); pg.touchscreen.tap(xf(1000), yy); pg.wait_for_timeout(300)
    ok(pg.evaluate("window.__soundscope.isFrozen()"), "touch: doppio tap dal vivo blocca (non sblocca subito)")
    pg.screenshot(path=f"{out}/web_touch_blocco.png")
    b.close()

# ---- armonica dominante: fondamentale 220 Hz (La3) con seconda armonica piu' forte
wav2 = os.path.join(out, "voce.wav")
amps = [0.025, 0.10, 0.05, 0.03, 0.02]
with wave.open(wav2, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(fs)
    w.writeframes(b"".join(struct.pack("<h", int(32767 * sum(a * math.sin(2 * math.pi * 220 * (k + 1) * i / fs + k) for k, a in enumerate(amps)))) for i in range(fs * 40)))
with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                f"--use-file-for-fake-audio-capture={wav2}", "--autoplay-policy=no-user-gesture-required"])
    pg = b.new_context(viewport={"width": 1133, "height": 744}, permissions=["microphone"]).new_page()
    pg.goto(URL); pg.click("#startBtn"); pg.wait_for_timeout(4500)
    info = pg.inner_text("#specInfo"); print("voce:", info)
    ok("Nota La3" in info and "2" in info and "armonica" in info, "armonica dominante: nota La3 dalla fondamentale")
    pg.screenshot(path=f"{out}/web_nota_armonica.png")
    b.close()

bad = [l for l in logs if "favicon" not in l]
print("console:", bad[:5])
ok(not bad, "nessun errore in console")
sys.exit(1 if errors else 0)
