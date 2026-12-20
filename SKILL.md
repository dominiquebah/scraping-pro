---
name: scraping-pro
description: "Collecte web furtive et polie sous Tor, v2 : analyse d'une page (titre, metas, liens, formulaires, JSON-LD), extraction par recette YAML (CSS/XPath/regex, blocs multiples, pagination), crawl borne et reprenable (profondeur, pages max, delai + jitter par domaine, robots.txt, arret sur blocage), telechargement des medias (images, videos, audio, flux m3u8/mpd) par Tor, export JSONL + CSV et rapport.md. Mode fantome : 11 personas de navigation coherents (homme, femme, enfant, IA ; desktop/mobile), identite Tor aleatoire, delais log-normaux, file melangee. Tout le trafic sort par le SOCKS5 Tor 127.0.0.1:9052 (socks5h, aucun DNS local) avec empreinte TLS de vrai navigateur (curl_cffi) ou Chromium durci (Playwright : WebRTC sans candidat, QUIC/IPv6/extensions/DNS-prefetch coupes) quand le JS est requis. Fail-closed sans sortie Tor verifiee. A invoquer pour toute collecte de donnees publiques."
---

# Scraping furtif et poli (skill `scraping-pro`)

Outil **autonome** (Python 3 + venv local), sans dependance a un outil de scraping tiers.
Toutes les requetes sortent par le proxy SOCKS5 local **127.0.0.1:9052** (Tor
local ; `SCRAPER_SOCKS=hote:port` pour un autre port) ; aucun nom n'est resolu localement (`socks5h`, ATYP=3) ; une garde
loopback fait echouer tout `connect()` hors du proxy. **Fail-closed** : sans
sortie Tor verifiee (`check.torproject.org` -> `IsTor=true`), rien ne part.

## Cadre d'usage (obligatoire)

- **Donnees publiques uniquement** : pages accessibles sans compte ni
  contournement d'authentification.
- **Finalite obligatoire** : `--finalite "..."` sur chaque commande reseau
  (code retour 3 sinon), recopiee dans `rapport.md`. `--mandat "..."` quand une
  autorisation existe (client, ayant droit).
- **Poli par defaut, non desactivable** : `robots.txt` lu et applique (refus
  -> code 6, page marquee `robots`), delai + jitter par domaine (1,5 s + 0,5 s
  par defaut), `Crawl-delay` prioritaire, `Retry-After` respecte, domaine
  suspendu apres 3 refus consecutifs.
- **Aucun contournement de blocage** : un 403/429, un challenge Cloudflare ou
  un captcha arrete la page et l'inscrit dans `rapport.md` (« Blocages
  observes — aucun contournement tente »). Pas de rotation d'identite, pas de
  resolution de captcha.
