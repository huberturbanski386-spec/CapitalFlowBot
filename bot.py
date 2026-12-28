import asyncio
import hashlib
import json
import os
import requests
from playwright.async_api import async_playwright

DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK")
URL = "https://capitalflowai-app.github.io/#charts"
OBSERWOWANE_AKTYWA = ["Nasdaq 100", "S&P 500", "Złoto", "Bitcoin", "Ethereum"]
STATE_FILE = "stan_danych.json"

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

def get_hash(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()

def send_discord_image(title, image_path):
    if not DISCORD_WEBHOOK_URL or not os.path.exists(image_path):
        return
    with open(image_path, "rb") as img:
        payload = {"content": f"**{title}**"}
        files = {"file": (os.path.basename(image_path), img, "image/png")}
        res = requests.post(DISCORD_WEBHOOK_URL, data=payload, files=files)
        print(f"Wysłano {title} -> {res.status_code}")

async def scrape_capitalflow():
    state = load_state()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 2400}, device_scale_factor=2)

        await page.goto(URL, wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(5000)

        # CZĘŚĆ A: ZAKŁADKA "GLOBAL" (INSIDERZY + KALENDARZ MAKRO)
        try:
            global_btn = page.get_by_text("Global", exact=True).first
            if await global_btn.count() > 0:
                await global_btn.click()
                await page.wait_for_timeout(4000)

            # 1. SZEROKI SCREEN: INSIDERZY SPÓŁEK USA
            insider_text = await page.evaluate("""() => {
                const el = Array.from(document.querySelectorAll('*')).find(e => e.textContent.trim() === 'Insiderzy spółek USA');
                if (!el) return null;
                let card = el.parentElement;
                while (card && card.parentElement && !card.parentElement.innerText.includes('Kalendarz makro')) {
                    card = card.parentElement;
                }
                if (!card) return null;
                card.style.width = '820px';
                card.style.maxWidth = '820px';
                card.style.background = '#ffffff';
                card.style.padding = '20px';
                card.setAttribute('data-shot-insider', 'true');
                return card.innerText;
            }""")

            if insider_text:
                current_hash = get_hash(insider_text)
                if state.get("insider_img_hash") != current_hash:
                    await page.locator("[data-shot-insider='true']").screenshot(path="insiderzy.png")
                    send_discord_image("📊 Insiderzy spółek USA — Aktualizacja transakcji", "insiderzy.png")
                    state["insider_img_hash"] = current_hash
        except Exception as e:
            print(f"Błąd Insiderzy: {e}")

        # 2. SZEROKI SCREEN: KALENDARZ MAKRO (CAŁY MIESIĄC)
        try:
            await page.evaluate("""() => {
                const buttons = Array.from(document.querySelectorAll('button, [role="button"], span, div'));
                const monthBtn = buttons.find(b => b.textContent.trim() === 'Miesiąc');
                if (monthBtn) monthBtn.click();
            }""")
            await page.wait_for_timeout(1500)

            await page.evaluate("""() => {
                const buttons = Array.from(document.querySelectorAll('button, [role="button"], span, div, a'));
                const moreBtn = buttons.find(b => b.textContent.trim().startsWith('Pokaż więcej'));
                if (moreBtn) moreBtn.click();
            }""")
            await page.wait_for_timeout(1500)

            cal_text = await page.evaluate("""() => {
                const header = Array.from(document.querySelectorAll('*')).find(e => e.textContent.trim() === 'Kalendarz makro');
                if (!header) return null;
                let card = header.parentElement;
                while (card && card.parentElement && !card.parentElement.innerText.includes('Strach i chciwość')) {
                    card = card.parentElement;
                }
                if (!card) return null;

                Array.from(card.querySelectorAll('*')).forEach(el => {
                    if (el.textContent.trim().startsWith('Giełdy: dni bez sesji') && el.parentElement) {
                        el.parentElement.style.display = 'none';
                    }
                });

                card.style.width = '820px';
                card.style.maxWidth = '820px';
                card.style.background = '#ffffff';
                card.style.padding = '20px';
                card.setAttribute('data-shot-calendar', 'true');
                return card.innerText;
            }""")

            if cal_text:
                current_hash = get_hash(cal_text)
                if state.get("calendar_img_hash") != current_hash:
                    await page.locator("[data-shot-calendar='true']").screenshot(path="kalendarz.png")
                    send_discord_image("📅 Kalendarz Makro (Cały Miesiąc)", "kalendarz.png")
                    state["calendar_img_hash"] = current_hash
        except Exception as e:
            print(f"Błąd Kalendarz: {e}")

        # CZĘŚĆ B: WYKRESY — OKAZJE POD KUPNO (LONG) I POD SPADKI (SHORT)
        sygnaly_long = (
            "wybicie górą", "trójkąt zwyżkujący", "odwrócona głowa z ramionami",
            "podwójne dno", "klin zniżkujący", "flaga byka"
        )
        sygnaly_short = (
            "wybicie dołem", "trójkąt zniżkujący", "głowa z ramionami",
            "podwójny szczyt", "klin zwyżkujący", "flaga niedźwiedzia"
        )

        try:
            wykresy_btn = page.get_by_text("Wykresy", exact=True).first
            if await wykresy_btn.count() > 0:
                await wykresy_btn.click()
                await page.wait_for_timeout(3500)

            for aktywo in OBSERWOWANE_AKTYWA:
                try:
                    btn = page.get_by_text(aktywo, exact=True).first
                    if await btn.count() > 0:
                        await btn.click()
                        await page.wait_for_timeout(2000)

                        chart_info = await page.evaluate("""(assetName) => {
                            const titleEl = Array.from(document.querySelectorAll('*')).find(e =>
                                e.textContent.trim().startsWith(assetName) &&
                                e.getBoundingClientRect().x > 160 &&
                                e.getBoundingClientRect().y > 160
                            );
                            const bottomCard = Array.from(document.querySelectorAll('*')).find(e => e.textContent.trim() === 'Profil wolumenu');
                            if (!titleEl || !bottomCard) return null;

                            let card = bottomCard.parentElement;
                            while (card && card.parentElement && card.getBoundingClientRect().height < 110) {
                                card = card.parentElement;
                            }

                            const topY = titleEl.getBoundingClientRect().y + window.scrollY - 12;
                            const bottomY = card.getBoundingClientRect().bottom + window.scrollY + 16;

                            return {
                                x: 178,
                                y: topY,
                                width: 1245,
                                height: bottomY - topY,
                                text: card.parentElement ? card.parentElement.innerText : ''
                            };
                        }""", aktywo)

                        if chart_info and chart_info["height"] > 300:
                            tekst_wykresu = chart_info["text"].lower()
                            ma_long = any(s in tekst_wykresu for s in sygnaly_long)
                            ma_short = any(s in tekst_wykresu for s in sygnaly_short)

                            if not ma_long and not ma_short:
                                print(f"Pomijam {aktywo} — brak formacji LONG/SHORT")
                                continue

                            if ma_long and ma_short:
                                naglowek = f"🟡 ⚡ {aktywo} — Okazja LONG & SHORT"
                            elif ma_long:
                                naglowek = f"🟢 📈 {aktywo} — Okazja pod KUPNO (LONG)"
                            else:
                                naglowek = f"🔴 📉 {aktywo} — Okazja pod SPADKI (SHORT)"

                            key = f"chart_img_{aktywo}"
                            current_hash = get_hash(chart_info["text"])
                            if state.get(key) != current_hash:
                                filename = f"wykres_{aktywo.replace(' ', '_')}.png"
                                await page.screenshot(
                                    path=filename,
                                    clip={
                                        "x": chart_info["x"],
                                        "y": max(0, chart_info["y"]),
                                        "width": chart_info["width"],
                                        "height": min(1100, chart_info["height"])
                                    },
                                    full_page=True
                                )
                                send_discord_image(naglowek, filename)
                                state[key] = current_hash
                except Exception as e:
                    print(f"Błąd wykresu {aktywo}: {e}")
        except Exception as e:
            print(f"Błąd przejścia do Wykresów: {e}")

        save_state(state)
       await browser.close()

if __name__ == "__main__":
    asyncio.run(scrape_capitalflow())

