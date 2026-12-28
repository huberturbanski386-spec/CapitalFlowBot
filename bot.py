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
        requests.post(DISCORD_WEBHOOK_URL, data=payload, files=files)

async def scrape_capitalflow():
    state = load_state()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 2400}, device_scale_factor=2)

        await page.goto(URL, wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(3000)

        # CZĘŚĆ A: ZAKŁADKA "GLOBAL"
        try:
            global_btn = page.get_by_text("Global", exact=True).first
            if await global_btn.count() > 0:
                await global_btn.click()
                await page.wait_for_timeout(3000)

            # 1. TYLKO KARTA: INSIDERZY SPÓŁEK USA
            insider_box = await page.evaluate("""() => {
                const el = Array.from(document.querySelectorAll('*')).find(e => e.textContent.trim() === 'Insiderzy spółek USA');
                if (!el) return null;
                let card = el.parentElement;
                while (
                    card &&
                    card.parentElement &&
                    !card.parentElement.innerText.includes('Kalendarz makro') &&
                    card.parentElement.getBoundingClientRect().height < 650
                ) {
                    card = card.parentElement;
                }
                if (!card) return null;
                card.style.zoom = '1.35';
                const rect = card.getBoundingClientRect();
                return { x: rect.x, y: rect.y + window.scrollY, width: rect.width, height: rect.height, text: card.innerText };
            }""")

            if insider_box and insider_box["height"] > 100:
                current_hash = get_hash(insider_box["text"])
                if state.get("insider_img_hash") != current_hash:
                    await page.screenshot(
                        path="insiderzy.png",
                        clip={
                            "x": max(0, insider_box["x"] - 4),
                            "y": max(0, insider_box["y"] - 4),
                            "width": insider_box["width"] + 8,
                            "height": insider_box["height"] + 8
                        },
                        full_page=True
                    )
                    send_discord_image("📊 Insiderzy spółek USA — Aktualizacja", "insiderzy.png")
                    state["insider_img_hash"] = current_hash
        except Exception as e:
            print(f"Błąd Insiderzy: {e}")

        # 2. TYLKO KARTA: KALENDARZ MAKRO (CAŁY MIESIĄC)
        try:
            await page.evaluate("""() => {
                const buttons = Array.from(document.querySelectorAll('button, [role="button"], span, div'));
                const monthBtn = buttons.find(b => b.textContent.trim() === 'Miesiąc');
                if (monthBtn) monthBtn.click();
            }""")
            await page.wait_for_timeout(1200)

            await page.evaluate("""() => {
                const buttons = Array.from(document.querySelectorAll('button, [role="button"], span, div, a'));
                const showAllBtn = buttons.find(b => b.textContent.trim().startsWith('Pokaż wszystkie'));
                if (showAllBtn) showAllBtn.click();
            }""")
            await page.wait_for_timeout(1200)

            cal_box = await page.evaluate("""() => {
                const header = Array.from(document.querySelectorAll('*')).find(e => e.textContent.trim() === 'Kalendarz makro');
                if (!header) return null;

                let card = header.parentElement;
                while (
                    card &&
                    card.parentElement &&
                    !card.parentElement.innerText.includes('Strach i chciwość') &&
                    !card.parentElement.innerText.includes('Giełdy: dni bez sesji')
                ) {
                    card = card.parentElement;
                }
                if (!card) return null;

                card.style.zoom = '1.45';
                const rect = card.getBoundingClientRect();
                return { x: rect.x, y: rect.y + window.scrollY, width: rect.width, height: rect.height, text: card.innerText };
            }""")

            if cal_box and cal_box["height"] > 150:
                current_hash = get_hash(cal_box["text"])
                if state.get("calendar_img_hash") != current_hash:
                    await page.screenshot(
                        path="kalendarz.png",
                        clip={
                            "x": max(0, cal_box["x"] - 4),
                            "y": max(0, cal_box["y"] - 4),
                            "width": cal_box["width"] + 8,
                            "height": min(2800, cal_box["height"] + 8)
                        },
                        full_page=True
                    )
                    send_discord_image("📅 Kalendarz Makro (Cały Miesiąc)", "kalendarz.png")
                    state["calendar_img_hash"] = current_hash
        except Exception as e:
            print(f"Błąd Kalendarz: {e}")

        # CZĘŚĆ B: TYLKO WYKRESY + 4 KARTY FORMACJI POD SPODEM
        try:
            wykresy_btn = page.get_by_text("Wykresy", exact=True).first
            if await wykresy_btn.count() > 0:
                await wykresy_btn.click()
                await page.wait_for_timeout(2500)

            for aktywo in OBSERWOWANE_AKTYWA:
                try:
                    btn = page.get_by_text(aktywo, exact=True).first
                    if await btn.count() > 0:
                        await btn.click()
                        await page.wait_for_timeout(1500)

                        chart_info = await page.evaluate("""(assetName) => {
                            const titleEl = Array.from(document.querySelectorAll('*')).find(e =>
                                e.textContent.trim().startsWith(assetName) &&
                                e.getBoundingClientRect().y > 140 &&
                                e.getBoundingClientRect().y < 480 &&
                                e.getBoundingClientRect().x > 190
                            );
                            const bottomCard = Array.from(document.querySelectorAll('*')).find(e => e.textContent.trim() === 'Profil wolumenu');
                            if (!titleEl || !bottomCard) return null;

                            let card = bottomCard.parentElement;
                            while (card && card.parentElement && card.getBoundingClientRect().height < 120) {
                                card = card.parentElement;
                            }

                            const topY = titleEl.getBoundingClientRect().y + window.scrollY - 14;
                            const bottomY = card.getBoundingClientRect().bottom + window.scrollY + 14;
                            const leftX = Math.max(195, titleEl.getBoundingClientRect().x - 14);
                            const rightX = card.getBoundingClientRect().right + 14;

                            return {
                                x: leftX,
                                y: topY,
                                width: rightX - leftX,
                                height: bottomY - topY,
                                text: card.parentElement ? card.parentElement.innerText : ''
                            };
                        }""", aktywo)

                        if chart_info and 380 < chart_info["height"] < 1050:
                            key = f"chart_img_{aktywo}"
                            current_hash = get_hash(chart_info["text"])
                            if state.get(key) != current_hash:
                                filename = f"wykres_{aktywo.replace(' ', '_')}.png"
                                await page.screenshot(
                                    path=filename,
                                    clip={
                                        "x": chart_info["x"],
                                        "y": max(0, chart_info["y"]),
                                        "width": min(1240, chart_info["width"]),
                                        "height": chart_info["height"]
                                    },
                                    full_page=True
                                )
                                send_discord_image(f"📈 {aktywo}", filename)
                                state[key] = current_hash
                except Exception as e:
                    print(f"Błąd wykresu {aktywo}: {e}")
        except Exception as e:
            print(f"Błąd przejścia do Wykresów: {e}")

        save_state(state)
        await browser.close()

if __name__ == "__main__":
    asyncio.run(scrape_capitalflow())
