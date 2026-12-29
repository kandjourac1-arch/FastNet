# FastNet

FastNet est un moteur d'optimisation réseau et de téléchargement (PC + mobile/Termux) écrit en Python. Il mesure la qualité de la connexion (latence, jitter, perte), en déduit un état de santé et un mode d'autopilote, et télécharge les fichiers avec **parallélisme HTTP Range**, reprise vérifiée, relances maîtrisées et contrôle d'intégrité.

## Prérequis

- Python 3.12 (testé avec 3.12.10)
- `requests` 2.34.2, `psutil` 7.2.2 (`requirements.txt`)
- Aucune dépendance de test externe : la suite utilise `unittest`.

## Démarrage rapide

```powershell
python main.py help
python main.py diagnose
python main.py download URL FICHIER [MODE] [--connections N] [--sha256 HEX]
python daemon.py [--interval SECONDES] [--once]
```

- `MODE` : `auto` (défaut), `eco` (2 connexions), `balanced` (4), `performance` (8).
- `--connections N` : force N connexions parallèles (entier de 1 à 32).
- `--sha256 HEX` : vérifie l'empreinte SHA-256 du fichier final (supprimé si elle diffère).
- En `auto`, la CLI lance d'abord `diagnose` puis choisit le mode adapté à la santé réseau.

### Exemple

```powershell
python main.py download https://example.com/gros-fichier.iso gros.iso performance --connections 4
```

Le téléchargement :
- utilise un seul flux en dessous de 1 Mio, ou si le serveur n'accepte pas `Range` ;
- découpe les fichiers plus gros en morceaux (256 Kio à 8 Mio selon la taille), avec 2 à 8 connexions (ou `--connections`) ;
- écrit dans un fichier temporaire préalloué, avec reprise (`<sortie>.parts/meta.json`, `state.json`, `data`) ou `<sortie>.part` en flux unique ;
- vérifie la cohérence du `Content-Range`, la taille finale, l'espace disque, et relance uniquement les erreurs réessayables en respectant `Retry-After` ;
- supprime les fichiers temporaires après succès et affiche le débit moyen.

## Tests

```powershell
python -m unittest discover -s tests -v
```

**48 tests** couvrent : mesure réseau (repli hôte/TCP, perte, hors ligne), santé/autopilote/daemon, moteur d'échec, cache atomique, métriques, validation de `--connections`, découpage, petit fichier, parallèle, HEAD 405/redirections, serveur sans Range, `Content-Range` incohérent, 503 `Retry-After: 0`, 404 non réessayé, fichier vide, reprises flux unique et parallèle (ETag, état corrompu, réponse tronquée), SHA-256, espace disque, CLI, daemon, helpers mobiles.

## Benchmark

Le banc `benchmark.py` + `tests/http_server.py` reproduit un serveur qui limite le débit **par connexion** et compare chaque mode à une référence à 1 connexion.

```powershell
python benchmark.py --size-mib 8 --rate-mib 2 --json docs/benchmarks/apres.json --label "mesure"
python benchmark.py --size-mib 64 --rate-mib 8 --json docs/benchmarks/apres_64mib.json --label "64 MiB"
```

Résultats mesurés (détail dans `docs/RECHERCHE.md` §10 et `docs/AUDIT.md`) :

| Scénario | eco (2 conn.) | balanced (4 conn.) | performance (8 conn.) | auto |
|---|---|---|---|---|
| 8 Mio, 2 Mio/s/conn. — avant | +0,9 % | −4,5 % | +1,5 % | +0,4 % |
| 8 Mio, 2 Mio/s/conn. — après (3 mesures) | +58,6 % à +84,6 % | +206,9 % à +238,0 % | +335,4 % à +562,0 % | +355,2 % à +553,0 % |
| 64 Mio, 8 Mio/s/conn. — après (2 mesures) | +55,7 % à +61,4 % | +146,7 % à +201,1 % | +215,4 % à +236,9 % | +299,7 % à +355,7 % |

**Interprétation** : le parallélisme agrège des plafonds par flux ; il n'ajoute pas de bande passante si le goulot est partagé (lien FAI saturé ou plafond par IP). La connexion réelle de la machine de test étant trop lente et instable (RTT 0,5–2,6 s, jitter 0,7–1,6 s, ~10 Ko/s), les gains réels n'ont pas pu être chiffrés ici ; le protocole pour les mesurer sur une vraie connexion est décrit dans `docs/RECHERCHE.md` §10.6.

## Structure

```
config.py                 constantes et profils
main.py                   CLI (diagnose, download, help)
daemon.py                 surveillance continue, journal JSONL, PID
core/                     network, health, autopilot, engine, failure, cache, metrics, console
download/                 manager, parallel, resume, verifier
pc/                       disk, cpu, network_stack
mobile/                   termux, battery, connectivity (Termux:API)
tests/                    http_server.py, test_fastnet.py
benchmark.py              banc de comparaison des modes
docs/AUDIT.md             défauts, corrections, preuves
docs/RECHERCHE.md         recherche complète sur l'amélioration du débit
docs/benchmarks/          résultats JSON avant/après
logs/fastnet.jsonl        journal du daemon (les 62 premières lignes proviennent de l'ancienne version)
```

## Sécurité, fiabilité et limites

- Les fichiers téléchargés ne sont jamais recollés à partir d'octets incohérents : un `Content-Range` invalide redémarre le flux ou bascule en téléchargement unique.
- Le journal du daemon est en ajout seul (JSONL) ; le fichier PID est supprimé à la sortie.
- `logs/fastnet.jsonl` conserve d'anciennes entrées antérieures aux corrections (dont une ligne incohérente documentée dans `docs/AUDIT.md`).
- FastNet ne contourne pas les limites physiques de l'accès Internet et ne modifie pas les réglages système (BBR, SQM, Wi-Fi, DNS, VPN) : ces méthodes sont recensées avec leurs sources dans `docs/RECHERCHE.md`.
