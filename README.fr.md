![FastNet](docs/assets/banner.svg)

# FastNet

[![CI](https://github.com/OWNER/fastnet/actions/workflows/ci.yml/badge.svg)](https://github.com/OWNER/fastnet/actions/workflows/ci.yml)
[![Docs](https://github.com/OWNER/fastnet/actions/workflows/docs.yml/badge.svg)](https://OWNER.github.io/fastnet/)
[![Licence : MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)

**Trouvez pourquoi votre connexion est lente, en commençant par le câble Ethernet, et téléchargez sans risque sur plusieurs connexions.**

[English](README.md) · [Documentation](docs/index.md) · [Mesures](docs/benchmarks.md) · [Versions](CHANGELOG.md)

> Un logiciel ne peut pas dépasser le débit vendu par votre fournisseur. FastNet ne promet jamais de « boost ». Il mesure, dit quel maillon est en cause et utilise la capacité que vous avez déjà.

## En 30 secondes

Sortie réelle sur un portable dont la liaison Ethernet est en panne :

```text
Ethernet - Intel(R) Ethernet Connection (4) I219-LM
  État       : PAS DE LIEN
  Maximum    : 1000 Mb/s
  30 jours   : 93 coupures (dont 24 en 24 h), meilleure vitesse 100 Mb/s, 13 fois en half-duplex
  Dernière coupure : 2026-12-30 01:26:43
  (les mises en veille et débranchements volontaires comptent aussi)

  [!!] Aucun lien physique : la carte ne détecte rien au bout du câble.
       -> Rebranchez les deux bouts jusqu'au clic, puis essayez un autre port de la box et un autre câble.
  [ !] Lien instable : 24 coupures en 24 h.
       -> Remplacez le câble en premier (Cat 5e ou mieux), puis testez un autre port de la box.
  [ !] Le lien n'a jamais dépassé 100 Mb/s alors que la carte gère 1 Gb/s.
       -> Vérifiez si le port de la box est gigabit. Si oui, le câble n'a que 4 fils utilisables : remplacez-le par un Cat 5e ou mieux.

Internet passe actuellement par le Wi-Fi.
```

## Pourquoi FastNet

| Problème | Ce que fait FastNet |
|---|---|
| « Mon câble est branché mais c'est lent » | Lit la vitesse négociée, le duplex, les coupures et les redémarrages, et dit quoi remplacer |
| « Est-ce mon PC, ma box ou mon fournisseur ? » | Mesure séparément le lien, la box, Internet et le DNS, puis donne la première cause à traiter |
| Un serveur limite chaque connexion | N'ouvre d'autres connexions que si le débit total augmente vraiment |
| Les téléchargements s'arrêtent en route | Reprend, et refuse de mélanger deux versions du fichier distant |

Ce qu'il ne fait **pas** : contourner une limite du fournisseur ou d'un serveur, changer des réglages dans votre dos, désactiver une protection, ou accélérer une ligne déjà pleine.

## Installation

Python 3.10 ou plus récent.

```bash
pipx install git+https://github.com/OWNER/fastnet
```

Depuis une copie de ce dossier :

```bash
python -m pip install .
```

**Sans installer :** `python -m pip install -r requirements.txt`, puis `python main.py ethernet`. Cela marche aussi dans Termux sur Android.

**Windows, sans Python :** double-cliquez sur `NetBoost.bat`. Une page locale s'ouvre avec la carte Ethernet, le suivi du lien en direct et des réglages facultatifs et réversibles.

<img src="docs/assets/netboost.png" alt="NetBoost devant une carte Ethernet sans lien" width="600">

## Démarrage rapide

```bash
fastnet ethernet                 # câble, vitesse, duplex, coupures
fastnet ethernet --watch 120     # bougez le câble et suivez le lien en direct
fastnet diagnose                 # lien, box, Internet, DNS, verdict
fastnet diagnose --load          # latence sous charge en plus (consomme 5 Mo)
fastnet download https://example.com/fichier.iso fichier.iso --sha256 <64 caractères hexadécimaux>
```

## Commandes

| Commande | Options |
|---|---|
| `ethernet` | `--watch S`, `--days N`, `--json` |
| `diagnose` | `--load`, `--load-url URL`, `--days N`, `--json` |
| `download URL FICHIER [MODE]` | `--connections N` (1 à 32), `--sha256 HEX`, `--limit DEBIT` (`500K`, `2M`, octets/s), `--interface NOM`, `--header 'N: V'`, `--discard-partial`, `--progress text\|json\|none` |
| `tune` | simulation par défaut ; `--only CLE`, `--apply`, `--yes`, `--json` |
| `restore` | `--yes`, `--json` |
| `monitor` | `--interval S`, `--once` |

Options générales : `--version`, `--state-dir DOSSIER`, `help`.

`MODE` vaut `auto` (adaptatif, par défaut), `eco` (2 connexions), `balanced` (4) ou `performance` (8).

| Code de sortie | Sens |
|---|---|
| 0 | Succès |
| 1 | Échec |
| 2 | Mauvais usage |
| 3 | Erreur d'intégrité |
| 4 | Disque plein ou non inscriptible |
| 5 | Problème de liaison détecté (`ethernet`) |
| 130 | Interruption |

## Fonctionnement

```mermaid
flowchart LR
  D[Diagnostic<br/>lien, box, Internet, DNS] --> V[Verdict]
  U[URL] --> I[Taille, Range, ETag]
  I --> P[Planificateur<br/>octets manquants]
  P --> W[Travailleurs<br/>Range + If-Range]
  W --> F[(Fichier sur disque)]
  W --> C[Contrôleur<br/>débit mesuré]
  C -->|plus ou moins de connexions| W
  F --> S[Taille et SHA-256]
  S --> R[Renommage atomique]
  F -.->|interruption| P
```

Détails dans [docs/architecture.md](docs/architecture.md).

## Mesures

![Débit comparé à une seule connexion](docs/assets/benchmarks.svg)

<!-- benchmarks:start -->

| Scénario | 1 connexion | `performance` (8) | `auto` | Gain d'`auto` |
|---|---|---|---|---|
| 8 Mio, 2 Mio/s par connexion | **2,0** (1,9–2,0) | **8,5** (6,8–11,5) | **7,3** (5,3–8,2) | ×3,7 |
| 64 Mio, 4 Mio/s par connexion | **4,0** (3,8–4,0) | **24,3** (20,4–25,9) | **16,5** (14,1–30,7) | ×4,1 |
| 8 Mio, même plafond, latence de 300 à 400 ms | **1,8** (1,8–1,8) | **6,6** (5,0–7,4) | **4,1** (3,7–4,2) | ×2,3 |
| 8 Mio, même plafond, 429 au-delà de 4 connexions | **1,9** (1,8–2,0) | **6,5** (5,8–7,0) | **5,4** (3,9–5,6) | ×2,9 |
| 16 Mio, ligne saturée (8 Mio/s partagés) | **7,7** (7,5–8,1) | **7,2** (7,1–7,5) | **7,0** (6,9–7,2) | ×0,9 |
| 64 Mio, sans plafond, boucle locale | **52,1** (45,0–53,7) | **30,6** (26,8–39,1) | **35,5** (29,4–41,3) | ×0,7 |

Médiane en Mio/s (minimum–maximum), 5 essais, Windows 11, Python 3.12.10, serveur local.

<!-- benchmarks:end -->

Ces chiffres viennent d'un serveur local aux limites connues, pas d'Internet. Méthode, chiffres « avant » et données brutes : [docs/benchmarks.md](docs/benchmarks.md).

```bash
python scripts/benchmark.py par-connexion-8m
```

## Limites, clairement

- **Ligne pleine** (`plafond-global` ci-dessus) : plusieurs connexions n'apportent rien et coûtent un peu.
- **Serveur qui limite par adresse** : même résultat. Trop de connexions peuvent même être refusées (`429`) ; FastNet ralentit alors.
- **`auto` n'est pas toujours le plus rapide.** Il démarre avec 4 connexions et a besoin de temps pour mesurer. Sur un fichier court avec un plafond par connexion, `performance` gagne.
- **Le Wi-Fi, le câble et la box** comptent plus que tout réglage de Windows. Voir [docs/tuning.md](docs/tuning.md).
- HTTP/1.1 seulement. HTTP/2 et HTTP/3 ne sont [pas implémentés](docs/roadmap.md).
- Les messages sont en français.

## Face aux autres outils

Vérifié dans les manuels officiels le 30 décembre 2026. Détails et sources : [docs/comparison.md](docs/comparison.md).

| | FastNet | curl | wget2 | aria2 |
|---|---|---|---|---|
| Découpe un fichier sur plusieurs connexions | oui | non | oui, sur option | oui |
| Adapte le nombre de connexions au débit mesuré | oui | – | non | non |
| Vérifie une empreinte fournie | oui | non | Metalink | oui |
| HTTP/2 | non | oui | oui | non |
| Plusieurs miroirs, BitTorrent | non | non | Metalink | oui |
| Explique les défauts Ethernet et Wi-Fi | oui | non | non | non |

Pour des scripts, FTP, HTTP/2 ou des torrents, prenez ces outils : ils sont plus anciens et plus complets.

## Dépannage

| Symptôme | À essayer |
|---|---|
| Lien à 100 Mb/s sur une carte gigabit | Un autre câble (Cat 5e ou mieux, 8 fils), puis un autre port de la box |
| Le lien coupe | `fastnet ethernet --watch 120` en bougeant chaque extrémité |
| Code de sortie 5 | Un problème de liaison a été trouvé : suivez le conseil affiché |
| `Reprise impossible` | Le fichier distant a changé ; le téléchargement repart proprement |

Guide complet : [docs/troubleshooting.md](docs/troubleshooting.md). Questions : [docs/faq.md](docs/faq.md).

## Projet

[Feuille de route](docs/roadmap.md) · [Contribuer](CONTRIBUTING.md) · [Sécurité](SECURITY.md) · [Aide](SUPPORT.md) · [Gouvernance](GOVERNANCE.md) · [Citation](CITATION.cff) · [Licence MIT](LICENSE)
