# Débit Internet : ce qui aide vraiment, et ce que FastNet peut y faire

Rédigé le 29 décembre 2026, révisé le 30 décembre 2026 pour la version 1.0.0.
Documents liés : [audit](AUDIT.md), [mesures actuelles](benchmarks.md), [réglages](tuning.md).

> **À lire d'abord.** Aucun logiciel ne dépasse le débit vendu par le fournisseur. Les gains chiffrés de ce document ont été obtenus sur un **serveur local qui limite volontairement chaque connexion**. Sur une ligne déjà pleine, le gain est nul ou légèrement négatif : c'est mesuré, voir [benchmarks.md](benchmarks.md). Le titre d'origine, « objectif +50 % », laissait croire à un gain général ; il a été corrigé.
>
> Les tableaux des §1 et §10 sont ceux de la première campagne (29 décembre, une mesure par mode). Ils sont gardés comme historique. Les chiffres à citer sont ceux de [benchmarks.md](benchmarks.md) (5 mesures, médiane, dispersion). Les noms de fichiers et les commandes des §10, §12 et §13 décrivent aussi le code de cette date ; le [README](https://github.com/kandjourac1-arch/fastnet/blob/main/README.fr.md) donne les commandes actuelles.

---

## 1. Résumé exécutif

**Objectif de départ** : trouver les méthodes réalistes pour améliorer la vitesse, les appliquer à FastNet quand c'est possible, et mesurer si le débit peut augmenter d'au moins 50 % **quand un serveur limite chaque connexion**.

**Ce qui a été fait** :

1. Audit complet de FastNet et correction de 18 défauts (voir `docs/AUDIT.md`).
2. Revue des leviers possibles, de l'application jusqu'à la couche physique et au fournisseur d'accès : parallélisme HTTP Range, keep-alive/TLS/DNS, HTTP/2–3/QUIC, compression, CDN/miroirs/P2P, BBR et autotuning TCP, IW10, MPTCP, MTU/PMTUD, RSS/offloads, SQM/fq_codel/CAKE contre le bufferbloat, DNS, économie d'énergie, Wi-Fi (bandes, canaux, largeur, génération, placement), Ethernet, routeur, agrégation cellulaire/5G, VPN/peering/limitation FAI.
3. Implémentation dans FastNet des leviers applicatifs pertinents : téléchargement parallèle par morceaux (HTTP Range) sur fichier temporaire unique préalloué, reprise vérifiée, sessions HTTP par thread, gestion de `Retry-After`, vérification SHA-256, contrôle d'espace disque, métriques, autopilote cohérent, journal daemon.
4. Banc d'essai local reproductible (`tests/http_server.py` + `benchmark.py`) parce que la connexion réelle de cette machine est trop lente pour chiffrer un débit (RTT 0,5–2,6 s, jitter 0,7–1,6 s, ~10 Ko/s vers Cloudflare). Le banc reproduit le cas où le serveur/FAI **plafonne le débit par connexion**, ce qui est précisément le cas où le parallélisme apporte un gain.

**Résultats mesurés (fichier de 8 Mio, plafond 2 Mio/s par connexion, référence 1 connexion ≈ 1,99 Mio/s)** :

| Mode | Connexions | Mesure 1 | Mesure 2 | Mesure 3 | Gain minimal |
|---|---|---|---|---|---|
| `eco` | 2 | +58,6 % (3,163 Mio/s) | +84,6 % (3,663) | +84,5 % (3,685) | **+58,6 %** |
| `balanced` | 4 | +206,9 % (6,120) | +231,5 % (6,576) | +238,0 % (6,749) | **+206,9 %** |
| `performance` | 8 | +562,0 % (13,201) | +344,6 % (8,821) | +335,4 % (8,694) | **+335,4 %** |
| `auto` → `performance` | 8 | +553,0 % (13,021) | +355,2 % (9,032) | +484,7 % (11,676) | **+355,2 %** |
| Avant correction (tous modes) | 1 | +0,9 % / −4,5 % / +1,5 % / +0,4 % | — | — | ≈ 0 % |

**Contrôle sur un fichier de 64 Mio (8 Mio/s par connexion, référence 1 connexion ≈ 7,99 Mio/s)** :

| Mode | Mesure 1 | Mesure 2 | Gain minimal |
|---|---|---|---|
| `eco` (2 conn.) | +61,4 % (12,891 Mio/s) | +55,7 % (12,441) | **+55,7 %** |
| `balanced` (4 conn.) | +201,1 % (24,042) | +146,7 % (19,705) | **+146,7 %** |
| `performance` (8 conn.) | +236,9 % (26,901) | +215,4 % (25,194) | **+215,4 %** |
| `auto` (8 conn.) | +355,7 % (36,391) | +299,7 % (31,932) | **+299,7 %** |

**Conclusion, valable pour ce seul scénario** : le seuil de +50 % est dépassé dans tous les modes sur les deux tailles de fichier (minimum observé : +55,7 % en éco sur 64 Mio ; +58,6 % en éco sur 8 Mio), avec un facteur brut jusqu'à ≈ 6,6× en mode performance sur 8 Mio. Ces chiffres démontrent la correction du défaut principal de FastNet (seuil de 25 Mio et absence de véritable parallélisme) dans le scénario « plafond par connexion ». Ils ne créent pas de bande passante : si le goulot est partagé (lien FAI saturé, plafond par IP), le gain réel tend vers 0. Les conditions exactes d'application sont détaillées au §10.

---

## 2. Où se situe le goulot d'étranglement ?

Avant de lister les méthodes, il faut comprendre ce qui limite un téléchargement. Le débit utile d'un flux TCP est borné par le plus lent des éléments suivants :

1. **Le débit physique de l'accès** (fibre, câble, DSL, 4G/5G, Wi-Fi) : c'est un plafond partagé, que rien côté logiciel ne peut dépasser.
2. **La fenêtre de congestion et le RTT** : un flux TCP ne peut pas envoyer plus de `fenêtre / RTT` octets par seconde (produit bande passante × délai, *BDP*). Une fenêtre de 64 Kio avec 100 ms de RTT plafonne à ≈ 5,2 Mbit/s, même sur un lien 1 Gb/s. La fenêtre augmente avec le *slow start*, l'auto-tuning et la taille initiale de fenêtre (IW10).
3. **Les plafonds par connexion** : de nombreux serveurs (et certains FAI) limitent volontairement chaque flux (par exemple 1–10 Mbit/s par connexion) ou chaque téléchargement. Le lien global peut être loin d'être saturé alors qu'une seule connexion est bridée.
4. **La perte de paquets et la congestion** : sur un lien lossy ou à grand RTT, CUBIC réduit fortement sa fenêtre ; un algorithme comme BBR résiste mieux.
5. **Le serveur d'origine** : CPU, disque, peering, limitation applicative, `429/503`, absence de support `Range`.
6. **Le chemin réseau et le peering** : congestion aux heures de pointe, transit, CDN mal choisi par le DNS.
7. **Le réseau local** : Wi-Fi congestionné (canaux, interférences), signal faible, vieux routeur, câble défectueux, bufferbloat, économie d'énergie.
8. **La machine** : CPU/NIC (RSS, offloads), disque, antivirus, pile TCP mal réglée.

Sources de cadrage : Feamster & Livingood, *Measuring Internet Speed* (CACM 2020) [S1] ; Balakrishnan et al., *TCP Behavior of a Busy Internet Server* (INFOCOM 1998) [S2] ; RFC 9438 (CUBIC) [S3] ; RFC 6928 (IW10) [S4].

**Conséquence clé** : ouvrir plusieurs connexions TCP et partager le fichier en requêtes `Range` augmente le débit **si et seulement si** le goulot est un plafond par flux (cas 2 et 3) ou une limitation par connexion côté serveur. Si le goulot est un lien partagé saturé (cas 1) ou un plafond par IP, le débit total reste identique, voire se dégrade (plus de pertes, plus de latence, renvois `429`).

---

## 3. Méthodes côté application

### 3.1 Connexions parallèles + requêtes HTTP Range (téléchargement segmenté)

**Principe** : découper le fichier en morceaux et demander chaque morceau avec `Range: bytes=début-fin` sur plusieurs connexions simultanées, puis écrire les morceaux dans le fichier final. Normalisé par HTTP Semantics (RFC 9110, §14) [S5]. C'est la technique historique des gestionnaires de téléchargement (Axel, aria2 avec `-x`/`-s`/`-k` [S6]) et des navigateurs (Balakrishnan et al. ont analysé les connexions parallèles dès 1998 [S2]).

**Gain potentiel** :
- Si chaque flux est plafonné à `R` et que le lien autorise `N × R`, le débit approche `N × R` : jusqu'à `N` fois plus vite. Sur notre banc : 8 Mio à 2 Mio/s/connexion → 4,0 s avec 1 connexion, 0,61–0,92 s avec 8 connexions (facteur 4,4–6,6×).
- Si le goulot est la fenêtre TCP sur un lien à grand RTT, `N` flux cumulent `N` fenêtres : gain possible mais limité par la fenêtre totale et le buffer du routeur.
- Si le goulot est partagé, gain ≈ 0 ; des flux supplémentaires peuvent même créer du bufferbloat et des pertes.

**Limites et effets négatifs** : au-delà de 4–8 connexions, le gain marginal décroît ; trop de connexions nuisent à l'équité entre utilisateurs, déclenchent des limitations par IP ou des `429/403`, consomment CPU/batterie et peuvent aggraver la congestion. Des travaux de simulation (WSC 2001) et les recommandations de congestion control « moins que le meilleur effort » (LEDBAT, RFC 6817 [S7]) insistent sur la modération nécessaire.

**Dans FastNet** : **implémenté**. `workers` = 2 (`eco`), 4 (`balanced`), 8 (`performance`), surchargeable par `--connections 1..32`. Découpage en morceaux de taille fixe selon la taille du fichier (256 Kio jusqu'à 16 Mio, 1 Mio jusqu'à 128 Mio, 4 Mio jusqu'à 1 Gio, 8 Mio au-delà), plafond 4096 morceaux. Un fichier de 8 Mio est découpé en 32 morceaux de 256 Kio, ce qui permet un équilibrage dynamique entre workers (pas de « traînard »). En dessous de 1 Mio, un seul flux (le coût d'ouverture de connexions dépasse le gain).

### 3.2 Réutilisation des connexions : keep-alive, sessions, TLS, DNS, Happy Eyeballs

**Principe** :
- **HTTP keep-alive** : réutiliser la même connexion TCP/TLS pour plusieurs requêtes, au lieu de repayer un handshake (1 RTT TCP + 1–2 RTT TLS + éventuellement DNS) à chaque requête. MDN documente la gestion des connexions HTTP/1.x [S8].
- **Reprise de session TLS** : `session_id`/tickets permettent de reprendre une session TLS sans refaire une négociation complète (TLS 1.3 : 0-RTT possible, RFC 8446 [S9]) — High Performance Browser Networking [S10].
- **DNS** : résoudre tôt, mettre en cache, utiliser un résolveur rapide (DoH RFC 8484 [S11], DoT RFC 7858 [S12]).
- **Happy Eyeballs v2 (RFC 8305 [S13])** : essayer IPv4 et IPv6 en parallèle avec un léger décalage pour éviter d'attendre un protocole injoignable.

**Gain potentiel** : surtout sur les petits fichiers, les pages web et les enchaînements de requêtes (quelques centaines de ms à plusieurs secondes économisées par requête) ; négligeable sur un gros téléchargement unique.

**Dans FastNet** : **implémenté en partie**. Une session `requests` par thread de téléchargement + une session principale, `Connection: keep-alive`, `Accept-Encoding: identity`, `HTTPAdapter(max_retries=0)` ; les retries sont gérés par FastNet. La reprise TLS dépend de la pile `urllib3`/OpenSSL embarquée. DNS/Happy Eyeballs dépendent de la pile système. `NetworkEngine` garde sa session entre les mesures et mémorise l'hôte qui répond en premier.

### 3.3 HTTP/2, HTTP/3 et QUIC

**Principe** :
- **HTTP/2** (RFC 9113 [S14]) multiplexe plusieurs requêtes sur une seule connexion TCP, ce qui supprime le blocage de tête de file (*HOL blocking*) au niveau HTTP, mais pas au niveau TCP : une perte de paquet bloque tous les flux de la connexion.
- **HTTP/3** (RFC 9114 [S15]) utilise **QUIC** sur UDP (RFC 9000 [S16]) : flux indépendants, pas de HOL blocking entre flux, reprise/0-RTT, migration de connexion. Voir Cloudflare, *HTTP/3: the past, present, and future* [S17].
- **Attention** : HTTP/3 multiplexe les flux dans **une** connexion QUIC avec un contrôleur de congestion partagé ; pour un plafond par connexion, HTTP/3 seul ne multiplie pas le débit. Il faut soit plusieurs connexions, soit HTTP/2/3 pour de nombreuses petites requêtes.

**Gain potentiel** : réduction de latence et meilleure résilience sur les réseaux lossy (mobile), en particulier pour les pages et API ; pour le téléchargement d'un gros fichier, limité si le serveur plafonne par connexion.

**Dans FastNet** : **non implémenté** (`requests` fait du HTTP/1.1). Piste : `httpx`/`aiohttp` (HTTP/2, HTTP/3 expérimental) pour les usages multi-requêtes ; pour le téléchargement parallèle, HTTP/1.1 + Range reste adapté.

### 3.4 Compression des contenus

**Principe** : négocier `Accept-Encoding` (gzip, brotli, zstd) pour transférer moins d'octets pour un même contenu. MDN [S18] ; Brotli [S19] ; Zstandard [S20].

**Gain potentiel** : 50–80 % de réduction sur HTML/CSS/JS/JSON/texte ; quasi nul sur les médias, archives et fichiers déjà compressés. Utile pour les pages et API, pas pour un binaire déjà compressé.

**Dans FastNet** : **non appliqué volontairement** aux téléchargements parallèles : `Range` s'applique aux octets **encodés** du fichier ; laisser le serveur compresser dynamiquement décalerait les offsets (d'où `Accept-Encoding: identity`). Une négociation de compression serait possible pour un mode « texte » avec vérification d'intégrité, mais n'apporte rien aux fichiers binaires visés.

