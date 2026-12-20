"""rapport — rapport.md d'un run de scraping (lisible sans relire la base)."""
from __future__ import annotations

import json
import os
import time


def rediger(dossier: str, ctx: dict, stats: dict, chemins: dict,
            apercu: list[dict] | None = None) -> str:
    L = []
    L.append("# Rapport de scraping — %s" % ctx.get("cible", "?"))
    L.append("")
    L.append("- Run : `%s`" % ctx.get("run_id", os.path.basename(dossier)))
    L.append("- Horodatage : %s" % ctx.get("horodatage", time.strftime("%Y-%m-%d %H:%M:%S %Z")))
    L.append("- Finalite declaree : %s" % ctx.get("finalite", "?"))
    if ctx.get("mandat"):
        L.append("- Mandat : %s" % ctx["mandat"])
    L.append("- Recette : %s" % ctx.get("recette", "(generique)"))
    L.append("- Moteur : %s (profil %s)" % (ctx.get("moteur", "?"), ctx.get("profil", "?")))
    if ctx.get("persona"):
        L.append("- Persona : %s (%s, %s) — %s" % (
            ctx.get("persona"), ctx.get("persona_famille", "?"),
            ctx.get("persona_genre", "?"), ctx.get("persona_description", "")))
    if ctx.get("persona_note"):
        L.append("- Rendu JS : %s" % ctx["persona_note"])
    if ctx.get("fantome"):
        L.append("- Mode fantome : actif (identite Tor %s, file melangee, rythme log-normal)"
                 % ctx.get("identite", "?"))
    if ctx.get("js"):
        L.append("- Rendu JavaScript : oui (Playwright, Chromium durci sous Tor)")
    L.append("- Sortie Tor verifiee : IsTor=%s (IP %s)" % (
        ctx.get("is_tor", "?"), ctx.get("ip_tor", "?")))
    L.append("")
    L.append("## Cadre et politesse")
    L.append("")
    L.append("- robots.txt : respecte, aucune option de desactivation.")
    if ctx.get("fantome"):
        L.append("- Delais : mode fantome (log-normal, rafales, pauses longues ; plancher %s s)."
                 % ctx.get("delai"))
    else:
        L.append("- Delai par domaine : %s s + jitter %s s." % (ctx.get("delai"), ctx.get("jitter")))
    L.append("- Profondeur max : %s ; pages max : %s." % (ctx.get("profondeur"), ctx.get("max_pages")))
    if ctx.get("suspendus"):
        L.append("- Domaines suspendus (refus repetes) : %s" % ", ".join(ctx["suspendus"]))
    else:
        L.append("- Aucun domaine suspendu.")
    L.append("")
    L.append("## Resultats")
    L.append("")
    L.append("| Mesure | Valeur |")
    L.append("|---|---|")
    L.append("| Pages traitees | %s |" % stats.get("pages"))
    L.append("| Items extraits | %s |" % stats.get("items"))
    if stats.get("medias"):
        L.append("| Medias telecharges | %s (%s octets) |" % (
            stats.get("medias"), stats.get("medias_octets")))
    L.append("| Octets recus | %s |" % stats.get("octets"))
    L.append("| Duree cumulee des requetes | %.1f s |" % float(stats.get("duree_pages") or 0))
    L.append("| Statuts HTTP | %s |" % json.dumps(stats.get("codes", {}), ensure_ascii=False))
    L.append("| File d'attente | %s |" % json.dumps(stats.get("file", {}), ensure_ascii=False))
    L.append("")
    bl = stats.get("blocages") or []
    if bl:
        L.append("## Blocages observes (aucun contournement tente)")
        L.append("")
        for b in bl[:20]:
            L.append("- %s — %s" % (b.get("blocage"), b.get("url")))
        L.append("")
    if apercu:
        L.append("## Apercu des items (max 10)")
        L.append("")
        for it in apercu[:10]:
            L.append("- `%s` %s" % (it.get("url_source", ""),
                                     json.dumps(it.get("donnees"), ensure_ascii=False)[:300]))
        L.append("")
    L.append("## Fichiers")
    L.append("")
    for nom, chemin in chemins.items():
        L.append("- %s : `%s`" % (nom, os.path.basename(chemin)))
    L.append("- base : `run.sqlite` (reprise possible)")
    L.append("")
    L.append("_scraping-pro — brique autonome, sortie uniquement par Tor (SOCKS5 127.0.0.1:9052)._")
    p = os.path.join(dossier, "rapport.md")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return p
