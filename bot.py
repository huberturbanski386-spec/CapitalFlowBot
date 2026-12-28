import asyncio
import hashlib
import json
import os
import requests
from playwright.async_api import async_playwright

DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK")
URL = "https://capitalflowai-app.github.io/#charts"
OBSERWOWANE_AKTYWA = ["Złoto", "Bitcoin", "Ethereum", "S&P 500", "Nasdaq 100"]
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
        requests.post(DISCORD_WEBHOOK_URL, data=payload, files=files)

async def scrape_capitalflow():
    state = load_state()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        # Wysoka rozdzielczość i skala 2x dla ostrych wykresów jak Retina
        page = await browser.new_page(viewport={"width": 1440, "height": 1600}, device_scale_factor=2)

        await page.goto(URL, wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(4000)

        # 1. ZRZUT EKRANU: INSIDERZY SPÓŁEK USA
        try:
            insider_box = await page.evaluate("""() => {
                const el = Array.from(document.querySelectorAll('*')).find(e => e.textContent.trim().startsWith('Insiderzy spółek USA'));
                if (!el) return null;
                let card = el.parentElement;
                while (card && card.parentElement && card.getBoundingClientRect().height < 250) {
                    card = card.parentElement;
                }
                const rect = card.getBoundingClientRect();
                return { x: rect.x, y: rect.y + window.scrollY, width: rect.width, height: rect.height, text: card.innerText };
            }""")

            if insider_box and insider_box["height"] > 50:
                current_hash = get_hash(insider_box["text"])
                if state.get("insider_img_hash") != current_hash:
                    await page.screenshot(
                        path="insiderzy.png",
                        clip={
                            "x": max(0, insider_box["x"] - 10),
                            "y": max(0, insider_box["y"] - 10),
                            "width": min(1440, insider_box["width"] + 20),
                            "height": min(2000, insider_box["height"] + 20)
                        },
                        full_page=True
                    )
                    send_discord_image("📊 Insiderzy spółek USA", "insiderzy.png")
                    state["insider_img_hash"] = current_hash
        except Exception as e:
            print(f"Błąd zrzutu Insiderzy: {e}")

        # 2. ZRZUTY EKRANU: WYKRESY + FORMACJE POD WEJŚCIA
        for aktywo in OBSERWOWANE_AKTYWA:
            try:
                btn = page.get_by_text(aktywo, exact=True).first
                if await btn.count() > 0:
                    await btn.click()
                    await page.wait_for_timeout(2000)

                    chart_box = await page.evaluate("""() => {
                        const headers = Array.from(document.querySelectorAll('*')).filter(e =>
                            e.textContent.includes('Strefy zgodności') || e.textContent.includes('Profil wolumenu')
                        );
                        if (!headers.length) return null;
                        let card = headers[headers.length - 1].parentElement;
                        while (card && card.parentElement && card.getBoundingClientRect().height < 550) {
                            card = card.parentElement;
                        }
                        const rect = card.getBoundingClientRect();
                        return { x: rect.x, y: rect.y + window.scrollY, width: rect.width, height: rect.height, text: card.innerText };
                    }""")

                    if chart_box and chart_box["height"] > 200:
                        key = f"chart_img_{aktywo}"
                        current_hash = get_hash(chart_box["text"])
                        if state.get(key) != current_hash:
                            filename = f"wykres_{aktywo.replace(' ', '_')}.png"
                            await page.screenshot(
                                path=filename,
                                clip={
                                    "x": max(0, chart_box["x"] - 10),
                                    "y": max(0, chart_box["y"] - 10),
                                    "width": min(1440, chart_box["width"] + 20),
                                    "height": min(2200, chart_box["height"] + 20)
                                },
                                full_page=True
                            )
                            send_discord_image(f"📈 Wykres i formacje: {aktywo}", filename)
                            state[key] = current_hash
            except Exception as e:
                print(f"Błąd wykresu {aktywo}: {e}")

        # 3. ZRZUT EKRANU: KALENDARZ MAKRO (CAŁY MIESIĄC)
        try:
            await page.evaluate("""() => {
                const buttons = Array.from(document.querySelectorAll('button, [role="button"], span, div'));
                const monthBtn = buttons.find(el => el.textContent.trim() === 'Miesiąc');
                if (monthBtn) monthBtn.click();
            }""")
            await page.wait_for_timeout(1500)

            cal_box = await page.evaluate("""() => {
                const headers = Array.from(document.querySelectorAll('*')).filter(e => e.textContent.includes('Kalendarz makro'));
                if (!headers.length) return null;
                let card = headers[headers.length - 1].parentElement;
                while (card && card.parentElement && card.getBoundingClientRect().height < 350) {
                    card = card.parentElement;
                }
                const rect = card.getBoundingClientRect();
                return { x: rect.x, y: rect.y + window.scrollY, width: rect.width, height: rect.height, text: card.innerText };
            }""")

            if cal_box and cal_box["height"] > 100:
                current_hash = get_hash(cal_box["text"])
                if state.get("calendar_img_hash") != current_hash:
                    await page.screenshot(
                        path="kalendarz.png",
                        clip={
                            "x": max(0, cal_box["x"] - 10),
                            "y": max(0, cal_box["y"] - 10),
                            "width": min(1440, cal_box["width"] + 20),
                            "height": min(2500, cal_box["height"] + 20)
                        },
                        full_page=True
                    )
                    send_discord_image("📅 Kalendarz Makro (Cały Miesiąc)", "kalendarz.png")
                    state["calendar_img_hash"] = current_hash
        except Exception as e:
            print(f"Błąd zrzutu Kalendarz: {e}")

        save_state(state)
        await browser.close()

if __name__ == "__main__":
    asyncio.run(scrape_capitalflow())
