import asyncio, hashlib, json, os, requests
from playwright.async_api import async_playwright

DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK")
URL = "https://capitalflowai-app.github.io/#charts"
OBSERWOWANE_AKTYWA = ["Nasdaq 100", "S&P 500", "Złoto", "Bitcoin", "Ethereum"]
STATE_FILE = "stan_danych.json"

def load_state():
    return json.load(open(STATE_FILE, "r", encoding="utf-8")) if os.path.exists(STATE_FILE) else {}

def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

def get_hash(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()

def send_discord_image(title, image_path, description=""):
    if not DISCORD_WEBHOOK_URL or not os.path.exists(image_path): return
    tresc = f"**{title}**\n{description}" if description else f"**{title}**"
    with open(image_path, "rb") as img:
        res = requests.post(DISCORD_WEBHOOK_URL, data={"content": tresc[:1950]}, files={"file": (os.path.basename(image_path), img, "image/png")})
        print(f"Wysłano {title} -> {res.status_code}")

def zbuduj_uzasadnienie(tekst_kart):
    t = tekst_kart.lower()
    linie = [l.strip() for l in tekst_kart.split("\n") if l.strip()]
    if "klin zniżkujący" in t or "klin spadkowy" in t:
        kierunek = "🟢 **SYGNAŁ POD KUPNO (LONG) — Interwał 1H**"
        powod = "• **Formacja:** Klin zniżkujący (cena spada w coraz węższym zakresie — układ wyczerpania podaży i wybicia górą)."
    elif "klin zwyżkujący" in t or "klin wzrostowy" in t:
        kierunek = "🔴 **SYGNAŁ POD SPRZEDAŻ (SHORT) — Interwał 1H**"
        powod = "• **Formacja:** Klin zwyżkujący (cena rośnie w zwężającym się kanale — układ osłabienia popytu i wybicia dołem)."
    elif "elliott" in t or "5 fal" in t or "fala 5" in t:
        kierunek = "🟢 **SYGNAŁ POD KUPNO (LONG — 5 fal)**" if ("wybicie górą" in t or "wzrost" in t) else "🔴 **SYGNAŁ POD SPRZEDAŻ (SHORT — 5 fal)**"
        powod = "• **Struktura falowa:** Wykryto układ 5 fal Elliotta na wykresie godzinowym."
    else:
        return None, None
    szczegoly = [f"• **{k}:** {l}" for l in linie for pat, k in [("cena jest między liniami", "Zakres klina"), ("zasięg wynikający z kształtu", "Potencjalny zasięg"), ("najbliższa strefa", "Strefy zgodności"), ("najwięcej handlu przy", "Wolumen (POC)")] if pat in l.lower()]
    return kierunek, f"{kierunek}\n{powod}\n" + "\n".join(szczegoly)

async def scrape_capitalflow():
    state = load_state()
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 2600}, device_scale_factor=2)
        await page.goto(URL, wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(4000)

        # 1. GLOBAL: INSIDERZY USA + KALENDARZ MAKRO (CAŁY MIESIĄC)
        try:
            await page.evaluate("() => { const g = Array.from(document.querySelectorAll('*')).find(e => e.textContent.trim() === 'Global'); if (g) g.click(); }")
            await page.wait_for_timeout(3500)
            await page.evaluate("() => { const m = Array.from(document.querySelectorAll('button, [role=\"button\"], span, div')).find(b => b.textContent.trim() === 'Miesiąc'); if (m) m.click(); }")
            await page.wait_for_timeout(1200)
            await page.evaluate("() => { const more = Array.from(document.querySelectorAll('button, [role=\"button\"], span, div, a')).find(b => b.textContent.trim().startsWith('Pokaż więcej')); if (more) more.click(); }")
            await page.wait_for_timeout(1200)

            ins = await page.evaluate("() => { const el = Array.from(document.querySelectorAll('*')).find(e => e.textContent.trim() === 'Insiderzy spółek USA'); if (!el) return null; let c = el.parentElement; while (c && c.parentElement && !c.parentElement.innerText.includes('Kalendarz makro')) c = c.parentElement; if (!c) return null; c.style.cssText = 'width:780px;max-width:780px;background:#fff;padding:16px;position:relative;z-index:9999'; const r = c.getBoundingClientRect(); return {x:r.x, y:r.y+window.scrollY, w:r.width, h:r.height, t:c.innerText}; }")
            if ins and ins["h"] > 80 and state.get("insider_img_hash") != get_hash(ins["t"]):
                await page.screenshot(path="insiderzy.png", clip={"x": max(0, ins["x"]), "y": max(0, ins["y"]), "width": min(1440, ins["w"]), "height": min(2400, ins["h"])}, full_page=True)
                send_discord_image("📊 Insiderzy spółek USA — Aktualizacja transakcji", "insiderzy.png")
                state["insider_img_hash"] = get_hash(ins["t"])

            cal = await page.evaluate("() => { const h = Array.from(document.querySelectorAll('*')).find(e => e.textContent.trim() === 'Kalendarz makro'); if (!h) return null; let c = h.parentElement; while (c && c.parentElement && !c.parentElement.innerText.includes('Strach i chciwość')) c = c.parentElement; if (!c) return null; Array.from(c.querySelectorAll('*')).forEach(el => { if (el.textContent.trim().startsWith('Giełdy: dni bez sesji') && el.parentElement) el.parentElement.style.display = 'none'; }); c.style.cssText = 'width:780px;max-width:780px;background:#fff;padding:16px;position:relative;z-index:9999'; const r = c.getBoundingClientRect(); return {x:r.x, y:r.y+window.scrollY, w:r.width, h:r.height, t:c.innerText}; }")
            if cal and cal["h"] > 100 and state.get("calendar_img_hash") != get_hash(cal["t"]):
                await page.screenshot(path="kalendarz.png", clip={"x": max(0, cal["x"]), "y": max(0, cal["y"]), "width": min(1440, cal["w"]), "height": min(2400, cal["h"])}, full_page=True)
                send_discord_image("📅 Kalendarz Makro (Cały Miesiąc)", "kalendarz.png")
                state["calendar_img_hash"] = get_hash(cal["t"])
        except Exception as e:
            print(f"Błąd Global: {e}")

        # 2. WYKRESY — INTERWAŁ 1 GODZ. (GODZINÓWKA) + KLINY / 5 FAL ELLIOTTA
        try:
            await page.evaluate("() => { const w = Array.from(document.querySelectorAll('*')).find(e => e.textContent.trim() === 'Wykresy'); if (w) w.click(); }")
            await page.wait_for_timeout(3000)
            for aktywo in OBSERWOWANE_AKTYWA:
                try:
                    ok = await page.evaluate("(n) => { const t = Array.from(document.querySelectorAll('span.tk-n, button, div, span')).find(e => e.textContent.trim() === n); if (t) { t.click(); return true; } return false; }", aktywo)
                    if not ok: continue
                    await page.wait_for_timeout(1500)
                    await page.evaluate("() => { const b = Array.from(document.querySelectorAll('button, [role=\"button\"], span, div')).find(e => e.textContent.trim() === '1 godz.'); if (b) b.click(); }")
                    await page.wait_for_timeout(2000)

                    ch = await page.evaluate("(n) => { const t = Array.from(document.querySelectorAll('*')).find(e => e.textContent.trim().startsWith(n) && e.getBoundingClientRect().x > 160 && e.getBoundingClientRect().y > 160); const b = Array.from(document.querySelectorAll('*')).find(e => e.textContent.trim() === 'Profil wolumenu'); if (!t || !b) return null; let c = b.parentElement; while (c && c.parentElement && c.getBoundingClientRect().height < 110) c = c.parentElement; const txt = c.parentElement?.parentElement?.innerText || c.parentElement?.innerText || ''; return {x:178, y:t.getBoundingClientRect().y+window.scrollY-12, w:1245, h:c.getBoundingClientRect().bottom+window.scrollY+16-(t.getBoundingClientRect().y+window.scrollY-12), t:txt}; }", aktywo)
                    if ch and ch["h"] > 300:
                        kierunek, opis = zbuduj_uzasadnienie(ch["t"])
                        if not kierunek: continue
                        key = f"chart_1h_{aktywo}"
                        if state.get(key) != get_hash(ch["t"]):
                            fn = f"wykres_1h_{aktywo.replace(' ', '_')}.png"
                            await page.screenshot(path=fn, clip={"x": ch["x"], "y": max(0, ch["y"]), "width": ch["w"], "height": min(1100, ch["h"])}, full_page=True)
                            send_discord_image(f"{aktywo} (1H)", fn, description=opis)
                            state[key] = get_hash(ch["t"])
                except Exception as e:
                    print(f"Błąd {aktywo}: {e}")
        except Exception as e:
            print(f"Błąd Wykresy: {e}")

        save_state(state)
        await browser.close()

if __name__ == "__main__":
    asyncio.run(scrape_capitalflow())

