"""medias — telechargement des images / videos / audio / flux, via le Tor.

Aucun media n'est ecrit sans passer par le client SOCKS5 (donc par Tor). On
refuse les hotes locaux (bonne pratique SSRF, la garde loopback fait le
reste), les URL non http(s), les reponses texte (page d'erreur piegee), et
tout objet plus gros que `max_octets`. Chaque fichier est nomme par son
SHA-256 : deux telechargements du meme contenu ne creent pas de doublon.
"""
from __future__ import annotations

import hashlib
import os
import re
from urllib.parse import urlsplit

EXT_PAR_TYPE = {
    "image": (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".bmp", ".svg", ".ico"),
    "video": (".mp4", ".webm", ".mov", ".mkv", ".avi", ".m4v", ".ogv"),
    "audio": (".mp3", ".ogg", ".wav", ".m4a", ".flac", ".aac", ".opus"),
    "flux": (".m3u8", ".mpd", ".ts"),
    "document": (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip",
                 ".csv", ".json", ".xml", ".txt"),
}
EXT_EXT = {}
for _t, _exts in EXT_PAR_TYPE.items():
    for _e in _exts:
        EXT_EXT[_e] = _t

MIME_PAR_TYPE = {
    "image/png": "image", "image/jpeg": "image", "image/webp": "image", "image/gif": "image",
    "image/avif": "image", "image/bmp": "image", "image/svg+xml": "image",
    "video/mp4": "video", "video/webm": "video", "video/quicktime": "video",
    "video/x-matroska": "video", "video/ogg": "video",
    "audio/mpeg": "audio", "audio/ogg": "audio", "audio/wav": "audio", "audio/x-wav": "audio",
    "audio/mp4": "audio", "audio/flac": "audio",
    "application/vnd.apple.mpegurl": "flux", "application/x-mpegurl": "flux",
    "application/dash+xml": "flux", "video/mp2t": "flux",
    "application/pdf": "document",
}

_HOTES_REFUSES = {"localhost", "127.0.0.1", "::1", "0.0.0.0", "metadata.google.internal"}


def suffixe(url: str) -> str:
    chemin = urlsplit(url).path or ""
    m = re.search(r"(\.[A-Za-z0-9]{2,5})$", chemin)
    return m.group(1).lower() if m else ""


def type_url(url: str) -> str | None:
    return EXT_EXT.get(suffixe(url))


def type_mime(mime: str) -> str | None:
    return MIME_PAR_TYPE.get((mime or "").split(";")[0].strip().lower())


