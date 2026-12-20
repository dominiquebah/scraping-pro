# scraping-pro — collecte web furtive et polie sous Tor

Brique **autonome** en Python 3 pour explorer et extraire des données de pages
**publiques** à travers un proxy SOCKS5 local (Tor), sans compte ni cookie :
analyse d'une page, extraction par recette YAML, crawl borné et reprenable,
téléchargement des médias, export JSONL/CSV et rapport lisible. Chaque résultat
porte sa raison d'être : un blocage ou une erreur n'est jamais un « vide ».

Version 2.0.0 — décembre 2026. Licence MIT.

## Ce que ça fait

| Commande | Résultat |
|---|---|
| `analyser <url>` | anatomie d'une page : titre, métas, h1/h2, liens normalisés, formulaires, JSON-LD, images |
| `extraire <url>` | items extraits par une recette YAML/JSON (CSS, XPath, regex, blocs multiples) ou en mode générique |
| `medias <url>` | images, vidéos, audio, flux (`.m3u8`/`.mpd` listés), documents → téléchargés par Tor dans `<run>/medias/`, nommés par leur SHA-256 |
| `crawl <url>` | file SQLite en largeur (BFS), bornée par `--profondeur` / `--max-pages`, reprise par `--reprendre <run-dir>`, sortie `items.jsonl` + `items.csv` + `pages.jsonl` + `rapport.md` |
| `export <run-dir>` | régénère les exports d'un run |
| `anonymat` | batterie de contrôles : sortie Tor (`IsTor`), empreinte réelle du navigateur en `--js`, verdict `anonyme` / `NON CONFORME` |
| `verifier` | état du moteur (curl_cffi / Playwright / Chromium) et sortie Tor ; code 0 = conforme |
| `personas` / `recettes` | catalogue des 11 personas (contrôle de cohérence) / liste des recettes livrées |

## Ce qui distingue cette brique

- **Garde d'anonymat fail-closed** : tout le trafic sort par le proxy SOCKS5
  local, avec résolution distante (`socks5h`, ATYP=3) — aucun nom n'est résolu
  localement. `anonsocks.enable_guard()` remplace `socket.connect/connect_ex` :
  seule l'adresse du proxy reste joignable, **tout le reste lève
  `BlockedByPolicy`**. Sans sortie Tor vérifiée (`check.torproject.org` →
  `IsTor=true`), aucune commande réseau ne part (code retour 2).
- **Politesse par défaut, non désactivable** : `robots.txt` lu et appliqué
  (refus → code 6, ou page marquée `robots`), délai + jitter par domaine
  (1,5 s + 0,5 s par défaut), `Crawl-delay` prioritaire, `Retry-After` respecté,
  domaine suspendu après 3 refus consécutifs.
- **Aucun contournement de blocage** : un 403/429, un challenge Cloudflare ou un
  captcha arrête la page et l'inscrit dans `rapport.md`. Pas de rotation
  d'identité hors Tor, pas de résolution de captcha.
- **Mode fantôme (`--fantome`)** : 11 personas de navigation cohérents (homme,
  femme, enfant, IA ; desktop/mobile ; fr/en) — UA, client hints, langues,
  fuseau, écran, WebGL, comportement de lecture — plus identité SOCKS5 aléatoire
  (circuit Tor distinct), délais log-normaux avec rafales et pauses longues,
  file mélangée, `Referer` de la page parente. Un persona est un profil de
  variabilité, pas une identité réelle.
- **Empreinte de vrai navigateur** : `curl_cffi` pose une empreinte TLS + HTTP/2
  de Chrome, Firefox, Safari ou Edge ; Chromium durci (`--js`, Playwright)
  quand le JavaScript est requis.
- **Traçabilité** : `rapport.md` porte la finalité, le mandat, la recette, le
  moteur, `IsTor`, la politesse appliquée, les mesures et les blocages ;
  `pages.jsonl` garde code, octets, durée, moteur, titre, blocage, erreur.

## Installation

Prérequis : Python ≥ 3.10 et un proxy SOCKS5 joignable — une instance Tor locale
par défaut sur `127.0.0.1:9052`, configurable par la variable d'environnement
`SCRAPER_SOCKS` (ou `OSINT_SOCKS`) au format `hôte:port`, par exemple
`SCRAPER_SOCKS=127.0.0.1:9050` pour un Tor standard.

