"""personas — profils de navigation coherents pour le mode fantome.

Un persona est un ensemble COHERENT d'indices de navigateur : User-Agent,
client hints, plateforme, langues, fuseau, ecran, WebGL, comportement. Une
empreinte constante est une signature ; varier de facon coherente la rend
banale. Ce n'est ni une identite reelle ni l'usurpation d'une personne :
c'est la variabilite qu'un utilisateur ordinaire produit naturellement.

Familles : `humain` (genres homme, femme, enfant) et `ia` (assistant
automatise, rythme cadence). `resoudre(style)` accepte un nom exact, une
famille, un genre, un materiel, ou `fantome`/`aleatoire` (tirage au sort).
"""
from __future__ import annotations

import random

_HDR_FR = "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7"
_HDR_EN = "en-US,en;q=0.9,fr;q=0.4"
_HDR_ENGB = "en-GB,en;q=0.9"

# User-Agent et client hints sont accordes a `impersonate` (empreinte TLS de
# curl_cffi) et a `navigateur`. Firefox/Safari n'emettent pas de Sec-CH-UA.
_UA = {
    "chrome154_win": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36"),
    "chrome154_mac": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36"),
    "chrome154_linux": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36"),
    "chrome131_android": ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"),
    "chrome131_tablette": ("Mozilla/5.0 (Linux; Android 14; SM-X710) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "edge101_win": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/101.0.4951.67 Safari/537.36 Edg/101.0.1210.53"),
    "firefox135_linux": "Mozilla/5.0 (X11; Linux x86_64; rv:135.0) Gecko/20100101 Firefox/135.0",
    "firefox153_win": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:153.0) Gecko/20100101 Firefox/153.0",
    "safari184_mac": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
                      "(KHTML, like Gecko) Version/18.4 Safari/605.1.15"),
}

_CH = {
    "chrome154_win": ('"Chromium";v="154", "Google Chrome";v="154", "Not.A/Brand";v="24"',
                      '"Windows"', "?0"),
    "chrome154_mac": ('"Chromium";v="154", "Google Chrome";v="154", "Not.A/Brand";v="24"',
                      '"macOS"', "?0"),
    "chrome154_linux": ('"Chromium";v="154", "Google Chrome";v="154", "Not.A/Brand";v="24"',
                        '"Linux"', "?0"),
    "chrome131_android": ('"Chromium";v="131", "Google Chrome";v="131", "Not.A/Brand";v="24"',
                          '"Android"', "?1"),
    "chrome131_tablette": ('"Chromium";v="131", "Google Chrome";v="131", "Not.A/Brand";v="24"',
                           '"Android"', "?0"),
    "edge101_win": ('" Not A;Brand";v="99", "Chromium";v="101", "Microsoft Edge";v="101"',
                    '"Windows"', "?0"),
}

# Comportement de lecture : pauses log-normales (mediane + sigma), pauses
# longues occasionnelles, rafales de 1..n pages, defilement, cadence clavier.
def _c(pause=2.4, sigma=0.45, pl_prob=0.07, pl=(5.0, 14.0), rafale=(1, 3),
       pause_rafale=(0.4, 1.2), scroll=True, dactylo=4.8):
    return {"pause_mediane": pause, "pause_sigma": sigma, "pause_longue_prob": pl_prob,
            "pause_longue_s": list(pl), "rafale": list(rafale),
            "pause_rafale_s": list(pause_rafale), "scroll": scroll, "dactylo_cps": dactylo}


def _p(nom, famille, genre, description, ua, impersonate, *, systeme, materiel,
       langues, locale, fuseau, viewport, ecran, dpr=1, is_mobile=False,
       has_touch=False, coeurs=8, memoire=8, webgl=None, plateforme="Win32",
       comportement=None, js_equivalent=None, sec_ch=None) -> dict:
    ch = _CH.get(sec_ch) if sec_ch else None
    w, h = viewport
    ew, eh = ecran
    return {
        "nom": nom, "famille": famille, "genre": genre, "description": description,
        "navigateur": ("edge" if "Edg/" in ua else "firefox" if "Firefox/" in ua
                       else "safari" if "Safari/" in ua and "Chrome/" not in ua else "chrome"),
        "systeme": systeme, "materiel": materiel, "impersonate": impersonate,
        "ua": ua, "sec_ch_ua": ch[0] if ch else "", "sec_ch_ua_platform": ch[1] if ch else "",
        "sec_ch_ua_mobile": ch[2] if ch else "",
        "langues": langues, "langue_js": locale, "fuseau": fuseau,
        "viewport": {"width": w, "height": h}, "ecran": {"width": ew, "height": eh},
        "dpr": dpr, "is_mobile": is_mobile, "has_touch": has_touch,
        "coeurs": coeurs, "memoire_go": memoire,
        "webgl": webgl or {"vendor": "Google Inc. (Intel)",
                           "renderer": "ANGLE (Intel, Intel(R) UHD Graphics 630 Direct3D11 vs_5_0 ps_5_0, D3D11)"},
        "plateforme_js": plateforme, "comportement": comportement or _c(),
        "js_equivalent": js_equivalent,
    }