- **Interdit** (l'agent refuse) : espace prive ou compte tiers, donnees de
  personnes sans mandat, donnees de mineurs, pression sur un service (crawl
  large, delais nuls), cibles hors du perimetre autorise.

## Commandes

```
python3 ${SKILL_DIR}/scripts/scraper.py verifier [--json]
python3 ${SKILL_DIR}/scripts/scraper.py personas
python3 ${SKILL_DIR}/scripts/scraper.py recettes [--dossier DIR]
python3 ${SKILL_DIR}/scripts/scraper.py anonymat [--persona X|--fantome] [--js] [--json]
python3 ${SKILL_DIR}/scripts/scraper.py analyser <url>  --finalite "..." [--js] [--sortie DIR]
python3 ${SKILL_DIR}/scripts/scraper.py extraire <url>  --finalite "..." [--recette R] [--js] [--sortie DIR]
python3 ${SKILL_DIR}/scripts/scraper.py medias <url>    --finalite "..." [--type tout|image|video|audio|flux|document]
                                   [--max-fichiers 40] [--max-taille 25000000] [--js] [--sortie DIR]
python3 ${SKILL_DIR}/scripts/scraper.py crawl <url>     --finalite "..." [--recette R]
                                   [--profondeur 2] [--max-pages 50]
                                   [--delai 1.5] [--jitter 0.5] [--js]
                                   [--reprendre RUN] [--sortie DIR]
python3 ${SKILL_DIR}/scripts/scraper.py export <run-dir>
```

Options communes : `--profil chrome|firefox|safari|edge` (empreinte TLS/UA),
`--timeout`, `--identite "nom"` (identite SOCKS5 -> circuit Tor distinct,
`IsolateSOCKSAuth` cote torrc), `--js` + `--attendre N` /
`--attendre-selecteur CSS` (rendu Playwright), `--persona STYLE` (alias
`--style`), `--fantome`.

- `verifier` : etat du moteur (stdlib / curl_cffi / Playwright / Chromium) et
  sortie Tor. Code 0 = conforme, 2 = Tor non verifie.
- `personas` : catalogue des 11 profils de navigation et controle de coherence.
- `recettes` : liste les recettes livrees dans `${SKILL_DIR}/recettes/`.
- `anonymat` : batterie de controles -> sortie Tor (`IsTor`), et avec `--js`
  empreinte reelle du navigateur (UA, fuseau, langues, `navigator.webdriver`,
  candidats ICE WebRTC) + verdict `anonyme` / `NON CONFORME` (code 2).
- `analyser` : anatomie d'une page -> `<sortie>/analyse-<hote>-<horodatage>.json`
  (titre, metas, h1/h2, liens normalises, formulaires, JSON-LD, images).
- `extraire` : une page -> items selon la recette (ou generique sans recette).
- `medias` : extrait les medias de la page (img src/srcset/lazy, video/source/
  poster, audio, og:, JSON-LD, liens, motifs `.m3u8/.mp4`, reponses reseau en
  `--js`) puis les telecharge via Tor dans `<run>/medias/` (nom = SHA-256,
  dimensions image, plafonds `--max-fichiers` / `--max-taille` ; refus des
  reponses texte, des hotes locaux et des `data:`).
- `crawl` : file d'attente SQLite en largeur (BFS), bornee par `--profondeur`
  et `--max-pages`, reprise par `--reprendre <run-dir>`.
- `export` : re-regenerer `items.jsonl` / `items.csv` / `pages.jsonl` /
  `medias.jsonl` d'un run.

### Personas et mode fantome

- `--persona` accepte un nom (`homme-chrome-windows`, `femme-chrome-macos`,
  `homme-edge-windows`, `femme-firefox-linux`, `homme-firefox-windows`,
  `femme-safari-macos`, `mobile-homme-android`, `mobile-femme-android`,
  `enfant-android`, `enfant-tablette`, `ia-assistant`) ou un alias (`homme`,
  `femme`, `enfant`, `humain`, `ia`, `mobile`, `desktop`, `tablette`,
  `fantome`, `aleatoire`). Un persona regle UA, client hints, langues, fuseau,
  ecran, mobile/tactile, WebGL, et un comportement de lecture.
- `--fantome` : persona au hasard + identite SOCKS5 aleatoire (circuit Tor
  distinct) + delais log-normaux avec rafales et pauses longues + file
  melangee + `Referer` de la page parente. Combiner avec `--persona` pour
  imposer le style, ou seul pour laisser le tirage au sort.
- En `--js`, seul Chromium existe : un persona Firefox/Safari est bascule sur
  son equivalent Chromium (note dans `rapport.md`).
- Un persona est une variation d'empreinte coherente, pas une identite reelle.

### Codes retour

`0` ok — `2` sortie Tor non verifiee (ou anonymat non conforme) — `3` cadre
(`--finalite` manquante) — `4` recette ou persona invalide — `5` reseau /
argument — `6` interdit par robots.txt.

## Fichiers d'un run

`<sortie>/<hote>-<AAAAMMJJ-HHMMSS>/` (defaut `scraping-sorties/` dans le
dossier courant) :

| Fichier | Contenu |
|---|---|
| `rapport.md` | cadre (finalite, mandat, recette, moteur, IsTor), politesse, mesures, blocages, apercu de 10 items, liste des fichiers |
| `items.jsonl` | un item par ligne : `url_source`, `rang`, `donnees` |
| `items.csv` | meme contenu a plat (colonnes = union des cles, listes en JSON) |
| `pages.jsonl` | une ligne par page : url, profondeur, code, octets, duree, moteur, titre, blocage, erreur |
| `medias.jsonl` | (commande `medias`) un media telecharge par ligne : url, page, type, mime, octets, sha256, fichier, largeur/hauteur, origine, alt |
| `medias/` | (commande `medias`) fichiers telecharges, nommes `<sha256[:12]>-<nom>.<ext>` |
| `medias-rejets.json` | (commande `medias`) refus et motif (texte, hote local, trop gros, plafond) |
| `run.sqlite` | file d'attente + pages + items + medias ; sert a `--reprendre` et a `export` |

`analyser` ecrit un seul fichier : `analyse-<hote>-<horodatage>.json`.

## Recettes d'extraction (YAML ou JSON)

```yaml
nom: ma-liste
genre: liste
scope:                       # perimetre du crawl
  motifs: ["^https://exemple\\.org/prod"]   # regex autorisees (vides = tout l'hote)
  exclusions: ["/panier", "\\?sort="]        # regex refusees
  profondeur: 2
pagination: {type: lien, selecteur: "a.next"}   # ou {type: motif, motif: "…{n}…", debut, max}
champs:
  titre: {css: "h1"}                                  # valeur unique (1re occurrence)
  page:  {constante: "liste-produits"}
  refs:  {regex: "REF-[0-9]+", mode: liste, portee: texte}   # portee: texte|html|url
  fiches:                                             # bloc multiple -> un item par bloc
    css: "article.produit"
    multiple: true
    champs:
      nom:   {css: "h2"}
      prix:  {css: ".prix::text", nombre: true}       # ne garde que les nombres, "," -> "."
      lien:  {css: "a::attr(href)", absurl: true}     # resolu par rapport a l'URL de la page
      photo: {xpath: "./img/@src", absurl: true}
```

- Un selecteur est **css** (`h1`, `a.next::attr(href)`, `.x::text`), **xpath**
  ou **regex** ; `constante` sert pour une valeur fixe (page, source).
- `mode: liste` rend une liste (toutes occurrences), `mode: texte` (defaut) une
  valeur unique ; `absurl`, `nombre`, `portee`, `defaut` sont optionnels.
- Cles de champ admises : `css`, `xpath`, `regex`, `constante`, `defaut`,
  `mode`, `portee`, `absurl`, `multiple`, `champs`, `nombre`. Toute cle
  inconnue ou tout champ sans source est refuse (code 4).
- Les champs **communs** (hors bloc multiple) sont recopies dans chaque item.
- Recettes livrees : `${SKILL_DIR}/recettes/*.yaml`, listees par `recettes`.

## Exemples

```
python3 ${SKILL_DIR}/scripts/scraper.py verifier --json
python3 ${SKILL_DIR}/scripts/scraper.py analyser https://exemple.org/ --finalite "veille prix"
python3 ${SKILL_DIR}/scripts/scraper.py extraire https://exemple.org/prod --finalite "veille prix" \
        --recette ${SKILL_DIR}/recettes/exemple-liste.yaml --sortie ~/scraping-sorties
python3 ${SKILL_DIR}/scripts/scraper.py crawl https://exemple.org/ --finalite "veille prix" \
        --mandat "client X" --profondeur 2 --max-pages 20 --delai 2 --jitter 0.8
python3 ${SKILL_DIR}/scripts/scraper.py crawl https://exemple.org/ --finalite "veille prix" \
        --sortie ~/scraping-sorties --reprendre ~/scraping-sorties/exemple-org-20261220-101500
python3 ${SKILL_DIR}/scripts/scraper.py export ~/scraping-sorties/exemple-org-20261220-101500
python3 ${SKILL_DIR}/scripts/scraper.py medias https://exemple.org/galerie --finalite "veille prix" \
        --type image --max-fichiers 10 --sortie ~/scraping-sorties
python3 ${SKILL_DIR}/scripts/scraper.py crawl https://exemple.org/ --finalite "veille prix" \
        --fantome --max-pages 15
python3 ${SKILL_DIR}/scripts/scraper.py analyser https://exemple.org/ --finalite "veille prix" \
        --persona femme --js
python3 ${SKILL_DIR}/scripts/scraper.py anonymat --js --fantome --json
```

## Lecture des resultats

- Lire `rapport.md` d'abord ; il porte la finalite, le moteur, `IsTor` et les
  blocages. Un run sans item est un resultat (page vide, robots, blocage),
  pas un echec silencieux : `pages.jsonl` en donne la raison (`blocage`,
  `erreur`, file `robots`/`bloque`/`suspendu`).
- Un statut 403/429 ou un captcha **n'est pas** contourne : le dire tel quel et
  ne pas relancer le meme domaine sans necessite.
- **Recouper** les champs extraits (`items.jsonl`) avec la page source avant
  toute conclusion ; une recette peut rendre des champs vides.

## Maintenance

- Moteur : `scripts/scraperlib/net.py` (curl_cffi + repli stdlib, personas,
  Referer), `anonsocks.py` (SOCKS5h, garde fail-closed), `personas.py`
  (catalogue + coherence), `comportement.py` (LimiteurFantome, script furtif,
  derive), `politesse.py` (robots.txt + limiteur), `frontiere.py`
  (normalisation, empreinte, scope, blocage), `extraction.py` (+ medias),
  `medias.py` (telechargement via Tor), `recettes.py`, `stockage.py` (SQLite +
  exports), `rapport.py`, `rendu.py` (Chromium durci, diagnostic).
- CLI : `scripts/scraper.py` ; controles : `python3 ${SKILL_DIR}/scripts/selftest.py`
  (170 controles hors reseau ; `--reseau` ajoute le bout en bout Tor, dont
  `anonymat --js`).
- Venv : `${SKILL_DIR}/.venv` (`curl_cffi`, `playwright`, `pyyaml`,
  `beautifulsoup4`, `lxml`) ; `scraper.py` s'y relance seul (`sys.prefix`).
  Chromium : `playwright install chromium` (ou `SCRAPER_CHROMIUM=/chemin/chrome`,
  ou un Chromium systeme dans PATH).
- Apres modification : `python3 ${SKILL_DIR}/scripts/selftest.py` puis
  `scraper.py verifier` (attendu `IsTor=true` sous Tor).
- Pieges connus : `.venv/bin/python` pointe sur `/usr/bin/python3` (comparer
  `sys.prefix`, pas `realpath(sys.executable)`) ; `curl_cffi` exige le proxy
  complet avec identite (`socks5h://scraping:<id>@hote:port`) ; un echec
  `robots.txt` (403 ou illisible) est **fail-closed** (tout refuse) ;
  un serveur STUN par nom d'hote (ex. `stun.l.google.com`) est resolu **avant**
  d'appliquer la politique WebRTC (fuite DNS constatee le 20/12/2026) -> le
  script furtif vide `iceServers` et le diagnostic utilise une IP litterale ;
  un garde-fou pare-feu doit aussi refuser le port 53 loopback a l'utilisateur
  qui execute la brique.
