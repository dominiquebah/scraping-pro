"""rendu — rendu JavaScript optionnel (Playwright + Chromium, sous Tor, durci).

Le navigateur sort par le meme SOCKS5 Tor (--proxy-server). Chromium :
SCRAPER_CHROMIUM, puis celui installe par Playwright
(~/.cache/ms-playwright, ou PLAYWRIGHT_BROWSERS_PATH), puis PATH.

Durcissement (« toutes les extensions » de fuite) :
  - WebRTC : politique `disable_non_proxied_udp` + script d'init qui force
    `iceTransportPolicy: relay` -> aucun candidat host/srflx ;
  - QUIC/HTTP3 desactive (UDP non proxyfiable), prefetch DNS desactive,
    IPv6 desactive, extensions et services de fond coupes (component
    update, sync, domain reliability, safebrowsing, pings) ;
  - persona : UA, langues, fuseau, ecran, mobile/tactile, WebGL, coeurs ;
  - capture des reponses reseau (medias charges en JS) pour `medias`.

Utilise seulement avec --js ; le moteur HTTP normal reste la voie rapide.
"""
from __future__ import annotations

import glob
import json
import os
import random
import shutil

from . import anonsocks, comportement as _comportement


def chromium_disponible() -> str | None:
    env = os.environ.get("SCRAPER_CHROMIUM", "").strip()
    if env and os.path.exists(env):
        return env
    racine = (os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()
              or os.path.expanduser("~/.cache/ms-playwright"))
    motif = os.path.join(racine, "chromium-*", "chrome-linux*", "chrome")
    for p in sorted(glob.glob(motif), reverse=True):
        if os.path.exists(p):
            return p
    for nom in ("chromium", "chromium-browser", "google-chrome"):
        p = shutil.which(nom)
        if p:
            return p
    return None


def playwright_disponible() -> bool:
    try:
        import playwright  # noqa: F401
        return True
    except Exception:
        return False


# Independant de Chromium : construit la liste d'arguments (testable sans lancer).
def arguments_chromium(proxy: tuple[str, int] | None = None) -> list[str]:
    args = [
        "--no-sandbox", "--disable-dev-shm-usage",
        "--disable-blink-features=AutomationControlled",
        # surface de fond / extensions / mises a jour
        "--disable-extensions", "--disable-component-extensions-with-background-pages",
        "--disable-component-update", "--disable-background-networking",
        "--disable-domain-reliability", "--disable-sync", "--metrics-recording-only",
        "--no-first-run", "--no-default-browser-check", "--no-pings",
        "--disable-client-side-phishing-detection", "--safebrowsing-disable-auto-update",
        "--disable-default-apps", "--disable-breakpad",
        # reseau : pas d'UDP hors proxy, pas de DNS prefetch, pas d'IPv6
        "--disable-quic", "--dns-prefetch-disable", "--disable-ipv6",
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        "--disable-features=WebRtcHideLocalIpsWithMdns,Translate,OptimizationHints,"
        "MediaRouter,InterestFeedContentSuggestions,CalculateNativeWinOcclusion",
        "--force-color-profile=srgb",
        "--mute-audio",
    ]
    if proxy:
        args.append("--proxy-server=socks5://%s:%d" % (proxy[0], proxy[1]))
    return args


_DIAGNOSTIC_JS = r"""async () => {
  const out = {
    webdriver: (typeof navigator.webdriver === 'undefined') ? null : navigator.webdriver,
    ua: navigator.userAgent, platform: navigator.platform,
    langues: Array.from(navigator.languages || []), langue: navigator.language,
    coeurs: navigator.hardwareConcurrency || null,
    memoire: (typeof navigator.deviceMemory === 'undefined') ? null : navigator.deviceMemory,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    ecran: [screen.width, screen.height], fenetre: [innerWidth, innerHeight],
    dpr: window.devicePixelRatio, touch: navigator.maxTouchPoints,
    plugins: (navigator.plugins || []).length, vendor: navigator.vendor,
    webgl: null, webrtc: {candidats: 0, erreur: null}
  };
  try {
    const c = document.createElement('canvas');
    const gl = c.getContext('webgl') || c.getContext('experimental-webgl');
    if (gl) {
      const e = gl.getExtension('WEBGL_debug_renderer_info');
      out.webgl = e ? [gl.getParameter(e.UNMASKED_VENDOR_WEBGL), gl.getParameter(e.UNMASKED_RENDERER_WEBGL)]
                    : ['(masque)'];
    }
  } catch (e) {}
  try {
    // IP litterale de test (TEST-NET-1) : aucune resolution DNS declenchee par
    // le diagnostic lui-meme ; le script furtif vide de toute facon iceServers.
    const pc = new RTCPeerConnection({iceServers: [{urls: 'stun:192.0.2.1:3478'}]});
    let n = 0;
    pc.onicecandidate = (ev) => { if (ev.candidate) n++; };
    pc.createDataChannel('d');
    await pc.setLocalDescription(await pc.createOffer());
    await new Promise(r => setTimeout(r, 2500));
    out.webrtc.candidats = n;
    try { await pc.close(); } catch (e) {}
  } catch (e) { out.webrtc.erreur = String(e); }
  return out;
}"""


