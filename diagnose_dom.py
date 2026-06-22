import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError


URL = "https://funcardmaker.thaledric.fr/"
TEMPLATE_NAME = "Old Basic"  # visible text
HEADLESS = False            # mets True si tu veux
SLOWMO_MS = 100             # ralentit un peu les actions pour stabiliser
TIMEOUT_MS = 20000          # timeout par action


def safe_filename(s: str) -> str:
    s = s.strip()
    s = re.sub(r"[\\/:*?\"<>|]+", "_", s)
    s = re.sub(r"\s+", " ", s)
    return s[:120]


def dump_step(page, outdir: Path, name: str):
    name = safe_filename(name)
    # HTML complet
    html = page.content()
    (outdir / f"{name}.html").write_text(html, encoding="utf-8")
    # Screenshot
    page.screenshot(path=str(outdir / f"{name}.png"), full_page=True)


def first_visible(locator):
    # prend le premier élément visible dans une liste
    for i in range(locator.count()):
        el = locator.nth(i)
        try:
            if el.is_visible():
                return el
        except Exception:
            pass
    return locator.first


def click_menu_item(page, label: str):
    # menu gauche (items visibles)
    # on clique un lien (a) dont le texte correspond
    menu = page.locator("nav#fcm-menu, nav.fcm-menu").first
    # fallback: cliquer directement dans la page si nav pas détecté
    target = menu.get_by_text(label, exact=False) if menu.count() else page.get_by_text(label, exact=False)
    first_visible(target).click(timeout=TIMEOUT_MS)


def collect_background_dom(page):
    """
    On collecte :
    - les 3 blocs selectors (base / capabox / capaboxborder)
    - les inputs hidden associés
    - la liste des boutons data-value et leur title
    """
    data = {}

    # Le panel fond de carte (oldbasicbackground) visible
    panel = page.locator("section.fcm-panel.active").filter(has_text="Le fond de carte").first

    # IDs les plus probables (à confirmer par dump)
    candidates = [
        ("base_selector", "#fcm-background-base-selector"),
        ("capabox_selector", "#fcm-background-capabox-selector"),
        ("capaboxborder_selector", "#fcm-background-capaboxborder-selector"),
        ("base_grid", "#fcm-background-base-grid"),
        ("capabox_grid", "#fcm-background-capabox-grid"),
        ("capaboxborder_grid", "#fcm-background-capaboxborder-grid"),
        ("field_base", "#fcm-field-background-base"),
        ("field_capabox", "#fcm-field-background-capabox"),
        ("field_capaboxborder", "#fcm-field-background-capaboxborder"),
    ]

    # Sauvegarde outerHTML pour chaque cible si elle existe
    for key, css in candidates:
        loc = page.locator(css)
        if loc.count():
            try:
                data[key] = loc.first.evaluate("el => el.outerHTML")
            except Exception as e:
                data[key] = f"[ERR] outerHTML failed: {e}"
        else:
            data[key] = None

    # Découverte “smart”: tous les inputs hidden liés au background
    # (au cas où les IDs diffèrent)
    try:
        hidden_inputs = page.locator("input[type='hidden'][id^='fcm-field-background']")
        inputs_list = []
        for i in range(hidden_inputs.count()):
            el = hidden_inputs.nth(i)
            inputs_list.append({
                "id": el.get_attribute("id"),
                "name": el.get_attribute("name"),
                "value": el.get_attribute("value"),
                "outerHTML": el.evaluate("e => e.outerHTML"),
            })
        data["all_hidden_background_fields"] = inputs_list
    except Exception as e:
        data["all_hidden_background_fields"] = f"[ERR] {e}"

    # Découverte “smart”: tous les grids/background selector inner
    try:
        selector_inners = page.locator("div.fcm-selector-inner[id*='background']")
        inners = []
        for i in range(selector_inners.count()):
            el = selector_inners.nth(i)
            inners.append({
                "id": el.get_attribute("id"),
                "outerHTML": el.evaluate("e => e.outerHTML")[:30000],  # limite pour éviter des dumps énormes
            })
        data["all_selector_inners_background"] = inners
    except Exception as e:
        data["all_selector_inners_background"] = f"[ERR] {e}"

    # Liste des boutons couleurs data-value présents dans le panel
    try:
        btns = panel.locator("button.fcm-selector-button")
        btn_list = []
        for i in range(btns.count()):
            b = btns.nth(i)
            btn_list.append({
                "data_value": b.get_attribute("data-value"),
                "title": b.get_attribute("title"),
                "class": b.get_attribute("class"),
                "outerHTML": b.evaluate("e => e.outerHTML"),
            })
        data["buttons_in_background_panel"] = btn_list
    except Exception as e:
        data["buttons_in_background_panel"] = f"[ERR] {e}"

    return data


