"""extraction — selecteurs CSS/XPath/regex, extraction generique, liens."""
from __future__ import annotations

import json
import re
from urllib.parse import urljoin

from .frontiere import normaliser

_ATTR_RE = re.compile(r"::attr\(([^)]+)\)\s*$")
_TEXTE_RE = re.compile(r"::text(?:\(\))?\s*$")
_ESPACE = re.compile(r"[ \t\r\f\v\u00a0]+")


def _soupe(html_text: str):
    from bs4 import BeautifulSoup
    try:
        return BeautifulSoup(html_text, "lxml")
    except Exception:
        return BeautifulSoup(html_text, "html.parser")


def nettoyer(s: str) -> str:
    if s is None:
        return ""
    lignes = [l.strip() for l in str(s).replace("\r", "\n").split("\n")]
    return "\n".join(l for l in lignes if l).strip()


def _decouper(sel: str) -> tuple[str, str | None]:
    m = _ATTR_RE.search(sel or "")
    if m:
        return sel[:m.start()].strip(), m.group(1).strip()
    m = _TEXTE_RE.search(sel or "")
    if m:
        return sel[:m.start()].strip(), None
    return (sel or "").strip(), None


def _xpath(html_text: str, xp: str) -> list[str]:
    from lxml import html as lxhtml
    arbre = lxhtml.fromstring(html_text or "<html></html>")
    out = []
    for r in arbre.xpath(xp):
        if isinstance(r, str):
            out.append(nettoyer(r))
        elif hasattr(r, "text_content"):
            out.append(nettoyer(r.text_content()))
        else:
            out.append(nettoyer(str(r)))
    return out


def _cibler(soupe, sel: str, attr: str | None) -> list[str]:
    vals = []
    for el in soupe.select(sel):
        if attr:
            v = el.get(attr) or ""
            vals.append(v.strip())
        else:
            vals.append(nettoyer(el.get_text(" ")))
    return vals


def _depuis_textes(html_text: str, spec: dict, url: str):
    """Pour regex : choisit la matiere analysee (texte, html ou url)."""
    portee = spec.get("portee") or "texte"
    if portee == "html":
        matiere = html_text
    elif portee == "url":
        matiere = url
    else:
        matiere = _soupe(html_text).get_text(" ")
    return matiere


def _appliquer(spec: dict, html_text: str, url: str) -> list[str]:
    if "constante" in spec:
        return [str(spec["constante"])]
    if "regex" in spec:
        matiere = _depuis_textes(html_text, spec, url)
        vals = re.findall(spec["regex"], matiere, re.S if spec.get("portee") == "html" else 0)
        out = []
        for v in vals:
            out.append(nettoyer(" ".join(v) if isinstance(v, tuple) else v))
        return out
    if "xpath" in spec:
        return _xpath(html_text, spec["xpath"])
    if "css" in spec:
        sel, attr = _decouper(spec["css"])
        return _cibler(_soupe(html_text), sel, attr)
    return []


def extraire_champ(html_text: str, spec: dict, url: str):
    vals = _appliquer(spec, html_text, url)
    if spec.get("absurl"):
        vals = [urljoin(url, v) if v else "" for v in vals]
    if spec.get("nombre"):
        vals = [v for v in vals if re.fullmatch(r"-?\d+(\.\d+)?", v.replace(",", ".").replace(" ", ""))]
        vals = [v.replace(",", ".").replace(" ", "") for v in vals]
    if spec.get("mode") == "liste":
        return vals
    if vals:
        return vals[0]
    return spec.get("defaut")


def selectionner(html_text: str, spec: dict) -> list:
    """Elements d'un bloc `multiple` (css uniquement)."""
    sel, attr = _decouper(spec.get("css") or "")
    if not sel:
        return []
    return _soupe(html_text).select(sel)


def extraire(html_text: str, url: str, recette: dict) -> list[dict]:
    """Applique la recette : liste d'items (un dict par ligne logique)."""
    champs = recette.get("champs") or {}
    communs: dict = {}
    blocs: list[tuple[str, dict]] = []
    for nom, spec in champs.items():
        if spec.get("multiple"):
            blocs.append((nom, spec))
        else:
            communs[nom] = extraire_champ(html_text, spec, url)
    if not blocs:
        return [communs] if any(v not in (None, "", []) for v in communs.values()) else []
    items: list[dict] = []
    for nom_bloc, spec in blocs:
        elements = selectionner(html_text, spec)
        for el in elements:
            morceau = str(el)
            item = dict(communs)
            for s_nom, s_spec in spec.get("champs", {}).items():
                item[s_nom] = extraire_champ(morceau, s_spec, url)
            items.append(item)
    return items