```bash
git clone https://github.com/dominiquebah/scraping-pro.git
cd scraping-pro
python3 -m venv .venv
.venv/bin/pip install curl_cffi playwright pyyaml beautifulsoup4 lxml
.venv/bin/playwright install chromium          # uniquement pour --js
.venv/bin/python scripts/selftest.py           # 170 contrôles hors réseau
```

- `scraper.py` se relance **seul** dans `.venv` s'il existe (test sur
  `sys.prefix`) : `python3 scripts/scraper.py …` suffit après l'installation.
- `curl_cffi`, `playwright`, `beautifulsoup4` et `lxml` sont **optionnels** :
  sans `curl_cffi` le moteur retombe sur le client stdlib (`anonsocks.py`,
  HTTP/1.1 seulement) ; sans Playwright/Chromium, `--js` est indisponible.
  `pyyaml` est requis pour les recettes YAML (les recettes JSON passent
  toujours).
- Chromium est cherché dans cet ordre : `SCRAPER_CHROMIUM=/chemin/chrome`, puis
  le répertoire des navigateurs de Playwright (`~/.cache/ms-playwright`, ou
  `PLAYWRIGHT_BROWSERS_PATH` s'il est défini), puis `chromium`,
  `chromium-browser` et `google-chrome` du `PATH`.
- Le selftest n'a pas besoin du réseau (il lance un faux proxy SOCKS5 local) ;
  `--reseau` ajoute un bout en bout contre le vrai Tor.

## Commandes

```bash
python3 scripts/scraper.py verifier [--json]
python3 scripts/scraper.py personas
python3 scripts/scraper.py recettes [--dossier DIR]
python3 scripts/scraper.py anonymat [--persona X|--fantome] [--js] [--json]
python3 scripts/scraper.py analyser <url>  --finalite "..." [--js] [--sortie DIR]
python3 scripts/scraper.py extraire <url>  --finalite "..." [--recette R] [--js] [--sortie DIR]
python3 scripts/scraper.py medias <url>    --finalite "..." [--type tout|image|video|audio|flux|document]
                                [--max-fichiers 40] [--max-taille 25000000] [--js] [--sortie DIR]
python3 scripts/scraper.py crawl <url>     --finalite "..." [--recette R]
                                [--profondeur 2] [--max-pages 50]
                                [--delai 1.5] [--jitter 0.5] [--js]
                                [--reprendre RUN] [--sortie DIR]
python3 scripts/scraper.py export <run-dir>
```

Options communes : `--profil chrome|firefox|safari|edge` (empreinte TLS/UA),
`--timeout`, `--identite "nom"` (identité SOCKS5 → circuit Tor distinct,
`IsolateSOCKSAuth`), `--js` + `--attendre N` / `--attendre-selecteur CSS`
(rendu Playwright), `--persona STYLE` (alias `--style`), `--fantome`,
`--finalite` (obligatoire), `--mandat`.

Codes retour : **0** ok — **2** sortie Tor non vérifiée (ou anonymat non
conforme) — **3** cadre (`--finalite` manquante) — **4** recette ou persona
invalide — **5** réseau / argument — **6** interdit par `robots.txt`.

## Recettes d'extraction (YAML ou JSON)

```yaml
nom: ma-liste
genre: liste
scope:                       # périmètre du crawl
  motifs: ["^https://exemple\\.org/prod"]   # regex autorisées (vides = tout l'hôte)
  exclusions: ["/panier", "\\?sort="]        # regex refusées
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
      lien:  {css: "a::attr(href)", absurl: true}     # résolu par rapport à l'URL de la page
      photo: {xpath: "./img/@src", absurl: true}
```

- Sélecteurs : **css** (`h1`, `a.next::attr(href)`, `.x::text`), **xpath**,
  **regex**, ou `constante` pour une valeur fixe.
- `mode: liste` rend toutes les occurrences, `mode: texte` (défaut) une valeur
  unique ; `absurl`, `nombre`, `portee`, `defaut` sont optionnels.
- Clés admises : `css`, `xpath`, `regex`, `constante`, `defaut`, `mode`,
  `portee`, `absurl`, `multiple`, `champs`, `nombre`. Toute clé inconnue ou tout
  champ sans source est refusé (code 4).
- Les champs **communs** (hors bloc multiple) sont recopiés dans chaque item.
- Recette livrée : `recettes/exemple-liste.yaml`, listée par `recettes`.

## Personas et mode fantôme

- `--persona` accepte un nom (`homme-chrome-windows`, `femme-chrome-macos`,
  `homme-edge-windows`, `femme-firefox-linux`, `homme-firefox-windows`,
  `femme-safari-macos`, `mobile-homme-android`, `mobile-femme-android`,
  `enfant-android`, `enfant-tablette`, `ia-assistant`) ou un alias (`homme`,
  `femme`, `enfant`, `humain`, `ia`, `mobile`, `desktop`, `tablette`,
  `fantome`, `aleatoire`).
- Chaque persona fixe de façon cohérente : User-Agent, client hints
  (`Sec-CH-UA*` pour Chromium seulement), plateforme, langues, fuseau, écran,
  viewport, mobile/tactile, cœurs/mémoire, WebGL, et un comportement de lecture
  (médiane et dispersion des pauses, rafales, pauses longues, défilement).
- `--fantome` : persona tiré au hasard, **identité SOCKS5 aléatoire** (circuit
  Tor distinct), `LimiteurFantome` (délais log-normaux, rafales, pauses
  longues, plancher de politesse), file d'attente mélangée
  (`ORDER BY profondeur, RANDOM()`), `Referer` de la page parente.
- En `--js`, seul Chromium existe : un persona Firefox/Safari bascule sur son
  équivalent Chromium (noté dans `rapport.md`) ; en HTTP, `curl_cffi` utilise
  l'empreinte TLS correspondante (`chrome154`, `firefox135`, `safari184`,
  `edge101`, `chrome131_android`).
