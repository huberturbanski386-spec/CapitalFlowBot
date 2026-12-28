import asyncio
import hashlib
import json
import os
import re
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

def send_discord_embed(title, description, color=3447003):
    if not DISCORD_WEBHOOK_URL:
        return
    embed = {
        "title": title,
        "description": description[:3950],
        "color": color,
        "footer": {"text": "CapitalFlowAI Live • Aktualizacja"}
    }
    requests.post(DISCORD_WEBHOOK_URL, json={"embeds": [embed]})

def format_calendar_text(raw_text):
    text = re.sub(r"Kalendarz makro.*?(pon\.|wt\.|śr\.|czw\.|pt\.|sob\.|niedz\.)", r"\1", raw_text)
    text = text.split("Obserwacja, nie prognoza")[0]
    text = re.sub(r"([a-ząćęłńóśźż])([A-ZĄĆĘŁŃÓŚŹŻ])", r"\1\n\2", text)
    text = re.sub(r"(\d{1,2}:\d{2})([A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż])", r"\1 — **\2**", text)
    text = re.sub(r"\s*(pon\.|wt\.|śr\.|czw\.|pt\.|sob\.|niedz\.),\s*(\d{1,2}\s+[a-ząćęłńóśźż]+)", r"\n\n📅 **\1, \2**\n", text)
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    return "\n".join(lines)

async def scrape_capitalflow():
    state = load_state()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 1200})

        await page.route("**/*.{png,jpg,jpeg,gif,svg,woff,woff2}", lambda route: route.abort())

        await page.goto(URL, wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(2500)

        # 1. INSIDERZY SPÓŁEK USA
        try:
            full_text = await page.locator("body").inner_text()
            lines = [l.strip() for l in full_text.split("\n") if l.strip()]
            for i, line in enumerate(lines):
                if "Insiderzy spółek USA" in line:
                    clean_insider = [l for l in lines[i:i+28] if "Dzień = data zgłoszenia" not in l]
                    insider_block = "\n".join(clean_insider)
                    insider_hash = get_hash(insider_block)
                    if state.get("insider_hash") != insider_hash:
                        send_discord_embed(
                            title="📊 Insiderzy spółek USA",
                            description=f"```\n{insider_block}\n```",
                            color=3066993
                        )
                        state["insider_hash"] = insider_hash
                    break
        except Exception as e:
            print(f"Błąd Insiderzy: {e}")

        # 2. WYKRESY I FORMACJE POD WEJŚCIA
        ignore_phrases = ("×", "Historia cen jest tu za krótka", "To opis wykresu", "Świece pokazują kontrakt")
        keywords = (
            "Trójkąt", "Klin", "Kanał", "Flaga", "RGR", "głowa z ramionami",
            "Podwójne", "Wybicie", "Strefy zgodności", "Profil wolumenu"
        )

        for aktywo in OBSERWOWANE_AKTYWA:
            try:
                btn = page.get_by_text(aktywo, exact=True).first
                if await btn.count() > 0:
                    await btn.click()
                    await page.wait_for_timeout(900)

                    page_text = await page.locator("body").inner_text()
                    lines = [l.strip() for l in page_text.split("\n") if l.strip()]

                    clean_cards = []
                    used_indices = set()

                    for i, line in enumerate(lines):
                        if i in used_indices or any(p in line for p in ignore_phrases):
                            continue
                        if any(k.lower() in line.lower() for k in keywords):
                            card = f"**• {line}**"
                            if i + 1 < len(lines) and not any(p in lines[i + 1] for p in ignore_phrases):
                                card += f"\n  _{lines[i + 1]}_"
                                used_indices.add(i + 1)
                            if card not in clean_cards:
                                clean_cards.append(card)

                    if clean_cards:
                        formations_text = "\n\n".join(clean_cards[:6])
                        key = f"chart_{aktywo}"
                        current_hash = get_hash(formations_text)
                        if state.get(key) != current_hash:
                            send_discord_embed(
                                title=f"📈 Formacje i sygnały: {aktywo}",
                                description=formations_text,
                                color=15844367
                            )
                            state[key] = current_hash
            except Exception as e:
                print(f"Błąd {aktywo}: {e}")

        # 3. KALENDARZ MAKRO (CAŁY MIESIĄC)
        try:
            clicked_month = await page.evaluate("""() => {
                const buttons = Array.from(document.querySelectorAll('button, [role="button"], span, div'));
                const monthBtn = buttons.find(el => el.textContent.trim() === 'Miesiąc');
                if (monthBtn) {
                    monthBtn.click();
                    return true;
                }
                return false;
            }""")
            if clicked_month:
                await page.wait_for_timeout(1200)

            cal_text = await page.evaluate("""() => {
                const headers = Array.from(document.querySelectorAll('*')).filter(el => el.textContent.includes('Kalendarz makro'));
                if (!headers.length) return '';
                let container = headers[headers.length - 1].parentElement;
                for (let i = 0; i < 5; i++) {
                    if (container && container.parentElement && container.innerText.length < 500) {
                        container = container.parentElement;
                    }
                }
                return container ? container.innerText : '';
            }""")

            if cal_text:
                formatted_cal = format_calendar_text(cal_text)
                cal_hash = get_hash(formatted_cal)

                if state.get("calendar_month_hash") != cal_hash:
                    send_discord_embed(
                        title="📅 Kalendarz Makro (Cały Miesiąc)",
                        description=formatted_cal,
                        color=10181046
                    )
                    state["calendar_month_hash"] = cal_hash
        except Exception as e:
            print(f"Błąd Kalendarz: {e}")

        save_state(state)
        await browser.close()

if __name__ == "__main__":
    asyncio.run(scrape_capitalflow())