def _catalogue() -> list[dict]:
    h = "human"
    return [
        _p("homme-chrome-windows", "humain", "homme",
           "Bureau Windows 11, Chrome, francais, grand ecran",
           _UA["chrome154_win"], "chrome154", systeme="Windows", materiel="desktop",
           langues=_HDR_FR, locale="fr-FR", fuseau="Europe/Paris",
           viewport=(1366, 768), ecran=(1920, 1080), coeurs=8, memoire=8,
           sec_ch="chrome154_win",
           webgl={"vendor": "Google Inc. (Intel)",
                  "renderer": "ANGLE (Intel, Intel(R) UHD Graphics 630 Direct3D11 vs_5_0 ps_5_0, D3D11)"},
           comportement=_c(pause=2.5, sigma=0.45)),

        _p("femme-chrome-macos", "humain", "femme",
           "MacBook, Chrome, francais, ecran Retina",
           _UA["chrome154_mac"], "chrome154", systeme="macOS", materiel="desktop",
           langues=_HDR_FR, locale="fr-FR", fuseau="Europe/Paris",
           viewport=(1440, 900), ecran=(1512, 982), dpr=2, coeurs=8, memoire=8,
           plateforme="MacIntel", sec_ch="chrome154_mac",
           webgl={"vendor": "Google Inc. (Apple)",
                  "renderer": "ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)"},
           comportement=_c(pause=3.1, sigma=0.5, pause_rafale=(0.6, 1.6))),

        _p("homme-edge-windows", "humain", "homme",
           "Bureau Windows, Edge, francais",
           _UA["edge101_win"], "edge101", systeme="Windows", materiel="desktop",
           langues=_HDR_FR, locale="fr-FR", fuseau="Europe/Paris",
           viewport=(1536, 864), ecran=(1920, 1080), coeurs=4, memoire=8,
           sec_ch="edge101_win", comportement=_c(pause=2.2, sigma=0.4)),

        _p("femme-firefox-linux", "humain", "femme",
           "Portable Linux, Firefox, francais (HTTP seulement en JS)",
           _UA["firefox135_linux"], "firefox135", systeme="Linux", materiel="desktop",
           langues=_HDR_FR, locale="fr-FR", fuseau="Europe/Paris",
           viewport=(1366, 768), ecran=(1920, 1080), coeurs=4, memoire=8,
           plateforme="Linux x86_64",
           webgl={"vendor": "Mozilla", "renderer": "Mozilla"},
           comportement=_c(pause=2.8, sigma=0.5), js_equivalent="femme-chrome-macos"),

        _p("homme-firefox-windows", "humain", "homme",
           "Bureau Windows, Firefox, anglais (USA, New York)",
           _UA["firefox153_win"], "firefox153", systeme="Windows", materiel="desktop",
           langues=_HDR_EN, locale="en-US", fuseau="America/New_York",
           viewport=(1920, 1080), ecran=(1920, 1080), coeurs=12, memoire=8,
           comportement=_c(pause=2.0, sigma=0.4, rafale=(2, 4)),
           js_equivalent="homme-chrome-windows"),

        _p("femme-safari-macos", "humain", "femme",
           "Mac, Safari, francais (HTTP seulement en JS)",
           _UA["safari184_mac"], "safari184", systeme="macOS", materiel="desktop",
           langues=_HDR_FR, locale="fr-FR", fuseau="Europe/Paris",
           viewport=(1280, 800), ecran=(1440, 900), dpr=2, coeurs=8, memoire=8,
           plateforme="MacIntel",
           webgl={"vendor": "Apple Inc.", "renderer": "Apple GPU"},
           comportement=_c(pause=3.4, sigma=0.55, pl_prob=0.1),
           js_equivalent="femme-chrome-macos"),

        _p("mobile-homme-android", "humain", "homme",
           "Smartphone Android, Chrome mobile, francais",
           _UA["chrome131_android"], "chrome131_android", systeme="Android", materiel="mobile",
           langues=_HDR_FR, locale="fr-FR", fuseau="Europe/Paris",
           viewport=(412, 915), ecran=(412, 915), dpr=2.625, is_mobile=True, has_touch=True,
           coeurs=8, memoire=8, plateforme="Linux armv8l", sec_ch="chrome131_android",
           webgl={"vendor": "Qualcomm", "renderer": "Adreno (TM) 730"},
           comportement=_c(pause=1.8, sigma=0.5, pl_prob=0.05, scroll=True, dactylo=3.2)),

        _p("mobile-femme-android", "humain", "femme",
           "Smartphone Android, Chrome mobile, anglais (UK)",
           _UA["chrome131_android"], "chrome131_android", systeme="Android", materiel="mobile",
           langues=_HDR_ENGB, locale="en-GB", fuseau="Europe/London",
           viewport=(393, 873), ecran=(393, 873), dpr=2.75, is_mobile=True, has_touch=True,
           coeurs=8, memoire=4, plateforme="Linux armv8l", sec_ch="chrome131_android",
           webgl={"vendor": "ARM", "renderer": "Mali-G78 MP14"},
           comportement=_c(pause=2.2, sigma=0.55, scroll=True, dactylo=3.6)),

        _p("enfant-android", "humain", "enfant",
           "Telephone Android familial, Chrome, francais, ecran petit, visites courtes",
           _UA["chrome131_android"], "chrome131_android", systeme="Android", materiel="mobile",
           langues=_HDR_FR, locale="fr-FR", fuseau="Europe/Paris",
           viewport=(360, 780), ecran=(360, 780), dpr=2.0, is_mobile=True, has_touch=True,
           coeurs=4, memoire=4, plateforme="Linux armv8l", sec_ch="chrome131_android",
           webgl={"vendor": "Qualcomm", "renderer": "Adreno (TM) 610"},
           comportement=_c(pause=1.2, sigma=0.35, pl_prob=0.02, pl=(3.0, 7.0),
                           rafale=(1, 2), pause_rafale=(0.8, 2.0), scroll=True, dactylo=2.4)),

        _p("enfant-tablette", "humain", "enfant",
           "Tablette Android a la maison, Chrome, francais, reseau lent",
           _UA["chrome131_tablette"], "chrome131_android", systeme="Android", materiel="tablette",
           langues=_HDR_FR, locale="fr-FR", fuseau="Europe/Paris",
           viewport=(800, 1280), ecran=(800, 1280), dpr=2.0, is_mobile=False, has_touch=True,
           coeurs=4, memoire=4, plateforme="Linux armv8l", sec_ch="chrome131_tablette",
           webgl={"vendor": "ARM", "renderer": "Mali-G57 MC5"},
           comportement=_c(pause=1.6, sigma=0.4, pl_prob=0.03, rafale=(1, 2),
                           pause_rafale=(0.6, 1.5), scroll=True, dactylo=2.0),
           js_equivalent="enfant-android"),

        _p("ia-assistant", "ia", "neutre",
           "Assistant automatise : Chrome Linux, anglais, UTC, rythme cadence, sans defilement",
           _UA["chrome154_linux"], "chrome154", systeme="Linux", materiel="desktop",
           langues=_HDR_EN, locale="en-US", fuseau="UTC",
           viewport=(1280, 720), ecran=(1280, 720), coeurs=4, memoire=4,
           plateforme="Linux x86_64", sec_ch="chrome154_linux",
           webgl={"vendor": "Google Inc. (Google)",
                  "renderer": "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)), SwiftShader driver)"},
           comportement=_c(pause=1.0, sigma=0.12, pl_prob=0.0, rafale=(1, 1),
                           pause_rafale=(0.3, 0.6), scroll=False, dactylo=0.0)),
    ]