def extraire_liens(html_text: str, url: str) -> list[tuple[str, str]]:
    """Liens <a href> : (url canonique, texte d'ancre), dedupliques."""
    soupe = _soupe(html_text)
    out, vus = [], set()
    for a in soupe.select("a[href]"):
        u = normaliser(a.get("href") or "", url)
        if not u or u in vus:
            continue
        vus.add(u)
        out.append((u, nettoyer(a.get_text(" "))[:120]))
    return out


def page_suivante(html_text: str, url: str, recette: dict) -> str | None:
    """URL de la page suivante (pagination par lien uniquement)."""
    pag = recette.get("pagination") or {}
    if pag.get("type") != "lien" or not pag.get("selecteur"):
        return None
    sel, attr = _decouper(pag["selecteur"])
    for el in _soupe(html_text).select(sel):
        v = (el.get(attr or "href") or "").strip()
        if v:
            u = normaliser(v, url)
            if u:
                return u
    return None


_EXT_MEDIA_RE = re.compile(
    r"https?://[^\s\"'<>\\]+?\.(?:m3u8|mpd|mp4|webm|mov|mkv|mp3|ogg|wav|flac|m4a)"
    r"(?:\?[^\s\"'<>\\]*)?", re.I)


def _srcset(v: str) -> list[str]:
    out = []
    for morceau in (v or "").split(","):
        morceau = morceau.strip()
        if morceau:
            out.append(morceau.split()[0])
    return out


def extraire_medias(html_text: str, url: str, reponses_reseau=None) -> dict:
    """Medias d'une page : images, videos, audio, flux (m3u8/mpd), documents.

    Sources : balises img/srcset/picture, video/source/poster, audio, metas
    og:/twitter:, JSON-LD (contentUrl, thumbnailUrl), liens directs, motifs
    d'URL dans le HTML, et les reponses reseau capturees par `--js`.
    """
    from . import medias as _med
    res = {"images": [], "videos": [], "audio": [], "flux": [], "documents": [],
           "details": {}}
    vus: set[str] = set()

    def ajouter(brut: str, categorie: str, origine: str, alt: str = "") -> None:
        brut = (brut or "").strip()
        if not brut or brut.startswith(("data:", "javascript:", "blob:", "about:")):
            return
        u = urljoin(url, brut)
        if not u.lower().startswith(("http://", "https://")):
            return
        if u in vus:
            return
        vus.add(u)
        cat = _med.type_url(u) or categorie
        if cat not in ("image", "video", "audio", "flux", "document"):
            cat = categorie
        cle = {"image": "images", "video": "videos", "audio": "audio",
               "flux": "flux", "document": "documents"}[cat]
        res[cle].append(u)
        res["details"][u] = {"type": cat, "origine": origine, "alt": (alt or "")[:200]}

    soupe = _soupe(html_text)
    for img in soupe.select("img"):
        alt = img.get("alt") or ""
        for attr_ in ("src", "data-src", "data-original", "data-lazy-src", "data-url"):
            if img.get(attr_):
                ajouter(img.get(attr_), "image", "img:" + attr_, alt)
        if img.get("srcset"):
            for u in _srcset(img.get("srcset")):
                ajouter(u, "image", "img:srcset", alt)
    for src in soupe.select("picture source[srcset], source[srcset]"):
        for u in _srcset(src.get("srcset")):
            ajouter(u, "image", "source:srcset", "")
    for v in soupe.select("video"):
        if v.get("src"):
            ajouter(v.get("src"), "video", "video:src", "")
        if v.get("poster"):
            ajouter(v.get("poster"), "image", "video:poster", "")
        for s in v.select("source[src]"):
            ajouter(s.get("src"), "video", "video:source", "")
    for s in soupe.select("source[src]"):
        ajouter(s.get("src"), _med.type_url(s.get("src") or "") or "audio", "source:src", "")
    for a in soupe.select("audio[src], audio source[src]"):
        ajouter(a.get("src"), "audio", "audio:src", "")
    for m in soupe.select("meta[property], meta[name]"):
        cle = (m.get("property") or m.get("name") or "").lower()
        contenu = m.get("content") or ""
        if cle in ("og:image", "og:image:secure_url", "og:image:url", "twitter:image",
                   "twitter:image:src"):
            ajouter(contenu, "image", "meta:" + cle, "")
        elif cle in ("og:video", "og:video:url", "og:video:secure_url"):
            ajouter(contenu, "video", "meta:" + cle, "")
        elif cle in ("og:audio", "og:audio:url", "og:audio:secure_url"):
            ajouter(contenu, "audio", "meta:" + cle, "")

    def _jsonld(obj, parent=""):
        if isinstance(obj, list):
            for x in obj:
                _jsonld(x, parent)
        elif isinstance(obj, dict):
            t = str(obj.get("@type") or parent)
            for cle in ("contentUrl", "thumbnailUrl", "embedUrl"):
                v = obj.get(cle)
                if isinstance(v, str):
                    if cle == "thumbnailUrl":
                        ajouter(v, "image", "jsonld:thumbnailUrl", "")
                    elif cle == "contentUrl":
                        cat = _med.type_url(v) or ("video" if "video" in t.lower() else "image")
                        ajouter(v, cat, "jsonld:contentUrl", "")
            for cle in ("url", "image"):
                v = obj.get(cle)
                if isinstance(v, str) and _med.type_url(v):
                    ajouter(v, _med.type_url(v), "jsonld:" + cle, "")
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    _jsonld(v, t)
    for sc in soupe.select('script[type="application/ld+json"]'):
        try:
            _jsonld(json.loads(sc.string or sc.get_text() or "null"))
        except ValueError:
            pass

    for a in soupe.select("a[href]"):
        u = a.get("href") or ""
        t = _med.type_url(urljoin(url, u) if u else "")
        if t:
            ajouter(u, t, "lien", nettoyer(a.get_text(" ")))

    for m in _EXT_MEDIA_RE.finditer(html_text or ""):
        u = m.group(0)
        t = _med.type_url(u) or "flux"
        ajouter(u, t, "motif")

    for rep in reponses_reseau or []:
        if isinstance(rep, dict):
            u, ctype = rep.get("url") or "", rep.get("type") or ""
        else:
            u, ctype = (rep + (None, None))[:2]
        cat = _med.type_mime(ctype) or _med.type_url(u)
        if cat and cat != "document":
            ajouter(u, cat, "reseau:%s" % (ctype or "?"), "")
    return res


