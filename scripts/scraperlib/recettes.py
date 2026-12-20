"""recettes — chargement et validation des recettes d'extraction (YAML/JSON).

Recette minimale :

    nom: ma-liste
    scope: {motifs: ["^https://exemple\\.org/prod"], profondeur: 2}
    pagination: {type: lien, selecteur: "a.next"}
    champs:
      titre:  {css: "h1"}
      prix:   {css: ".prix::text"}
      photo:  {css: "img.principale::attr(src)", absurl: true}
      refs:   {regex: "REF-[0-9]+", mode: liste, portee: texte}
      fiches: {css: "article.produit", multiple: true,
               champs: {nom: {css: "h2"}, url: {css: "a::attr(href)", absurl: true}}}

Un selecteur est soit css (`h1`, `a.next::attr(href)`, `.x::text`), soit
xpath (`//h1/text()`), soit regex. `mode: liste` rend une liste ; sinon une
valeur unique (premiere occurrence). `absurl: true` resout par rapport a
l'URL de la page. `constante`, `defaut` sont acceptes.
"""
from __future__ import annotations

import json
import os

CLES_CHAMP = {"css", "xpath", "regex", "constante", "defaut", "mode", "portee",
              "absurl", "multiple", "champs", "nombre"}
CRIBLE = ("nom", "description", "genre", "scope", "pagination", "champs")


class RecetteInvalide(ValueError):
    pass


def lister(dossier: str) -> list[str]:
    out = []
    if not os.path.isdir(dossier):
        return out
    for f in sorted(os.listdir(dossier)):
        if f.endswith((".yaml", ".yml", ".json")):
            out.append(os.path.join(dossier, f))
    return out


def charger(chemin: str) -> dict:
    with open(chemin, encoding="utf-8") as f:
        if chemin.endswith(".json"):
            doc = json.load(f)
        else:
            try:
                import yaml
            except ImportError as e:
                raise RecetteInvalide("PyYAML absent : recette JSON requise (%s)" % e)
            doc = yaml.safe_load(f)
    rec = valider(doc)
    rec["_source"] = os.path.abspath(chemin)
    return rec


def _champ(chemin: str, spec) -> dict:
    if not isinstance(spec, dict):
        raise RecetteInvalide("%s : objet attendu" % chemin)
    inconnues = set(spec) - CLES_CHAMP
    if inconnues:
        raise RecetteInvalide("%s : cles inconnues %s" % (chemin, sorted(inconnues)))
    if not any(k in spec for k in ("css", "xpath", "regex", "constante")):
        raise RecetteInvalide("%s : une source css/xpath/regex/constante est requise" % chemin)
    mode = spec.get("mode", "texte")
    if mode not in ("texte", "liste"):
        raise RecetteInvalide("%s : mode %r (texte|liste attendu)" % (chemin, mode))
    out = dict(spec)
    out["mode"] = mode
    if spec.get("multiple"):
        sous = spec.get("champs") or {}
        if not isinstance(sous, dict) or not sous:
            raise RecetteInvalide("%s : bloc multiple sans champs" % chemin)
        out["champs"] = {n: _champ("%s.%s" % (chemin, n), s) for n, s in sous.items()}
    return out


def valider(doc) -> dict:
    if not isinstance(doc, dict):
        raise RecetteInvalide("la recette doit etre un objet")
    out = {"nom": str(doc.get("nom") or "sans-nom"),
           "description": str(doc.get("description") or ""),
           "genre": str(doc.get("genre") or "generique"),
           "_source": None}
    scope = doc.get("scope") or {}
    if not isinstance(scope, dict):
        raise RecetteInvalide("scope : objet attendu")
    out["scope"] = {"motifs": [str(x) for x in (scope.get("motifs") or [])],
                    "exclusions": [str(x) for x in (scope.get("exclusions") or [])],
                    "profondeur": int(scope.get("profondeur", 2))}
    pag = doc.get("pagination") or {}
    if not isinstance(pag, dict):
        raise RecetteInvalide("pagination : objet attendu")
    ptype = pag.get("type") or ""
    if ptype not in ("", "lien", "motif"):
        raise RecetteInvalide("pagination.type : lien|motif attendu")
    out["pagination"] = {"type": ptype,
                         "selecteur": pag.get("selecteur"),
                         "motif": pag.get("motif"),
                         "debut": int(pag.get("debut", 2)),
                         "max": int(pag.get("max", 50)),
                         "base": pag.get("base")}
    champs = doc.get("champs") or {}
    if not isinstance(champs, dict):
        raise RecetteInvalide("champs : objet attendu")
    out["champs"] = {str(n): _champ(n, s) for n, s in champs.items()}
    return out