_CACHE: list[dict] | None = None


def tous() -> list[dict]:
    global _CACHE
    if _CACHE is None:
        _CACHE = _catalogue()
    return _CACHE


def noms() -> list[str]:
    return [p["nom"] for p in tous()]


def obtenir(nom: str) -> dict:
    for p in tous():
        if p["nom"] == nom:
            return p
    raise KeyError("persona inconnu: %r (connus: %s)" % (nom, ", ".join(noms())))


def _filtre(**crit):
    out = [p for p in tous() if all(p.get(k) == v for k, v in crit.items())]
    return out


def tirer(graine: int | None = None, **crit) -> dict:
    """Tire un persona au hasard (optionnellement dans un sous-ensemble)."""
    rng = random.Random(graine)
    pool = _filtre(**crit) if crit else list(tous())
    if not pool:
        raise KeyError("aucun persona pour %r" % (crit,))
    return rng.choice(pool)


_ALIAS = {"fantome": None, "aleatoire": None, "random": None,
          "humain": {"famille": "humain"}, "ia": {"famille": "ia"},
          "homme": {"genre": "homme"}, "femme": {"genre": "femme"},
          "enfant": {"genre": "enfant"}, "mobile": {"materiel": "mobile"},
          "desktop": {"materiel": "desktop"}, "tablette": {"materiel": "tablette"}}