### 3.5 CDN, anycast, miroirs et multi-source / P2P

**Principe** :
- Choisir un **CDN/anycast** proche (Cloudflare CDN [S21]) : le DNS attribue généralement le point de présence le plus proche.
- Utiliser un **miroir** rapide (miroir universitaire, régional, autre domaine) ou un **multi-source** (aria2, Metalink) qui télécharge des morceaux depuis plusieurs serveurs.
- **P2P / BitTorrent** (BEP 3 [S22]) : le fichier est partagé entre pairs, ce qui répartit la charge et peut saturer le lien local même si l'origine est lente.

**Gain potentiel** : jusqu'à plusieurs fois si l'origine est mal connectée ou bridée par flux, alors que d'autres sources sont proches ; aucun gain si l'accès local est saturé.

**Dans FastNet** : **non implémenté** (une seule URL). Piste : miroirs configurables avec le même SHA-256, voire téléchargement multi-URL par morceaux. À noter : beaucoup de sites publics proposent déjà des miroirs et BitTorrent pour les gros fichiers (distributions Linux, etc.).

### 3.6 Découpage intelligent, reprise, work-stealing et écriture disque

**Principe** :
- **Taille de morceau** : trop petite → beaucoup de requêtes et de métadonnées ; trop grande → un worker lent retarde la fin (straggler). Un découpage en dizaines de morceaux de taille homogène, distribués dynamiquement aux workers (work-stealing), équilibre la charge.
- **Reprise** : conserver l'état des morceaux terminés et la progression pour ne pas retélécharger après une coupure.
- **Fichier temporaire unique préalloué** : écrire chaque morceau à son offset dans un seul fichier (`seek` + `write`) évite une étape d'assemblage finale (copie de tous les morceaux) et des dizaines de fichiers temporaires. Pendant l'audit, sur ce disque, recoller 32 fichiers de 256 Kio pour reconstituer 8 Mio prenait ≈ 0,86 s, contre ≈ 0,04 s pour les écrire et ≈ 0,10 s pour 32 écritures à offset dans un fichier unique — d'où la refonte.
- **Journal de progression lissé** : écrire `state.json` à chaque morceau coûtait plusieurs centaines de ms sur Windows (remplacements de fichiers) ; l'écriture est désormais limitée à une fois toutes les 0,5 s (et forcée en cas d'erreur).
- **Validation** : vérifier `Content-Range`, la taille finale, éventuellement SHA-256 ; réessayer uniquement les erreurs réessayables ; respecter `Retry-After`.

