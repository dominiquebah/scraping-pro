#!/usr/bin/env python3
"""scraper.py — CLI du skill `scraping-pro` (v2 : mode fantome, medias).

Tout le trafic sort par le SOCKS5 Tor 127.0.0.1:9052 (fail-closed : sans
`IsTor: true`, code retour 2). `--finalite` est obligatoire (trace dans le run).

    scraper.py verifier [--json]
    scraper.py personas                 catalogue des profils de navigation
    scraper.py recettes
    scraper.py anonymat --finalite "..." [--persona X] [--js] [--json]
    scraper.py analyser <url>   --finalite "..." [--js] [--persona X] [--fantome]
    scraper.py extraire <url>   --finalite "..." [--recette R] [--js]
    scraper.py medias <url>     --finalite "..." [--type tout|image|video|audio|flux]
                                [--max-fichiers 40] [--max-taille 25000000] [--js]
    scraper.py crawl <url>      --finalite "..." [--recette R]
                                [--profondeur 2] [--max-pages 50] [--js]
                                [--delai 1.5] [--jitter 0.5] [--reprendre RUN]
                                [--persona homme|femme|enfant|ia|...] [--fantome]
    scraper.py export <run-dir>

Personas (--persona / --style) : homme-chrome-windows, femme-chrome-macos,
homme-edge-windows, femme-firefox-linux, homme-firefox-windows,
femme-safari-macos, mobile-homme-android, mobile-femme-android, enfant-android,
enfant-tablette, ia-assistant ; alias : homme, femme, enfant, humain, ia,
mobile, desktop, tablette, fantome/aleatoire. `--fantome` = persona tire au
hasard + identite Tor aleatoire + delais log-normaux + file melangee.

Codes retour : 0 ok, 2 sortie Tor non verifiee (ou anonymat non conforme),
3 cadre (--finalite), 4 recette ou persona invalide, 5 reseau, 6 interdit par
robots.txt (robots.txt non desactivable).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import secrets
import sys
import time
from urllib.parse import urlsplit

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RACINE, "scripts"))

from scraperlib import (VERSION, anonsocks, comportement, extraction, frontiere, medias,  # noqa: E402
                        net, personas, politesse, rapport, recettes, rendu, stockage)

CODES = {"ok": 0, "tor": 2, "cadre": 3, "recette": 4, "reseau": 5, "robots": 6}
DEFAUT_SORTIE = "scraping-sorties"


def _erreur(msg: str) -> None:
    print("[scraping-pro] ERREUR: %s" % msg, file=sys.stderr)


def _dans_venv() -> None:
    """Relance via le venv du skill (curl_cffi + Playwright) s'il existe.

    Comparaison sur `sys.prefix`, pas sur `sys.executable` : le lien
    `.venv/bin/python` pointe sur `/usr/bin/python3`, donc `realpath` est
    identique au systeme et l'ancien test ne relancait jamais.
    """
    if os.environ.get("SCRAPER_DANS_VENV") == "1":
        return
    venv_dir = os.path.join(RACINE, ".venv")
    venv = os.path.join(venv_dir, "bin", "python")
    if not os.path.exists(venv):
        return
    if os.path.realpath(sys.prefix) == os.path.realpath(venv_dir):
        return
    os.environ["SCRAPER_DANS_VENV"] = "1"
    os.execv(venv, [venv, os.path.abspath(__file__)] + sys.argv[1:])


def _horodatage() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def _titre(html: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", html or "", re.S | re.I)
    return extraction.nettoyer(m.group(1))[:200] if m else ""


def _delai(args) -> float:
    return 1.5 if getattr(args, "delai", None) is None else float(args.delai)


def _persona_selon_args(args):
    """(persona, note) depuis --persona/--style et --fantome."""
    style = getattr(args, "persona", None)
    fantome = bool(getattr(args, "fantome", False))
    if not style and not fantome:
        return None, ""
    if not style:
        style = "fantome"
    try:
        p = personas.resoudre(style)
    except KeyError as e:
        _erreur(str(e).strip("'"))
        raise SystemExit(CODES["recette"])
    note = ""
    if getattr(args, "js", False):
        p2, note = personas.pour_js(p)
        if p2 is None:
            _erreur("persona %s : %s" % (p["nom"], note))
            raise SystemExit(CODES["recette"])
        p = p2
    return p, note


def _ctx_persona(client) -> dict:
    p = getattr(client, "persona", None)
    d = {"persona": "", "persona_famille": "", "persona_genre": "",
         "persona_description": "", "persona_note": getattr(client, "persona_note", ""),
         "fantome": bool(getattr(client, "fantome", False)),
         "identite": getattr(client, "identite", None) or ""}
    if p:
        d.update({"persona": p["nom"], "persona_famille": p["famille"],
                  "persona_genre": p["genre"], "persona_description": p["description"]})
    return d


def preparer(args):
    """Garde loopback + cadre + sortie Tor + limiteur + robots."""
    anonsocks.enable_guard()
    if not getattr(args, "finalite", "").strip():
        _erreur("--finalite \"...\" est obligatoire (but declare de la collecte)")
        raise SystemExit(CODES["cadre"])
    persona, note = _persona_selon_args(args)
    fantome = bool(getattr(args, "fantome", False))
    identite = getattr(args, "identite", "") or None
    if fantome and not identite:
        identite = "fantome-" + secrets.token_hex(4)
        args.identite = identite
    client = net.ClientTor(profil=args.profil, timeout=args.timeout, identite=identite,
                           persona=persona, fantome=fantome)
    client.persona_note = note
    etat = client.verifier_sortie()
    if not etat.get("ok"):
        _erreur("sortie Tor NON verifiee (IsTor=%r, %s) — arret fail-closed"
                % (etat.get("is_tor"), etat.get("erreur") or etat.get("ip")))
        raise SystemExit(CODES["tor"])
    if fantome:
        etat["identite"] = identite
        plancher = 0.3 if getattr(args, "delai", None) is None else float(args.delai)
        limiteur = comportement.LimiteurFantome(
            comportement=(persona or {}).get("comportement"), plancher=plancher,
            delai=_delai(args), jitter=args.jitter, rng=random.Random())
    else:
        limiteur = politesse.Limiteur(_delai(args), args.jitter)
    robots = politesse.Robots(client)
    return client, etat, limiteur, robots


def cmd_verifier(args) -> int:
    anonsocks.enable_guard()
    cl = net.ClientTor(profil=args.profil, timeout=20)
    etat = cl.verifier_sortie()
    def _a(m):
        try:
            __import__(m); return True
        except Exception:
            return False
    info = {
        "version": VERSION,
        "moteur": cl.moteur,
        "curl_cffi": net.curl_cffi_dispo(),
        "playwright": rendu.playwright_disponible(),
        "chromium": rendu.chromium_disponible(),
        "bs4": _a("bs4"), "lxml": _a("lxml"), "yaml": _a("yaml"),
        "proxy": "%s:%d" % anonsocks.proxy_addr(),
        "profil": args.profil,
        "personas": len(personas.noms()),
        "sortie": etat,
    }
    if args.json:
        print(json.dumps(info, indent=2, ensure_ascii=False))
    else:
        print("scraping-pro %s — moteur %s (curl_cffi=%s, playwright=%s, chromium=%s)"
              % (info["version"], info["moteur"], info["curl_cffi"],
                 info["playwright"], bool(info["chromium"])))
        print("proxy SOCKS5 %s — sortie Tor: ok=%s ip=%s (%s ms)"
              % (info["proxy"], etat.get("ok"), etat.get("ip"), etat.get("ms")))
    return 0 if etat.get("ok") else CODES["tor"]


def cmd_analyser(args) -> int:
    client, etat, _, robots = preparer(args)
    url = frontiere.normaliser(args.url)
    if not url:
        _erreur("URL invalide")
        return CODES["reseau"]
    ok_robots, motif = robots.peut(url)
    if not ok_robots:
        _erreur("robots.txt interdit %s (%s)" % (url, motif))
        return CODES["robots"]
    if args.js:
        if not rendu.playwright_disponible():
            _erreur("--js demande mais Playwright est absent du venv du skill")
            return CODES["reseau"]
        with rendu.Rendu(client.profil, timeout_ms=int(args.timeout * 1000),
                         attendre=args.attendre,
                         attendre_selecteur=args.attendre_selecteur) as r:
            html = r.html(url)
            code, moteur = r.dernier_code, "playwright"
    else:
        rep = client.get(url)
        code, moteur = rep.status, client.moteur
        html = rep.text() if "html" in (rep.headers.get("content-type") or "").lower() \
            or rep.body[:200].lstrip().startswith(b"<") else ""
    res = extraction.extraire_generique(html, url)
    res["_meta"] = {"code": code, "moteur": moteur, "finalite": args.finalite,
                    "mandat": args.mandat or "", "horodatage": _horodatage()}
    res["_meta"].update(_ctx_persona(client))
    dossier = args.sortie
    os.makedirs(dossier, exist_ok=True)
    p = os.path.join(dossier, "analyse-%s-%s.json" % (
        (urlsplit(url).hostname or "site").replace(":", "_"), _horodatage()))
    with open(p, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print("analyse: %s — HTTP %s (%s) — %d liens, %d formulaires, %d blocs JSON-LD"
          % (url, code if code is not None else "n/a", moteur, res["nb_liens"],
             len(res["formulaires"]), len(res["jsonld"])))
    print("titre: %s" % res["titre"])
    print("ecrit: %s" % p)
    return 0


def _finaliser(dossier: str, ctx: dict, run) -> int:
    chemins = run.exporter()
    stats = run.stats()
    ctx.setdefault("horodatage", time.strftime("%Y-%m-%d %H:%M:%S"))
    p = rapport.rediger(dossier, ctx, stats, chemins, run.items(10))
    print(json.dumps({"dossier": dossier, "pages": stats["pages"], "items": stats["items"],
                      "codes": stats["codes"], "blocages": len(stats["blocages"]),
                      "file": stats["file"], "rapport": p,
                      "items_jsonl": chemins["items_jsonl"],
                      "items_csv": chemins["items_csv"]}, ensure_ascii=False))
    return CODES["ok"]


def _recette_ou_auto(args):
    if not args.recette:
        return None
    try:
        return recettes.charger(args.recette)
    except (OSError, recettes.RecetteInvalide) as e:
        _erreur("recette invalide: %s" % e)
        raise SystemExit(CODES["recette"])


def _slug(url: str) -> str:
    h = urlsplit(url).hostname or "site"
    return re.sub(r"[^a-z0-9]+", "-", h.lower()).strip("-") or "site"


def _page_get(client, ctx_rendu, url, timeout, referer=None):
    """(html, code, entetes, moteur, octets, duree)."""
    t0 = time.monotonic()
    if ctx_rendu is not None:
        html = ctx_rendu.html(url)
        return (html, ctx_rendu.dernier_code, {}, "playwright", len(html),
                time.monotonic() - t0)
    rep = client.get(url, referer=referer)
    ctype = (rep.headers.get("content-type") or "").lower()
    est_html = ("html" in ctype or "xml" in ctype
                or rep.body[:200].lstrip().startswith(b"<"))
    html = rep.text() if est_html else ""
    return html, rep.status, rep.headers, client.moteur, len(rep.body), rep.elapsed


def cmd_extraire(args) -> int:
    client, etat, _, robots = preparer(args)
    rec = _recette_ou_auto(args)
    url = frontiere.normaliser(args.url)
    if not url:
        _erreur("URL invalide")
        return CODES["reseau"]
    run_id = "%s-%s" % (_slug(url), _horodatage())
    dossier = os.path.join(args.sortie, run_id)
    run = stockage.Run(dossier)
    run.meta("run_id", run_id)
    run.meta("depart", url)
    run.meta("finalite", args.finalite)
    run.meta("mandat", args.mandat or "")
    run.meta("persona", (client.persona or {}).get("nom", ""))
    ok_robots, motif = robots.peut(url)
    if not ok_robots:
        h = frontiere.empreinte(url)
        run.enregistrer_page(url=url, empreinte=h, profondeur=0, moteur="robots",
                             blocage="robots.txt (%s)" % motif, titre="")
        run.marquer(h, "robots")
        _erreur("robots.txt interdit %s (%s)" % (url, motif))
        return CODES["robots"]
    ctx_rendu = None
    if args.js:
        if not rendu.playwright_disponible():
            _erreur("--js demande mais Playwright est absent du venv du skill")
            return CODES["reseau"]
        ctx_rendu = rendu.Rendu(client.profil, timeout_ms=int(args.timeout * 1000),
                                attendre=args.attendre,
                                attendre_selecteur=args.attendre_selecteur)
        ctx_rendu.__enter__()
    try:
        html, code, entetes, moteur, octets, duree = _page_get(
            client, ctx_rendu, url, args.timeout)
    finally:
        if ctx_rendu is not None:
            ctx_rendu.__exit__(None, None, None)
    raison = frontiere.blocage(code if code is not None else 200, entetes, html)
    if raison:
        run.enregistrer_page(url=url, empreinte=frontiere.empreinte(url), profondeur=0,
                             code=code, octets=octets, duree=duree, moteur=moteur,
                             blocage=raison, titre=_titre(html))
        run.marquer(frontiere.empreinte(url), "bloque", code)
    else:
        items = (extraction.extraire(html, url, rec) if rec
                 else [extraction.extraire_generique(html, url)])
        for i, it in enumerate(items):
            run.ajouter_item(url, i, it)
        run.enregistrer_page(url=url, empreinte=frontiere.empreinte(url), profondeur=0,
                             code=code, octets=octets, duree=duree, moteur=moteur,
                             titre=_titre(html))
    ctx = {"cible": url, "run_id": run_id, "finalite": args.finalite,
           "mandat": args.mandat or "", "recette": (rec or {}).get("nom", "(generique)"),
           "moteur": moteur, "profil": args.profil, "js": bool(args.js),
           "is_tor": etat.get("is_tor"), "ip_tor": etat.get("ip"),
           "delai": _delai(args), "jitter": args.jitter, "profondeur": 0,
           "max_pages": 1, "suspendus": []}
    ctx.update(_ctx_persona(client))
    return _finaliser(dossier, ctx, run)


def cmd_crawl(args) -> int:
    client, etat, limiteur, robots = preparer(args)
    rec = _recette_ou_auto(args)
    depart = frontiere.normaliser(args.url)
    if not depart:
        _erreur("URL de depart invalide")
        return CODES["reseau"]
    if args.reprendre:
        dossier = os.path.abspath(args.reprendre)
        if not os.path.exists(os.path.join(dossier, "run.sqlite")):
            _erreur("run introuvable: %s" % dossier)
            return CODES["reseau"]
        run = stockage.Run(dossier)
        run_id = run.meta("run_id") or os.path.basename(dossier)
        depart = run.meta("depart") or depart
        if run.meta("profondeur") is not None:
            args.profondeur = int(run.meta("profondeur"))
        if rec is None and run.meta("recette"):
            try:
                rec = recettes.charger(run.meta("recette"))
            except Exception:
                rec = None
    else:
        run_id = "%s-%s" % (_slug(depart), _horodatage())
        dossier = os.path.join(args.sortie, run_id)
        run = stockage.Run(dossier)
        for k, v in (("run_id", run_id), ("depart", depart),
                     ("finalite", args.finalite), ("mandat", args.mandat or ""),
                     ("profondeur", args.profondeur),
                     ("recette", (rec or {}).get("_source") or ""),
                     ("persona", (client.persona or {}).get("nom", "")),
                     ("fantome", "1" if client.fantome else ""),
                     ("debut", time.strftime("%Y-%m-%d %H:%M:%S"))):
            run.meta(k, v)
    sr = (rec or {}).get("scope") or {}
    scope = frontiere.Scope(depart, motifs=sr.get("motifs"), exclusions=sr.get("exclusions"),
                            profondeur=args.profondeur)
    if not args.reprendre:
        run.enfiler(depart, 0)
        pag = (rec or {}).get("pagination") or {}
        if pag.get("type") == "motif" and pag.get("motif"):
            for n in range(int(pag.get("debut", 2)), int(pag.get("max", 50)) + 1):
                u = frontiere.normaliser(pag["motif"].format(n=n))
                if u and scope.accepte(u, 0)[0]:
                    run.enfiler(u, 0, "pagination")
    ctx_rendu = None
    if args.js:
        if not rendu.playwright_disponible():
            _erreur("--js demande mais Playwright est absent du venv du skill")
            return CODES["reseau"]
        ctx_rendu = rendu.Rendu(client.profil, timeout_ms=int(args.timeout * 1000),
                                attendre=args.attendre,
                                attendre_selecteur=args.attendre_selecteur)
        ctx_rendu.__enter__()
    traitees = 0
    try:
        while traitees < args.max_pages:
            row = run.suivant_aleatoire() if client.fantome else run.suivant()
            if row is None:
                break
            url, prof, h = row["url"], row["profondeur"], row["empreinte"]
            ok_robots, motif_robots = robots.peut(url)
            if not ok_robots:
                run.marquer(h, "robots")
                run.enregistrer_page(url=url, empreinte=h, profondeur=prof, moteur="robots",
                                     blocage="robots.txt (%s)" % motif_robots, titre="")
                continue
            if not limiteur.avant(url, robots.delai(url)):
                run.marquer(h, "suspendu")
                continue
            traitees += 1
            ref = row["source"] if str(row["source"] or "").startswith("http") else None
            try:
                html, code, entetes, moteur, octets, duree = _page_get(
                    client, ctx_rendu, url, args.timeout, referer=ref)
            except Exception as e:
                run.marquer(h, "erreur")
                run.enregistrer_page(url=url, empreinte=h, profondeur=prof,
                                     erreur=str(e)[:200], titre="")
                print("  ! %s — %s" % (url, str(e)[:140]), file=sys.stderr)
                continue
            status = code if code is not None else 200
            raison = frontiere.blocage(status, entetes, html)
            if raison:
                limiteur.apres(url, status, entetes)
                run.marquer(h, "bloque", code)
                run.enregistrer_page(url=url, empreinte=h, profondeur=prof, code=code,
                                     octets=octets, duree=duree, moteur=moteur,
                                     blocage=raison, titre=_titre(html))
                print("  x %s — %s" % (url[:110], raison))
                continue
            limiteur.apres(url, status, entetes)
            if not html:
                run.marquer(h, "hors-html", code)
                run.enregistrer_page(url=url, empreinte=h, profondeur=prof, code=code,
                                     octets=octets, duree=duree, moteur=moteur, titre="")
                continue
            items = (extraction.extraire(html, url, rec) if rec
                     else [extraction.extraire_generique(html, url)])
            for i, it in enumerate(items):
                run.ajouter_item(url, i, it)
            for u, _ancre in extraction.extraire_liens(html, url):
                if scope.accepte(u, prof + 1)[0]:
                    run.enfiler(u, prof + 1, url)
            suiv = extraction.page_suivante(html, url, rec) if rec else None
            if suiv and scope.accepte(suiv, 0)[0]:
                run.enfiler(suiv, prof, url)
            run.marquer(h, "faite", code)
            run.enregistrer_page(url=url, empreinte=h, profondeur=prof, code=code,
                                 octets=octets, duree=duree, moteur=moteur,
                                 titre=_titre(html))
            print("  + [%d/%d p%d] %s — %d item(s)"
                  % (traitees, args.max_pages, prof, url[:110], len(items)))
    finally:
        if ctx_rendu is not None:
            ctx_rendu.__exit__(None, None, None)
    ctx = {"cible": depart, "run_id": run_id,
           "horodatage": "%s (debut %s)" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                            run.meta("debut") or "?"),
           "finalite": run.meta("finalite") or args.finalite,
           "mandat": run.meta("mandat") or args.mandat or "",
           "recette": (rec or {}).get("nom", "(generique)"),
           "moteur": "playwright" if ctx_rendu is not None else client.moteur,
           "profil": args.profil, "js": bool(args.js),
           "is_tor": etat.get("is_tor"), "ip_tor": etat.get("ip"),
           "delai": 0.3 if (client.fantome and args.delai is None) else _delai(args),
           "jitter": args.jitter,
           "profondeur": args.profondeur, "max_pages": args.max_pages,
           "suspendus": sorted(limiteur.suspendus)}
    ctx.update(_ctx_persona(client))
    return _finaliser(dossier, ctx, run)


def cmd_personas(args) -> int:
    """Catalogue des personas + controle de coherence."""
    for p in personas.tous():
        ok, motifs = personas.coherence(p)
        print("%-24s %-7s %-7s %-9s %-8s %-17s %s%s"
              % (p["nom"], p["famille"], p["genre"], p["materiel"], p["navigateur"],
                 p["fuseau"], p["description"][:70],
                 "" if ok else "  [INCOHERENT: %s]" % "; ".join(motifs)))
    return 0


def cmd_anonymat(args) -> int:
    """Batterie de controles d'anonymat : sortie Tor + empreinte du navigateur."""
    anonsocks.enable_guard()
    persona, note = _persona_selon_args(args)
    client = net.ClientTor(profil=args.profil, timeout=args.timeout, persona=persona)
    etat = client.verifier_sortie()
    info = {"version": VERSION, "moteur": client.moteur,
            "persona": persona["nom"] if persona else None, "note": note,
            "sortie": etat, "navigateur": None, "fuites": {}, "verdict": "?"}
    fuites: dict = {}
    if args.js:
        if not rendu.playwright_disponible():
            _erreur("--js demande mais Playwright est absent du venv du skill")
            return CODES["reseau"]
        with rendu.Rendu(client.profil, timeout_ms=int(args.timeout * 1000)) as r:
            d = r.diagnostic()
        info["navigateur"] = d
        fuites["webdriver_masque"] = d.get("webdriver") in (None, False)
        fuites["webrtc_aucun_candidat"] = int((d.get("webrtc") or {}).get("candidats") or 0) == 0
        if persona:
            fuites["timezone"] = d.get("timezone") == persona["fuseau"]
            fuites["langue"] = (d.get("langues") or [None])[0] == persona["langue_js"]
            fuites["ua"] = d.get("ua") == persona["ua"]
        info["fuites"] = fuites
    ok = bool(etat.get("ok")) and all(fuites.values() if fuites else [True])
    info["verdict"] = "anonyme" if ok else "NON CONFORME"
    if args.json:
        print(json.dumps(info, indent=2, ensure_ascii=False))
    else:
        print("scraping-pro %s — anonymat" % VERSION)
        print("sortie Tor : ok=%s ip=%s IsTor=%s (%s ms) moteur=%s"
              % (etat.get("ok"), etat.get("ip"), etat.get("is_tor"), etat.get("ms"),
                 client.moteur))
        if persona:
            print("persona : %s (%s, %s)" % (persona["nom"], persona["famille"],
                                             persona["genre"]))
        if info["navigateur"]:
            d = info["navigateur"]
            print("navigateur : ua=%s" % d.get("ua"))
            print("  timezone=%s langues=%s webdriver=%r webrtc_candidats=%s"
                  % (d.get("timezone"), d.get("langues"), d.get("webdriver"),
                     (d.get("webrtc") or {}).get("candidats")))
            print("  ecran=%s fenetre=%s coeurs=%s touch=%s webgl=%s"
                  % (d.get("ecran"), d.get("fenetre"), d.get("coeurs"), d.get("touch"),
                     d.get("webgl")))
            print("fuites : %s" % json.dumps(fuites, ensure_ascii=False))
        print("verdict : %s" % info["verdict"])
    return 0 if ok else CODES["tor"]


