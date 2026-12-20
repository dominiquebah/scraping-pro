"""politesse — robots.txt, debit par domaine, backoff et suspension.

Regles (crawl « propre », indispensable pour un outil professionnel) :
  - robots.txt est lu et respecte par defaut (aucune option ne le desactive) ;
  - une requete toutes les `delai` secondes par domaine, plus un jitter ;
  - sur 429/503 avec Retry-After : attente du delai annonce (borne) ;
  - 3 refus consecutifs (403/429/captcha) sur un domaine : domaine suspendu
    pour le reste du run, aucune tentative de contournement.
"""
from __future__ import annotations

import random
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from . import anonsocks


class Robots:
    """Cache robots.txt par (schema, hote) et decision can_fetch.

    Un hoquet reseau (circuit Tor qui tombe) est retente `tentatives` fois
    avant la conclusion fail-closed « illisible » : un incident transitoire ne
    doit pas condamner un domaine pour tout le run.
    """

    def __init__(self, client, timeout: float = 15.0, tentatives: int = 2,
                 pause: float = 1.5):
        self.client = client
        self.timeout = timeout
        self.tentatives = max(1, int(tentatives))
        self.pause = max(0.0, float(pause))
        self._cache: dict[tuple[str, str], tuple[RobotFileParser | None, float | None]] = {}

    def _charger(self, scheme: str, host: str):
        key = (scheme, host)
        if key in self._cache:
            return self._cache[key]
        url = "%s://%s/robots.txt" % (scheme, host)
        for essai in range(self.tentatives):
            rp = RobotFileParser()
            rp.set_url(url)
            try:
                rep = self.client.get(url, redirections=True)
            except Exception:
                if essai + 1 < self.tentatives:
                    if self.pause:
                        time.sleep(self.pause)
                    continue
                self._cache[key] = (None, None)
                break
            if rep.status == 200 and rep.body:
                rp.parse(rep.text().splitlines())
                self._cache[key] = (rp, 200)
            elif rep.status in (401, 403):
                rp.parse(["User-agent: *", "Disallow: /"])
                self._cache[key] = (rp, rep.status)
            else:
                # 404/410/5xx : rien d'exploitable -> autorise, mais note le code
                rp.parse([])
                self._cache[key] = (rp, rep.status)
            break
        return self._cache[key]

    def peut(self, url: str) -> tuple[bool, str]:
        sp = urlsplit(url)
        if sp.scheme not in ("http", "https") or not sp.hostname:
            return False, "schema ou hote invalide"
        rp, code = self._charger(sp.scheme, sp.hostname)
        if rp is None:
            return False, "robots.txt illisible (fail-closed)"
        autorise = rp.can_fetch("*", url)
        return bool(autorise), ("robots %s" % ("allow" if autorise else "disallow"))

    def delai(self, url: str) -> float | None:
        sp = urlsplit(url)
        rp, _ = self._cache.get((sp.scheme, sp.hostname), (None, None))
        if rp is None:
            return None
        try:
            c = rp.crawl_delay("*")
            return float(c) if c is not None else None
        except Exception:
            return None


class Limiteur:
    """Debit par domaine + jitter + suspension apres refus repetes."""

    def __init__(self, delai: float = 1.5, jitter: float = 0.5,
                 max_refus: int = 3, sleep=time.sleep, clock=time.monotonic):
        self.delai = max(0.0, float(delai))
        self.jitter = max(0.0, float(jitter))
        self.max_refus = max(1, int(max_refus))
        self._sleep = sleep
        self._clock = clock
        self._dernier: dict[str, float] = {}
        self._refus: dict[str, int] = {}
        self.suspendus: dict[str, str] = {}
        self.attente_totale = 0.0

    def _attendre(self, secondes: float) -> None:
        if secondes > 0:
            self.attente_totale += secondes
            self._sleep(secondes)

    def avant(self, url: str, delai_robots: float | None = None) -> bool:
        """Attend le temps necessaire ; False si le domaine est suspendu."""
        host = urlsplit(url).hostname or ""
        if host in self.suspendus:
            return False
        intervalle = max(self.delai, delai_robots or 0.0)
        if intervalle > 0:
            intervalle += random.uniform(0, self.jitter)
        dernier = self._dernier.get(host)
        if dernier is not None:
            reste = intervalle - (self._clock() - dernier)
            if reste > 0:
                self._attendre(reste)
        self._dernier[host] = self._clock()
        return True

    def apres(self, url: str, status: int, entetes: dict | None = None) -> None:
        host = urlsplit(url).hostname or ""
        if status in (403, 429) or (status == 503 and entetes):
            self._refus[host] = self._refus.get(host, 0) + 1
            if status == 429 and entetes:
                ra = (entetes.get("retry-after") or "").strip()
                if ra.isdigit():
                    self._attendre(min(float(ra), 120.0))
            if self._refus[host] >= self.max_refus:
                self.suspendus[host] = "suspendu apres %d refus (%d)" % (
                    self._refus[host], status)
        elif 200 <= status < 400:
            self._refus[host] = 0