**Dans FastNet** : **implémenté** (fichier `data` préalloué, `meta.json` v3 + `state.json` v1 validés, `Retry-After`, SHA-256, reprise flux unique et parallèle). C'est ce qui a permis de passer des premiers essais après correction (~3,5–5 Mio/s en performance sur 8 Mio) aux mesures finales (8,7–13,2 Mio/s).

### 3.7 Backoff, erreurs et qualité de service applicative

- **Backoff exponentiel** avec plafond et jitter pour éviter les tempêtes de requêtes.
- **Distinguer les erreurs** : `404/403` = définitive (ne pas réessayer) ; `408/425/429/500/502/503/504` = réessayables avec `Retry-After` si fourni (RFC 9110 §10.2.3 [S5]).
- **Ne pas réessayer un `Content-Range` incohérent indéfiniment** : redémarrer proprement le flux/morceau ou basculer en flux unique.
- **Priorité/équité** : pour les transferts en arrière-plan, un algorithme comme LEDBAT (RFC 6817 [S7]) ou une limitation de débit évite d'écraser les autres usages.

**Dans FastNet** : **implémenté** (`_with_retries`, `_retry_after`, codes réessayables, backoff 2 s × 2^n plafonné à 15 s, `RangeUnsupported` → repli flux unique).

---

## 4. Transport et système d'exploitation

### 4.1 Contrôle de congestion : CUBIC vs BBR

- **CUBIC** (RFC 9438 [S3]) est le contrôleur par défaut de Linux, Windows (depuis Windows 10 1709 / Server 2019 [S23]) et Apple. Il est fondé sur la perte : dès qu'un paquet est perdu, il réduit sa fenêtre, ce qui pénalise les liens à grand RTT ou avec une perte non congestionnelle (Wi-Fi, mobile).
- **BBR** (Bottleneck Bandwidth and Round-trip propagation time), développé par Google, modélise le débit et le RTT du goulot au lieu de réagir aux pertes. Google Cloud l'a activé en 2017 et rapportait déjà +4 % de débit YouTube et de meilleures latences [S24] ; des mesures indépendantes montrent des gains importants sur les liens lossy ou à grand RTT, mais aussi des questions d'équité et de pertes accrues face à CUBIC. BBRv2/v3 cherchent à corriger ces défauts [S25].
- **Linux** : `sysctl net.ipv4.tcp_congestion_control` (choisir `bbr`), `net.core.default_qdisc=fq` ; à mettre côté client **et** serveur pour un effet maximal. Voir la documentation noyau `ip-sysctl` [S26].
- **Windows** : pas de BBR grand public ; CUBIC/CTCP sont les options natives. `Get-NetTCPSetting` / `netsh` permettent d'inspecter les profils.

**Gain potentiel** : de quelques pourcents à plusieurs fois sur les liens à perte / grand RTT ; parfois neutre ou contre-productif sur un lien propre. **Applicabilité** : réglage OS (Linux), routeur, ou serveur ; FastNet ne peut pas changer le contrôleur de congestion depuis Python sans privilèges.

### 4.2 Fenêtre TCP, auto-tuning et buffers

- **Window scaling** (RFC 7323 [S27]) et **auto-tuning** : la fenêtre de réception doit pouvoir atteindre le BDP. Windows l'active par défaut (`Receive Window Auto-Tuning` ; `netsh interface tcp show global`, remise à `normal` via `netsh interface tcp set global autotuninglevel=normal`) [S28][S29]. Linux : `net.ipv4.tcp_rmem`, `net.ipv4.tcp_wmem`, `net.ipv4.tcp_moderate_rcvbuf=1`, `net.core.rmem_max`, `net.core.wmem_max` [S26].
- **Gain** : un lien 1 Gb/s avec 100 ms de RTT nécessite ≈ 12,5 Mo de fenêtre par flux ; sans auto-tuning, le débit plafonne à quelques Mbit/s. **Applicabilité** : OS/routeur.

### 4.3 Fenêtre initiale (IW10) et TCP Fast Open

- **IW10** (RFC 6928 [S4]) porte la fenêtre initiale de 4 à 10 segments MSS (≈ 14,6 Kio) : les petits transferts et le début de chaque connexion gagnent un RTT ou plus. Linux et Windows récents l'utilisent par défaut.
- **TCP Fast Open** (RFC 7413 [S30]) permet d'envoyer des données dans le SYN et d'économiser un RTT, mais son déploiement reste limité et encadré.
- **Gain** : surtout pour les requêtes courtes ; pour FastNet, chaque connexion worker ne transporte qu'un seul gros Range, donc l'effet est marginal.

### 4.4 MPTCP et multipath QUIC