def cmd_medias(args) -> int:
    """Extrait puis telecharge les medias d'une page (images, videos, flux...)."""
    client, etat, limiteur, robots = preparer(args)
    url = frontiere.normaliser(args.url)
    if not url:
        _erreur("URL invalide")
        return CODES["reseau"]
    ok_robots, motif = robots.peut(url)
    if not ok_robots:
        _erreur("robots.txt interdit %s (%s)" % (url, motif))
        return CODES["robots"]
    run_id = "%s-%s" % (_slug(url), _horodatage())
    dossier = os.path.join(args.sortie, run_id)
    run = stockage.Run(dossier)
    for k, v in (("run_id", run_id), ("depart", url), ("finalite", args.finalite),
                 ("mandat", args.mandat or ""),
                 ("persona", (client.persona or {}).get("nom", "")),
                 ("fantome", "1" if client.fantome else "")):
        run.meta(k, v)
    ctx_rendu = None
    reponses_reseau: list[dict] = []
    if args.js:
        if not rendu.playwright_disponible():
            _erreur("--js demande mais Playwright est absent du venv du skill")
            return CODES["reseau"]
        ctx_rendu = rendu.Rendu(client.profil, timeout_ms=int(args.timeout * 1000),
                                attendre=args.attendre,
                                attendre_selecteur=args.attendre_selecteur)
        ctx_rendu.__enter__()
    try:
        if ctx_rendu is not None:
            html = ctx_rendu.html(url)
            code = ctx_rendu.dernier_code
            moteur = "playwright"
        else:
            rep = client.get(url)
            code = rep.status
            moteur = client.moteur
            ctype = (rep.headers.get("content-type") or "").lower()
            html = rep.text() if ("html" in ctype or rep.body[:200].lstrip().startswith(b"<")) else ""
    finally:
        if ctx_rendu is not None:
            reponses_reseau = list(ctx_rendu.reponses)
            ctx_rendu.__exit__(None, None, None)
    raison = frontiere.blocage(code if code is not None else 200, {}, html)
    if raison:
        run.enregistrer_page(url=url, empreinte=frontiere.empreinte(url), profondeur=0,
                             code=code, moteur=moteur, blocage=raison, titre=_titre(html))
        run.marquer(frontiere.empreinte(url), "bloque", code)
    else:
        run.enregistrer_page(url=url, empreinte=frontiere.empreinte(url), profondeur=0,
                             code=code, octets=len(html), moteur=moteur, titre=_titre(html))
        run.marquer(frontiere.empreinte(url), "faite", code)
        mm = extraction.extraire_medias(html, url, reponses_reseau)
        cles = {"image": "images", "video": "videos", "audio": "audio",
                "flux": "flux", "document": "documents"}
        choisies = list(cles.values()) if args.type == "tout" else [cles[args.type]]
        liste = []
        for cle in choisies:
            for u in mm[cle]:
                det = mm["details"].get(u, {})
                liste.append({"url": u, "type": det.get("type", cle.rstrip("s")),
                              "origine": det.get("origine", ""), "alt": det.get("alt", "")})
        client.max_bytes = int(args.max_taille) + 1
        res = medias.telecharger(client, liste, dossier, limiteur=limiteur,
                                 max_fichiers=args.max_fichiers,
                                 max_octets=args.max_taille, referer=None)
        for m in res["fichiers"]:
            run.ajouter_media(url, m)
        with open(os.path.join(dossier, "medias-rejets.json"), "w", encoding="utf-8") as f:
            json.dump(res["rejets"], f, ensure_ascii=False, indent=1)
        print("medias: %d telecharge(s), %d rejete(s), %d octets — candidats: %d"
              % (len(res["fichiers"]), len(res["rejets"]), res["octets"], len(liste)))
    ctx = {"cible": url, "run_id": run_id, "finalite": args.finalite,
           "mandat": args.mandat or "", "recette": "(medias)",
           "moteur": moteur, "profil": args.profil, "js": bool(args.js),
           "is_tor": etat.get("is_tor"), "ip_tor": etat.get("ip"),
           "delai": 0.3 if (client.fantome and args.delai is None) else _delai(args),
           "jitter": args.jitter, "profondeur": 0, "max_pages": 1, "suspendus": []}
    ctx.update(_ctx_persona(client))
    return _finaliser(dossier, ctx, run)


