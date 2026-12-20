"""comportement — rythme fantome, script furtif JS, derive de lecture.

Trois briques du mode fantome :
  - `LimiteurFantome` : delais log-normaux (mediane du persona), rafales
    courtes suivies de pauses plus longues, pauses longues occasionnelles.
    Un intervalle constant est une signature ; un rythme irregulier ne l'est
    pas. Un plancher absolu (`plancher`) reste toujours respecte ;
  - `script_furtif(persona)` : script d'init injecte avant toute page dans
    Chromium (webdriver, langues, plateforme, coeurs/memoire, WebGL, WebRTC
    force en `relay` donc aucun candidat hors proxy) ;
  - `derive(page, comportement, rng)` : defilement doux et pauses courtes.
"""
from __future__ import annotations

import json
import math
import random
import time
from urllib.parse import urlsplit

from .politesse import Limiteur


class LimiteurFantome(Limiteur):
    """Limiteur a rythme irregulier (log-normal + rafales + pauses longues)."""

    def __init__(self, comportement: dict | None = None, plancher: float = 0.3,
                 delai: float = 1.5, jitter: float = 0.5, rng: random.Random | None = None,
                 max_refus: int = 3, sleep=time.sleep, clock=time.monotonic):
        super().__init__(delai=max(0.0, float(plancher)), jitter=jitter,
                         max_refus=max_refus, sleep=sleep, clock=clock)
        c = comportement or {}
        self.mediane = float(c.get("pause_mediane", 2.2))
        self.sigma = float(c.get("pause_sigma", 0.45))
        self.pl_prob = float(c.get("pause_longue_prob", 0.06))
        pl = c.get("pause_longue_s") or [5.0, 14.0]
        self.pl = (float(pl[0]), float(pl[1]))
        raf = c.get("rafale") or [1, 3]
        self.rafale = (max(1, int(raf[0])), max(1, int(raf[1])))
        pr = c.get("pause_rafale_s") or [0.4, 1.2]
        self.pause_rafale = (float(pr[0]), float(pr[1]))
        self.plancher = max(0.0, float(plancher))
        self._rng = rng or random.Random()
        self._compte: dict[str, int] = {}

    def intervalle(self, host: str) -> float:
        """Delai tire pour une prochaine requete vers `host`."""
        n = self._compte.get(host, 0)
        self._compte[host] = n + 1
        t = self._rng.randint(self.rafale[0], self.rafale[1])
        if n % t != 0:
            # dans la rafale : pause courte, jamais sous le plancher
            return max(self.plancher, self._rng.uniform(*self.pause_rafale))
        m = max(self.mediane, self.plancher, 0.05)
        v = max(self.plancher, self._rng.lognormvariate(math.log(m), self.sigma))
        if self._rng.random() < self.pl_prob:
            v += self._rng.uniform(*self.pl)
        return v

    def avant(self, url: str, delai_robots: float | None = None) -> bool:
        host = urlsplit(url).hostname or ""
        if host in self.suspendus:
            return False
        intervalle = self.intervalle(host)
        if delai_robots:
            intervalle = max(intervalle, float(delai_robots))
        dernier = self._dernier.get(host)
        if dernier is not None:
            reste = intervalle - (self._clock() - dernier)
            if reste > 0:
                self._attendre(reste)
        self._dernier[host] = self._clock()
        return True


_SCRIPT = r"""(() => {
  const cfg = __CFG__;
  const def = (obj, prop, val) => { try { Object.defineProperty(obj, prop, {get: () => val, configurable: true}); } catch (e) {} };
  try { delete Navigator.prototype.webdriver; } catch (e) {}
  def(Navigator.prototype, 'webdriver', undefined);
  def(Navigator.prototype, 'languages', cfg.langues);
  def(Navigator.prototype, 'language', cfg.langues[0]);
  def(Navigator.prototype, 'platform', cfg.plateforme);
  def(Navigator.prototype, 'hardwareConcurrency', cfg.coeurs);
  def(Navigator.prototype, 'deviceMemory', cfg.memoire);
  def(Navigator.prototype, 'maxTouchPoints', cfg.touch ? 5 : 0);
  def(Navigator.prototype, 'vendor', cfg.vendor);
  def(Navigator.prototype, 'doNotTrack', null);
  const patchGL = (proto) => {
    if (!proto) return;
    const orig = proto.getParameter;
    proto.getParameter = function (p) {
      if (p === 37445) return cfg.webgl[0];
      if (p === 37446) return cfg.webgl[1];
      return orig.apply(this, arguments);
    };
  };
  patchGL(window.WebGLRenderingContext && WebGLRenderingContext.prototype);
  patchGL(window.WebGL2RenderingContext && WebGL2RenderingContext.prototype);
  if (cfg.chromium) {
    if (!window.chrome) window.chrome = {};
    if (!window.chrome.runtime) window.chrome.runtime = {connect() {}, sendMessage() {}};
  }
  // WebRTC : politique relay ET aucun serveur ICE -> aucun candidat host/srflx,
  // donc aucune fuite d'IP ni resolution DNS d'un serveur STUN/TURN.
  if (window.RTCPeerConnection) {
    const Orig = window.RTCPeerConnection;
    const Enveloppe = function (conf, ...reste) {
      conf = Object.assign({}, conf || {}, {iceTransportPolicy: 'relay', iceServers: []});
      return new Orig(conf, ...reste);
    };
    Enveloppe.prototype = Orig.prototype;
    window.RTCPeerConnection = Enveloppe;
    if (window.webkitRTCPeerConnection) window.webkitRTCPeerConnection = Enveloppe;
  }
})();"""


def script_furtif(persona: dict | None) -> str:
    """Script d'init Chromium qui rend l'empreinte JS coherente avec le persona."""
    p = persona or {}
    cfg = {
        "langues": [p.get("langue_js", "fr-FR"), p.get("langue_js", "fr-FR").split("-")[0]],
        "plateforme": p.get("plateforme_js", "Win32"),
        "coeurs": p.get("coeurs", 4),
        "memoire": p.get("memoire_go", 4),
        "touch": bool(p.get("has_touch", False)),
        "vendor": "Google Inc." if p.get("navigateur") in ("chrome", "edge", None) else "",
        "webgl": [(p.get("webgl") or {}).get("vendor", "Google Inc. (Intel)"),
                  (p.get("webgl") or {}).get("renderer", "ANGLE (Intel, Intel(R) UHD Graphics 630)")],
        "chromium": p.get("navigateur") in ("chrome", "edge", None),
    }
    return _SCRIPT.replace("__CFG__", json.dumps(cfg, ensure_ascii=False))


def derive(page, comportement: dict | None, rng: random.Random | None = None) -> None:
    """Defilement et micro-pauses facon lecture humaine (page Playwright)."""
    c = comportement or {}
    if not c.get("scroll", False):
        return
    r = rng or random.Random()
    for _ in range(r.randint(1, 4)):
        page.mouse.wheel(0, r.randint(120, 600))
        page.wait_for_timeout(r.randint(60, 350))
        if r.random() < 0.25:
            page.wait_for_timeout(r.randint(400, 1200))