- **MPTCP** (RFC 8684 [S31]) ajoute des sous-flux à une connexion TCP sur plusieurs interfaces (Wi-Fi + 4G/5G) : agrégation de débit, bascule transparente en cas de perte d'une interface. Voir CACM, *Multipath TCP* [S32] et Cloudflare, *Multi-Path TCP: Revolutionizing connectivity, one path at a time* [S33].
- **Prérequis** : noyau/OS compatible, serveur compatible, et souvent un routeur/opérateur qui ne bloque pas les options MPTCP. Sur mobile, Apple utilise MPTCP pour certaines fonctions ; côté serveur, Cloudflare le propose.
- **Gain** : proche de la somme des débits des chemins (ex. Wi-Fi + cellulaire), plus une meilleure résilience. Pour FastNet, le parallélisme applicatif remplit déjà un seul chemin ; MPTCP serait complémentaire au niveau OS/routeur (ex. routeur OpenWrt avec MPTCP, ou fonctions opérateur).

### 4.5 MTU, MSS et découverte du MTU du chemin (PMTUD)

- Une MTU mal réglée (PPPoE 1492, VPN, PPP, tunnels) ou des paquets `ICMP Fragmentation Needed` bloqués par un pare-feu provoquent des **trous noirs MTU** : les gros paquets disparaissent, les téléchargements stagnent ou échouent. Voir Cisco, *Resolve IP Fragmentation, MTU, MSS, and PMTUD Issues* [S34].
- **Diagnostic** : `ping -f -l 1472 8.8.8.8` (Windows) pour trouver la MTU ; `netsh interface ipv4 show subinterfaces` ; côté routeur, MTU WAN 1492/1480/1420 selon l'encapsulation ; MSS clamping (MSS ≈ MTU − 40).
- **Gain** : supprime des blocages et retransmissions ; n'augmente pas la bande passante sur un chemin sain.

### 4.6 RSS, interruptions, offloads et pilotes réseau

- **RSS (Receive Side Scaling)** répartit le traitement réseau sur plusieurs cœurs (Microsoft Learn [S35]) ; les **offloads** (checksum, TSO/LRO/GSO) allègent le CPU ; des pilotes à jour corrigent des baisses de débit et des pertes.
- **Gain** : indispensable à partir du multi-gigabit ou avec beaucoup de flux ; sur une machine modeste, un CPU saturé par l'antivirus ou le chiffrement peut plafonner avant la carte réseau. Vérifier `Get-NetAdapter`, `Get-NetAdapterRss`, gestionnaire de tâches.

### 4.7 QoS, SQM, fq_codel, CAKE et bufferbloat

- **Bufferbloat** : des buffers de routeur trop grands et mal gérés créent des files d'attente de plusieurs centaines de ms à plusieurs secondes dès que le lien est chargé ; le débit mesuré à vide est bon mais tout devient lent et saccadé en usage réel. Références : Gettys & Nichols, *Bufferbloat: Dark Buffers in the Internet* (ACM Queue) [S36] ; bufferbloat.net [S37].
- **Remèdes** : AQM `fq_codel` (RFC 8290 [S38]), `CAKE`, sur le routeur (OpenWrt SQM [S39], pfSense/OPNsense, routeurs récents avec QoS intelligente). Régler le *shaper* à ≈ 85–95 % du débit mesuré en émission/réception.
- **Gain** : latence sous charge divisée par 5 à 20 (de 500–2000 ms à < 50 ms), meilleure expérience visio/jeu, et parfois **meilleur débit utile** car les files ne s'effondrent plus. Tester avec Waveform Bufferbloat [S40] ou Flent [S41].
- **Applicabilité** : routeur (recommandé) ; Windows ne propose pas de SQM équivalent simple.

### 4.8 DNS

- Un résolveur lent ou éloigné ajoute des centaines de ms avant chaque connexion ; un mauvais résolveur peut aussi diriger vers un CDN sous-optimal. Public resolvers : Cloudflare 1.1.1.1 [S42], Google Public DNS, quadruple 9 ; comparatif DNSPerf [S43] ; DoH/DoT [S11][S12].
- **Gain** : temps de démarrage de connexion et choix du nœud CDN ; **pas** de gain sur le débit d'un gros transfert déjà établi.
- **Attention** : changer de DNS peut changer le CDN attribué et donc le débit ; mesurer avant/après.

### 4.9 Gestion de l'énergie et économies d'énergie

- La **mise en veille de l'interface Wi-Fi** (power save) et l'**Energy Efficient Ethernet** économisent la batterie mais ajoutent latence et parfois réduisent le débit. Côté Linux, `iwlwifi` documente `power_save` [S44] ; côté Windows, les mots-clés standardisés de gestion d'énergie des pilotes (Wake on Magic Packet, etc.) [S45] et les réglages avancés Intel [S46] ; `powercfg` permet de passer en mode « performances élevées ».
- **Gain** : latence et régularité (surtout jeux/visio) ; inconvénient : autonomie réduite. À tester avant/après.

### 4.10 Pare-feu, antivirus, « optimiseurs » et intégrité de la pile

- Les « optimiseurs TCP » qui modifient des dizaines de clés de registre sont pour la plupart obsolètes ou risqués : les piles modernes s'auto-règlent (Microsoft, *Guidance for troubleshooting TCP/IP performance* [S28]).
- En cas de corruption de la pile : `netsh winsock reset` / `netsh int ip reset` (redémarrage requis) ; mettre à jour les pilotes ; vérifier qu'un antivirus/pare-feu ne plafonne pas le trafic.
- **Gain** : rétablit un débit normal en cas de corruption, pas un bonus universel.

---

## 5. Réseau local et sans-fil

### 5.1 Wi-Fi : bande, canal, largeur de canal