def main():
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    outdir = Path("logs") / f"dom_dump_{ts}"
    outdir.mkdir(parents=True, exist_ok=True)

    console_log = []
    failed_requests = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=HEADLESS, slow_mo=SLOWMO_MS)
        context = browser.new_context()
        page = context.new_page()
        page.set_default_timeout(TIMEOUT_MS)

        page.on("console", lambda msg: console_log.append(f"[{msg.type}] {msg.text}"))
        page.on("requestfailed", lambda req: failed_requests.append(f"{req.method} {req.url} -> {req.failure}"))

        page.goto(URL, wait_until="domcontentloaded")
        dump_step(page, outdir, "00_home")

        # Clique "Nouvelle carte" sans strict mode (il y a parfois 2 matches)
        # On privilégie l'élément header/menu
        try:
            # Header contient "Nouvelle carte"
            header = page.locator("header, #fcm-header").first
            link = header.get_by_text("Nouvelle carte", exact=False)
            first_visible(link).click()
        except Exception:
            # fallback global
            page.get_by_text("Nouvelle carte", exact=False).first.click()

        page.wait_for_load_state("domcontentloaded")
        dump_step(page, outdir, "01_after_new_card")

        # Sélection template
        # On cible la zone template (section active) puis texte du template
        try:
            tpl_panel = page.locator("section.fcm-panel.active").filter(has_text="Choisissez votre template").first
            tpl_panel.get_by_text(TEMPLATE_NAME, exact=False).click()
        except Exception:
            page.get_by_text(TEMPLATE_NAME, exact=False).first.click()

        # Attendre que le menu “Fond de carte” soit cliquable
        time.sleep(0.5)
        dump_step(page, outdir, "02_template_selected")

        # Aller sur “Fond de carte”
        click_menu_item(page, "Fond de carte")
        time.sleep(0.5)
        dump_step(page, outdir, "03_background_panel")

        # Collecte DOM spécifique
        dom_data = collect_background_dom(page)
        (outdir / "dom_selectors.json").write_text(json.dumps(dom_data, indent=2, ensure_ascii=False), encoding="utf-8")

        # On tente un clic couleur simple sur BASE: choisir Blanc (data-value='w') si trouvé
        # puis re-dump pour voir si l'input hidden a changé
        try:
            base_grid = page.locator("#fcm-background-base-grid")
            if base_grid.count():
                btn_w = base_grid.locator("button.fcm-selector-button[data-value='w']").first
                btn_w.scroll_into_view_if_needed()
                btn_w.click()
                time.sleep(0.4)
        except Exception:
            pass

        dump_step(page, outdir, "04_after_click_base_w")

        dom_data2 = collect_background_dom(page)
        (outdir / "dom_selectors_after_click.json").write_text(json.dumps(dom_data2, indent=2, ensure_ascii=False), encoding="utf-8")

        # logs console + network failures
        (outdir / "console.log").write_text("\n".join(console_log), encoding="utf-8")
        (outdir / "network_failed.log").write_text("\n".join(failed_requests), encoding="utf-8")

        context.close()
        browser.close()

    print(f"[OK] Dump créé dans: {outdir}")


if __name__ == "__main__":
    main()
