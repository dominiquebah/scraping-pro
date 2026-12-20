#!/usr/bin/env python3
"""selftest — tests du pack scraping-pro, sans Tor ni reseau (sauf --reseau).

Un faux proxy SOCKS5 local sert des reponses HTTP programmees et journalise
les destinations demandees : c'est la preuve que l'hote part dans la requete
SOCKS5 (ATYP 3) et n'est jamais resolu localement (noms .test inexistants).

    python3 selftest.py            # tests hors reseau
    python3 selftest.py --reseau   # + verifier (Tor) et analyse example.com
"""
from __future__ import annotations

import gzip
import json
import math
import os
import random
import socket
import struct
import sys
import tempfile
import threading
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from scraperlib import (anonsocks, comportement, extraction, frontiere, medias, net,  # noqa: E402
                        personas, politesse, rapport, recettes, rendu, stockage)


def _png(w: int = 3, h: int = 2) -> bytes:
    """PNG RGB valide minimal (dimensions verifiables)."""
    def chunk(t: bytes, d: bytes) -> bytes:
        return (struct.pack("!I", len(d)) + t + d
                + struct.pack("!I", zlib.crc32(t + d) & 0xFFFFFFFF))
    ihdr = struct.pack("!IIBBBBB", w, h, 8, 2, 0, 0, 0)
    brut = b"".join(b"\x00" + b"\x10\x20\x30" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(brut)) + chunk(b"IEND", b""))

OK = 0
KO = 0


def verifier(nom: str, cond: bool, detail: str = "") -> None:
    global OK, KO
    if cond:
        OK += 1
        print("  [OK] %s" % nom)
    else:
        KO += 1
        print("  [KO] %s %s" % (nom, ("— " + detail) if detail else ""))


