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


def send_discord_embed(title, description, color=3447003):
    if not DISCORD_WEBHOOK_URL:
        print("Brak DISCORD_WEBHOOK_URL!")
        return
    embed = {
        "title": title,
        "description": description[:4000],
        "color": color,
        "footer": {"text": "CapitalFlowAI Live Monitor"}
    }
    requests.post(DISCORD_WEBHOOK_URL, json={"embeds": [embed]})


async def scrape_capitalflow():
    state = load_state()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()

        await page.goto(URL, wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(4000)

        # 1. INSIDERZY USA
        try:
            insider_section = page.locator("text=Insiderzy spółek USA").locator("..").locator("..")
            if await insider_section.count() > 0:
                insider_text = await insider_section.first.inner_text()
                insider_hash = get_hash(insider_text)
                if state.get("insider_hash") != insider_hash:
                    lines = [line.strip() for line in insider_text.split("\n") if line.strip()]
                    send_discord_embed(
                        title="📊 Nowe dane: Insiderzy spółek USA",
                        description=f"```\n{chr(10).join(lines[:18])}\n```",
                        color=3066993
                    )
                    state["insider_hash"] = insider_hash
        except Exception as e:
            print(f"Błąd Insiderzy: {e}")

        # 2. WYKRESY I FORMACJE
        for aktywo in OBSERWOWANE_AKTYWA:
            try:
                btn = page.get_by_text(aktywo, exact=True).first
                if await btn.count() > 0:
                    await btn.click()
                    await page.wait_for_timeout(1500)

                    page_text = await page.locator("body").inner_text()
                    relevant_lines = []
                    keywords = ["Trójkąt", "Klin", "Kanał", "Flaga", "RGR", "Podwójne", "Wybicie", "Strefy zgodności", "Profil wolumenu"]

                    lines = [l.strip() for l in page_text.split("\n") if l.strip()]
                    for i, line in enumerate(lines):
                        if any(k.lower() in line.lower() for k in keywords):
                            chunk = " | ".join(lines[i:i+3])
                            if chunk not in relevant_lines:
                                relevant_lines.append(chunk)

                    if relevant_lines:
                        formations_text = "\n".join(relevant_lines[:8])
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

        # 3. KALENDARZ MAKRO
        try:
            cal_header = page.locator("text=Kalendarz").first
            if await cal_header.count() > 0:
                cal_container = cal_header.locator("..").locator("..")
                cal_text = await cal_container.inner_text()
                cal_hash = get_hash(cal_text)
                if state.get("calendar_hash") != cal_hash:
                    lines = [l.strip() for l in cal_text.split("\n") if l.strip()]
                    send_discord_embed(
                        title="📅 Aktualizacja Kalendarza Makro",
                        description="\n".join(lines[:35]),
                        color=10181046
                    )
                    state["calendar_hash"] = cal_hash
        except Exception as e:
            print(f"Błąd Kalendarz: {e}")

        save_state(state)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(scrape_capitalflow())
