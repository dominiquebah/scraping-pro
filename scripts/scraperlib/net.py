"""net — moteur HTTP furtif du skill `scraping-pro`.

Deux moteurs, interface identique :
  - `curl_cffi` (venv du skill) : empreinte TLS + HTTP/2 d'un vrai Chrome,
    proxy SOCKS5h vers Tor, session a cookies ;
  - repli stdlib (`anonsocks`) : HTTP/1.1 via SOCKS5h, memes invariants
    d'anonymat (aucun DNS local, garde loopback ; cookies geres a la main).

Exclus volontairement : contournement de captcha, rotation d'IP hors Tor,
usurpation d'identite. Seules les URL http/https sont acceptees.

`verifier_sortie()` interroge check.torproject.org par le meme chemin que le
crawl : sans `IsTor: true`, le CLI s'arrete (code 2, fail-closed).
"""
from __future__ import annotations

import time
from http.cookies import SimpleCookie
from urllib.parse import urlsplit

from . import anonsocks

# Profils coherents : UA + en-tetes qui vont ensemble. `curl_cffi` pose seul
# UA/ch/empreinte quand il est la ; le profil sert surtout au repli stdlib.
PROFILS = {
    "chrome": {
        "ua": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
        "accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
                   "image/avif,image/webp,image/apng,*/*;q=0.8"),
        "headers": {
            "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
        },
        "impersonate": "chrome",
    },
    "firefox": {
        "ua": "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0",
        "accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
                   "image/avif,image/webp,*/*;q=0.8"),
        "headers": {
            "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.5",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
        },
        "impersonate": "firefox",
    },
}

SYSTEME_UA = "Mozilla/5.0 (compatible; scraping-pro/1.0)"

_ACCEPT_HTML = ("text/html,application/xhtml+xml,application/xml;q=0.9,"
                "image/avif,image/webp,image/apng,*/*;q=0.8")


def profil_depuis_persona(p: dict) -> dict:
    """Traduit un persona (`personas.py`) en profil utilisable par ClientTor.

    L'UA est pose explicitement (curl_cffi ET repli stdlib) pour que l'en-tete
    soit celui du persona ; les client hints ne sont envoyes que par les
    navigateurs Chromium (jamais Firefox/Safari).
    """
    h = {
        "Accept-Language": p["langues"],
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
    }
    if p.get("sec_ch_ua"):
        h["Sec-CH-UA"] = p["sec_ch_ua"]
        h["Sec-CH-UA-Mobile"] = p.get("sec_ch_ua_mobile") or "?0"
        h["Sec-CH-UA-Platform"] = p.get("sec_ch_ua_platform") or '"Linux"'
    return {"ua": p["ua"], "accept": _ACCEPT_HTML, "headers": h,
            "impersonate": p["impersonate"], "persona": p}


class Reponse:
    __slots__ = ("status", "headers", "body", "url", "elapsed", "moteur", "tronque")

    def __init__(self, status, headers, body, url, elapsed, moteur, tronque=False):
        self.status = status
        self.headers = headers
        self.body = body
        self.url = url
        self.elapsed = elapsed
        self.moteur = moteur
        self.tronque = tronque

    def text(self, encoding: str | None = None) -> str:
        if encoding:
            try:
                return self.body.decode(encoding, "replace")
            except LookupError:
                pass
        ctype = (self.headers.get("content-type") or "").lower()
        for enc in ("utf-8", "latin-1"):
            if enc in ctype:
                return self.body.decode(enc, "replace")
        return self.body.decode("utf-8", "replace")

    def json(self):
        import json as _json
        try:
            return _json.loads(self.text())
        except ValueError:
            return None


def curl_cffi_dispo() -> bool:
    try:
        import curl_cffi  # noqa: F401
        return True
    except Exception:
        return False