def dimensions_image(octets: bytes) -> tuple[int | None, int | None]:
    """Largeur/hauteur lues dans l'en-tete (PNG, GIF, JPEG, WebP) — stdlib."""
    b = octets or b""
    if len(b) >= 24 and b[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")
    if len(b) >= 10 and b[:6] in (b"GIF87a", b"GIF89a"):
        return int.from_bytes(b[6:8], "little"), int.from_bytes(b[8:10], "little")
    if len(b) >= 30 and b[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(b):
            if b[i] != 0xFF:
                i += 1
                continue
            marqueur = b[i + 1]
            if marqueur in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB,
                            0xCD, 0xCE, 0xCF):
                h = int.from_bytes(b[i + 5:i + 7], "big")
                w = int.from_bytes(b[i + 7:i + 9], "big")
                return w, h
            if marqueur in (0xD8, 0xD9) or 0xD0 <= marqueur <= 0xD7:
                i += 2
                continue
            if i + 4 > len(b):
                break
            i += 2 + int.from_bytes(b[i + 2:i + 4], "big")
    if len(b) >= 30 and b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        chunk = b[12:16]
        if chunk == b"VP8 " and len(b) >= 30:
            return int.from_bytes(b[26:28], "little") & 0x3FFF, \
                int.from_bytes(b[28:30], "little") & 0x3FFF
        if chunk == b"VP8X" and len(b) >= 30:
            w = 1 + int.from_bytes(b[24:27], "little")
            h = 1 + int.from_bytes(b[27:30], "little")
            return w, h
        if chunk == b"VP8L" and len(b) >= 25:
            bits = int.from_bytes(b[21:25], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    return None, None


def _nom(url: str, sha: str, ext: str) -> str:
    sp = urlsplit(url)
    base = re.sub(r"[^a-z0-9]+", "-", (sp.path or "").rsplit("/", 1)[-1].lower())
    base = base.rsplit(".", 1)[0].strip("-")[:28] or "media"
    return "%s-%s%s" % (sha[:12], base, ext)


def telecharger(client, medias: list, dossier: str, limiteur=None,
                max_fichiers: int = 40, max_octets: int = 25_000_000,
                referer: str | None = None) -> dict:
    """Telecharge les medias via `client` (Tor). Retour : fichiers + rejets."""
    dest = os.path.join(dossier, "medias")
    os.makedirs(dest, exist_ok=True)
    fichiers: list[dict] = []
    rejets: list[dict] = []
    vus: set[str] = set()
    octets_total = 0
    for m in medias:
        if isinstance(m, str):
            m = {"url": m, "type": type_url(m) or "inconnu", "origine": "", "alt": ""}
        url = m.get("url") or ""
        sp = urlsplit(url)
        hote = (sp.hostname or "").lower()
        if sp.scheme not in ("http", "https") or not hote:
            rejets.append({"url": url[:300], "motif": "schema ou hote refuse"})
            continue
        if hote in _HOTES_REFUSES:
            rejets.append({"url": url[:300], "motif": "hote local refuse"})
            continue
        if url in vus:
            continue
        vus.add(url)
        if len(fichiers) >= int(max_fichiers):
            rejets.append({"url": url[:300], "motif": "plafond max_fichiers atteint"})
            continue
        if limiteur is not None:
            try:
                if not limiteur.avant(url):
                    rejets.append({"url": url[:300], "motif": "domaine suspendu"})
                    continue
            except Exception:
                pass
        try:
            rep = client.get(url, referer=referer)
        except Exception as e:
            rejets.append({"url": url[:300], "motif": "erreur: %s" % str(e)[:120]})
            continue
        if rep.status != 200:
            rejets.append({"url": url[:300], "motif": "HTTP %s" % rep.status})
            continue
        ctype = (rep.headers.get("content-type") or "").split(";")[0].strip().lower()
        if ctype.startswith("text/"):
            rejets.append({"url": url[:300], "motif": "reponse texte (pas un media)"})
            continue
        if getattr(rep, "tronque", False) or len(rep.body) > int(max_octets):
            rejets.append({"url": url[:300], "motif": "plus de %d octets" % max_octets})
            continue
        if not rep.body:
            rejets.append({"url": url[:300], "motif": "corps vide"})
            continue
        sha = hashlib.sha256(rep.body).hexdigest()
        t = m.get("type") if m.get("type") not in (None, "", "inconnu") else None
        t = t or type_mime(ctype) or type_url(url) or "autre"
        ext = suffixe(url) or "." + (ctype.split("/")[-1] or "bin")
        nom = _nom(url, sha, ext)
        chemin = os.path.join(dest, nom)
        if not os.path.exists(chemin):
            with open(chemin, "wb") as f:
                f.write(rep.body)
        largeur = hauteur = None
        if t == "image":
            largeur, hauteur = dimensions_image(rep.body)
        octets_total += len(rep.body)
        fichiers.append({
            "url": url, "type": t, "mime": ctype, "octets": len(rep.body),
            "sha256": sha, "fichier": os.path.relpath(chemin, dossier),
            "largeur": largeur, "hauteur": hauteur,
            "origine": m.get("origine", ""), "alt": (m.get("alt") or "")[:200],
        })
    return {"fichiers": fichiers, "rejets": rejets, "octets": octets_total,
            "dossier": dest}
