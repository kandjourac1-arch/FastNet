# Audit de FastNet — défauts, corrections et preuves

Premier audit : 29 décembre 2026 (§1 à §5). Second audit : 30 décembre 2026, version 1.0.0 (§6).
Les noms de fichiers des §1 à §5 sont ceux d'avant la mise en paquet (`src/fastnet/`).
Environnement : Windows, Python 3.12.10, `requests` 2.34.2, `psutil` 7.2.2 (pas de `pytest` : suite `unittest`).

## 1. Méthode

1. Lecture de tous les modules du projet (`main.py`, `daemon.py`, `config.py`, `core/`, `download/`, `pc/`, `mobile/`, `logs/`).
2. Reproduction des défauts avant correction (moteur d'échec, incohérence santé/autopilote, reprise avec `Content-Range` décalé, etc.).
3. Mise en place d'un banc d'essai local reproductible : `tests/http_server.py` (serveur HTTP limitant le débit **par connexion**, avec Range, HEAD, redirections, pannes 503, `Content-Range` faussé, réponses tronquées) et `benchmark.py` (compare chaque mode à une référence à 1 connexion).
4. Réécriture/correction des modules fautifs, puis validation par **48 tests `unittest`** (`tests/test_fastnet.py`) et par des exécutions réelles de la CLI et du daemon.
5. Limite d'environnement : la connexion Internet réelle est extrêmement lente et instable (RTT 0,5–2,6 s, jitter 0,7–1,6 s mesurés, ~10 Ko/s vers Cloudflare). Les mesures réelles ne sont donc pas exploitables pour chiffrer un gain ; le banc local isole le cas où le débit est plafonné **par connexion**, ce qui est le levier principal de FastNet. La portée et les limites sont détaillées dans `docs/RECHERCHE.md` §10.

## 2. Synthèse des défauts

| # | Défaut identifié | Cause / impact | Correction apportée | Preuve |
|---|---|---|---|---|
| 1 | Seuil de parallélisme à **25 Mio** : tout fichier plus petit était téléchargé en un seul flux | Aucun gain sur les fichiers courants (un fichier de 8 Mio utilisait 1 connexion) | Seuil `MIN_PARALLEL_SIZE = 1 Mio`, profils de morceaux selon la taille (256 Kio → 8 Mio), plafond `MAX_CHUNKS = 4096` | `docs/benchmarks/avant.json` (gains ≈ 0 %) vs `apres*.json` (+58,6 % à +562 %) ; `test_choose_chunk_size_and_segments` |
| 2 | Découpage `segments = min(connections, size)` calculé **en octets** ; `--connections` non validé et non prioritaire | Jusqu'à 32 connexions pour un fichier de 32 octets ; valeurs invalides acceptées (`0`, `33`, `True`, `"4"`, `2.5`) | Validation stricte `1..32` (entiers uniquement, `bool` refusé), `workers = connections`, `choose_segments()` basé sur le nombre de morceaux | `test_connections_validation`, `test_choose_chunk_size_and_segments`, `CommandLineTests` (code retour 2) |
| 3 | Incohérence des barèmes : santé → `excellent` à 80/100, autopilote → `balanced` (seuil 85), daemon → autre logique encore | Un réseau sain pouvait être classé « excellent » puis bridé en mode `balanced` ; le daemon écrivait des états incohérents | Barème unique dans `HealthEngine` (85 / 60 / 40), `AutoPilot` piloté par `status` (repli score avec les mêmes seuils), `daemon.adaptation()` aligné | `test_score_and_status_boundaries`, `test_autopilot_legacy_score_only`, `test_daemon_adaptation_matches_status` ; ancien journal `logs/fastnet.jsonl` ligne 61 |
| 4 | `FailureEngine.retry(..., retries=0)` levait `TypeError: exceptions must derive from BaseException` | `raise last_error` avec `last_error = None` ; gestion d'échec inutilisable avec 0 tentative | `ValueError` si `retries < 1`, backoff exponentiel plafonné (`max_delay`), jitter optionnel, dernière erreur propagée | `test_failure_engine_rejects_zero_retries`, `test_failure_engine_retries_and_backoff`, `test_failure_engine_raises_last_error` |
| 5 | Sockets TCP non fermés (`_tcp_connect`, `internet_available`) | Fuite de descripteurs à chaque mesure / diagnostic | `with socket.create_connection(...)` : fermeture garantie | `test_internet_available_closes_socket_and_falls_back` (mock `__enter__`/`__exit__`) |
| 6 | Reprise sans validation du `Content-Range` | Un serveur renvoyant un décalage de 1 octet faisait échouer ou corrompait le fichier recollé | Analyse de `Content-Range` (`bytes début-fin/total`), contrôle du début et du total ; flux unique : redémarrage propre ; morceau : reprise à zéro ou `RangeUnsupported` → repli en flux unique | `test_single_stream_resume_incoherent_restarts`, `test_parallel_resume_incoherent_range_recovers`, `test_range_refused_after_analysis_falls_back` |
| 7 | `Retry-After` ignoré ; erreurs 4xx réessayées | Attentes inutiles ou tempêtes de requêtes sur 404/503 | Lecture de `Retry-After` (secondes ou date HTTP, plafonné à 30 s), 4xx non réessayables immédiatement, backoff pour le reste | `test_retry_after_zero_is_honoured` (2 × 503 `Retry-After: 0` avec `retry_base_delay = 5` → < 2 s), `test_non_retryable_404_is_not_retried` |
| 8 | Une seule `requests.Session` partagée entre threads ; `max_retries` implicite | Contention et comportement non déterministe des connexions ; les Range pouvaient porter sur un contenu décompressé | Session principale + **une session par thread** (thread-local), keep-alive, `max_retries=0` (retries gérés explicitement), `Accept-Encoding: identity` | Code `DownloadManager._worker_session` ; tests de téléchargement parallèle (12 requêtes Range pour 3 Mio) |
| 9 | Assemblage final des morceaux coûteux et journal de reprise réécrit à chaque morceau | Micro-banc sur ce disque : 32 fichiers de 256 Kio écrits en 0,04 s mais **0,856 s** pour les recoller ; les écritures répétées de `state.json` pénalisaient les gros fichiers | Fichier temporaire unique préalloué (`data`), écritures à offsets sous verrou, `os.replace` final, journal `state.json` versionné et validé, écritures lissées (≥ 0,5 s entre deux sauvegardes, vidage sur erreur) | `docs/benchmarks/apres*.json` : performance 8 Mio 0,61–1,03 s (contre ~4,0 s avant) ; 64 Mio éco +55,7 % / +61,4 % ; `test_parallel_resume_ignores_corrupt_or_inconsistent_state` |
| 10 | Découverte du fichier basée uniquement sur HEAD | Échec sur les serveurs refusant HEAD (405), redirections non suivies, fichiers vides, serveurs ignorant Range | HEAD avec redirections ; sinon sonde `Range: bytes=0-0` ; cas `416 bytes */0` (fichier vide) ; repli flux unique si le serveur répond 200 ou ne respecte pas Range | `test_redirect_and_head_405`, `test_empty_file`, `test_server_ignoring_range_falls_back_to_single_stream` |
| 11 | CLI : erreurs peu explicites, pas de codes retour, absence de vérification d'intégrité | Automatisation difficile, fichiers corrompus acceptés silencieusement | Codes retour 0/1/2, `UsageError`, `--connections` 1..32, `--sha256` (64 hexadécimaux), vérification SHA-256 après téléchargement (`IntegrityError` + suppression du fichier) | `CommandLineTests`, `test_sha256_verification`, exécution CLI locale de bout en bout (code 0, SHA-256 vérifié) |
| 12 | Aucun contrôle de l'espace disque | Échec après un long téléchargement ou disque rempli | Vérification via `pc/disk.py` avant de commencer (marge de 5 % + 16 Mio) | `test_insufficient_disk_space_is_detected` (0 requête GET, aucun fichier créé) |
| 13 | Daemon : pas de journal, pas de PID, pas d'options `--once`/`--interval`, barre de score non bornée, `clear` sous Windows | Surveillance inexploitable, PID obsolète, plantage d'affichage | Journal JSONL (`logs/fastnet.jsonl`), PID écrit puis supprimé, `argparse` avec validation de `--interval`, `bar()` bornée 0..100, `clear_screen()` compatible Windows et sans effet si la sortie est redirigée | `DaemonTests` ; exécution `python daemon.py --once --interval 0` (journal 63 lignes, aucun `fastnet.pid` résiduel) |
| 14 | Modules « morts » : `pc/disk.py`, `core/metrics.py`, `download/parallel.py`, `download/resume.py`, `download/verifier.py` ; `mobile/battery.py` et `mobile/connectivity.py` inutilisés/cassés | Fonctionnalités annoncées inexistantes ou fragiles | Intégration des cinq premiers ; `mobile/*` durcis (timeout 5 s, codes retour, exceptions) avec message de repli « Termux:API non disponible » | `test_metrics`, `test_parallel_downloader_cancels_on_error`, `test_insufficient_disk_space_is_detected`, `test_mobile_helpers_handle_missing_api_and_failures` |
| 15 | `Cache.save` non atomique, JSON ASCII par défaut | Fichier tronqué en cas d'arrêt pendant l'écriture ; accents échappés | Fichier temporaire unique (PID + thread) puis `os.replace`, nettoyage `finally`, `ensure_ascii=False`, lecture corrompue → `None` | `test_cache_atomic_save_and_corruption` (aucun `.tmp` résiduel, JSON corrompu → `None`) |
| 16 | Mesure réseau : un seul hôte, pas de repli, échec HEAD = hors ligne, perte non calculée, timeouts de connexion et de lecture confondus, réponses non fermées | Faux « hors ligne » quand HTTP est bloqué, scores incohérents (journal : latences jusqu'à 35 423 ms, 4 jitters à 0 sur 31, 31 offline/62) | Hôtes de secours + hôte préféré mémorisé, échantillon de chauffe, réponses fermées, repli TCP (`probe="tcp"`, `packet_loss=100.0`), perte calculée, `CONNECT_TIMEOUT` distinct du timeout de lecture, 1 seule passe TCP si le réseau est coupé | `NetworkEngineTests` (5 tests), `logs/fastnet.jsonl` |
| 17 | Encodage console Windows (cp1252) | Accents/cadres remplacés par `�` ou exceptions `UnicodeEncodeError` | `configure_console()` (UTF-8, `errors="replace"`) appelé dans `main.py`, `daemon.py` et `benchmark.py` | Sorties CLI relues en UTF-8 ; `test_clear_screen_does_nothing_when_redirected` |
| 18 | Documentation absente | Maintenance et vérification difficiles | `docs/AUDIT.md`, `docs/RECHERCHE.md`, `README.md` | Présents dans le projet |

## 3. Détails des défauts principaux

### 3.1 Le seuil de 25 Mio annulait le parallélisme (défaut n°1)

- **Avant** : `temps_parallele` n'était déclenché que pour les fichiers de plus de 25 Mio ; un fichier de 8 Mio passait par `download_normal` (1 connexion). Le benchmark d'origine (`docs/benchmarks/avant.json`, fichier de 8 Mio, 2 Mio/s par connexion) mesure :
  - `eco` : 4,031 s → 1,985 Mio/s (+0,9 %)
  - `balanced` : 4,256 s → 1,880 Mio/s (−4,5 %)
  - `performance` : 4,007 s → 1,997 Mio/s (+1,5 %)
  - `auto` : 4,048 s → 1,976 Mio/s (+0,4 %)
  - référence 1 connexion : 4,066 s → 1,968 Mio/s
  - `server_max_parallel_requests = 1` : aucune requête parallèle n'a jamais été observée.
- **Après** : `MIN_PARALLEL_SIZE = 1 Mio` ; un fichier de 8 Mio est découpé en 32 morceaux de 256 Kio et téléchargé avec 2 (eco), 4 (balanced) ou 8 (performance) connexions. Mesures finales : voir `docs/RECHERCHE.md` §10 et `docs/benchmarks/apres*.json`.

### 3.2 Calcul des segments en octets (défaut n°2)

- L'ancien calcul `segments = min(connections, size)` utilisait la taille en octets comme borne : un fichier de 12 octets avec `--connections 8` ouvrait 8 segments (dont 7 vides). Le nouveau calcul découpe d'abord en morceaux de taille fixe (indépendante du mode et de `--connections`, pour que la reprise reste valide), puis `choose_segments = max(1, min(workers, nombre_de_morceaux))`.
- `--connections` est validé strictement (`int` de 1 à 32, `bool` refusé) et force réellement `workers`. La CLI renvoie le code 2 pour toute valeur invalide.

### 3.3 Incohérence santé / autopilote / daemon (défaut n°3)

- **Reproduction avant correction** : `HealthEngine().evaluate({"online": True, "latency": 120, "jitter": 10})` renvoyait `score = 80`, `status = "excellent"`, mais `AutoPilot.choose_mode()` renvoyait `"balanced"` car il testait `score >= 85`.
- **Ancien journal** (`logs/fastnet.jsonl`, lignes 1–62, conservées telles quelles car le journal est en ajout seul) :
  - 62 lignes dont 31 `online` et 31 `offline` ; seul 4 lignes ont un score > 0 ;
  - latence maximale 35 423,23 ms, moyenne 4 573,8 ms sur les lignes « online » ;
  - 4 jitters à 0 sur 31 ;
  - ligne 61 : `{"online": true, "latency": 42, "jitter": 123}`, `"health": {"status": "online", "score": 0}`, `"mode": "performance"` → statut inexistant dans le nouveau barème, score 0 incompatible avec `performance`, jitter élevé ignoré.
- **Après** : `HealthEngine` calcule le score borné 0..100 puis un statut unique (`excellent ≥ 85`, `good ≥ 60`, `unstable ≥ 40`, sinon `poor` ; `offline` si hors ligne). `AutoPilot` et `daemon.adaptation()` ne lisent que ce statut. La ligne 63 du journal (nouvelle version) montre un cas cohérent : `poor` / 0 → `eco`.

### 3.4 Reprise et intégrité (défauts n°6, n°7, n°11, n°12)

- **Flux unique** (`download_normal`) : si un fichier `.part` existe et que le serveur répond `206`, le `Content-Range` doit commencer exactement à la taille existante et annoncer le bon total ; sinon le `.part` est supprimé et le téléchargement redémarre à zéro (via une nouvelle tentative). Un `416` sur un `.part` existant déclenche le même redémarrage propre.
- **Parallèle** (`download_parallel`) : chaque morceau est téléchargé dans `data` à l'offset `start + current`. Si le serveur renvoie un `Content-Range` incohérent en cours de morceau, le morceau repart de zéro ; s'il est incohérent dès le début ou si le serveur répond `200` / des bornes plus larges que demandées, `RangeUnsupported` est levée, le dossier `.parts` est supprimé et le téléchargement bascule en flux unique.
- **Journal de reprise** : `meta.json` (version 3 : URL, taille, ETag, Last-Modified, taille de morceau, nombre de morceaux) et `state.json` (version 1 : progression par morceau). Toute meta différente (ETag changé, autre découpage) ou tout état corrompu/incohérent (mauvaise version, longueur, valeurs négatives ou hors bornes) invalide l'ancienne progression et repart proprement.
- **Réponses tronquées** : un serveur qui limite la longueur de chaque réponse 206 (test `max_range_length=64 Kio`) est suivi par continuation interne, sans consommer de nouvelle tentative (`retries=0` dans le test).
- **SHA-256** : `--sha256` (CLI) ou `expected_sha256` (`DownloadManager.download`) vérifie le fichier final ; en cas d'écart, `IntegrityError` est levée et le fichier est supprimé.
- **Disque** : `disk_info(output.parent)` est contrôlé avant toute requête GET ; marge : 5 % de la taille + 16 Mio.

### 3.5 Sessions HTTP et débit (défauts n°8 et n°9)

- Une session `requests` par thread de téléchargement (en plus de la session principale) évite de partager un pool unique entre workers ; chaque session monte un `HTTPAdapter(pool_connections=2, pool_maxsize=2, max_retries=0)`. L'en-tête `Accept-Encoding: identity` garantit que les offsets `Range` portent sur les octets bruts du fichier.
- Le téléchargement parallèle écrit dans **un seul fichier temporaire préalloué** (`<sortie>.parts/data`) : chaque worker fait `seek(offset)` + `write()` sous un verrou d'E/S, puis le fichier est renommé atomiquement en sortie et `.parts` est supprimé. Plus d'étape d'assemblage finale ni de dizaines de fichiers de morceaux.
- Les sauvegardes de `state.json` sont lissées (`STATE_SAVE_INTERVAL = 0,5 s`) et forcées en cas d'erreur ; lors de la mise au point, l'écriture non lissée pénalisait le mode éco sur 64 Mio (+34,8 % observé) ; après lissage : +55,7 % et +61,4 % (`apres_64mib.json`, `apres_64mib_run2.json`).

### 3.6 Réseau et diagnostic (défaut n°16)

- `NetworkEngine.measure()` effectue une requête de chauffe (négociation TCP/TLS), puis `PING_SAMPLES = 3` mesures HEAD HTTP avec 0,2 s d'intervalle. Les réponses sont systématiquement fermées (`response.close()`).
- En cas d'échec du premier hôte, le second (`https://www.cloudflare.com`) est essayé ; l'hôte qui répond devient prioritaire pour les mesures suivantes.
- Si tous les HEAD échouent, 3 mesures TCP (puis arrêt immédiat si toutes les cibles échouent) distinguent « HTTP bloqué » (`online=True`, `probe="tcp"`, `packet_loss=100.0`) de « hors ligne » (`online=False`, `probe="none"`).
- La perte de paquets est calculée sur les tentatives HTTP : `(tentatives − échantillons) / tentatives × 100`, arrondie à 0,1.
- `CONNECT_TIMEOUT = 15 s` est distinct du timeout de lecture propre à chaque mode (10–20 s) ; `PING_TIMEOUT = 8 s`.
- `main.py diagnose` sur le réseau réel de la machine (29/12/2026) : `En ligne: True`, `Latence: 1190.78 ms`, `Jitter: 690.55 ms`, `Perte: 0.0 %`, `Sonde: http`, `État: poor`, `Score: 0 / 100`, `Mode: eco` — cohérent.

## 4. Preuves et reproductibilité

| Vérification | Commande | Résultat observé |
|---|---|---|
| Compilation | `python -m compileall -q .` | code retour 0 |
| Tests unitaires et d'intégration | `python -m unittest discover -s tests -v` | **48 tests, OK** (~2–8 s) |
| Benchmark 8 Mio, 2 Mio/s par connexion | `python benchmark.py --size-mib 8 --rate-mib 2 --json docs/benchmarks/apres.json --label "..."` | 3 mesures : voir §5 ; tous les modes ≥ +58,6 % |
| Benchmark 64 Mio, 8 Mio/s par connexion | `python benchmark.py --size-mib 64 --rate-mib 8 --json docs/benchmarks/apres_64mib.json --label "..."` | 2 mesures : tous les modes ≥ +55,7 % |
| Aide CLI | `python main.py help` | code 0, commandes affichées |
| Diagnostic réel | `python main.py diagnose` | code 0, Poor/0/eco (réseau réel dégradé) |
| Téléchargement CLI local de bout en bout | `python main.py download URL FICHIER performance --connections 4 --sha256 <empreinte>` sur serveur local 8 Mio à 2 Mio/s/connexion | code 0, « SHA-256 vérifié », 8,00 Mio en 1,43 s (5,59 Mio/s), fichier identique |
| Daemon une passe | `python daemon.py --once --interval 0` | code 0, ligne JSON ajoutée au journal, `logs/fastnet.pid` absent après sortie |

### Fichiers de benchmark

- `docs/benchmarks/avant.json` : référence avant correction (8 Mio, 2 Mio/s/connexion).
- `docs/benchmarks/apres.json`, `apres_run2.json`, `apres_run3.json` : trois mesures après correction (8 Mio).
- `docs/benchmarks/apres_64mib.json`, `apres_64mib_run2.json` : deux mesures après correction (64 Mio, 8 Mio/s/connexion).

## 5. Limites et points d'attention

- **Le parallélisme n'ajoute pas de bande passante** : il agrège des plafonds par flux (plafond serveur par connexion, fenêtre TCP sur un lien long, limitation par flux). Si le goulot est partagé (lien FAI saturé, plafond par IP), le gain tend vers 0. Voir `docs/RECHERCHE.md` §8 et §10.
- **Banc synthétique** : le serveur de test plafonne explicitement chaque connexion à 2 ou 8 Mio/s, ce qui reproduit un scénario réel fréquent mais ne garantit pas un gain identique sur tous les serveurs réels. Le réseau externe de cette machine ne permet pas de mesure réelle fiable.
- **Ancien journal conservé** : `logs/fastnet.jsonl` contient 62 lignes de l'ancienne version (juin/octobre 2026) suivies des lignes de la nouvelle version ; les anciennes lignes sont la preuve des défauts de mesure/score et n'ont pas été réécrites.
- **`pc/cpu.py` et `pc/network_stack.py`** restent de petits utilitaires (nombre de cœurs, nom d'OS) non critiques ; ils ne sont pas intégrés au chemin principal.
- **`mobile/battery.py` et `mobile/connectivity.py`** dépendent de Termux:API et ne sont pas appelés par la CLI ; ils sont testés et renvoient un message explicite si l'API est absente.
- **Mode `auto`** : `main.py download ... auto` lance un diagnostic réseau complet avant de choisir le mode ; sur le réseau réel très dégradé, il choisit `eco` (2 connexions). Le benchmark local résout `auto` avec un réseau sain (40 ms / 5 ms / 0 perte) → `performance`.

## 6. Second audit (30 décembre 2026, version 1.0.0)

Référence avant travaux : 51 tests réussis (le premier audit en annonçait 48).

### 6.1 Défauts trouvés et corrigés

| # | Défaut | Conséquence | Correction | Preuve |
|---|---|---|---|---|
| 19 | Version du fichier distant non vérifiée pendant le transfert | Fichier final fait de deux versions | `If-Range`, comparaison `ETag` et `Last-Modified`, redémarrage propre (2 au plus) | `test_file_changing_midway_never_mixes_versions` |
| 20 | État de reprise écrit avant que les données soient sur le disque | Après une coupure de courant, reprise sur des zéros | Données synchronisées avant l'état | `test_state_is_written_after_its_data_is_on_disk` |
| 21 | Nombre de connexions fixe | Trop de connexions sur une ligne pleine, pas assez ailleurs | Contrôleur piloté par le débit mesuré | `tests/test_scheduler.py` |
| 22 | Sur un refus `429`, des connexions qui marchaient étaient coupées | Ligne vide pendant près de 2 s | Les connexions refusées partent, les autres continuent | `test_connections_that_work_survive_a_429` |
| 23 | Carte Ethernet débranchée affichée comme active (NetBoost) | Mauvais diagnostic | Route prise seulement sur une carte connectée | `Get-LinkDefaultRoute` dans `data/link.ps1` |
| 24 | Aucune explication du lien physique | Un câble instable ou bloqué à 100 Mb/s passait inaperçu | `fastnet ethernet`, carte Ethernet de NetBoost | `tests/contracts/ethernet_cases.json` |
| 25 | URL en clair dans les fichiers de reprise et les messages | Fuite d'un lien signé | Empreinte SHA-256, paramètres masqués | `test_signed_url_is_not_written_to_disk` |
| 26 | `NetBoost.bat` échouait depuis un dossier avec apostrophe ou parenthèses | Rien ne s'ouvrait | Chemin transmis par variable d'environnement | `tests/test_netboost.py` |
| 27 | Dossiers créés au simple import, journaux dans le code | Dépôt pollué | Dossier d'état de l'utilisateur | `test_import_creates_nothing` |

### 6.2 Défauts introduits pendant ces travaux, trouvés par la mesure

- Le nombre de connexions dérivait de 4 à 10 sur une ligne pleine, à cause du bruit. La fenêtre de mesure est passée à 1 s.
- Le mode `performance` était 28 % plus lent qu'avant sur 8 Mio : la synchronisation du disque se faisait en une fois, à la fin. Elle est maintenant répartie pendant le transfert, mais garde un coût de 0,15 à 0,3 s par fichier sur cette machine : c'est le prix d'un fichier réellement écrit.
- Le serveur de test simulait mal la ligne partagée : il pénalisait une connexion seule, ce qui inventait un gain de 30 % là où aucun n'est possible. Corrigé avant toute publication de chiffres.

- Sur une ligne très lente, `auto` décidait sur deux ou trois blocs de 64 Kio et prenait le bruit pour un gain : jusqu'à 7 connexions, 6 % de données en trop et 7 % de temps en plus (simulation à 80 Ko/s, 5 essais). Il attend maintenant 512 Kio. Preuve : `test_very_slow_line_is_not_probed_on_a_few_blocks`.
- Ce défaut avait d'abord été annoncé comme bien plus grave (2 à 3 fois plus lent), d'après des essais sur le partage 4G. Ces essais portaient sur un fichier de 1 000 000 octets, sous le seuil de découpage de 1 Mio : tous utilisaient une seule connexion. L'écart venait de la ligne.

### 6.3 Test retiré

Le test de `ParallelDownloader` a disparu avec cette classe. Le découpage, l'arrêt sur erreur et la limite de connexions sont couverts par `tests/test_scheduler.py` et `tests/test_protocol.py`.

### 6.4 Non vérifié

- **Linux et macOS** : aucun essai réel. Leurs chemins sont testés avec des données simulées ; la CI GitHub les exécutera au premier envoi.
- **NetBoost en administrateur** : le lancement élevé et l'écriture réelle des réglages n'ont pas été essayés sur la machine. Seule la simulation de `fastnet tune` l'a été.
- **Workflows GitHub** : syntaxe et actions épinglées vérifiées, jamais exécutés. `actionlint` n'était pas disponible.
- **Gain sur Internet** : non mesuré, la ligne 4G de la machine perdait 50 % des paquets ce jour-là.
- **HTTP/2 et HTTP/3** : non implémentés.

### 6.5 Résultats

155 tests réussis sous Windows avec Python 3.10, 3.12 et 3.13. Couverture : 90 %, contre 86 % avant ces travaux. Paquet installé dans un environnement neuf, téléchargement interrompu brutalement puis repris. `pip-audit` : aucune vulnérabilité connue.
