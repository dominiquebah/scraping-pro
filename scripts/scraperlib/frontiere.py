"""frontiere — normalisation d'URL, scope de crawl, detection de blocage."""
from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

# Parametres de suivi/publicite retires avant dedup (jamais utiles au contenu).
TRACKING = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
            "utm_id", "utm_name", "fbclid", "gclid", "msclkid", "yclid", "mc_cid",
            "mc_eid", "_ga", "_gl", "igshid", "si", "ref_src", "ref_url", "mkt_tok"}
EXTENSIONS_TELECHARGEABLES = (".pdf", ".zip", ".rar", ".7z", ".gz", ".tar", ".exe",
                              ".msi", ".dmg", ".iso", ".jpg", ".jpeg", ".png", ".gif",
                              ".webp", ".svg", ".ico", ".mp3", ".mp4", ".avi", ".mov",
                              ".css", ".js", ".woff", ".woff2", ".ttf", ".eot")

_MOTIFS_BLOCAGE = (
    ("captcha", re.compile(r"captcha|recaptcha|hcaptcha|turnstile", re.I)),
    ("challenge", re.compile(r"just a moment|checking your browser|cf-chl|"
                             r"attention required|ddos-guard|antibot", re.I)),
)


def normaliser(url: str, base: str | None = None) -> str | None:
    """Forme canonique d'une URL http(s) ; None si inutilisable."""
    if base:
        url = urljoin(base, url)
    url = url.strip()
    if not url or url.startswith(("mailto:", "javascript:", "tel:", "data:", "#")):
        return None
    sp = urlsplit(url)
    if sp.scheme not in ("http", "https") or not sp.hostname:
        return None
    host = sp.hostname.lower().rstrip(".")
    port = sp.port
    if (sp.scheme == "http" and port == 80) or (sp.scheme == "https" and port == 443):
        port = None
    netloc = host if port is None else "%s:%d" % (host, port)
    chemin = sp.path or "/"
    chemin = re.sub(r"/{2,}", "/", chemin)
    if chemin != "/" and chemin.endswith("/"):
        chemin = chemin.rstrip("/") or "/"
    if len(chemin) > 1 and chemin.endswith("/index.html"):
        chemin = chemin[:-len("index.html")]
    params = [(k, v) for k, v in parse_qsl(sp.query, keep_blank_values=True)
              if k.lower() not in TRACKING]
    params.sort()
    query = urlencode(params, doseq=True)
    return urlunsplit((sp.scheme, netloc, chemin, query, ""))


def empreinte(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8", "replace")).hexdigest()


def extension(url: str) -> str:
    chemin = urlsplit(url).path.lower()
    for ext in EXTENSIONS_TELECHARGEABLES:
        if chemin.endswith(ext):
            return ext
    return ""


class Scope:
    """Ce que le crawl a le droit de visiter."""

    def __init__(self, depart: str, motifs: list[str] | None = None,
                 exclusions: list[str] | None = None, profondeur: int = 2,
                 autres_hotes: bool = False):
        self.depart = normaliser(depart)
        if not self.depart:
            raise ValueError("URL de depart invalide: %r" % depart)
        self.hote = urlsplit(self.depart).hostname or ""
        self.motifs = [re.compile(m) for m in (motifs or [])]
        self.exclusions = [re.compile(m) for m in (exclusions or [])]
        self.profondeur = int(profondeur)
        self.autres_hotes = bool(autres_hotes)

    def accepte(self, url: str, p: int) -> tuple[bool, str]:
        u = normaliser(url)
        if not u:
            return False, "url invalide"
        sp = urlsplit(u)
        if p > self.profondeur:
            return False, "profondeur"
        if not self.autres_hotes and sp.hostname != self.hote:
            return False, "hors hote"
        if self.motifs and not any(m.search(u) for m in self.motifs):
            return False, "hors motifs"
        if any(x.search(u) for x in self.exclusions):
            return False, "exclu"
        if extension(u):
            return False, "fichier binaire/asset"
        return True, "ok"


def blocage(status: int, entetes: dict, corps: str) -> str | None:
    """Renvoie la raison d'un blocage evident, sinon None (pas de contournement)."""
    if status == 429:
        return "HTTP 429 (debit limite)"
    if status == 403:
        return "HTTP 403 (refus)"
    ctype = (entetes.get("content-type") or "").lower()
    if "html" in ctype or corps[:200].lstrip().startswith("<"):
        tete = corps[:20000]
        for nom, motif in _MOTIFS_BLOCAGE:
            if motif.search(tete):
                return "page de %s" % nom
    return None