class Rendu:
    """Contexte Playwright headless durci ; `html(url)` renvoie le DOM apres JS."""

    def __init__(self, profil: dict, timeout_ms: int = 30000,
                 attendre: float = 0.0, attendre_selecteur: str | None = None,
                 derive: bool = True):
        self.profil = profil
        self.persona = (profil or {}).get("persona")
        self.timeout_ms = timeout_ms
        self.attendre = attendre
        self.attendre_selecteur = attendre_selecteur
        self.derive = derive
        self._pw = None
        self._nav = None
        self._ctx = None
        self._page = None
        self._rng = random.Random()
        self.dernier_code = None
        self.reponses: list[dict] = []
        self.medias: list[str] = []

    # -- capture reseau -------------------------------------------------
    def _sur_reponse(self, rep) -> None:
        try:
            url = rep.url
            ctype = (rep.headers.get("content-type") or "").split(";")[0].strip().lower()
            self.reponses.append({"url": url, "type": ctype, "status": rep.status})
            if (ctype.startswith(("image/", "video/", "audio/"))
                    or url.split("?")[0].lower().endswith(
                        (".m3u8", ".mpd", ".mp4", ".webm", ".m3u8", ".mp3", ".ogg",
                         ".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".svg"))):
                if url not in self.medias:
                    self.medias.append(url)
        except Exception:
            pass

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        exe = chromium_disponible()
        if not exe:
            raise RuntimeError("aucun Chromium trouve (SCRAPER_CHROMIUM, playwright install chromium, ou chromium systeme)")
        p = self.persona or {}
        self._pw = sync_playwright().start()
        self._nav = self._pw.chromium.launch(
            executable_path=exe, headless=True,
            args=arguments_chromium(anonsocks.proxy_addr()))
        ctx_kw = dict(
            user_agent=p.get("ua") or self.profil["ua"],
            locale=p.get("langue_js", "fr-FR"),
            viewport=p.get("viewport") or {"width": 1366, "height": 768},
            screen=p.get("ecran") or {"width": 1920, "height": 1080},
            device_scale_factor=float(p.get("dpr", 1)),
            is_mobile=bool(p.get("is_mobile", False)),
            has_touch=bool(p.get("has_touch", False)),
            extra_http_headers={"Accept-Language": p.get("langues", "fr-FR,fr;q=0.9,en;q=0.8")},
        )
        if p.get("fuseau"):
            ctx_kw["timezone_id"] = p["fuseau"]
        if p.get("sec_ch_ua"):
            ctx_kw["extra_http_headers"].update({
                "Sec-CH-UA": p["sec_ch_ua"],
                "Sec-CH-UA-Mobile": p.get("sec_ch_ua_mobile") or "?0",
                "Sec-CH-UA-Platform": p.get("sec_ch_ua_platform") or '"Linux"',
            })
        self._ctx = self._nav.new_context(**ctx_kw)
        self._ctx.add_init_script(_comportement.script_furtif(self.persona))
        self._page = self._ctx.new_page()
        self._page.on("response", self._sur_reponse)
        return self

    def html(self, url: str) -> str:
        page = self._page
        rep = page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)
        # Statut HTTP reel de la navigation (un 429/403 servi en JS doit etre vu
        # par frontiere.blocage, et non suppose 200).
        self.dernier_code = getattr(rep, "status", None) if rep is not None else None
        if self.attendre_selecteur:
            page.wait_for_selector(self.attendre_selecteur, timeout=self.timeout_ms)
        if self.attendre:
            page.wait_for_timeout(int(self.attendre * 1000))
        if self.derive and self.persona:
            _comportement.derive(page, self.persona.get("comportement"), self._rng)
        return page.content()

    def diagnostic(self) -> dict:
        """Empreinte reelle du navigateur (page data:, sans navigation externe)."""
        page = self._page
        page.goto("data:text/html,<html><body>diagnostic</body></html>",
                  wait_until="load", timeout=self.timeout_ms)
        return page.evaluate(_DIAGNOSTIC_JS)

    def __exit__(self, *exc):
        for obj in (self._ctx, self._nav):
            try:
                if obj:
                    obj.close()
            except Exception:
                pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass


def rendre(url: str, profil: dict, timeout_ms: int = 30000,
           attendre: float = 0.0, attendre_selecteur: str | None = None) -> str:
    with Rendu(profil, timeout_ms, attendre, attendre_selecteur) as r:
        return r.html(url)