def _lire(c: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        x = c.recv(n - len(buf))
        if not x:
            break
        buf += x
    return buf


class FauxProxy(threading.Thread):
    """SOCKS5 local : sert des reponses HTTP fixes pour des hotes *.test."""

    IDENTITE = ("scraping", "identite-test")
    daemon = True

    def __init__(self):
        super().__init__(name="faux-proxy-socks5")
        self.ecoute = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.ecoute.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.ecoute.bind(("127.0.0.1", 0))
        self.ecoute.listen(32)
        self.port = self.ecoute.getsockname()[1]
        self.journal: list[tuple[str, int, str]] = []
        self.arret = False

    def run(self):
        while not self.arret:
            try:
                cli, _ = self.ecoute.accept()
            except OSError:
                break
            try:
                self._servir(cli)
            except Exception as e:
                print("  (faux-proxy: %s)" % e)
            finally:
                try:
                    cli.close()
                except OSError:
                    pass

    def arreter(self):
        self.arret = True
        try:
            self.ecoute.close()
        except OSError:
            pass

    def _servir(self, c: socket.socket):
        c.settimeout(5)
        tete = _lire(c, 2)
        if len(tete) < 2 or tete[0] != 5:
            return
        methodes = _lire(c, tete[1]) if tete[1] else b""
        if 2 in methodes:
            c.sendall(b"\x05\x02")
            _lire(c, 1)
            u = _lire(c, _lire(c, 1)[0]).decode()
            p = _lire(c, _lire(c, 1)[0]).decode()
            if (u, p) != self.IDENTITE:
                c.sendall(b"\x01\x01")
                return
            c.sendall(b"\x01\x00")
        else:
            c.sendall(b"\x05\x00")
        req = _lire(c, 4)
        if len(req) < 4:
            return
        if req[3] == 1:
            hote = socket.inet_ntoa(_lire(c, 4))
        elif req[3] == 3:
            hote = _lire(c, _lire(c, 1)[0]).decode("idna")
        elif req[3] == 4:
            hote = socket.inet_ntop(socket.AF_INET6, _lire(c, 16))
        else:
            return
        port = struct.unpack("!H", _lire(c, 2))[0]
        if hote.startswith("refuse."):
            c.sendall(b"\x05\x05\x00\x01" + b"\x00" * 6)
            return
        c.sendall(b"\x05\x00\x00\x01" + socket.inet_aton("127.0.0.1") + b"\x00\x00")
        brut = b""
        while b"\r\n\r\n" not in brut and len(brut) < 16384:
            x = c.recv(4096)
            if not x:
                break
            brut += x
        ligne = brut.split(b"\r\n", 1)[0].decode("latin-1")
        morceaux = ligne.split(" ")
        chemin = morceaux[1] if len(morceaux) > 1 else "/"
        self.journal.append((hote, port, chemin))
        status, ctype, corps, extras, entetes_sup = self._reponse(chemin)
        entetes = ["HTTP/1.1 %d X" % status, "Content-Type: %s" % ctype,
                   "Content-Length: %d" % len(corps), "Connection: close"]
        entetes += extras
        entetes += ["%s: %s" % kv for kv in entetes_sup]
        c.sendall(("\r\n".join(entetes) + "\r\n\r\n").encode("latin-1") + corps)

    @staticmethod
    def _reponse(chemin: str):
        tab = {"status": 200, "ctype": "text/html; charset=utf-8",
               "corps": b"<html><head><title>Page test</title></head><body><h1>Bonjour</h1><a href='/ok2'>lien</a></body></html>",
               "extras": [], "sup": []}
        if chemin == "/gzip":
            tab["corps"] = gzip.compress(b"<p>compresse gzip</p>")
            tab["extras"] = ["Content-Encoding: gzip"]
        elif chemin == "/deflate":
            import zlib
            tab["corps"] = zlib.compress(b"<p>compresse deflate</p>")
            tab["extras"] = ["Content-Encoding: deflate"]
        elif chemin == "/chunked":
            d = b"<p>morceau par morceau</p>"
            tab["corps"] = b"%x\r\n%s\r\n0\r\n\r\n" % (len(d), d)
            tab["extras"] = ["Transfer-Encoding: chunked"]
        elif chemin == "/redir":
            tab["status"] = 302
            tab["corps"] = b""
            tab["extras"] = ["Location: /ok"]
        elif chemin == "/cookie":
            tab["sup"] = [("Set-Cookie", "a=1; Path=/"), ("Set-Cookie", "b=2; Path=/")]
        elif chemin == "/bloque":
            tab["status"] = 403
            tab["corps"] = b"<html><body>Attention Required! | Cloudflare</body></html>"
        elif chemin == "/429":
            tab["status"] = 429
            tab["corps"] = b"trop de requetes"
            tab["extras"] = ["Retry-After: 1"]
        elif chemin.startswith("/404"):
            tab["status"] = 404
            tab["corps"] = b"<html><title>404</title></html>"
        elif chemin == "/img/a.png":
            tab["ctype"] = "image/png"
            tab["corps"] = _png(3, 2)
        elif chemin == "/video/v.mp4":
            tab["ctype"] = "video/mp4"
            tab["corps"] = b"\x00\x00\x00\x18ftypmp42" + b"A" * 64
        elif chemin == "/page-erreur.png":
            tab["ctype"] = "text/html"
            tab["corps"] = b"<html>pas une image</html>"
        elif chemin == "/img/trop.png":
            tab["ctype"] = "image/png"
            tab["corps"] = _png(3, 2) + b"\x00" * 5000
        return tab["status"], tab["ctype"], tab["corps"], tab["extras"], tab["sup"]


HTML_TEST = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<title>Fiches — test</title>
<meta name="description" content="Page de test"><meta name="generator" content="TestGen 1.0">
<script type="application/ld+json">{"@type":"ItemList","name":"Produits"}</script></head>
<body><h1>Nos produits</h1>
<article class="produit" data-ref="A1"><h2>Alpha</h2><span class="prix">12,50 EUR</span>
<a href="/p/alpha">voir</a><img src="/img/alpha.png"></article>
<article class="produit" data-ref="B2"><h2>Beta</h2><span class="prix">7 EUR</span>
<a href="/p/beta">voir</a><img src="/img/beta.png"></article>
<a class="next" href="?page=2&utm_source=x">Suivant</a>
<a href="mailto:contact@exemple.test">ecrire</a>
<p>Reference REF-1001 et REF-1002</p>
<form action="/recherche" method="get"><input name="q"></form></body></html>"""

RECETTE = os.path.join(os.path.dirname(HERE), "recettes", "exemple-liste.yaml")

HTML_MEDIA = """<!doctype html><html><head><meta charset="utf-8">
<meta property="og:image" content="/og/img.png">
<script type="application/ld+json">{"@type":"VideoObject","contentUrl":"/v/clip.mp4","thumbnailUrl":"/v/thumb.jpg"}</script>
</head><body>
<img src="/img/a.png" alt="A">
<img srcset="/img/s1.png 1x, /img/s2.png 2x">
<img data-src="/img/lazy.png" alt="L">
<video src="/video/v.mp4" poster="/img/poster.png"><source src="/video/b.webm"></video>
<audio src="/audio/son.mp3"></audio>
<a href="/docs/doc.pdf">pdf</a>
<a href="/flux/master.m3u8">flux</a>
<p>embed https://cdn.exemple.test/live/stream.m3u8?token=1 fin</p>
</body></html>"""


class _RngFixe:
    """RNG deterministe pour les tests de rythme (pas de hasard)."""

    def randint(self, a, b):
        return b

    def uniform(self, a, b):
        return (a + b) / 2.0

    def random(self):
        return 1.0

    def lognormvariate(self, mu, sigma):
        return math.exp(mu)


def test_garde(px: FauxProxy) -> None:
    print("\n== garde loopback (anonsocks.enable_guard)")
    anonsocks.enable_guard()
    try:
        socket.socket().connect(("8.8.8.8", 80))
        verifier("connect 8.8.8.8:80 refuse", False, "aucune exception")
    except anonsocks.BlockedByPolicy:
        verifier("connect 8.8.8.8:80 refuse", True)
    except Exception as e:
        verifier("connect 8.8.8.8:80 refuse", False, repr(e))
    try:
        socket.socket().connect(("127.0.0.1", px.port + 1))
        verifier("connect loopback hors proxy refuse", False)
    except anonsocks.BlockedByPolicy:
        verifier("connect loopback hors proxy refuse", True)
    except Exception as e:
        verifier("connect loopback hors proxy refuse", False, repr(e))
    try:
        s = socket.create_connection(("127.0.0.1", px.port), timeout=2)
        s.close()
        verifier("connect vers le proxy autorise", True)
    except Exception as e:
        verifier("connect vers le proxy autorise", False, repr(e))


def test_socks(px: FauxProxy) -> None:
    print("\n== anonsocks.request (faux proxy SOCKS5)")
    r = anonsocks.request("http://exemple.test/ok")
    verifier("200 + corps", r.status == 200 and b"Bonjour" in r.body)
    verifier("hote envoye en ATYP3 (aucun DNS local)",
             bool(px.journal) and px.journal[-1][0] == "exemple.test" and px.journal[-1][1] == 80,
             str(px.journal[-1:]))
    r = anonsocks.request("http://exemple.test/redir")
    verifier("redirection suivie", r.status == 200 and r.url.endswith("/ok"), r.url)
    r = anonsocks.request("http://exemple.test/gzip")
    verifier("gzip decode", b"compresse gzip" in r.body)
    r = anonsocks.request("http://exemple.test/deflate")
    verifier("deflate decode", b"compresse deflate" in r.body)
    r = anonsocks.request("http://exemple.test/chunked")
    verifier("chunked decode", b"morceau par morceau" in r.body)
    r = anonsocks.request("http://exemple.test/cookie")
    verifier("deux Set-Cookie conserves", r.headers.get("set-cookie", "").count("\n") == 1,
             repr(r.headers.get("set-cookie")))
    r = anonsocks.request("http://exemple.test/bloque")
    verifier("403 transmis tel quel", r.status == 403)
    r = anonsocks.request("http://exemple.test/ok",
                          identite=("scraping", FauxProxy.IDENTITE[1]))
    verifier("identite SOCKS5 acceptee", r.status == 200)
    try:
        anonsocks.request("http://exemple.test/ok", identite=("scraping", "faux"))
        verifier("identite SOCKS5 erronee refusee", False)
    except anonsocks.ProxyError:
        verifier("identite SOCKS5 erronee refusee", True)
    try:
        anonsocks.request("http://refuse.test/x")
        verifier("REP=5 -> ProxyError", False)
    except anonsocks.ProxyError:
        verifier("REP=5 -> ProxyError", True)
    try:
        anonsocks.request("file:///etc/passwd")
        verifier("schema file: refuse", False)
    except anonsocks.ProxyError:
        verifier("schema file: refuse", True)


def test_net(px: FauxProxy) -> None:
    print("\n== net.ClientTor (moteur %s)" % ("curl_cffi" if net.curl_cffi_dispo() else "stdlib"))
    cl = net.ClientTor(profil="firefox", timeout=8.0, identite=FauxProxy.IDENTITE[1])
    verifier("profil firefox connu", bool(cl.profil.get("ua")))
    r = cl.get("http://exemple.test/cookie")
    verifier("reponse 200 via ClientTor", r.status == 200 and r.moteur == cl.moteur)
    if cl.moteur == "stdlib":
        verifier("cookies memorises", cl._cookies.get("a") == "1" and cl._cookies.get("b") == "2",
                 repr(cl._cookies))
    verifier("compteurs mis a jour", cl.requetes >= 1 and cl.octets > 0)
    etat = cl.verifier_sortie()
    verifier("sortie non-Tor -> ok False (fail-closed)", etat.get("ok") is False, json.dumps(etat))
    try:
        cl.get("ftp://exemple.test/x")
        verifier("ftp refuse", False)
    except anonsocks.ProxyError:
        verifier("ftp refuse", True)


def test_frontiere() -> None:
    print("\n== frontiere")
    n = frontiere.normaliser
    got = n("HTTP://Exemple.TEST:80/a//b/?utm_source=x&b=2&a=1#frag")
    verifier("casse/port/utms/fragment", got == "http://exemple.test/a/b?a=1&b=2", str(got))
    verifier("url relative resolue",
             n("../page.html", base="https://exemple.test/x/y/z") == "https://exemple.test/x/page.html")
    verifier("index.html simplifie", n("https://exemple.test/index.html") == "https://exemple.test/")
    verifier("mailto refuse", n("mailto:contact@exemple.test") is None)
    verifier("javascript refuse", n("javascript:void(0)") is None)
    verifier("empreinte stable",
             frontiere.empreinte("http://a.test/") == frontiere.empreinte("http://a.test/"))
    sc = frontiere.Scope("http://exemple.test/liste",
                         motifs=[r"/p/"], exclusions=[r"/compte/"], profondeur=1)
    verifier("scope ok", sc.accepte("http://exemple.test/p/alpha", 1)[0])
    verifier("scope hors hote", not sc.accepte("http://autre.test/p/alpha", 1)[0])
    verifier("scope hors motifs", not sc.accepte("http://exemple.test/liste", 1)[0])
    verifier("scope exclu", not sc.accepte("http://exemple.test/compte/p/alpha", 1)[0])
    verifier("scope profondeur", not sc.accepte("http://exemple.test/p/alpha", 2)[0])
    verifier("scope asset", not sc.accepte("http://exemple.test/p/alpha.pdf", 1)[0])
    verifier("blocage 403", bool(frontiere.blocage(403, {}, "")))
    verifier("blocage 429", bool(frontiere.blocage(429, {}, "")))
    verifier("blocage challenge cloudflare",
             frontiere.blocage(200, {"content-type": "text/html"},
                               "<html><title>Attention Required! | Cloudflare</title>") == "page de challenge")
    verifier("page normale non bloquee",
             frontiere.blocage(200, {"content-type": "text/html"}, HTML_TEST) is None)
    verifier("captcha detecte",
             frontiere.blocage(200, {"content-type": "text/html"},
                               "<form><div class='g-recaptcha'></div></form>") == "page de captcha")


class FauxClientTexte:
    """Client factice : sert un texte fixe pour robots.txt."""

    def __init__(self, txt: str, status: int = 200):
        self.txt, self.status, self.appels = txt, status, 0

    def get(self, url: str, redirections: bool = True):
        self.appels += 1
        return net.Reponse(self.status, {"content-type": "text/plain"},
                           self.txt.encode("utf-8"), url, 0.0, "faux")

    def _entetes(self):
        return {}


class ClientMulet:
    def get(self, url: str, redirections: bool = True):
        raise anonsocks.ProxyError("proxy absent")


def test_politesse() -> None:
    print("\n== politesse")
    rp = "User-agent: *\nDisallow: /prive\nCrawl-delay: 3\n"
    fc = FauxClientTexte(rp)
    rb = politesse.Robots(fc)
    verifier("robots.txt : page autorisee", rb.peut("http://exemple.test/page")[0])
    verifier("robots.txt : /prive refuse", rb.peut("http://exemple.test/prive/x") == (False, "robots disallow"))
    verifier("robots.txt : delai lu", rb.delai("http://exemple.test/page") == 3.0)
    verifier("robots.txt : cache (1 seul appel)", fc.appels == 1, str(fc.appels))
    rb403 = politesse.Robots(FauxClientTexte("", 403))
    verifier("robots.txt 403 -> tout refuse", not rb403.peut("http://a.test/x")[0])
    rbmort = politesse.Robots(ClientMulet(), tentatives=1)
    ok, motif = rbmort.peut("http://a.test/x")
    verifier("robots.txt illisible -> fail-closed", ok is False and "illisible" in motif, motif)

    class ClientHoquet:
        def __init__(self):
            self.n = 0

        def get(self, url, redirections=True):
            self.n += 1
            if self.n == 1:
                raise anonsocks.ProxyError("hoquet transitoire")
            return net.Reponse(200, {"content-type": "text/plain"},
                               b"User-agent: *\nAllow: /\n", url, 0.0, "faux")

    ch = ClientHoquet()
    rbh = politesse.Robots(ch, tentatives=2, pause=0.0)
    verifier("robots.txt : nouvel essai apres hoquet reseau",
             rbh.peut("http://a.test/x")[0] and ch.n == 2, "appels=%d" % ch.n)

    t = [100.0]
    dort: list[float] = []

    def dodo(s: float) -> None:
        dort.append(round(s, 6))
        t[0] += s

    lim = politesse.Limiteur(delai=1.0, jitter=0.0, sleep=dodo, clock=lambda: t[0])
    verifier("1re requete sans attente", lim.avant("http://a.test/1") and not dort)
    verifier("2e requete meme domaine : attente",
             lim.avant("http://a.test/2") and dort == [1.0], str(dort))
    verifier("autre domaine sans attente", lim.avant("http://b.test/1") and len(dort) == 1)
    verifier("delai robots prioritaire",
             lim.avant("http://b.test/2", delai_robots=5.0) and dort[-1] == 5.0, str(dort))
    for _ in range(3):
        lim.apres("http://c.test/", 403)
    verifier("3 refus -> domaine suspendu",
             "c.test" in lim.suspendus and not lim.avant("http://c.test/x"))
    n0 = len(dort)
    lim.apres("http://d.test/", 429, {"retry-after": "2"})
    verifier("Retry-After respecte", len(dort) == n0 + 1 and dort[-1] == 2.0, str(dort))
    lim.apres("http://d.test/x", 200)
    lim.apres("http://d.test/x", 403)
    lim.apres("http://d.test/x", 403)
    verifier("succes remet le compteur a zero", "d.test" not in lim.suspendus)
    verifier("attente totale cumulee", lim.attente_totale > 0)


def test_extraction(rec: dict) -> None:
    print("\n== extraction")
    url = "http://exemple.test/liste"
    items = extraction.extraire(HTML_TEST, url, rec)
    verifier("2 fiches extraites", len(items) == 2, str(len(items)))
    i0 = items[0]
    verifier("champs communs inclus dans chaque item",
             i0.get("titre") == "Nos produits" and i0.get("page") == "Fiches — test")
    verifier("regex mode liste", i0.get("refs") == ["REF-1001", "REF-1002"], str(i0.get("refs")))
    verifier("css bloc : nom/prix", i0.get("nom") == "Alpha" and "12,50" in (i0.get("prix") or ""))
    verifier("xpath attribut du bloc", i0.get("ref") == "A1", repr(i0.get("ref")))
    verifier("absurl", i0.get("lien") == "http://exemple.test/p/alpha"
             and i0.get("photo") == "http://exemple.test/img/alpha.png",
             "%r %r" % (i0.get("lien"), i0.get("photo")))
    liens = extraction.extraire_liens(HTML_TEST, url)
    urls = [u for u, _ in liens]
    verifier("lien normalise (utm retire)", "http://exemple.test/liste?page=2" in urls, str(urls))
    verifier("lien interne absolu", "http://exemple.test/p/alpha" in urls)
    verifier("mailto ignore", all("mailto" not in u for u in urls))
    verifier("ancre nettoyee", dict(liens).get("http://exemple.test/p/alpha") == "voir")
    verifier("page suivante",
             extraction.page_suivante(HTML_TEST, url, rec) == "http://exemple.test/liste?page=2")
    g = extraction.extraire_generique(HTML_TEST, url)
    verifier("generique : titre/h1/lang", g["titre"] == "Fiches — test"
             and g["h1"] == ["Nos produits"] and g["lang"] == "fr")
    verifier("generique : metas", g["description"] == "Page de test"
             and g["generator"] == "TestGen 1.0")
    verifier("generique : json-ld", bool(g["jsonld"]) and g["jsonld"][0].get("@type") == "ItemList")
    verifier("generique : formulaire", bool(g["formulaires"])
             and g["formulaires"][0]["champs"] == ["q"], str(g["formulaires"]))
    verifier("generique : images absolues", "http://exemple.test/img/alpha.png" in g["images"])
    verifier("generique : nb_liens", g["nb_liens"] >= 3, str(g["nb_liens"]))


def test_recettes(rec: dict) -> None:
    print("\n== recettes")
    verifier("recette YAML chargee", rec.get("nom") == "exemple-liste"
             and len(rec.get("champs") or {}) == 4, str(rec.get("nom")))
    verifier("champ valide (mode par defaut)", rec["champs"]["titre"]["mode"] == "texte")
    verifier("bloc multiple valide", rec["champs"]["fiches"]["multiple"] is True
             and set(rec["champs"]["fiches"]["champs"]) == {"nom", "prix", "ref", "lien", "photo"})
    verifier("scope de la recette",
             rec["scope"]["profondeur"] == 2 and len(rec["scope"]["motifs"]) == 1)
    verifier("pagination de la recette",
             rec["pagination"]["type"] == "lien" and rec["pagination"]["selecteur"] == "a.next")
    for nom, doc in (("cle inconnue", {"champs": {"x": {"inconnu": 1}}}),
                     ("champ sans source", {"champs": {"x": {"mode": "liste"}}}),
                     ("mode invalide", {"champs": {"x": {"css": "h1", "mode": "tableau"}}}),
                     ("pagination invalide", {"pagination": {"type": "scroll"}}),
                     ("bloc multiple sans champs", {"champs": {"x": {"multiple": True}}})):
        try:
            recettes.valider(doc)
            verifier("refus : %s" % nom, False)
        except recettes.RecetteInvalide:
            verifier("refus : %s" % nom, True)
    trouves = recettes.lister(os.path.dirname(RECETTE))
    verifier("lister() voit la recette",
             any(f.endswith("exemple-liste.yaml") for f in trouves), str(trouves))


def test_stockage() -> None:
    print("\n== stockage / export / reprise")
    with tempfile.TemporaryDirectory(prefix="selftest-run-") as tmp:
        run = stockage.Run(tmp)
        a, b = "http://exemple.test/a", "http://exemple.test/b"
        verifier("enfile une url nouvelle", run.enfiler(a, 0) is True)
        verifier("dedoublonne a l'enfilement", run.enfiler(a, 0) is False)
        run.enfiler(b, 1, a)
        verifier("meta ecrite", run.meta("finalite", "autotest") == "autotest")
        t = run.suivant()
        verifier("suivant : BFS par profondeur",
                 t is not None and t["url"] == a, str(t["url"]) if t else "None")
        run.marquer(frontiere.empreinte(a), "faite", 200)
        t2 = run.suivant()
        verifier("file avance apres marquage", t2 is not None and t2["url"] == b)
        run.enregistrer_page(url=a, empreinte=frontiere.empreinte(a), profondeur=0,
                             code=200, octets=1234, type="text/html", duree=0.25,
                             titre="A", moteur="stdlib")
        run.ajouter_item(a, 0, {"titre": "A", "prix": 12.5, "tags": ["x", "y"]})
        run.ajouter_item(a, 1, {"titre": "B", "prix": None, "tags": []})
        chemins = run.exporter()
        verifier("items.jsonl ecrit", os.path.exists(chemins["items_jsonl"]))
        lignes = open(chemins["items_jsonl"], encoding="utf-8").read().strip().split("\n")
        verifier("items.jsonl : 2 lignes", len(lignes) == 2, str(len(lignes)))
        verifier("items.jsonl relisible", json.loads(lignes[1])["donnees"]["titre"] == "B")
        entete = open(chemins["items_csv"], encoding="utf-8").readline().strip().split(",")
        verifier("items.csv : entete url_source,rang + colonnes",
                 entete[:2] == ["url_source", "rang"] and "prix" in entete, str(entete))
        corps = open(chemins["items_csv"], encoding="utf-8").read().strip().split("\n")
        verifier("items.csv : entete + 2 lignes", len(corps) == 3, str(len(corps)))
        verifier("pages.jsonl ecrit", os.path.exists(chemins["pages_jsonl"]))
        s = run.stats()
        verifier("stats : pages/items/codes",
                 s["pages"] == 1 and s["items"] == 2 and s["codes"].get("200") == 1,
                 json.dumps(s["codes"]))
        verifier("stats : file", s["file"].get("faite") == 1 and s["file"].get("attente") == 1,
                 str(s["file"]))
        p = rapport.rediger(tmp, {"cible": a, "run_id": "autotest", "finalite": "autotest",
                                  "moteur": "stdlib", "profil": "chrome", "delai": 1.5,
                                  "jitter": 0.5, "profondeur": 2, "max_pages": 50},
                            s, chemins, run.items(5))
        texte = open(p, encoding="utf-8").read()
        verifier("rapport.md ecrit", os.path.exists(p) and "Rapport de scraping" in texte)
        verifier("rapport.md : finalite et moteur", "autotest" in texte and "stdlib" in texte)
        run.db.close()
        run2 = stockage.Run(tmp)
        verifier("reprise : items conserves", len(run2.items()) == 2)
        verifier("reprise : file conservee", run2.compter_file().get("faite") == 1,
                 str(run2.compter_file()))
        run2.db.close()


def test_personas() -> None:
    print("\n== personas (profils de navigation)")
    noms = personas.noms()
    verifier("catalogue >= 10 personas", len(noms) >= 10, str(len(noms)))
    for p in personas.tous():
        ok, motifs = personas.coherence(p)
        verifier("coherent : %s" % p["nom"], ok, "; ".join(motifs))
    verifier("alias homme", personas.resoudre("homme")["genre"] == "homme")
    verifier("alias femme", personas.resoudre("femme")["genre"] == "femme")
    verifier("alias enfant", personas.resoudre("enfant")["genre"] == "enfant")
    verifier("alias ia", personas.resoudre("ia")["famille"] == "ia")
    verifier("alias humain", personas.resoudre("humain")["famille"] == "humain")
    verifier("alias mobile", personas.resoudre("mobile")["materiel"] == "mobile")
    verifier("fantome -> persona connu", personas.resoudre("fantome")["nom"] in noms)
    try:
        personas.resoudre("style-inexistant")
        verifier("style inconnu refuse", False)
    except KeyError:
        verifier("style inconnu refuse", True)
    pjs, note = personas.pour_js(personas.obtenir("femme-safari-macos"))
    verifier("persona Safari -> equivalent Chromium en JS",
             pjs is not None and pjs["navigateur"] == "chrome" and bool(note), str(note))
    p2, note0 = personas.pour_js(personas.obtenir("homme-chrome-windows"))
    verifier("persona Chromium conserve en JS",
             p2["nom"] == "homme-chrome-windows" and note0 == "")
    pm = personas.obtenir("mobile-homme-android")
    cl = net.ClientTor(persona=pm)
    h = cl._entetes()
    verifier("UA du persona pose", h.get("User-Agent") == pm["ua"])
    verifier("client hints mobile coherents",
             h.get("Sec-CH-UA-Mobile") == "?1" and "Android" in h.get("Sec-CH-UA-Platform", ""))
    h2 = net.ClientTor(persona=personas.obtenir("femme-firefox-linux"))._entetes()
    verifier("Firefox sans client hints", "Sec-CH-UA" not in h2)
    h3 = cl._entetes(referer="http://exemple.test/liste")
    verifier("Referer + Sec-Fetch coherents",
             h3.get("Referer") == "http://exemple.test/liste"
             and h3.get("Sec-Fetch-Site") == "same-origin")


def test_comportement() -> None:
    print("\n== comportement (mode fantome, durcissement)")
    comp = personas.obtenir("homme-chrome-windows")["comportement"]
    lim = comportement.LimiteurFantome(comportement=comp, plancher=0.3, rng=random.Random(42))
    vals = [lim.intervalle("exemple.test") for _ in range(400)]
    verifier("rythme non constant", len({round(v, 3) for v in vals}) > 50)
    verifier("plancher respecte", min(vals) >= 0.3, str(min(vals)))
    verifier("pauses longues presentes",
             sum(1 for v in vals if v > 5.0) >= 10, str(sum(1 for v in vals if v > 5.0)))
    fixe = comportement.LimiteurFantome(comportement=comp, plancher=0.3, rng=_RngFixe())
    a = [fixe.intervalle("h.test") for _ in range(3)]
    verifier("rafale : 1re posee puis 2 courtes", a[0] == 2.5 and a[1] <= 1.2 and a[2] <= 1.2,
             str(a))
    lim2 = comportement.LimiteurFantome(comportement=comp, plancher=2.0, rng=random.Random(1))
    verifier("plancher explicite (--delai) respecte",
             min(lim2.intervalle("h") for _ in range(100)) >= 2.0)
    js = comportement.script_furtif(personas.obtenir("homme-chrome-windows"))
    verifier("script masque navigator.webdriver", "webdriver" in js and "undefined" in js)
    verifier("script WebRTC force en relay", "iceTransportPolicy: 'relay'" in js)
    verifier("script WebRTC vide iceServers (aucun STUN resolu)", "iceServers: []" in js)
    verifier("script WebGL du persona", "37446" in js and "ANGLE (Intel" in js)
    verifier("script langues du persona", '"fr-FR"' in js)
    js_f = comportement.script_furtif(personas.obtenir("femme-firefox-linux"))
    verifier("script Firefox sans objet chrome", '"chromium": false' in js_f)
    args = rendu.arguments_chromium(("127.0.0.1", 9052))
    verifier("proxy socks5 dans les args",
             "--proxy-server=socks5://127.0.0.1:9052" in args)
    verifier("WebRTC non proxifie coupe",
             any("disable_non_proxied_udp" in x for x in args))
    verifier("QUIC desactive", "--disable-quic" in args)
    verifier("extensions desactivees", "--disable-extensions" in args)
    verifier("IPv6 desactive", "--disable-ipv6" in args)
    verifier("prefetch DNS desactive", "--dns-prefetch-disable" in args)


def test_medias(px: FauxProxy) -> None:
    print("\n== medias (extraction + telechargement via le proxy)")
    url = "http://exemple.test/page"
    mm = extraction.extraire_medias(HTML_MEDIA, url, [
        {"url": "http://exemple.test/img/dyn.png", "type": "image/png"}])
    imgs = mm["images"]
    verifier("img src absolue", "http://exemple.test/img/a.png" in imgs)
    verifier("srcset eclate", "http://exemple.test/img/s1.png" in imgs
             and "http://exemple.test/img/s2.png" in imgs, str(imgs))
    verifier("img data-src (lazy)", "http://exemple.test/img/lazy.png" in imgs)
    verifier("og:image", "http://exemple.test/og/img.png" in imgs, str(imgs))
    verifier("video poster", "http://exemple.test/img/poster.png" in imgs)
    verifier("jsonld thumbnailUrl", "http://exemple.test/v/thumb.jpg" in imgs, str(imgs))
    verifier("reponse reseau capturee", "http://exemple.test/img/dyn.png" in imgs)
    vids = mm["videos"]
    verifier("video src + source + jsonld contentUrl",
             "http://exemple.test/video/v.mp4" in vids
             and "http://exemple.test/video/b.webm" in vids
             and "http://exemple.test/v/clip.mp4" in vids, str(vids))
    verifier("audio", "http://exemple.test/audio/son.mp3" in mm["audio"], str(mm["audio"]))
    verifier("flux m3u8 (lien + motif)",
             "http://exemple.test/flux/master.m3u8" in mm["flux"]
             and "https://cdn.exemple.test/live/stream.m3u8?token=1" in mm["flux"],
             str(mm["flux"]))
    verifier("document pdf", "http://exemple.test/docs/doc.pdf" in mm["documents"])
    verifier("alt conserve", mm["details"]["http://exemple.test/img/a.png"]["alt"] == "A")
    verifier("detail type video m3u8", mm["details"][
        "https://cdn.exemple.test/live/stream.m3u8?token=1"]["type"] == "flux")
    verifier("pas de doublon", len(imgs) == len(set(imgs)))
    w, h = medias.dimensions_image(_png(3, 2))
    verifier("dimensions PNG", (w, h) == (3, 2), "%r %r" % (w, h))
    verifier("dimensions GIF", medias.dimensions_image(
        b"GIF89a" + b"\x40\x01\xf0\x00" + b"\x00" * 20) == (320, 240))
    verifier("type_url m3u8", medias.type_url("https://x.test/a/b.m3u8?x=1") == "flux")
    cl = net.ClientTor(profil="chrome", timeout=8.0, identite=FauxProxy.IDENTITE[1],
                       max_bytes=4000)
    items = [
        {"url": "http://exemple.test/img/a.png", "type": "image", "origine": "img"},
        {"url": "http://exemple.test/video/v.mp4", "type": "video", "origine": "video"},
        {"url": "http://exemple.test/page-erreur.png", "type": "image"},
        {"url": "data:image/png;base64,AAAA", "type": "image"},
        {"url": "http://localhost/x.png", "type": "image"},
        {"url": "http://exemple.test/img/trop.png", "type": "image"},
    ]
    with tempfile.TemporaryDirectory(prefix="selftest-medias-") as tmp:
        res = medias.telecharger(cl, items, tmp, max_fichiers=10, max_octets=4000)
        f = res["fichiers"]
        verifier("2 fichiers telecharges", len(f) == 2, str([x.get("url") for x in f]))
        par_url = {x["url"]: x for x in f}
        a = par_url.get("http://exemple.test/img/a.png") or {}
        verifier("image : dims + type + mime",
                 a.get("largeur") == 3 and a.get("hauteur") == 2
                 and a.get("type") == "image" and a.get("mime") == "image/png", str(a)[:200])
        verifier("image : sha256 + fichier ecrit",
                 bool(a.get("sha256")) and os.path.exists(os.path.join(tmp, a.get("fichier", ""))))
        v = par_url.get("http://exemple.test/video/v.mp4") or {}
        verifier("video : type + octets", v.get("type") == "video" and v.get("octets", 0) > 0)
        motifs = " | ".join(r["motif"] for r in res["rejets"])
        verifier("page text/html refusee", "reponse texte" in motifs, motifs)
        verifier("data: refuse", "schema ou hote refuse" in motifs, motifs)
        verifier("localhost refuse", "hote local refuse" in motifs, motifs)
        verifier("trop gros refuse (tronque)", "plus de 4000 octets" in motifs, motifs)
        verifier("rejets comptes", len(res["rejets"]) == 4, str(len(res["rejets"])))
        res2 = medias.telecharger(cl, items, tmp, max_fichiers=1, max_octets=4000)
        verifier("plafond max_fichiers", len(res2["fichiers"]) == 1
                 and any("max_fichiers" in r["motif"] for r in res2["rejets"]))


def test_stockage_medias() -> None:
    print("\n== stockage medias")
    with tempfile.TemporaryDirectory(prefix="selftest-med-run-") as tmp:
        run = stockage.Run(tmp)
        run.ajouter_media("http://exemple.test/", {
            "url": "http://exemple.test/img/a.png", "type": "image", "mime": "image/png",
            "octets": 10, "sha256": "ab" * 32, "fichier": "medias/ab-a.png",
            "largeur": 3, "hauteur": 2, "origine": "img", "alt": "A"})
        s = run.stats()
        verifier("stats : medias + octets", s["medias"] == 1 and s["medias_octets"] == 10)
        ch = run.exporter()
        lignes = open(ch["medias_jsonl"], encoding="utf-8").read().strip().split("\n")
        verifier("medias.jsonl relisible",
                 len(lignes) == 1 and json.loads(lignes[0])["largeur"] == 3)
        verifier("stats medias dans le rapport",
                 "Medias telecharges" in open(
                     rapport.rediger(tmp, {"cible": "http://exemple.test/", "run_id": "t",
                                           "finalite": "autotest", "moteur": "stdlib",
                                           "profil": "chrome", "delai": 1.5, "jitter": 0.5,
                                           "profondeur": 0, "max_pages": 1},
                                     s, ch, []), encoding="utf-8").read())
        run.db.close()


def test_reseau() -> None:
    """Bout en bout sur le vrai Tor (--reseau) : verifier, analyser, crawl, export."""
    import subprocess
    print("\n== reseau reel via Tor (--reseau)")
    print("  proxy : %s:%s" % anonsocks.proxy_addr())
    script = os.path.join(HERE, "scraper.py")
    cp = subprocess.run([sys.executable, script, "verifier", "--json"],
                        capture_output=True, text=True, timeout=180)
    try:
        info = json.loads(cp.stdout or "{}")
    except ValueError:
        info = {}
    sortie = info.get("sortie") or {}
    verifier("verifier --json : code 0 + IsTor", cp.returncode == 0 and sortie.get("ok") is True,
             "rc=%s %s %s" % (cp.returncode, (cp.stderr or "").strip()[:200], cp.stdout[:200]))
    verifier("moteur annonce", info.get("moteur") in ("curl_cffi", "stdlib"),
             str(info.get("moteur")))
    print("  moteur=%s ip=%s ms=%s" % (info.get("moteur"), sortie.get("ip"), sortie.get("ms")))
    cp_ano = subprocess.run([sys.executable, script, "anonymat", "--js", "--json",
                             "--persona", "homme-chrome-windows"],
                            capture_output=True, text=True, timeout=300)
    try:
        ano = json.loads(cp_ano.stdout or "{}")
    except ValueError:
        ano = {}
    verifier("anonymat --js : verdict anonyme",
             cp_ano.returncode == 0 and ano.get("verdict") == "anonyme",
             "rc=%s %s" % (cp_ano.returncode, (cp_ano.stderr or "").strip()[:200]))
    fuites = ano.get("fuites") or {}
    verifier("anonymat : webdriver masque + WebRTC sans candidat",
             fuites.get("webdriver_masque") is True
             and fuites.get("webrtc_aucun_candidat") is True, json.dumps(fuites)[:200])
    verifier("anonymat : timezone, langue et UA du persona",
             fuites.get("timezone") is True and fuites.get("langue") is True
             and fuites.get("ua") is True, json.dumps(fuites)[:200])
    finalite = "autotest du skill scraping-pro (selftest --reseau)"
    with tempfile.TemporaryDirectory(prefix="selftest-net-") as tmp:
        cp2 = subprocess.run([sys.executable, script, "analyser", "https://example.com",
                              "--finalite", finalite, "--sortie", tmp],
                             capture_output=True, text=True, timeout=240)
        verifier("analyser example.com : code 0", cp2.returncode == 0,
                 "rc=%s %s" % (cp2.returncode, (cp2.stderr or "").strip()[:200]))
        js = sorted(f for f in os.listdir(tmp) if f.endswith(".json"))
        res = {}
        if js:
            with open(os.path.join(tmp, js[0]), encoding="utf-8") as f:
                res = json.load(f)
        # La page example.com d'IANA est reduite a ~577 octets (ni h1 ni lien) :
        # on verifie le titre, le code HTTP et la finalite, pas nb_liens.
        meta = res.get("_meta") or {}
        verifier("analyse : titre + code 200 + finalite",
                 "Example Domain" in (res.get("titre") or "") and meta.get("code") == 200
                 and meta.get("finalite") == finalite,
                 "titre=%r meta=%r" % (res.get("titre"), meta))
        cp3 = subprocess.run([sys.executable, script, "crawl", "https://example.com",
                              "--finalite", finalite, "--max-pages", "3", "--delai", "1.0",
                              "--jitter", "0.1", "--timeout", "30", "--sortie", tmp],
                             capture_output=True, text=True, timeout=600)
        verifier("crawl example.com : code 0", cp3.returncode == 0,
                 "rc=%s %s" % (cp3.returncode, (cp3.stderr or "").strip()[:300]))
        dossier = ""
        for r, _d, fichiers in os.walk(tmp):
            if "run.sqlite" in fichiers and "rapport.md" in fichiers:
                dossier = r
        verifier("crawl : run.sqlite + items.jsonl + rapport.md + pages.jsonl",
                 bool(dossier) and all(os.path.exists(os.path.join(dossier, f)) for f in
                                       ("items.jsonl", "pages.jsonl", "items.csv")), dossier)
        if dossier:
            cp4 = subprocess.run([sys.executable, script, "export", dossier],
                                 capture_output=True, text=True, timeout=120)
            verifier("export (re-export d'un run) : code 0", cp4.returncode == 0,
                     (cp4.stderr or "").strip()[:200])
            with open(os.path.join(dossier, "rapport.md"), encoding="utf-8") as f:
                print("\n".join(f.read().splitlines()[:14]))


def main() -> int:
    print("scraping-pro — selftest (hors Tor, hors reseau)")
    px = FauxProxy()
    px.start()
    # Le faux proxy ne vaut que pour les tests hors reseau : les valeurs
    # d'origine (Tor) sont retablies avant test_reseau(), sinon les
    # sous-processus de --reseau viseraient le faux proxy.
    avant = {k: os.environ.get(k) for k in ("SCRAPER_SOCKS", "OSINT_SOCKS")}
    os.environ["SCRAPER_SOCKS"] = "127.0.0.1:%d" % px.port
    os.environ.pop("OSINT_SOCKS", None)
    print("faux proxy SOCKS5 : 127.0.0.1:%d" % px.port)
    try:
        test_garde(px)
        test_socks(px)
        test_net(px)
        test_frontiere()
        test_politesse()
        try:
            rec = recettes.charger(RECETTE)
        except Exception as e:  # pyyaml absent, etc.
            print("\n== recettes\n  [KO] chargement de la recette d'exemple : %s" % e)
            globals()["KO"] += 1
            rec = None
        if rec:
            test_extraction(rec)
            test_recettes(rec)
        test_stockage()
        test_stockage_medias()
        test_personas()
        test_comportement()
        test_medias(px)
    finally:
        px.arreter()
    if "--reseau" in sys.argv[1:]:
        for k, v in avant.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        test_reseau()
    print("\n%d OK, %d KO" % (OK, KO))
    return 0 if KO == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