class ClientTor:
    """Client HTTP sortant uniquement par le SOCKS5 Tor (9052)."""

    def __init__(self, profil: str = "chrome", timeout: float = 30.0,
                 identite: str | None = None, max_bytes: int = 8_000_000,
                 persona: dict | None = None, fantome: bool = False):
        if persona is not None:
            self.profil = profil_depuis_persona(persona)
        elif profil in PROFILS:
            self.profil = PROFILS[profil]
        else:
            raise ValueError("profil inconnu: %r" % profil)
        self.persona = persona
        self.fantome = bool(fantome)
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.identite = identite
        ha, hp = anonsocks.proxy_addr()
        if identite:
            from urllib.parse import quote
            self._proxy = "socks5h://%s:%s@%s:%d" % ("scraping", quote(identite, safe=""), ha, hp)
        else:
            self._proxy = "socks5h://%s:%d" % (ha, hp)
        self._auth = ("scraping", identite) if identite else None
        self.moteur = "curl_cffi" if curl_cffi_dispo() else "stdlib"
        self._s = None
        self._cookies: dict[str, str] = {}
        if self.moteur == "curl_cffi":
            from curl_cffi import requests as creq
            self._s = creq.Session(
                impersonate=self.profil["impersonate"],
                proxies={"http": self._proxy, "https": self._proxy},
                timeout=timeout)
        self.requetes = 0
        self.octets = 0
        self.duree = 0.0

    def _entetes(self, referer: str | None = None) -> dict:
        h = {"Accept": self.profil["accept"]}
        h.update(self.profil["headers"])
        if self.persona is not None or self.moteur == "stdlib":
            h["User-Agent"] = self.profil["ua"]
        if self.moteur == "stdlib" and self._cookies:
            h["Cookie"] = "; ".join("%s=%s" % kv for kv in self._cookies.items())
        if referer:
            h["Referer"] = referer
            h["Sec-Fetch-Site"] = "same-origin"
            h["Sec-Fetch-Dest"] = "empty"
            h["Sec-Fetch-Mode"] = "no-cors"
            h.pop("Sec-Fetch-User", None)
        return h

    def _maj_cookies(self, entetes: dict) -> None:
        brut = entetes.get("set-cookie")
        if not brut:
            return
        for ligne in brut.split("\n"):
            c = SimpleCookie()
            try:
                c.load(ligne)
            except Exception:
                continue
            for nom, morsel in c.items():
                self._cookies[nom] = morsel.value

    def get(self, url: str, redirections: bool = True, referer: str | None = None,
            max_bytes: int | None = None) -> Reponse:
        sp = urlsplit(url)
        if sp.scheme not in ("http", "https") or not sp.hostname:
            raise anonsocks.ProxyError("URL refusee (schema ou hote): %r" % url[:160])
        hdrs = self._entetes(referer=referer)
        mb = int(max_bytes) if max_bytes else self.max_bytes
        t0 = time.monotonic()
        self.requetes += 1
        if self.moteur == "curl_cffi":
            r = self._s.get(url, headers=hdrs, allow_redirects=redirections)
            body = r.content if r.content is not None else b""
            entetes = {k.lower(): v for k, v in dict(r.headers).items()}
            rep = Reponse(r.status_code, entetes, body[:mb], r.url,
                          time.monotonic() - t0, "curl_cffi", tronque=len(body) > mb)
        else:
            raw = anonsocks.request(url, headers=hdrs, timeout=self.timeout,
                                    max_bytes=mb,
                                    redirects=5 if redirections else 0,
                                    identite=self._auth)
            self._maj_cookies(raw.headers)
            tronque = len(raw.body) >= mb
            rep = Reponse(raw.status, raw.headers, raw.body, raw.url,
                          time.monotonic() - t0, "stdlib", tronque=tronque)
        self.octets += len(rep.body)
        self.duree += rep.elapsed
        return rep

    def verifier_sortie(self) -> dict:
        """Sortie Tor : {'ok': bool, 'ip', 'is_tor', 'ms', 'moteur'}."""
        t0 = time.monotonic()
        try:
            r = self.get("https://check.torproject.org/api/ip")
        except Exception as e:  # proxy absent, TLS, timeout...
            return {"ok": False, "erreur": str(e)[:160], "ms": 0, "moteur": self.moteur}
        ms = int((time.monotonic() - t0) * 1000)
        obj = r.json() if r.status == 200 else None
        if not isinstance(obj, dict):
            return {"ok": False, "ms": ms, "moteur": self.moteur,
                    "erreur": "check.torproject.org: HTTP %d" % r.status}
        return {"ok": bool(obj.get("IsTor")), "ip": obj.get("IP"),
                "is_tor": bool(obj.get("IsTor")), "ms": ms, "moteur": self.moteur}