def resoudre(style: str | None, graine: int | None = None) -> dict | None:
    """Nom exact, alias de famille/genre/materiel, ou fantome -> un persona."""
    if style is None or style == "":
        return None
    s = style.strip().lower()
    if s in noms():
        return obtenir(s)
    if s == "neutre":
        return obtenir("ia-assistant")
    if s in _ALIAS:
        crit = _ALIAS[s]
        return tirer(graine) if crit is None else tirer(graine, **crit)
    raise KeyError("style inconnu: %r — %s" % (style, ", ".join(noms() + list(_ALIAS))))


def coherence(p: dict) -> tuple[bool, list[str]]:
    """Controle qu'un persona ne se contredit pas (UA, CH, ecran, fuseau...)."""
    m = []
    nav = p.get("navigateur")
    if nav not in ("chrome", "edge", "firefox", "safari"):
        m.append("navigateur %r" % nav)
    if nav in ("chrome", "edge") and not p.get("sec_ch_ua"):
        m.append("client hints absents pour %s" % nav)
    if nav in ("firefox", "safari") and p.get("sec_ch_ua"):
        m.append("client hints presents pour %s" % nav)
    if not p.get("ua", "").split(" ")[0].startswith("Mozilla/"):
        m.append("UA inattendu")
    if nav == "firefox" and "Firefox/" not in p.get("ua", ""):
        m.append("UA sans Firefox")
    if nav == "safari" and ("Safari/" not in p.get("ua", "") or "Chrome/" in p.get("ua", "")):
        m.append("UA non Safari")
    if nav == "edge" and "Edg/" not in p.get("ua", ""):
        m.append("UA sans Edg")
    if nav == "chrome" and "Chrome/" not in p.get("ua", ""):
        m.append("UA sans Chrome")
    if not p.get("impersonate", "").startswith(nav):
        m.append("impersonate %r incoherent avec %s" % (p.get("impersonate"), nav))
    materiel = p.get("materiel")
    if materiel in ("mobile", "tablette"):
        if not p.get("is_mobile") and materiel == "mobile":
            m.append("mobile sans is_mobile")
        if "Android" not in p.get("ua", ""):
            m.append("UA mobile non Android")
        if p.get("sec_ch_ua_mobile") != ("?1" if materiel == "mobile" else "?0"):
            m.append("Sec-CH-UA-Mobile incoherent")
    else:
        if p.get("is_mobile"):
            m.append("desktop marque mobile")
        if p.get("sec_ch_ua_mobile") not in ("", "?0"):
            m.append("Sec-CH-UA-Mobile incoherent")
    if p.get("fuseau") not in ("Europe/Paris", "Europe/London", "America/New_York", "UTC"):
        m.append("fuseau %r" % p.get("fuseau"))
    vp, ec = p.get("viewport") or {}, p.get("ecran") or {}
    if vp.get("width", 0) < 320 or vp.get("height", 0) < 480:
        m.append("viewport trop petit")
    if vp.get("width", 0) > ec.get("width", 0) or vp.get("height", 0) > ec.get("height", 0):
        m.append("viewport > ecran")
    if p.get("coeurs") not in (2, 4, 6, 8, 12, 16):
        m.append("coeurs %r" % p.get("coeurs"))
    if p.get("memoire_go") not in (2, 4, 8):
        m.append("memoire %r" % p.get("memoire_go"))
    c = p.get("comportement") or {}
    if c.get("pause_mediane", 0) <= 0 or c.get("pause_sigma", 0) <= 0:
        m.append("comportement invalide")
    return (not m), m


def pour_js(p: dict | None) -> tuple[dict | None, str]:
    """Renvoie (persona utilisable par Chromium, note). Chromium est le seul
    moteur JS installe : un persona Firefox/Safari est bascule sur son
    equivalent Chromium (meme genre) le temps du rendu."""
    if p is None:
        return None, ""
    if p.get("navigateur") in ("chrome", "edge"):
        return p, ""
    eq = p.get("js_equivalent")
    if eq:
        try:
            return obtenir(eq), "persona %s -> %s pour le rendu JS (Chromium seul)" % (
                p["nom"], eq)
        except KeyError:
            pass
    return None, "persona %s sans equivalent Chromium" % p.get("nom")