- **Bandes** : 2,4 GHz (portée, mais seulement 3 canaux non chevauchants 1/6/11, très encombré), 5 GHz (plus de canaux, moins d'interférences, portée moindre), 6 GHz (Wi-Fi 6E/7 : spectre propre, canaux 80/160/320 MHz) [S47][S48].
- **Largeur de canal** : 20 MHz (robuste), 40/80/160 MHz (débit plus élevé, plus de sensibilité aux interférences et au DFS). En 2,4 GHz, rester en 20 MHz ; en 5/6 GHz, 80 MHz est souvent le meilleur compromis.
- **Choix de canal** : analyser les réseaux voisins (NetSpot [S49], Wi-Fi Analyzer) et choisir un canal libre ; éviter les canaux DFS si le routeur gère mal les radars.
- **Gain** : jusqu'à 2–5× sur Wi-Fi congestionné ou mal réglé ; sans effet si le goulot est l'accès FAI.

### 5.2 Génération Wi-Fi et fonctions

- **Wi-Fi 5 (802.11ac)** vs **Wi-Fi 6 (802.11ax)** vs **Wi-Fi 6E** vs **Wi-Fi 7 (802.11be)** : Wi-Fi 6 ajoute OFDMA, MU-MIMO amélioré, TWT, 1024-QAM ; Wi-Fi 6E ouvre le 6 GHz ; Wi-Fi 7 ajoute 4096-QAM, canaux 320 MHz et **MLO** (multi-link operation) [S47][S48][S50].
- **Gain** : débit crête et surtout capacité en environnement dense ; nécessite routeur **et** client compatibles.

### 5.3 Placement, topologie et backhaul

- Placer le routeur au centre, en hauteur, dégagé ; éviter les murs épais, le micro-ondes, les aquariums, les voisins.
- **Mesh** avec backhaul Ethernet (ou Wi-Fi dédié) ; **CPL/powerline** ou **MoCA** si les murs sont difficiles ; **câble Ethernet** direct pour les postes fixes (le plus fiable).
- **Gain** : souvent le meilleur rapport effort/résultat pour un problème de débit local.

### 5.4 Ethernet et câblage

- Vérifier la négociation de lien : `Get-NetAdapter` (Windows) ou `ethtool` (Linux) ; un câble abîmé ou Cat5 ancien peut limiter à 100 Mbit/s au lieu de 1 Gbit/s ; Cat5e suffit pour 1 GbE, Cat6 pour 2,5/5/10 GbE selon distance.
- `fastnet ethernet` fait cette vérification : vitesse négociée, duplex, coupures sur 30 jours, meilleure vitesse jamais atteinte. `--watch 120` montre en direct l'effet d'un câble que l'on bouge.
- Une liaison gigabit utilise les 4 paires du câble, une liaison à 100 Mb/s seulement 2 (IEEE 802.3, clauses 25 et 40). Une carte gigabit qui reste à 100 Mb/s signale donc une paire coupée, un câble à 4 fils ou un port de box limité à 100 Mb/s. Aucun réglage logiciel n'y change rien.
- Un lien à 100 Mb/s ne ralentit pas Internet si l'abonnement est plus lent. Il ralentit les échanges entre appareils de la maison.
- Éviter les adaptateurs USB 2.0 (limitent à quelques centaines de Mbit/s), les switches 100 Mbit/s, les freeboxes en mode bridge mal configuré.

### 5.5 Routeur / box / firmware

- Redémarrer, mettre à jour le firmware, activer l'accélération matérielle NAT/CTF si disponible, limiter le nombre d'appareils, séparer un réseau invités, désactiver les vieux protocoles (802.11b/g), remplacer un routeur Wi-Fi 4/N par un Wi-Fi 6.
- Passer la box en **mode bridge** et utiliser un routeur personnel (meilleur Wi-Fi, SQM, VPN, DNS) ; vérifier le débit réel avec plusieurs outils.

---

## 6. Mobile, 4G et 5G

- **Agrégation de porteuses (Carrier Aggregation)** : combinée aux MIMO, elle agrège plusieurs bandes pour augmenter le débit radio (3GPP [S51]) ; le téléphone et l'antenne doivent la prendre en charge.
- **5G vs 4G** : la 5G NSA/SA offre plus de bande passante et moins de latence à proximité de l'antenne ; la couverture et la charge varient fortement.
- **Signal et placement** : RSRP/SINR, proximité de la fenêtre, orientation, éviction des obstacles ; en intérieur, un routeur 4G/5G externe avec antenne directive peut transformer le débit.
- **APN et réglages** : rétablir les APN par défaut de l'opérateur (IPv4/IPv6, proxy vide, pas de blocage « économie de données ») ; désactiver l'économie de batterie qui bride les applications en arrière-plan ; éviter le mode avion/veille.
- **Opérateur** : vérifier le plafond de data, la limitation après quota, la priorisation en heure de pointe, les options 5G, le partage de connexion (certains forfaits le limitent).
- **Dans FastNet** : `mobile/battery.py` et `mobile/connectivity.py` savent interroger Termux:API (`termux-battery-status`, `termux-telephony-deviceinfo`) avec timeout et repli propre ; ils ne modifient pas les réglages radio. Piste : adapter le mode selon le niveau de batterie et le type de réseau (ex. éviter 8 connexions en 4G faible / batterie basse).

---

## 7. FAI, VPN, peering et limitation de débit

- **Limitation par flux** : de nombreux fournisseurs ou serveurs limitent chaque connexion ; le parallélisme applicatif (§3.1) est alors le levier direct.
- **Limitation par protocole ou par service** : certains FAI brident le P2P, la vidéo ou le trafic chiffré ; un **VPN** peut contourner une limitation par flux/protocole mais ajoute un surcoût de chiffrement, un détour géographique et parfois un serveur surchargé. Utiliser un VPN **proche** et un protocole moderne (WireGuard) ; comparer avec et sans VPN. Références : Cloudflare, *What is a VPN?* [S52] ; Fortinet, glossaire VPN [S53].
- **Peering et transit** : la congestion aux heures de pointe dépend des accords de peering ; changer de FAI/offre ou passer par un CDN/miroir mieux placé peut aider.
- **Itinérance/box 4G/5G** : une box 4G/5G peut être plus rapide qu'une ligne DSL/fibre dégradée ; vérifier l'éligibilité fibre.
- **Débit annoncé vs débit utile** : mesurer à plusieurs moments, avec plusieurs serveurs (Ookla, Fast.com, Cloudflare Speed Test, iperf3 [S54]) et en tenant compte du bufferbloat (Waveform [S40], Flent [S41]).
- **Légalité/équité** : contourner une limitation n'est pas toujours autorisé par les CGU ; le parallélisme doit rester modéré, en particulier sur les réseaux partagés.

---

## 8. Limites, équité et effets contre-productifs

1. **Aucune méthode ne dépasse la capacité physique** de l'accès. Le parallélisme ne fait que mieux utiliser une capacité disponible que le goulot par flux empêchait d'exploiter.
2. **Bottleneck partagé** : si le lien est saturé par d'autres usages, ouvrir 8 connexions répartit simplement la même bande passante, en augmentant pertes et latence.
3. **Équité** : de nombreux flux TCP parallelisent la bande passante aux dépens des autres flux (HTTP, visio, jeu) ; c'est pourquoi les débits doivent rester modestes (2–8 connexions), adaptatifs, et pourquoi des mécanismes comme LEDBAT (RFC 6817 [S7]) existent pour les transferts d'arrière-plan.
4. **Réactions du serveur/FAI** : `429 Too Many Requests`, `403`, plafond par IP, blocage Range, détection de comportement anormal.
5. **Coûts** : plus de CPU (chiffrement, threads), de batterie (Wi-Fi/cellulaire), de mémoire ; sur mobile, l'ouverture de 8 connexions use la batterie et chauffe le modem.
6. **Complexité** : la reprise multi-morceaux et la validation `Content-Range` sont indispensables ; sans elles, le parallélisme peut corrompre les fichiers (défaut corrigé dans FastNet).
7. **Rendements décroissants** : passé 4–8 flux, le gain marginal est faible ; les mesures de simulation (WSC 2001) et la pratique (aria2, gestionnaires de téléchargement) recommandent 4–8 connexions.

---

## 9. Tableau d'applicabilité à FastNet

| Méthode | Gain potentiel | Où l'appliquer | Statut dans FastNet |
|---|---|---|---|
| Connexions parallèles + Range | jusqu'à N× si plafond par connexion ; 0 si goulot partagé | application | **Implémenté** (2/4/8, `--connections 1..32`, work-stealing, reprise) |
| Taille de morceau adaptée + fichier préalloué | supprime l'overhead d'assemblage (~0,8 s sur 8 Mio ici) | application | **Implémenté** (profils par taille, fichier unique, `state.json` lissé) |
| Keep-alive / sessions par thread | latence de handshake | application | **Implémenté** (session par worker + principale) |
| Reprise TLS / 0-RTT | 1–2 RTT par connexion | application | Partiel (dépend de urllib3/OpenSSL) |
| DNS rapide / cache / préconnexion | latence de démarrage | OS/routeur | Recommandation (§4.8) |
| Happy Eyeballs (RFC 8305) | évite l'attente IPv6 | OS/navigateur | Dépend de la pile système |
| HTTP/2 | HOL applicatif, requêtes multiples | application | Non implémenté (piste `httpx`) |
| HTTP/3 / QUIC | latence, pertes, mobilité | application/serveur | Non implémenté |
| Compression gzip/brotli/zstd | 50–80 % sur texte, nul sur binaire | serveur/application | Non appliqué (identity pour Range) |
| CDN / anycast / miroirs | jusqu'à plusieurs × si origine lente | serveur/URL | Non implémenté (piste miroirs + SHA-256) |
| P2P / BitTorrent | agrégation de pairs | application | Non implémenté (hors périmètre) |
| Backoff, `Retry-After`, classification d'erreurs | fiabilité, évite les tempêtes | application | **Implémenté** |
| SHA-256 / validation d'intégrité | fiabilité | application | **Implémenté** (`--sha256`) |
| Contrôle d'espace disque | évite les échecs tardifs | application | **Implémenté** (`pc/disk.py`) |
| BBR | quelques % à plusieurs × sur liens lossy/long RTT | OS (Linux)/routeur/serveur | Recommandation (§4.1) |
| Auto-tuning TCP / buffers | débit sur lien à grand BDP | OS | Recommandation (§4.2) |
| IW10 / TFO | démarrage des petits flux | OS/serveur | Défaut des piles modernes ; marginal ici |
| MPTCP | somme de Wi-Fi + cellulaire | OS/routeur/opérateur | Recommandation (§4.4) |
| MTU/MSS/PMTUD | supprime les blocages | OS/routeur | Recommandation (§4.5) |
| RSS / offloads / pilotes | évite le plafond CPU | OS/NIC | Recommandation (§4.6) |
| SQM / fq_codel / CAKE | latence sous charge ÷5–20 | routeur | Recommandation (§4.7) |
| Wi-Fi : bande/canal/largeur/placement | jusqu'à 2–5× | routeur/physique | Recommandation (§5) |
| Wi-Fi 6/6E/7, MLO | débit/capacité | matériel | Recommandation (§5.2) |
| Ethernet / câblage / switch | évite le plafond 100 Mbit/s | physique | Recommandation (§5.4) |
| Routeur : firmware, bridge, offload NAT | stabilité, débit | routeur | Recommandation (§5.5) |
| Agrégation cellulaire / 5G / APN / signal | jusqu'à plusieurs × | mobile/opérateur | Recommandation (§6) ; helpers Termux prêts |
| VPN (contournement de bridage) | variable, souvent négatif | système/réseau | Recommandation (§7), à mesurer |
| Économie d'énergie / power save | latence, régularité | OS | Recommandation (§4.9) |

---

## 10. Première campagne (29 décembre 2026) : protocole, résultats, interprétation

### 10.1 Pourquoi un banc local

La connexion Internet réelle de l'environnement est inutilisable pour comparer des débits :

- `python main.py diagnose` (29/12/2026) : `En ligne: True`, `Latence: 1190.78 ms`, `Jitter: 690.55 ms`, `Perte: 0.0 %`, `Sonde: http`, `État: poor`, `Score: 0/100`, `Mode: eco` (une autre mesure a donné 2598,86 ms / 1598,93 ms ; une autre 2603,52 ms / 1607,95 ms).
- Le débit vers Cloudflare est de l'ordre de 10 Ko/s, avec des RTT de 0,5 à 2,6 s.

Un benchmark réel avant/après y serait dominé par le bruit et ne démontrerait rien. Le banc local isole le mécanisme que FastNet est censé exploiter : **un serveur qui plafonne chaque connexion**.

### 10.2 Dispositif

- `tests/http_server.py` : serveur HTTP local en threads, HTTP/1.1 keep-alive, support `Range`, `ETag`, `Accept-Ranges`, `HEAD`, redirections, pannes 503 avec `Retry-After`, `Content-Range` faussé, réponses tronquées ; **débit limité par connexion** (`rate`), compteurs `range_requests`, `max_active`, `bytes_sent`.
- `benchmark.py` : télécharge un fichier avec chaque mode via `DownloadManager`, chronomètre, vérifie la taille écrite, calcule le débit et le gain par rapport à une référence `performance` avec `--connections 1` (une seule connexion).
- Paramètres des mesures principales : fichier 8 Mio, `rate = 2 Mio/s` par connexion, 8 cœurs, serveur local sur `127.0.0.1`. Mode `auto` résolu en `performance` sur un réseau synthétique sain (latence 40 ms, jitter 5 ms, perte 0).
- 3 exécutions successives pour vérifier la reproductibilité ; contrôle sur 64 Mio avec `rate = 8 Mio/s` par connexion.
- Limite du banc : le serveur lui-même consomme du CPU (threads, `sleep`), le disque et Windows ajoutent de la latence ; les chiffres sont donc légèrement inférieurs au maximum théorique `N × 2 Mio/s`.

### 10.3 Résultats 8 Mio — avant vs après

Référence avant (`docs/benchmarks/avant.json`) : 1 connexion, 4,066 s, 1,968 Mio/s.

| Mode | Avant : temps / débit / gain | Après mesure 1 | Après mesure 2 | Après mesure 3 | Gain minimal après |
|---|---|---|---|---|---|
| `eco` (2 conn.) | 4,031 s / 1,985 / +0,9 % | 2,529 s / 3,163 / +58,6 % | 2,184 s / 3,663 / +84,6 % | 2,171 s / 3,685 / +84,5 % | **+58,6 %** |
| `balanced` (4 conn.) | 4,256 s / 1,880 / −4,5 % | 1,307 s / 6,120 / +206,9 % | 1,216 s / 6,576 / +231,5 % | 1,185 s / 6,749 / +238,0 % | **+206,9 %** |
| `performance` (8 conn.) | 4,007 s / 1,997 / +1,5 % | 0,606 s / 13,201 / +562,0 % | 0,907 s / 8,821 / +344,6 % | 0,920 s / 8,694 / +335,4 % | **+335,4 %** |
| `auto` (→ performance) | 4,048 s / 1,976 / +0,4 % | 0,614 s / 13,021 / +553,0 % | 0,886 s / 9,032 / +355,2 % | 0,685 s / 11,676 / +484,7 % | **+355,2 %** |
| 1 connexion (réf.) | 4,066 s / 1,968 / 0 % | 4,012 s / 1,994 / 0 % | 4,033 s / 1,984 / 0 % | 4,006 s / 1,997 / 0 % | 0 % |

Fichiers : `docs/benchmarks/avant.json`, `apres.json`, `apres_run2.json`, `apres_run3.json`.
Avant : `server_max_parallel_requests = 1` ; après : `max_active = 8`.

### 10.4 Résultats 64 Mio — contrôle

Référence 1 connexion : 8,015 s / 7,985 Mio/s (mesure 1) et 8,011 s / 7,989 Mio/s (mesure 2).

| Mode | Mesure 1 (`apres_64mib.json`) | Mesure 2 (`apres_64mib_run2.json`) | Gain minimal |
|---|---|---|---|
| `eco` (2 conn.) | 4,965 s / 12,891 Mio/s / +61,4 % | 5,144 s / 12,441 / +55,7 % | **+55,7 %** |
| `balanced` (4 conn.) | 2,662 s / 24,042 / +201,1 % | 3,248 s / 19,705 / +146,7 % | **+146,7 %** |
| `performance` (8 conn.) | 2,379 s / 26,901 / +236,9 % | 2,540 s / 25,194 / +215,4 % | **+215,4 %** |
| `auto` (→ performance) | 1,759 s / 36,391 / +355,7 % | 2,004 s / 31,932 / +299,7 % | **+299,7 %** |

### 10.5 Lecture des résultats

- **Le mécanisme est bien celui attendu** : avec un plafond de 2 Mio/s par connexion, 2 connexions plafonnent théoriquement à +100 %, 4 à +300 %, 8 à +700 %. Les gains observés (éco +58,6 à +84,6 %, balanced +206,9 à +238,0 %, performance +335,4 à +562,0 %) sont dans ces enveloppes, amputés par les surcoûts (analyse HEAD, préallocation, écritures d'état, threads Python, ordonnanceur Windows, charge de la machine — le processeur était par moments à 100 % et la mémoire à ~92 %).
- **La correction du seuil de 25 Mio est déterminante** : avant, un fichier de 8 Mio ne déclenchait jamais le parallélisme (gain ≈ 0 %, `max_active = 1`) ; après, il est découpé en 32 morceaux et téléchargé sur 2 à 8 connexions.
- **Dans ce scénario, tous les modes dépassent +50 % sur les deux tailles de fichier** : le plus faible gain observé est +55,7 % (éco, 64 Mio, mesure 2) ; sur 8 Mio, le plus faible est +58,6 % (éco, mesure 1).
- **Optimisations découvertes pendant le benchmark** (voir `docs/AUDIT.md` §3.5) : l'assemblage des morceaux coûtait ≈ 0,86 s sur ce disque et les écritures répétées de `state.json` pénalisaient les gros fichiers ; le fichier temporaire unique préalloué et le lissage des sauvegardes ont fait passer la performance 8 Mio de ~3,5–5 Mio/s à 8,7–13,2 Mio/s et l'éco 64 Mio au-dessus de +55 %.

### 10.6 Ce que cela démontre — et ce que cela ne démontre pas

**Démontré** :
- FastNet parallélise effectivement les téléchargements à partir de 1 Mio et respecte `--connections` ;
- sur un serveur plafonné par connexion, FastNet augmente le débit de +58,6 % à +562 % (8 Mio) et de +55,7 % à +355,7 % (64 Mio) par rapport à une seule connexion, pour tous les modes ;
- le code corrigé est fiable : 48 tests, reprise, validation `Content-Range`, SHA-256, CLI, daemon.

**Non démontré** :
- qu'un serveur réel donné offrira le même gain : cela dépend de sa politique (plafond par connexion ou par IP, support Range, `429`, CDN) et du goulot FAI/sans-fil ;
- que la connexion réelle de cette machine gagnera 50 % : elle est trop lente et instable pour être mesurée de façon fiable ici, et un goulot partagé ne peut pas être multiplié par le parallélisme.

**Comment vérifier sur une vraie connexion** (quand le réseau s'y prête) :
1. Choisir une URL de gros fichier supportant Range (ex. image ISO d'une distribution Linux, ou un fichier de test sur un serveur à soi).
2. Mesurer la référence : `python main.py download URL ref.bin performance --connections 1` (ou comparer avec `curl -o /dev/null`).
3. Mesurer FastNet : `python main.py download URL test.bin performance` (8 connexions) ou `--connections 4`, puis `eco` (2 connexions).
4. Comparer les temps ; si le gain est nul, le goulot est partagé ou par IP ; tester alors BBR, SQM, Wi-Fi, DNS, VPN (§4–§7).

---

## 11. Sources

Les liens ont été consultés en décembre 2026.

**Cadrage, mesure, TCP**
- [S1] N. Feamster, J. Livingood, *Measuring Internet Speed: Current Challenges and Future Recommendations*, Communications of the ACM, 2020 — https://cacm.acm.org/research/measuring-internet-speed (prépublication : https://arxiv.org/abs/1905.02334)
- [S2] H. Balakrishnan, V. N. Padmanabhan, S. Seshan, M. Stemm, R. H. Katz, *TCP Behavior of a Busy Internet Server: Analysis and Improvements*, IEEE INFOCOM 1998 — https://www.microsoft.com/en-us/research/wp-content/uploads/2021/01/infocom98.pdf
- [S3] RFC 9438, *CUBIC for Fast and Long-Distance Networks* — https://www.rfc-editor.org/rfc/rfc9438
- [S4] RFC 6928, *Increasing the TCP Initial Congestion Window to 10* — https://www.rfc-editor.org/rfc/rfc6928
- [S5] RFC 9110, *HTTP Semantics* (Range, Retry-After) — https://www.rfc-editor.org/rfc/rfc9110
- [S7] RFC 6817, *Low Extra Delay Background Transport (LEDBAT)* — https://www.rfc-editor.org/rfc/rfc6817

**Application, web, protocoles**
- [S6] aria2, manuel (options `-x`, `-s`, `-k`) — https://aria2.github.io/manual/en/html/aria2c.html
- [S8] MDN, *Connection management in HTTP/1.x* — https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Connection_management_in_HTTP_1.x
- [S9] RFC 8446, *The Transport Layer Security (TLS) Protocol Version 1.3* — https://www.rfc-editor.org/rfc/rfc8446
- [S10] I. Grigorik, *High Performance Browser Networking* (TLS, HTTP/2) — https://hpbn.co/
- [S11] RFC 8484, *DNS Queries over HTTPS (DoH)* — https://www.rfc-editor.org/rfc/rfc8484
- [S12] RFC 7858, *Specification for DNS over TLS* — https://www.rfc-editor.org/rfc/rfc7858
- [S13] RFC 8305, *Happy Eyeballs Version 2* — https://www.rfc-editor.org/rfc/rfc8305
- [S14] RFC 9113, *HTTP/2* — https://www.rfc-editor.org/rfc/rfc9113
- [S15] RFC 9114, *HTTP/3* — https://www.rfc-editor.org/rfc/rfc9114
- [S16] RFC 9000, *QUIC: A UDP-Based Multiplexed and Secure Transport* — https://www.rfc-editor.org/rfc/rfc9000
- [S17] Cloudflare, *HTTP/3: the past, present, and future* — https://blog.cloudflare.com/http-3-the-past-present-and-future/
- [S18] MDN, *Compression in HTTP* — https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Compression
- [S19] Brotli — https://github.com/google/brotli
- [S20] Zstandard — https://facebook.github.io/zstd/
- [S21] Cloudflare, *What is a CDN?* — https://www.cloudflare.com/learning/cdn/what-is-a-cdn/
- [S22] BitTorrent, BEP 3 (*The BitTorrent Protocol Specification*) — https://www.bittorrent.org/beps/bep_0003.html

**Transport, OS, routeur**
- [S23] Microsoft Learn, *What's new in Windows Server 2019* (CUBIC par défaut) — https://learn.microsoft.com/en-us/windows-server/get-started/whats-new-in-windows-server-2019
- [S24] Google Cloud, *TCP BBR congestion control comes to GCP – your Internet just got faster* — https://cloud.google.com/blog/products/networking/tcp-bbr-congestion-control-comes-to-gcp-your-internet-just-got-faster
- [S25] Google, dépôt BBR — https://github.com/google/bbr
- [S26] Documentation du noyau Linux, *IP Sysctl* (`tcp_congestion_control`, `tcp_rmem`, `tcp_wmem`, etc.) — https://docs.kernel.org/networking/ip-sysctl.html
- [S27] RFC 7323, *TCP Extensions for High Performance* (window scaling) — https://www.rfc-editor.org/rfc/rfc7323
- [S28] Microsoft Learn, *Guidance for troubleshooting TCP/IP performance* — https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-tcp-ip-performance-guidance
- [S29] Microsoft Learn, *Receive Window Auto-Tuning feature for HTTP traffic* — https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/receive-window-auto-tuning-for-http
- [S30] RFC 7413, *TCP Fast Open* — https://www.rfc-editor.org/rfc/rfc7413
- [S31] RFC 8684, *TCP Extensions for Multipath Operation with Multiple Addresses (MPTCP)* — https://www.rfc-editor.org/rfc/rfc8684
- [S32] CACM, *Multipath TCP* — https://cacm.acm.org/practice/multipath-tcp
- [S33] Cloudflare, *Multi-Path TCP: Revolutionizing connectivity, one path at a time* — https://blog.cloudflare.com/multi-path-tcp-revolutionizing-connectivity-one-path-at-a-time
- [S34] Cisco, *Resolve IP Fragmentation, MTU, MSS, and PMTUD Issues with GRE and IPsec* — https://www.cisco.com/c/en/us/support/docs/ip/generic-routing-encapsulation-gre/25885-pmtud-issues.html
- [S35] Microsoft Learn, *Introduction to Receive Side Scaling (RSS)* — https://learn.microsoft.com/en-us/windows-hardware/drivers/network/introduction-to-receive-side-scaling
- [S36] J. Gettys, K. Nichols, *Bufferbloat: Dark Buffers in the Internet*, ACM Queue, 2011 — https://queue.acm.org/detail.cfm?id=2071893
- [S37] Bufferbloat.net — https://www.bufferbloat.net/
- [S38] RFC 8290, *The Flow Queue CoDel Packet Scheduler and Active Queue Management Algorithm* — https://www.rfc-editor.org/rfc/rfc8290
- [S39] OpenWrt, *SQM (Smart Queue Management)* — https://openwrt.org/docs/guide-user/network/traffic-shaping/sqm
- [S40] Waveform, *Bufferbloat Test* — https://www.waveform.com/tools/bufferbloat
- [S41] Flent — https://flent.org/
- [S42] Cloudflare 1.1.1.1 — https://1.1.1.1/
- [S43] DNSPerf — https://www.dnsperf.com/
- [S44] Documentation noyau, *iwlwifi* (power save) — https://wireless.docs.kernel.org/en/latest/en/users/drivers/iwlwifi.html
- [S45] Microsoft Learn, *Standardized INF Keywords for Power Management* — https://learn.microsoft.com/en-us/windows-hardware/drivers/network/standardized-inf-keywords-for-power-management
- [S46] Intel, *How to access and configure the Intel Wireless Adapter advanced settings* — https://www.intel.com/content/www/us/en/support/articles/000005585/wireless.html

**Wi-Fi, mobile, FAI**
- [S47] Wi-Fi Alliance, *Wi-Fi 6E: The details you need to know* — https://www.wi-fi.org/beacon/chuck-lukaszewski/wi-fi-6e-the-details-you-need-to-know
- [S48] Wi-Fi Alliance, *Wi-Fi CERTIFIED 7* — https://www.wi-fi.org/news-events/newsroom/wi-fi-alliance-introduces-wi-fi-certified-7
- [S49] NetSpot, guide des canaux Wi-Fi — https://www.netspotapp.com/blog/wifi-channels/
- [S50] Wi-Fi Alliance, *Wi-Fi 7: Advanced connectivity for the next generation* — https://www.wi-fi.org/beacon/the-beacon/wi-fi-7-advanced-connectivity-for-the-next-generation
- [S51] 3GPP, *Carrier Aggregation explained* — https://3gpp.org/technologies/101-carrier-aggregation-explained
- [S52] Cloudflare, *What is a VPN?* — https://www.cloudflare.com/learning/access-management/what-is-a-vpn/
- [S53] Fortinet, *What is a VPN?* — https://www.fortinet.com/resources/cyberglossary/vpn
- [S54] iPerf3 — https://software.es.net/iperf/

**Outil de mesure utilisé dans ce projet**
- Feamster & Livingood [S1] sur les limites des tests de débit ; iPerf3 [S54] ; Flent [S41] ; Waveform [S40].

---

## 12. Fichiers livrés

| Fichier | Rôle |
|---|---|
| `config.py` | Constantes : modes, workers (2/4/8), timeouts, hôtes de test, cibles TCP, profils de morceaux, `MAX_CHUNKS`, `MAX_CONNECTIONS`, chemins |
| `core/network.py` | Mesure HTTP HEAD + repli TCP, hôte préféré, perte, jitter, latence |
| `core/health.py`, `core/autopilot.py`, `core/engine.py` | Score 0..100, statut, mode cohérent |
| `core/failure.py`, `core/cache.py`, `core/metrics.py`, `core/console.py` | Backoff, cache atomique, métriques thread-safe, console UTF-8 |
| `download/manager.py` | Téléchargement flux unique / parallèle, reprise, `Content-Range`, `Retry-After`, SHA-256, espace disque |
| `download/parallel.py`, `download/resume.py`, `download/verifier.py` | Pool de threads, taille de `.part`, SHA-256 |
| `pc/disk.py`, `pc/cpu.py`, `pc/network_stack.py` | Infos système |
| `mobile/battery.py`, `mobile/connectivity.py`, `mobile/termux.py` | Termux:API durci |
| `daemon.py`, `main.py` | Surveillance continue + journal JSONL/PID ; CLI |
| `tests/http_server.py`, `tests/test_fastnet.py` | Serveur local de test/benchmark ; 48 tests `unittest` |
| `benchmark.py` | Comparaison des modes vs 1 connexion, export JSON |
| `docs/benchmarks/*.json` | Mesures avant/après (8 Mio et 64 Mio) |
| `docs/AUDIT.md`, `docs/RECHERCHE.md`, `README.md` | Audit, recherche, mode d'emploi |

---

## 13. Commandes de reproduction

```powershell
# Commandes de la première campagne. Actuelles : voir benchmarks.md.
# Tests (48 tests)
python -m unittest discover -s tests -v

# Benchmark 8 Mio, 2 Mio/s par connexion (3 mesures)
python benchmark.py --size-mib 8 --rate-mib 2 --json docs/benchmarks/apres.json --label "apres corrections - mesure 1"

# Benchmark 64 Mio, 8 Mio/s par connexion
python benchmark.py --size-mib 64 --rate-mib 8 --json docs/benchmarks/apres_64mib.json --label "apres corrections - 64 MiB"

# CLI
python main.py help
python main.py diagnose
python main.py download URL FICHIER performance --connections 4 --sha256 <64 hex>

# Daemon (une mesure)
python daemon.py --once --interval 0
```