def cmd_recettes(args) -> int:
    dossier = args.dossier or os.path.join(RACINE, "recettes")
    fichiers = recettes.lister(dossier)
    if not fichiers:
        print("(aucune recette dans %s)" % dossier)
        return 0
    for f in fichiers:
        try:
            r = recettes.charger(f)
            print("%-28s %-12s %s" % (r["nom"], r["genre"], r["description"][:90]))
            print("  -> %s  (%d champ(s))" % (f, len(r["champs"])))
        except Exception as e:
            print("! %s : %s" % (os.path.basename(f), e))
    return 0


def cmd_export(args) -> int:
    dossier = os.path.abspath(args.run)
    if not os.path.exists(os.path.join(dossier, "run.sqlite")):
        _erreur("run introuvable: %s" % dossier)
        return CODES["reseau"]
    run = stockage.Run(dossier)
    chemins = run.exporter()
    stats = run.stats()
    print(json.dumps({"dossier": dossier, "pages": stats["pages"], "items": stats["items"],
                      "codes": stats["codes"], "fichiers": chemins},
                     ensure_ascii=False, indent=2))
    return 0


def construire_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="scraper.py",
        description="scraping-pro — collecte HTTP furtive et polie, sortie Tor obligatoire")
    p.add_argument("--version", action="version", version="scraping-pro " + VERSION)
    sub = p.add_subparsers(dest="commande", required=True)

    def commun(sp):
        sp.add_argument("--profil", choices=sorted(net.PROFILS), default="chrome")
        sp.add_argument("--timeout", type=float, default=30.0)
        sp.add_argument("--delai", type=float, default=None,
                        help="secondes entre requetes par domaine (defaut 1.5)")
        sp.add_argument("--jitter", type=float, default=0.5)
        sp.add_argument("--persona", "--style", dest="persona", default=None, metavar="STYLE",
                        help="profil de navigation : nom exact, homme|femme|enfant|humain|ia|"
                             "mobile|desktop|tablette|fantome|aleatoire")
        sp.add_argument("--fantome", action="store_true",
                        help="mode fantome : persona aleatoire, identite Tor aleatoire, "
                             "delais log-normaux, file melangee")
        sp.add_argument("--sortie", default=DEFAUT_SORTIE)
        sp.add_argument("--mandat", default="", help="autorisation/mandat (texte libre)")
        sp.add_argument("--finalite", default="", help="but declare de la collecte (obligatoire)")
        sp.add_argument("--js", action="store_true",
                        help="rendu Playwright (Chromium durci sous Tor)")
        sp.add_argument("--attendre", type=float, default=0.0)
        sp.add_argument("--attendre-selecteur", default=None)

    sp = sub.add_parser("verifier", help="etat du moteur et sortie Tor")
    sp.add_argument("--profil", choices=sorted(net.PROFILS), default="chrome")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fonction=cmd_verifier)

    sp = sub.add_parser("personas", help="catalogue des personas de navigation")
    sp.set_defaults(fonction=cmd_personas)

    sp = sub.add_parser("anonymat", help="controles d'anonymat (Tor + empreinte navigateur)")
    sp.add_argument("--profil", choices=sorted(net.PROFILS), default="chrome")
    sp.add_argument("--persona", "--style", dest="persona", default=None, metavar="STYLE")
    sp.add_argument("--fantome", action="store_true")
    sp.add_argument("--js", action="store_true")
    sp.add_argument("--timeout", type=float, default=30.0)
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fonction=cmd_anonymat)

    sp = sub.add_parser("recettes", help="lister les recettes livrees")
    sp.add_argument("--dossier", default=None)
    sp.set_defaults(fonction=cmd_recettes)

    sp = sub.add_parser("medias", help="extraire et telecharger les medias d'une page")
    sp.add_argument("url")
    sp.add_argument("--identite", default="")
    sp.add_argument("--type", choices=["tout", "image", "video", "audio", "flux", "document"],
                    default="tout")
    sp.add_argument("--max-fichiers", type=int, default=40)
    sp.add_argument("--max-taille", type=int, default=25_000_000)
    commun(sp)
    sp.set_defaults(fonction=cmd_medias)

    sp = sub.add_parser("analyser", help="anatomie d'une page (JSON)")
    sp.add_argument("url")
    sp.add_argument("--identite", default="")
    commun(sp)
    sp.set_defaults(fonction=cmd_analyser)

    sp = sub.add_parser("extraire", help="extraire une page (recette ou generique)")
    sp.add_argument("url")
    sp.add_argument("--recette", default=None)
    sp.add_argument("--identite", default="")
    commun(sp)
    sp.set_defaults(fonction=cmd_extraire)

    sp = sub.add_parser("crawl", help="crawl borne, poli, reprenable")
    sp.add_argument("url")
    sp.add_argument("--recette", default=None)
    sp.add_argument("--identite", default="")
    sp.add_argument("--profondeur", type=int, default=2)
    sp.add_argument("--max-pages", type=int, default=50)
    sp.add_argument("--reprendre", default=None, help="dossier d'un run a poursuivre")
    commun(sp)
    sp.set_defaults(fonction=cmd_crawl)

    sp = sub.add_parser("export", help="reexporter un run (JSONL/CSV)")
    sp.add_argument("run")
    sp.set_defaults(fonction=cmd_export)
    return p


def main(argv=None) -> int:
    _dans_venv()
    args = construire_parser().parse_args(argv)
    return args.fonction(args)


if __name__ == "__main__":
    raise SystemExit(main())