- Un persona est un profil de variabilité, pas une identité réelle ni
  l'usurpation d'une personne.

## Médias

`medias` extrait les médias de la page (img `src`/`srcset`/lazy, video/source/
poster, audio, metas `og:`, JSON-LD `contentUrl`/`thumbnailUrl`, liens directs,
motifs `.m3u8/.mpd/.mp4`, réponses réseau capturées par `--js`) puis les
télécharge **via Tor** dans `<run>/medias/`. Chaque fichier est nommé
`<sha256[:12]>-<nom>.<ext>`.

- Refus : schéma non http(s), hôte local, réponse `text/*` (page piégée), objet
  plus gros que `--max-taille` ou au-delà de `--max-fichiers`.
- `medias.jsonl` : url, page, type, mime, octets, sha256, largeur/hauteur
  (PNG/GIF/JPEG/WebP), origine, alt. `medias-rejets.json` liste les refus et
  leur motif.

## Fichiers d'un run

`<sortie>/<hôte>-<AAAAMMJJ-HHMMSS>/` (défaut `scraping-sorties/` dans le dossier
courant) :

| Fichier | Contenu |
|---|---|
| `rapport.md` | cadre (finalité, mandat, recette, moteur, `IsTor`), politesse, mesures, blocages, aperçu de 10 items, liste des fichiers |
| `items.jsonl` | un item par ligne : `url_source`, `rang`, `donnees` |
| `items.csv` | même contenu à plat (colonnes = union des clés, listes en JSON) |
| `pages.jsonl` | une ligne par page : url, profondeur, code, octets, durée, moteur, titre, blocage, erreur |
| `medias.jsonl` | (commande `medias`) un média téléchargé par ligne |
| `medias/` | (commande `medias`) fichiers téléchargés, nommés `<sha256[:12]>-<nom>.<ext>` |
| `medias-rejets.json` | (commande `medias`) refus et motif |
| `run.sqlite` | file d'attente + pages + items + médias ; sert à `--reprendre` et à `export` |

`analyser` écrit un seul fichier : `analyse-<hôte>-<horodatage>.json`.

## Lecture des résultats

- Lire `rapport.md` d'abord : il porte la finalité, le moteur, `IsTor` et les
  blocages. Un run sans item est un résultat (page vide, `robots`, blocage), pas
  un échec silencieux : `pages.jsonl` en donne la raison (`blocage`, `erreur`,
  file `robots`/`bloque`/`suspendu`).
- Un statut 403/429 ou un captcha **n'est pas** contourné : le dire tel quel et
  ne pas relancer le même domaine sans nécessité.
- **Recouper** les champs extraits (`items.jsonl`) avec la page source avant
  toute conclusion : une recette peut rendre des champs vides.

## Cadre d'usage

- **Données publiques uniquement** : pages accessibles sans compte ni
  contournement d'authentification.
- **Finalité obligatoire** : `--finalite "..."` sur chaque commande réseau
  (code retour 3 sinon), recopiée dans `rapport.md`. `--mandat "..."` quand une
  autorisation existe (client, ayant droit).
- **Poli par défaut, non désactivable** : voir plus haut.
- **Aucun contournement de blocage** : ni rotation d'identité hors Tor, ni
  résolution de captcha, ni API privée, ni faux compte.
