"""stockage — run SQLite (file, pages, items) + export JSONL/CSV.

Un run vit dans `<sortie>/<id>/` : `run.sqlite` (reprise possible), puis
`items.jsonl`, `pages.jsonl`, `items.csv`, `rapport.md` en fin de run.
"""
from __future__ import annotations

import csv
import json
import os
import sqlite3
import time

from .frontiere import empreinte

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (cle TEXT PRIMARY KEY, valeur TEXT);
CREATE TABLE IF NOT EXISTS file_attente (
    empreinte TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    profondeur INTEGER NOT NULL DEFAULT 0,
    source TEXT,
    etat TEXT NOT NULL DEFAULT 'attente',
    code INTEGER,
    ajoute REAL NOT NULL,
    traite REAL
);
CREATE TABLE IF NOT EXISTS pages (
    url TEXT PRIMARY KEY,
    empreinte TEXT,
    profondeur INTEGER,
    code INTEGER,
    octets INTEGER,
    type TEXT,
    duree REAL,
    titre TEXT,
    moteur TEXT,
    blocage TEXT,
    erreur TEXT,
    horodatage REAL
);
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url_source TEXT,
    rang INTEGER,
    donnees TEXT NOT NULL,
    horodatage REAL
);
CREATE TABLE IF NOT EXISTS medias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT,
    page TEXT,
    type TEXT,
    mime TEXT,
    octets INTEGER,
    sha256 TEXT,
    fichier TEXT,
    largeur INTEGER,
    hauteur INTEGER,
    origine TEXT,
    alt TEXT,
    horodatage REAL
);
"""


class Run:
    def __init__(self, dossier: str):
        self.dossier = os.path.abspath(dossier)
        os.makedirs(self.dossier, exist_ok=True)
        self.chemin = os.path.join(self.dossier, "run.sqlite")
        self.db = sqlite3.connect(self.chemin)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        self.db.commit()

    def meta(self, cle: str, valeur: str | None = None) -> str | None:
        if valeur is not None:
            self.db.execute("INSERT OR REPLACE INTO meta(cle, valeur) VALUES(?, ?)",
                            (cle, str(valeur)))
            self.db.commit()
            return str(valeur)
        r = self.db.execute("SELECT valeur FROM meta WHERE cle=?", (cle,)).fetchone()
        return r[0] if r else None

    def enfiler(self, url: str, profondeur: int, source: str | None = None) -> bool:
        """True si l'URL est nouvelle et mise en file."""
        h = empreinte(url)
        cur = self.db.execute(
            "INSERT OR IGNORE INTO file_attente(empreinte, url, profondeur, source, ajoute)"
            " VALUES(?,?,?,?,?)", (h, url, profondeur, source, time.time()))
        self.db.commit()
        return cur.rowcount > 0

    def suivant(self):
        return self.db.execute(
            "SELECT * FROM file_attente WHERE etat='attente'"
            " ORDER BY profondeur, ajoute LIMIT 1").fetchone()

    def suivant_aleatoire(self):
        """Mode fantome : ordre melange a profondeur egale (pas de signature BFS)."""
        return self.db.execute(
            "SELECT * FROM file_attente WHERE etat='attente'"
            " ORDER BY profondeur, RANDOM() LIMIT 1").fetchone()

    def marquer(self, h: str, etat: str, code: int | None = None) -> None:
        self.db.execute(
            "UPDATE file_attente SET etat=?, code=?, traite=? WHERE empreinte=?",
            (etat, code, time.time(), h))
        self.db.commit()

    def compter_file(self) -> dict:
        return {r["etat"]: r["n"] for r in self.db.execute(
            "SELECT etat, COUNT(*) n FROM file_attente GROUP BY etat")}

    def enregistrer_page(self, **kw) -> None:
        cols = ("url", "empreinte", "profondeur", "code", "octets", "type",
                "duree", "titre", "moteur", "blocage", "erreur", "horodatage")
        vals = [kw.get(c) for c in cols]
        vals[-1] = kw.get("horodatage") or time.time()
        self.db.execute(
            "INSERT OR REPLACE INTO pages(%s) VALUES(%s)"
            % (",".join(cols), ",".join("?" * len(cols))), vals)
        self.db.commit()

    def ajouter_item(self, url_source: str, rang: int, donnees: dict) -> None:
        self.db.execute(
            "INSERT INTO items(url_source, rang, donnees, horodatage) VALUES(?,?,?,?)",
            (url_source, rang, json.dumps(donnees, ensure_ascii=False), time.time()))
        self.db.commit()

    def ajouter_media(self, page: str, m: dict) -> None:
        self.db.execute(
            "INSERT INTO medias(url, page, type, mime, octets, sha256, fichier, largeur,"
            " hauteur, origine, alt, horodatage) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (m.get("url"), page, m.get("type"), m.get("mime"), m.get("octets"),
             m.get("sha256"), m.get("fichier"), m.get("largeur"), m.get("hauteur"),
             m.get("origine"), m.get("alt"), time.time()))
        self.db.commit()

    def medias(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM medias ORDER BY id")]

    def stats(self) -> dict:
        s: dict = {}
        s["pages"] = self.db.execute("SELECT COUNT(*) FROM pages").fetchone()[0]
        s["items"] = self.db.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        s["medias"] = self.db.execute("SELECT COUNT(*) FROM medias").fetchone()[0]
        s["medias_octets"] = self.db.execute(
            "SELECT COALESCE(SUM(octets),0) FROM medias").fetchone()[0]
        s["octets"] = self.db.execute("SELECT COALESCE(SUM(octets),0) FROM pages").fetchone()[0]
        s["duree_pages"] = self.db.execute(
            "SELECT COALESCE(SUM(duree),0) FROM pages").fetchone()[0]
        s["codes"] = {str(r[0]): r[1] for r in self.db.execute(
            "SELECT code, COUNT(*) FROM pages GROUP BY code")}
        s["blocages"] = [dict(r) for r in self.db.execute(
            "SELECT url, blocage FROM pages WHERE blocage IS NOT NULL")]
        s["file"] = self.compter_file()
        return s

    def items(self, limite: int | None = None) -> list[dict]:
        q = "SELECT url_source, rang, donnees FROM items ORDER BY id"
        if limite:
            q += " LIMIT %d" % int(limite)
        return [{"url_source": r["url_source"], "rang": r["rang"],
                 "donnees": json.loads(r["donnees"])} for r in self.db.execute(q)]

    def exporter(self) -> dict:
        chemins = {}
        lignes = self.items()
        p_items = os.path.join(self.dossier, "items.jsonl")
        with open(p_items, "w", encoding="utf-8") as f:
            for it in lignes:
                f.write(json.dumps(it, ensure_ascii=False) + "\n")
        chemins["items_jsonl"] = p_items
        p_pages = os.path.join(self.dossier, "pages.jsonl")
        with open(p_pages, "w", encoding="utf-8") as f:
            for r in self.db.execute("SELECT * FROM pages ORDER BY horodatage"):
                f.write(json.dumps(dict(r), ensure_ascii=False) + "\n")
        chemins["pages_jsonl"] = p_pages
        colonnes = ["url_source", "rang"]
        for it in lignes:
            for k in it["donnees"]:
                if k not in colonnes:
                    colonnes.append(k)
        p_csv = os.path.join(self.dossier, "items.csv")
        with open(p_csv, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(colonnes)
            for it in lignes:
                plat = {"url_source": it["url_source"], "rang": it["rang"], **it["donnees"]}
                w.writerow([_cellule(plat.get(c)) for c in colonnes])
        chemins["items_csv"] = p_csv
        p_med = os.path.join(self.dossier, "medias.jsonl")
        with open(p_med, "w", encoding="utf-8") as f:
            for m in self.medias():
                f.write(json.dumps(m, ensure_ascii=False) + "\n")
        chemins["medias_jsonl"] = p_med
        return chemins


def _cellule(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)