def extraire_generique(html_text: str, url: str) -> dict:
    """Photographie d'une page sans recette : titres, meta, liens, JSON-LD..."""
    soupe = _soupe(html_text)

    def _meta(cle: str) -> str:
        el = (soupe.select_one('meta[name="%s"]' % cle)
              or soupe.select_one('meta[property="%s"]' % cle))
        return (el.get("content") or "").strip() if el else ""

    metas: dict = {}
    for el in soupe.select("meta[name], meta[property]"):
        k = el.get("name") or el.get("property")
        if k and el.get("content") and k not in metas:
            metas[str(k)] = str(el.get("content"))[:300]
    jsonld = []
    for sc in soupe.select('script[type="application/ld+json"]'):
        try:
            jsonld.append(json.loads(sc.string or sc.get_text() or "null"))
        except ValueError:
            pass
    formulaires = []
    for f in soupe.select("form"):
        formulaires.append({"action": f.get("action") or "",
                            "methode": (f.get("method") or "get").lower(),
                            "champs": [c.get("name") for c in f.select("input[name], select[name], textarea[name]")][:20]})
    images = []
    for img in soupe.select("img[src]"):
        images.append(urljoin(url, img.get("src")))
    liens = extraire_liens(html_text, url)
    return {
        "url": url,
        "lang": (soupe.html.get("lang") if soupe.html else "") or "",
        "titre": nettoyer(soupe.title.get_text()) if soupe.title else "",
        "h1": [nettoyer(x.get_text(" ")) for x in soupe.select("h1")][:10],
        "h2": [nettoyer(x.get_text(" ")) for x in soupe.select("h2")][:15],
        "description": _meta("description"),
        "generator": _meta("generator"),
        "metas": metas,
        "jsonld": jsonld,
        "formulaires": formulaires,
        "images": images[:50],
        "liens": [{"url": u, "ancre": a} for u, a in liens[:200]],
        "nb_liens": len(liens),
    }