- **Interdit** : espace privé ou compte tiers, données de personnes sans
  mandat, données de mineurs, pression sur un service (crawl large, délais
  nuls), cibles hors du périmètre autorisé.
- L'agent **ne substitue pas** un `curl` ou un autre outil à la brique : cela
  sortirait du tunnel Tor et du cadre.
- L'utilisateur reste responsable de l'usage qu'il fait des résultats et du
  respect du droit applicable (RGPD et équivalents, conditions d'utilisation
  des sites interrogés).

## Utilisation comme skill d'agent

Le fichier `SKILL.md` suit la convention **Agent Skills** (frontmatter YAML
`name` + `description`, consignes en Markdown) : le dossier peut être déposé tel
quel dans le répertoire de skills d'un runtime d'agent qui lit ce format — par
exemple **ARTEX**, qui charge chaque skill depuis `<skills>/<nom>/SKILL.md` et
expose ses scripts à l'agent.

Ce qu'un runtime doit fournir :

| Exigence | Détail |
|---|---|
| Python 3 | ≥ 3.10 ; venv du skill pour `curl_cffi`, `playwright`, `pyyaml`, `beautifulsoup4`, `lxml` |
| Réseau | un proxy SOCKS5 local joignable (Tor) ; `SCRAPER_SOCKS=hôte:port` pour changer de port |
| Droits | aucun : ni root, ni port privilégié, ni écriture hors du dossier `--sortie` |
| Écriture | un dossier inscriptible pour `--sortie` (par défaut `scraping-sorties/`) |

Dans `SKILL.md`, `${SKILL_DIR}` désigne la racine du dossier du pack (celui qui
contient `SKILL.md`, `scripts/` et `recettes/`). L'agent appelle simplement :

```bash
${SKILL_DIR}/.venv/bin/python ${SKILL_DIR}/scripts/scraper.py verifier
```

puis suit les consignes du fichier : `--finalite` obligatoire, `rapport.md` à
lire avant d'interpréter, aucun `curl` en remplacement (cela sortirait du tunnel
Tor). Sans `${SKILL_DIR}/.venv`, `python3` fonctionne encore en mode dégradé
(moteur stdlib, pas de `--js`, pas de recette YAML).

Limite à connaître : un runtime **hébergé** qui n'offre pas de proxy SOCKS5 local
joignable ne peut pas exécuter les commandes réseau — la brique échoue alors
proprement (fail-closed, code retour 2) au lieu de fuiter en direct.

Si l'hôte sert aussi le proxy, un garde-fou pare-feu est recommandé : refuser
toute sortie directe de l'utilisateur qui exécute la brique (hors loopback) et
fermer le port 53 local, afin qu'aucun nom ne puisse être résolu en clair par
le résolveur système. Le résolveur NSS (`getaddrinfo`, `getent`) n'est jamais
appelé par la brique, mais un outil tiers lancé par le même utilisateur
pourrait le faire.

## Structure du dépôt

```
SKILL.md                          consignes d'utilisation (cadre, commandes, pièges)
recettes/exemple-liste.yaml       recette de démonstration (page de liste + blocs répétés)
scripts/scraper.py                CLI : verifier personas recettes anonymat analyser
                                  extraire medias crawl export
scripts/selftest.py               170 contrôles hors réseau (+ --reseau via Tor)
scripts/scraperlib/__init__.py    VERSION
scripts/scraperlib/anonsocks.py   SOCKS5h (ATYP=3, auth), HTTP/1.1, gzip/deflate/chunked, garde loopback
scripts/scraperlib/net.py         ClientTor : empreinte TLS curl_cffi, repli stdlib, profils, personas, cookies
scripts/scraperlib/personas.py    11 personas cohérents (homme/femme/enfant/IA, desktop/mobile, fr/en)
scripts/scraperlib/comportement.py LimiteurFantome (log-normal, rafales, pauses), script JS furtif, dérive
scripts/scraperlib/politesse.py   robots.txt (cache, fail-closed), Limiteur (délai+jitter, suspension, Retry-After)
scripts/scraperlib/frontiere.py   normalisation d'URL, empreinte, Scope, détection de blocage
scripts/scraperlib/extraction.py  recettes (css/xpath/regex, blocs), liens, page suivante, générique, médias
scripts/scraperlib/medias.py      téléchargement images/vidéos/audio/flux via Tor (SHA-256, dimensions, plafonds)
scripts/scraperlib/recettes.py    chargement + validation des recettes YAML/JSON
scripts/scraperlib/stockage.py    run SQLite (file, pages, items, médias), exports JSONL/CSV
scripts/scraperlib/rapport.py     rapport.md du run
scripts/scraperlib/rendu.py       Playwright + Chromium durci (--js), proxy SOCKS5, diagnostic d'empreinte
```

## Tests

```bash
python3 scripts/selftest.py              # 170 contrôles hors réseau, faux proxy SOCKS5 local
python3 scripts/selftest.py --reseau     # + bout en bout sur le vrai Tor (dont anonymat --js)
python3 scripts/scraper.py verifier --json
python3 scripts/scraper.py personas
python3 scripts/scraper.py anonymat --js --persona femme-chrome-macos --json
```

Attendu hors réseau : `170 OK, 0 KO`.

## Garanties et choix de conception

- **Anonymat fail-closed** : `anonsocks.enable_guard()` remplace
  `socket.connect/connect_ex` ; seule l'adresse du proxy (`127.0.0.1:9052`, ou
  `SCRAPER_SOCKS`/`OSINT_SOCKS`) reste joignable, tout le reste lève
  `BlockedByPolicy`. Les noms d'hôte partent dans la requête SOCKS5 (ATYP=3) :
  aucun DNS local. `--identite` active l'auth SOCKS5 (utilisateur `scraping`,
  mot de passe = identité) pour un circuit distinct (`IsolateSOCKSAuth` côté
  torrc).
- **Sortie Tor vérifiée** avant chaque commande réseau
  (`check.torproject.org` → `IsTor`) ; échec = code 2.
- **Chromium durci** (`--js`) : `--proxy-server=socks5://…`, WebRTC en
  `disable_non_proxied_udp` **et** script d'init qui vide `iceServers` (aucun
  STUN/TURN, donc aucune résolution DNS ni candidat ICE), QUIC/HTTP3 coupé,
  prefetch DNS coupé, IPv6 coupé, extensions et services de fond coupés,
  `navigator.webdriver` masqué, langues/plateforme/cœurs/WebGL du persona.
- **Cadre** : `--finalite` obligatoire (code 3), `--mandat` libre, tous deux
  recopiés dans `rapport.md` et `run.sqlite`.
- **Reprise** : la file vit dans `run.sqlite` (BFS par profondeur, dédoublonnée
  par empreinte d'URL normalisée ; ordre mélangé en mode fantôme) ;
  `--reprendre <run-dir>` poursuit un crawl.

## Limites connues

- Moteur stdlib : HTTP/1.1 sans HTTP/2, TLS Python (empreinte différente d'un
  navigateur) — préférer `curl_cffi` dès que le venv existe.
- Tor est un réseau public : les grands CDN (Cloudflare, DataDome) le
  repèrent ; un persona rend l'empreinte banale, il ne garantit pas le passage
  d'un captcha (et aucun captcha n'est résolu).
- `--js` : les délais du limiteur s'appliquent avant chaque navigation, pas aux
  sous-ressources ; la dérive de lecture ajoute 1 à 4 s par page pour les
  personas humains.
- Médias : les flux HLS/DASH (`m3u8`/`mpd`) sont détectés et listés, pas
  segmentés/téléchargés ; pas de sonde de durée vidéo (`ffprobe` absent) ;
  lecture des dimensions limitée à PNG/GIF/JPEG/WebP.
- La pagination `type: motif` n'enfile que des pages de profondeur 0.
- `robots.txt` en 403 ou illisible bloque tout le domaine ; la 404 autorise.
- Le journal d'un run est une trace applicative ; la preuve d'absence de fuite
  directe reste côté système (connexions sortantes observées hors du tunnel).

## Licence

MIT — voir `LICENSE`.

---

## À propos de l'auteur

**Dominique BAH** — technicien polyvalent informatique & électricité, Bourg-en-Bresse (Ain, France).
Systèmes, réseaux, maintenance, cybersécurité et installations électriques : comprendre le besoin, chercher la cause réelle, livrer une solution durable et vérifiable.

- Site : <https://dominiquebah.fr>
- Courriel : dominiquebah@orange.fr
- Profil et autres dépôts : [github.com/dominiquebah](https://github.com/dominiquebah) — [osint-anon](https://github.com/dominiquebah/osint-anon) · [instagram-pro](https://github.com/dominiquebah/instagram-pro) · [facebook-pro](https://github.com/dominiquebah/facebook-pro)
