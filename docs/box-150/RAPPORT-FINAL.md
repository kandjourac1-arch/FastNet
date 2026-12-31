# Rapport final — objectif box 150 Mbit/s (FastNet)

**Date :** 30 décembre 2026, 08:40–09:20 (heure locale du PC, UTC+1 ; les `measured_at` FastNet sont en UTC).  
**Machine :** Dell Latitude 7490, Windows 11 Professionnel 26200, 8 Go de RAM, Python 3.12.10, FastNet 1.0.0.  
**Droits :** session **sans administrateur** (`IsAdmin=False`).  
**Portée :** diagnostic et mesures réels, aucune modification du code FastNet, aucune modification de la box, aucun réglage système appliqué pendant cette mission.

Les sorties brutes et les JSON sont conservés dans [`docs/box-150/phase0/`](phase0/). Les mesures Wi-Fi de la nuit précédente (hotspot S24) restent dans [`docs/DIAGNOSTIC-WIFI.md`](../DIAGNOSTIC-WIFI.md).

---

## 1. Résumé

| Élément | Constat |
|---|---|
| Offre | 150 Mbit/s descendant annoncés par l'utilisateur. Débit montant exact de l'offre non communiqué. La Flybox 4G Cat4 est donnée publiquement pour jusqu'à 50 Mbit/s montants ; ce n'est pas une mesure de l'offre souscrite. |
| Technologie | **4G LTE Orange Guinée** (AS37461), pas de fibre/ADSL. La box bascule entre les bandes LTE 3 (1800 MHz) et 38 (2600 MHz TDD). |
| Box | Interface web Orange (`Demo-Webs`), identifiant logiciel relevé en lecture seule : `CPE_S20_RR21S_CAN_B-P24U02`, plateforme `V3T`. Le modèle exact et la version de firmware affichés dans l'interface authentifiée n'ont pas pu être lus sans session administrateur : **à confirmer sur l'étiquette de la box**. Les fonctions Wi-Fi exposées par l'interface indiquent `WIFI_HAS_5G = false`. |
| Topologie | PC → câble Ethernet → Flybox (`192.168.1.1`, LAN) → LTE Orange (WAN privé `10.63.216.251`, CGNAT) → IP publique `197.149.245.159`. Aucun répéteur, switch, CPL ou VPN détecté dans le chemin. Le Wi-Fi de la Flybox (`CONDE`, 2,4 GHz) était déconnecté en fin de mesure. |
| Verdict | **Le forfait 150 Mbit/s n'est pas atteint et en est très loin.** Le lien Ethernet négocie **100 Mbit/s** (plafond utile d'environ 94 Mbit/s) et l'accès LTE Orange mesuré délivre **0,06 à 4,1 Mbit/s** selon les minutes, avec des pertes et des latences majeures. Le Wi-Fi 5 GHz à 120 Mbit/s est impossible avec cette Flybox, qui n'émet qu'en 2,4 GHz. |

**Chiffres clés mesurés sur Ethernet le 30/12/2026 :**

- Téléchargement public `ping.online.net/1Mo.dat`, 1 connexion : **médiane 3,69 Mbit/s** (0,44 Mio/s), soit **2,5 %** du forfait 150 Mbit/s ; 0 erreur, 0 reprise, SHA-256 vérifié.
- Même fichier, 4 connexions : médiane **0,76 Mbit/s** ; mode `auto` : médiane **0,115 Mbit/s** (dégradation observée, voir §5).
- Téléchargement 10 Mo, 1 connexion, à 09:04 : **0,94 Mbit/s** en 85,26 s.
- Téléversement 256 Kio (httpbin, 3 mesures) : médiane **0,058 Mbit/s** (~0,06 Mbit/s).
- Latence au repos (08:51) : passerelle p50 **3,3 ms**, 0 % de perte ; Cloudflare p50 **31,6 ms**, Google p50 **109,3 ms**.
- Latence sous charge (08:51, `diagnose --load`) : p50 **335,7 ms**, p95 **946,1 ms**, soit **+304 ms** par rapport au repos → **bufferbloat sévère**.
- À 09:13, sur le même câble Ethernet : Cloudflare **0/4 paquets reçus (100 % de perte)**, Google p50 **536,9 ms**, p95 **2 096,7 ms**, première requête HTTPS en **échec TLS**.
- La box elle-même estimait son débit LTE à **0,24–0,82 Mbit/s descendant** et **0,12–0,28 Mbit/s montant**, avec RSRP **−94 dBm**, RSRQ **−7 à −13 dB**, SINR **0,1 à 6,1 dB**.

**Conclusion :** le goulot principal est l'accès radio LTE Orange (signal faible, qualité radio très dégradée, cellules 3/38, débit et latence erratiques). S'y ajoute un plafond physique Ethernet à 100 Mbit/s. Aucun réglage PC ne peut créer la bande manquante.

---

## 2. Informations demandées au départ : connues et manquantes

| Information | Statut |
|---|---|
| Offre exacte, débit montant, technologie | Partiel : 150 Mbit/s descendant indiqué par l'utilisateur ; montant exact inconnu ; technologie identifiée = 4G LTE Orange Guinée. |
| Modèle exact de la box, opérateur, firmware | Partiel : opérateur Orange Guinée, identifiant logiciel `CPE_S20_RR21S_CAN_B-P24U02`, interface Orange. Modèle et firmware complets non lisibles sans authentification. |
| Topologie | PC → Ethernet → Flybox → LTE, sans équipement intermédiaire détecté. |
| PC de test | Dell Latitude 7490, Ethernet Intel I219-LM (1 Gbit/s), Wi-Fi Intel AC 8265 (2,4/5 GHz, 802.11ac), Windows 11. |
| Accès administrateur à la box | **Non fourni / non utilisé.** Aucun mot de passe demandé ni saisi. Plusieurs réglages restent à vérifier par l'utilisateur dans l'interface. |
| État de FastNet | `python main.py help`, `info`, `ethernet`, `diagnose`, `monitor --once`, `tune` (simulation) et `benchmark.py --list` vérifiés. |

**À compléter par l'utilisateur :** débit montant contractuel, modèle/firmware sur l'étiquette ou dans l'interface, catégorie du câble et port LAN utilisé, quota/consommation data Orange, autres appareils actifs, et confirmation que la box est bien la Flybox fournie avec l'offre 150 Mbit/s.

---

## 3. Phase 0 — État des lieux sans modification

### 3.1 Commandes FastNet exécutées

| Commande | Résultat | Preuve |
|---|---|---|
| `python main.py help` | Affiche les commandes `ethernet`, `diagnose`, `download`, `tune`, `restore`, `monitor`, `info`. Le code de sortie 5 est annoncé pour un problème de liaison. | `00_help.txt` |
| `python main.py info --json` | FastNet 1.0.0, Python 3.12.10, Windows 11, 8 CPU, 87 % de RAM utilisée, 113 fonctionnalités. | `00_info.json` |
| `python main.py ethernet --json` | Sortie 5 ; dans l'historique : 26 coupures en 24 h, 15 half-duplex, meilleure vitesse jamais vue 100 Mbit/s. | `13_ethernet_now.json`, `07_ethernet_up.json` |
| `python main.py diagnose --json` | Plusieurs diagnostics selon l'état du lien (voir §3.4). | `02_`, `08_`, `20_diagnose*.json` |
| `python main.py diagnose --load --json` | Bufferbloat sévère mesuré sur Ethernet à 08:51. | `10_diagnose_load.json` |
| `python daemon.py --once` | À 08:44:50 : réseau `ONLINE`, latence 357 ms, gigue 133 ms, perte 0 %, santé `UNSTABLE` 40/100, mode `ECO`, action `PROTECTION`. | `03_monitor_once.txt` |
| `python main.py tune --json` | Simulation seule : `tcp-autotuning` déjà bon (`Normal`), `ethernet-autoneg` déjà bon (`0`), `ethernet-eee` signalé « à modifier » (`1 → 0`) ; `applied = null`. | `21_tune_simulation.json` |
| `python benchmark.py --list` | Scénarios disponibles : `par-connexion-8m`, `par-connexion-64m`, `plafond-global`, `latence-300ms`, `ligne-lente`, `limite-429`, `sans-plafond`. | `00_benchmark_list.txt` |

> **Interface réelle de `benchmark.py` :** les options `--size-mib` et `--rate-mib` citées dans la consigne ne sont pas acceptées par le script installé. J'ai utilisé les scénarios réellement proposés par `--list`, sans inventer d'option. Voir §5.

### 3.2 État du PC, des cartes et du chemin réseau

| Élément | Valeur relevée |
|---|---|
| Ethernet | Intel I219-LM, capacité **1 000 Mbit/s**, négociation **100 Mbit/s full duplex** depuis 08:51:30. `*SpeedDuplex = 0` (négociation automatique), EEE activé, contrôle de flux Rx/Tx activé. |
| Câble / port | Catégorie et port LAN utilisés non connus. Le lien a fait des allers-retours le 08:45–08:48 : montée à 100 Mbit/s full duplex à 08:45:57, coupure à 08:48:03, blips à 100 Mbit/s half duplex à 08:48:12 et 08:48:14, puis remontée stable à 100 Mbit/s full duplex à 08:51:30. |
| Historique Ethernet (30 j) | 96 coupures (dont 26 en 24 h), 104 montées, 15 half-duplex, 57 réinitialisations, meilleure vitesse 100 Mbit/s, dernière coupure 08:48:14. |
| Wi-Fi 2 | Intel Dual Band Wireless-AC 8265 #2, 802.11ac (2,4/5 GHz), déconnecté en fin de mesure. |
| Adressage Ethernet | IPv4 `192.168.1.142/24`, passerelle `192.168.1.1`, DNS `192.168.1.1`, DHCP actif. Aucune adresse IPv6 observée sur le PC. |
| Routes | Ethernet métrique 35, Wi-Fi 70 → tout le trafic de test passait par Ethernet. |
| Proxy / VPN | Proxy utilisateur désactivé (`ProxyEnable=0`, pas d'AutoConfigURL), aucun processus VPN/proxy détecté. |
| Applications réseau actives | `msedge` (21 connexions), `ChatGPT` (9), `claude` (6 + 3), `opencode-cli` (5), `GoogleDriveFS` (5), `codex` (4), `opencode-desktop` (3). **Non fermées** : elles peuvent concurrencer l'accès LTE. |
| Pilotes | Ethernet : 12.19.2.64 du 19/02/2025. Wi-Fi : 20.70.25.2 du 22/06/2021. |
| Power plan | Utilisation normale, alimentation secteur ; réglage Wi-Fi AC déjà au maximum. |

### 3.3 Box et LTE : lecture seule sans session

L'interface web locale `http://192.168.1.1` redirige vers `/main.html` (application Orange). Des requêtes GET en lecture seule vers `/reqproc/proc_get` ont permis de relever les champs ci-dessous **sans authentification** ; les champs protégés (version complète, quota, WPS, UPnP, DMZ, redirections de ports, administration distante, plage DHCP) ne sont pas accessibles sans session.

| Champ | 08:49 | 09:07 | 09:13 |
|---|---|---|---|
| Type réseau | LTE, PPP connecté, Orange (`61101`) | LTE, Orange | LTE, Orange |
| Bande / cellule | Bande 38 (TDD 2600), eNodeB 1243, phy cell 23 | Bande 3 (FDD 1800), eNodeB 1243, phy cell 21 | Bande 3, eNodeB 1243, cell_id 51, phy cell 21 |
| RSRP / RSRQ / SINR | −94 dBm / −7 dB / 6,1 dB | −94 dBm / −13 dB / **0,10 dB** | −94 dBm / −12 dB / 2,30 dB |
| MCS / CQI | 6 / 8 | 3 / 5 | 20 / 9 |
| Débit LTE estimé par la box (desc. / mont.) | 749 457 / 156 004 bit/s | 815 392 / 116 322 bit/s | 240 500 / 275 877 bit/s |
| Stations Wi-Fi connectées | 6 | 7 | 7 |
| WAN | `10.63.216.251` (privé, CGNAT) | idem | idem |
| DNS amont Orange | `197.149.221.6`, `197.149.220.6` | idem | idem |
| `limit_switch` | 1 | 1 | 1 |
| Version logicielle (`cr_version`) | `CPE_S20_RR21S_CAN_B-P24U02` | — | `CPE_S20_RR21S_CAN_B-P24U02` |

- IP publique testée à 08:46 : `197.149.245.159`, Conakry, Orange Guinée, AS37461. La nuit précédente le hotspot S24 sortait sur `197.149.242.82` (même opérateur) : l'amont Orange était déjà le goulot.
- `web_signal` affichait 4 à 5 barres sur 5, mais les indicateurs radio fins (RSRP −94 dBm, SINR 0,1–6,1 dB, MCS 3–20) et le débit estimé par la box (0,24–0,82 Mbit/s) montrent une liaison LTE très faible. Les barres de l'interface ne reflètent pas la qualité réelle.
- `limit_switch = 1` : le suivi/limite de consommation data paraît activé dans la box. Le quota et un éventuel bridage après épuisement ne sont pas lisibles sans session : **à vérifier dans l'interface ou l'espace client Orange**.
- Le scan Wi-Fi de 09:16 montre `CONDE` (BSSID `fc:3f:fc:c0:73:4d`, notre Flybox, 2,4 GHz, canal 6, 802.11n, WPA2-CCMP, 99 %) et `Flybox-99C12C` (2,4 GHz, 57 %). Un réseau voisin `SAGALANYA WIFI` émet en 2,4 GHz et 5 GHz (802.11ax, ouvert), mais il n'appartient pas à la box de l'utilisateur. **La Flybox `CONDE` n'émet qu'en 2,4 GHz.**
- L'interface web servie ne contient aucune occurrence de « QoS » et les drapeaux `WIFI_HAS_5G`, `WIFI_BAND_SUPPORT`, `WIFI_BANDWIDTH_SUPPORT` sont à `false`. Aucun réglage SQM/QoS ni 5 GHz n'est donc disponible via cette interface.

### 3.4 Mesures de référence Ethernet et comparaison Wi-Fi

#### Diagnostics FastNet complets

| Mesure (heure locale) | 08:44 Wi-Fi 2,4 GHz | 08:50 Wi-Fi 2,4 GHz | 08:51 **Ethernet** + `--load` | 09:13 **Ethernet** |
|---|---|---|---|---|
| Lien actif | Wi-Fi 2, 52 Mbit/s, canal 1, signal 62 % | Wi-Fi 2, 144,4 Mbit/s, canal 6, signal 99 % | Ethernet 100 Mbit/s (route par défaut) + Wi-Fi associé | Ethernet 100 Mbit/s |
| Passerelle p50 / p95 / perte | 2,63 / 6,24 ms / 0 % | 5,32 / 13,68 ms / 0 % | 3,30 / 7,94 ms / 0 % | 6,77 / 13,79 ms / 0 % |
| Cloudflare p50 / p95 / perte | 26,97 / 33,45 ms / 0 % | 1 225,8 / 1 444,8 ms / **50 %** | 31,62 / 224,98 ms / 0 % | **0/4 reçus, 100 % perte** |
| Google p50 / p95 / perte | 104,57 / 131,73 ms / 0 % | 1 677,5 / 1 971,7 ms / **33 %** | 109,31 / 279,31 ms / 0 % | 536,93 / 2 096,74 ms / 0 % |
| 1re requête HTTPS | OK, TTFB 254 ms | OK, TTFB 3 882 ms | OK, TTFB 517 ms | **échec TLS** (DNS 1 438 ms, TCP 4 265 ms) |
| DNS système | 24,1 ms, 0/5 échec | 1 201 ms, 2/5 échec | 770,9 ms, 0/5 échec | 413,8 ms, 1/5 échec |
| DNS Google / Quad9 | 158,8 / 142,9 ms, 0 échec | 1 191 / 1 128 ms, 1 échec | 348,1 / 325,2 ms, 0 échec | 1 383 / 1 452 ms, 4/5 échec |
| DNS Cloudflare `1.1.1.1` | 5/5 échec | 5/5 échec | 5/5 échec | 5/5 échec |
| Santé / verdict | 100/100, `excellent`, `wifi_24ghz` | 0/100, `poor`, `wifi_24ghz` | 90/100, `unstable` | 15/100, `poor`, `unstable` |

- En Wi-Fi comme en Ethernet, la passerelle locale répond en 2,6–6,8 ms (p50) avec 0 % de perte : **le maillon local PC → box est sain**.
- Les diagnostics de 08:44 et 09:13 montrent que l'accès Internet Orange peut passer de 27 ms/0 % de perte à 100 % de perte/2 s en quelques dizaines de minutes. La variabilité est majeure.
- Le DNS Cloudflare `1.1.1.1` échoue systématiquement (DNS et ICMP). Le DNS système est le plus fiable dans la majorité des relevés ; Google/Quad9 sont parfois plus rapides (08:51) mais échouent 4/5 à 09:13. **Aucun changement DNS n'est justifié.**
- Le DNS de la box est un relais local (`192.168.1.1`) configuré avec les résolveurs Orange ; ne pas modifier le DNS tant que l'accès LTE est dégradé.

#### Pings ICMP manuels sur Ethernet (09:03, 20 paquets chacun)

| Cible | Reçus | Perte | Min / moy. / max |
|---|---|---|---|
| Passerelle `192.168.1.1` | 20/20 | 0 % | 0 / 3 / 13 ms |
| `1.1.1.1` | 18/20 | **10 %** | 24 / 72 / 190 ms |
| `8.8.8.8` | 19/20 | **5 %** | 115 / 275 / 618 ms |

#### Bufferbloat (08:51:49, Ethernet 100 Mbit/s)

`python main.py diagnose --load --json` :

- Au repos : Cloudflare p50 **31,62 ms**.
- Pendant le chargement : 15/15 réponses, 0 % de perte, p50 **335,65 ms**, p95 **946,14 ms**, gigue 186,7 ms, max 946 ms.
- Augmentation : **+304,03 ms**, note FastNet **`severe`**.
- Débit moyen mesuré pendant cette charge : 2,16 Mbit/s pour 1 818 624 octets reçus.

Un second test de charge applicatif (FastNet 10 Mo, 1 connexion, 09:04) a été accompagné de pings vers `1.1.1.1` : p95 **1 525 ms**, max **2 140 ms**, 7,1 % de perte pendant le téléchargement. Les pings au repos immédiatement avant/après étaient déjà très mauvais (p50 1 091 ms et 908 ms, 25 % de perte), ce qui confirme que la liaison Orange était elle-même dégradée à ce moment ; ce test n'est donc pas un A/B propre, mais il confirme qu'aucune marge de latence n'existe sous charge.

### 3.5 Interprétation Phase 0

- Débit Ethernet médian observé : **3,69 Mbit/s au mieux (2,5 % du forfait)**, puis 0,94 Mbit/s, 0,76 Mbit/s en 4 connexions, 0,115 Mbit/s en `auto`, jusqu'à des pertes totales. On est très loin de 135–146 Mbit/s ; le lien négocié à 100 Mbit/s plafonne de toute façon vers 94 Mbit/s utiles.
- Débit montant : **~0,06 Mbit/s**, cohérent avec l'estimation box de 0,12–0,28 Mbit/s.
- Le Wi-Fi 2,4 GHz de la Flybox n'est pas le goulot : débit de lien 52–144,4 Mbit/s (52 Mbit/s à 08:44, 144,4 Mbit/s à 08:50), passerelle 2,6–5,3 ms, 0 % de perte locale. Il ne peut pas offrir l'objectif 120 Mbit/s Wi-Fi 5 GHz, mais même sur Ethernet le débit Internet est déjà effondré.
- La liaison LTE est très instable : bande 3/38, RSRP −94 dBm constant, SINR de 0,1 à 6,1 dB, MCS 3–20, estimations box 0,24–0,82 Mbit/s. Aucun réglage PC ne peut corriger un signal radio LTE faible, une cellule encombrée ou un éventuel bridage.

---

## 4. Phases 1 à 3 — Box, réglages et PC

### 4.1 Ce qui a été inspecté

- **Box / WAN :** LTE Orange, PPP connecté, bandes 3/38, RSRP −94 dBm, RSRQ −7 à −13 dB, SINR 0,1–6,1 dB, MCS 3–20, CQI 5–9, estimations de débit 0,24–0,82 Mbit/s descendant et 0,12–0,28 Mbit/s montant, WAN privé `10.63.216.251` (CGNAT), DNS Orange `197.149.221.6`/`197.149.220.6`, 6–7 stations Wi-Fi associées, `limit_switch=1`.
- **Wi-Fi box :** 2,4 GHz uniquement, 802.11n, canal 1 à 08:44 puis canal 6 à 08:50, WPA2-CCMP. Aucun SSID 5 GHz de la Flybox. Un voisin émet en 5 GHz/802.11ax, sans rapport avec la box.
- **QoS/SQM :** aucune trace de QoS/SQM dans l'interface web locale, aucun réglage accessible sans session. Non vérifiable dans les menus authentifiés.
- **Sécurité / administration :** WPS, UPnP, DMZ, redirections de ports, administration distante, plage DHCP et pare-feu de la box **non vérifiés** faute d'accès administrateur. Aucun réglage de sécurité n'a été désactivé.
- **PC :** Ethernet I219-LM 1 Gbit/s (pilote 12.19.2.64), Wi-Fi AC 8265 (pilote 20.70.25.2 de 2021), TCP autotuning `Normal`, proxy désactivé, aucun VPN. La carte Wi-Fi gère le 5 GHz/802.11ac ; c'est la Flybox qui ne l'émet pas.

### 4.2 Modifications appliquées

**Aucune modification n'a été appliquée pendant cette mission.**

| Réglage candidat | Valeur avant | Valeur souhaitée | Pourquoi non appliqué |
|---|---|---|---|
| Câble / port Ethernet | Câble inconnu, port LAN inconnu, lien 100 Mbit/s | Cat 5e/6 connu, autre port LAN, lien 1 000 Mbit/s | Action physique utilisateur indispensable ; aucune modification logicielle ne peut créer les paires manquantes. |
| EEE Ethernet (`ethernet-eee`) | `1` (activé) | `0` (désactivé) | Nécessite un terminal administrateur (`IsAdmin=False`) et doit être testé **après** changement du câble, selon FastNet lui-même. |
| QoS/SQM box | Inconnu / non exposé | Limite ~90–95 % du débit réel | Aucune interface QoS/SQM trouvée ; accès admin box non disponible ; ne pas régler une limite sur un débit erratique de 0,06–4 Mbit/s sans ligne stable. |
| Bande 5 GHz / Wi-Fi 5 GHz | Flybox 2,4 GHz seulement | 5 GHz, largeur 80 MHz, canal fixe | Impossible avec cette Flybox (pas de radio 5 GHz visible, `WIFI_HAS_5G=false`). |
| Mise à jour firmware box | Non lisible | Version stable officielle | Pas d'accès admin ; ne jamais flasher de firmware non officiel. |
| Mise à jour pilote Wi-Fi/Ethernet | Wi-Fi 2021, Ethernet 2025 | Dernière version officielle Dell/Intel | Non nécessaire pour le goulot actuel ; à faire plus tard via source officielle, avec mesure avant/après. |
| Redémarrage box | En service | Redémarrage propre 30 s | Non fait : box partagée, action utilisateur à planifier avec mesure avant/après. |

**Rappel hors mission :** une modification antérieure (diagnostic Wi-Fi de la nuit) avait déjà passé l'économie d'énergie Wi-Fi DC de `2` à `0` (AC déjà `0`) ; sauvegarde dans `C:\Users\KANDRAX\AppData\Local\Temp\opencode\wifi_adapter_backup_20261230.json`. Elle est sans effet sur le lien Ethernet actuel. Retour arrière si souhaité :

```powershell
powercfg /setdcvalueindex SCHEME_CURRENT 19cbb8fa-5279-450e-9fac-8a3d5fedd0c1 12bbebe6-58d6-4636-95bb-3217ef867c1a 2
powercfg /setactive SCHEME_CURRENT
```

`tune` n'a créé aucune sauvegarde (`tune_backup=false`) puisqu'aucune modification n'a été appliquée.

### 4.3 Pourquoi le lien négocie 100 Mbit/s

- La carte Intel I219-LM gère **1 000 Mbit/s** et `*SpeedDuplex` est en négociation automatique (`0`).
- Le lien négocie **100 Mbit/s** (full duplex stable depuis 08:51:30, avec des épisodes half-duplex le 08:48). L'historique FastNet sur 30 jours ne montre **jamais** plus de 100 Mbit/s malgré une carte 1 Gbit/s.
- Causes probables, par ordre de probabilité : câble Ethernet défectueux ou limité à 4 fils (Cat 5 non conforme / paire coupée), port LAN de la box limité à 100 Mbit/s (selon le modèle exact de Flybox), ou port/prise abîmé. Un port 100 Mbit/s plafonne structurellement le débit utile autour de 94 Mbit/s : **l'objectif 135–145 Mbit/s Ethernet est impossible tant que ce plafond physique reste à 100 Mbit/s**, même si l'accès Orange était rétabli.
- À faire : remplacer le câble par un Cat 5e ou Cat 6 connu bon, essayer un autre port LAN de la box, puis vérifier `Get-NetAdapter -Name Ethernet | Select-Object Status,LinkSpeed`. Attendu : `Up` et `1 Gbps`. Si le lien reste à 100 Mbit/s avec un câble neuf sur plusieurs ports, la box ou son port est en cause.

---

## 5. Phase 4 — FastNet : validation locale et mesures réelles

### 5.1 Validation du moteur en local (boucle locale 127.0.0.1, indépendante de la box)

Commandes réellement exécutées (voir `00_benchmark_list.txt` pour l'interface du script installé) :

```powershell
python -X utf8 benchmark.py par-connexion-8m --repeat 5 --json docs\box-150\phase0\04_bench_par_connexion_8m.json
python -X utf8 benchmark.py par-connexion-64m --repeat 3 --json docs\box-150\phase0\05_bench_par_connexion_64m.json
python -X utf8 benchmark.py plafond-global --repeat 3 --json docs\box-150\phase0\06_bench_plafond_global.json
```

| Scénario | Variante | Débit médian | Plage min–max | Gain vs 1 connexion | Requêtes médianes | Erreurs |
|---|---|---|---|---|---|---|
| 8 Mio, plafond 2 Mio/s **par connexion** | 1 connexion | 1,99 Mio/s | 1,97–1,99 | référence | 1 | 0 |
| | eco | 3,83 Mio/s | 3,81–3,89 | **+93,0 %** | 2 | 0 |
| | balanced | 7,25 Mio/s | 7,13–7,41 | **+264,9 %** | 4 | 0 |
| | performance | 12,02 Mio/s | 8,49–13,75 | **+505,2 %** | 8 | 0 |
| | auto | 9,41 Mio/s | 8,65–9,60 | **+373,9 %** | 12 | 0 |
| 64 Mio, plafond 4 Mio/s **par connexion** | 1 connexion | 3,99 Mio/s | 3,99–4,00 | référence | 1 | 0 |
| | performance | 26,43 Mio/s | 25,26–26,55 | **+562,5 %** | 11 | 0 |
| | auto | 32,43 Mio/s | 32,28–33,35 | **+712,9 %** | 24 | 0 |
| 16 Mio, plafond **global partagé** 8 Mio/s | 1 connexion | 7,90 Mio/s | 7,76–7,97 | référence | 1 | 0 |
| | performance | 7,72 Mio/s | 7,04–7,88 | **−2,2 %** | 8 | 0 |
| | auto | 7,76 Mio/s | 7,32–7,78 | **−1,7 %** | 16 | 0 |

**Lecture :**

- Quand le serveur limite **chaque connexion** (2 ou 4 Mio/s), FastNet agrège et augmente le débit de +93 % à +713 %, sans erreur, en se rapprochant du plafond agrégé (p. ex. 12,02 Mio/s observés avec 8 connexions dans le scénario à 2 Mio/s par connexion ; 26,4 et 32,4 Mio/s observés en 64 Mio).
- Quand le serveur applique un **plafond global partagé** de 8 Mio/s, toutes les variantes plafonnent autour de 7,7–7,9 Mio/s : le gain est nul (−1,7 à −2,2 %). FastNet ne dépasse donc pas un goulot partagé — c'est exactement le cas de la ligne LTE Orange.

### 5.2 Mesures réelles sur Internet (Ethernet, 08:51–09:10)

Toutes les mesures ci-dessous sont datées, avec fichier neuf et sortie JSON de FastNet. Le fichier `http://ping.online.net/1Mo.dat` (1 000 000 octets) porte le SHA-256 `E94F07260E8945E4D7A2BA17254AF4A23635BE0DCEFEC49C3987984700C0965B`, vérifié sur le premier essai de chaque série (`c1`, `c4`, `auto`), avec la même empreinte dans les trois cas. Le lien Ethernet était `Up 100 Mbps` pendant tous ces essais.

| Série | Mode / connexions | Taille | 3 essais (durée FastNet) | Débit médian | Erreurs / reprises | Gain vs 1 connexion |
|---|---|---|---|---|---|---|
| `ping.online.net/1Mo.dat` (08:58–09:03) | `auto --connections 1` | 1 Mo | 2,17 s ; 1,93 s ; 2,45 s | **3,69 Mbit/s** (0,439 Mio/s) | 0 / 0 | référence |
| même URL | `auto --connections 4` | 1 Mo | 19,47 s ; 3,42 s ; 10,53 s | **0,76 Mbit/s** (0,091 Mio/s) | 0 / 0 | **−79,4 %** |
| même URL | `auto` (défaut) | 1 Mo | 69,82 s ; 49,67 s ; 108,23 s | **0,115 Mbit/s** (0,014 Mio/s) | 0 / 0 | **−96,9 %** |
| `ping.online.net/10Mo.dat` (09:04) | `auto --connections 1` | 10 Mo | 85,26 s | **0,94 Mbit/s** | 0 / 0 | — |
| `https://speed.cloudflare.com/__down?bytes=2000000` (08:54) | `auto` (défaut) | 2 Mo | 47,74 s ; 23,95 s ; 28,38 s | **0,564 Mbit/s** | 0 / 0 | — |
| `speed.cloudflare.com/__down?bytes=2000000` (08:55) | `auto --connections 1` | 2 Mo | 1 essai réussi : 94,73 s, puis **HTTP 403** | 0,169 Mbit/s (essai isolé) | 0 / 0 sur l'essai réussi ; 1 échec 403 (essai suivant) | — |
| même URL Cloudflare | `auto --connections 4` | 2 Mo | **HTTP 403** immédiat | non mesuré | échec | — |

Trois essais préliminaires Cloudflare 2 Mo à 1 connexion (08:52:51, sortie silencieuse, `11_eth_fastnet_c1.txt`) avaient abouti avec `EXIT=0` en 21,64 s, 9,97 s et 21,24 s ; ils sont comptés dans le volume de données ci-dessous.

Détail des 9 essais `ping.online.net` (fichier `12_eth_fastnet_1mo_pingonline.txt`, résumé `23_fastnet_summary.json`) :

| Série | Essai 1 | Essai 2 | Essai 3 | Médiane |
|---|---|---|---|---|
| 1 connexion | 2,17 s → 3,687 Mbit/s | 1,93 s → 4,145 Mbit/s | 2,45 s → 3,265 Mbit/s | **3,687 Mbit/s** |
| 4 connexions | 19,47 s → 0,411 Mbit/s | 3,42 s → 2,339 Mbit/s | 10,53 s → 0,760 Mbit/s | **0,760 Mbit/s** |
| `auto` | 69,82 s → 0,115 Mbit/s | 49,67 s → 0,161 Mbit/s | 108,23 s → 0,074 Mbit/s | **0,115 Mbit/s** |

**Attention à l'interprétation :** ces essais ont été lancés séquentiellement (1 connexion d'abord, puis 4, puis `auto`) et la liaison LTE a fortement varié pendant la matinée ; ils ne constituent **pas un A/B parfaitement contrôlé**. La baisse de débit avec 4/`auto` est cohérente avec le benchmark local sur plafond partagé et avec les essais de la nuit sur le hotspot S24 (1 connexion 12–14 s contre 27 s à 4 connexions et 37 s en `auto`), mais elle ne prouve pas à elle seule que le parallélisme est la cause unique. Ce qui est solidement établi :

1. le moteur agrège bien les plafonds par connexion (benchmark local contrôlé) ;
2. il n'apporte aucun gain sur un plafond partagé (benchmark local : −2 %) ;
3. sur la liaison Orange actuelle, les réglages 4 connexions et `auto` n'ont jamais fait mieux que la connexion unique, et ont parfois été 5 à 30 fois plus lents.

Le test de charge 10 Mo à 09:04 (0,94 Mbit/s) avec pings concurrents a donné : 113 pings envoyés, 105 reçus (7,1 % de perte), p50 107 ms, **p95 1 525 ms**, max 2 140 ms. Les pings au repos avant/après étaient à p50 1 091 ms et 908 ms : la ligne était déjà dégradée, ce qui illustre encore l'instabilité de l'accès Orange. Les fichiers de test sont dans `C:\Users\KANDRAX\AppData\Local\Temp\opencode\fastnet_real\`.

**Consommation de données :** j'ai volontairement limité les fichiers publics à 1–10 Mo. Volume de nos tests : environ **36 Mo téléchargés** (1 Mo sonde + 1,8 Mo bufferbloat + 6 Mo Cloudflare c1 + 6 Mo Cloudflare auto + 2 Mo Cloudflare c1 JSON + 9 × 1 Mo ping.online + 10 Mo ping.online) et moins de 2 Mo téléversés (dont 3 × 256 Kio réussis vers httpbin et 1 × 256 Kio vers Cloudflare), hors échecs partiels et hors trafic des autres applications. Je n'ai pas lancé les fichiers de 200–250 Mo demandés en phase 4.3 : à 3,7 Mbit/s, un seul 200 Mo prendrait ~7 minutes ; à 0,9 Mbit/s, ~30 minutes ; 4 configurations × 3 essais représenteraient plusieurs heures et 2,4 Go sur un forfait dont le quota n'est pas connu. Les 9 essais de 1 Mo et le benchmark local suffisent à caractériser le moteur et le goulot.

### 5.3 Configuration FastNet recommandée pour l'état actuel

```powershell
python -X utf8 main.py download "<URL>" fichier.bin auto --connections 1
```

Une seule connexion est le choix le plus rapide et le moins destructeur pour la latence sur cet accès LTE saturé. À réévaluer après rétablissement d'un lien stable (Ethernet 1 Gbit/s et LTE ≥ dizaines de Mbit/s) avec un vrai A/B 1 / 2 / 4 / 8 connexions sur un fichier de taille suffisante (en prévenant de la consommation data).

---

## 6. Goulot d'étranglement restant

| Couche | État | Preuve | Responsable / action |
|---|---|---|---|
| **Accès LTE Orange (principal)** | **Goulot majeur** : 0,06–4,1 Mbit/s mesurés, 0,24–0,82 Mbit/s estimés par la box en descendant, 0,06 Mbit/s montant, perte 0–100 %, latence 31–2 097 ms, bufferbloat +304 ms. | Diagnostics 08:44–09:13 ; pings ; tests FastNet/upload ; `system_status` (RSRP −94 dBm, SINR 0,1–6,1 dB). | Opérateur (couverture/congestion/forfait) et/ou placement de la box. Ticket FAI + vérification quota + redémarrage/placement. |
| **Lien Ethernet** | **Plafond 100 Mbit/s** au lieu de 1 000 Mbit/s ; 26 coupures en 24 h ; épisodes half-duplex. | `Get-NetAdapter` 100 Mbps ; historique FastNet 30 j ; événements `e1dexpress` 08:45–08:48. | Câble Cat 5e/6 et autre port LAN à tester. Si la box ne propose que du 100 Mbit/s, objectif 135–145 Mbit/s impossible en Ethernet avec elle. |
| **Box Flybox** | LTE Cat4 (150 Mbit/s théoriques), Wi-Fi 2,4 GHz seulement, pas de QoS/SQM visible, 6–7 clients Wi-Fi, `limit_switch=1`. | Interface web lecture seule ; scan Wi-Fi ; flags JS. | Vérifier modèle/firmware/quota dans l'interface admin ; remplacer par une box/routeur adapté (5 GHz, QoS/SQM, Gigabit) si l'objectif 150 Mbit/s est maintenu ; ticket opérateur. |
| **Wi-Fi local** | Non goulot en 2,4 GHz : 52–144,4 Mbit/s de lien, passerelle 2,6–5,3 ms, 0 % de perte. Ne peut pas atteindre 120 Mbit/s 5 GHz. | Diagnostics 08:44, 08:50 ; `netsh wlan show interfaces`. | Utiliser Ethernet pour la stabilité ; pour du 5 GHz, prévoir un point d'accès 5 GHz ou une autre box (la carte AC 8265 du PC gère le 5 GHz). |
| **PC** | Pas de preuve de limitation PC : carte 1 Gbit/s, TCP Normal, proxy/VPN absents, passerelle locale à 3 ms. Pilote Wi-Fi ancien (2021) mais hors chemin actuel. | `info`, `tune`, `ipconfig`, pings. | Mettre à jour les pilotes via Dell/Intel officiel après correction du lien ; rien à modifier pour le débit actuel. |
| **Serveur de test** | `ping.online.net` fonctionne (SHA vérifié) ; Cloudflare a renvoyé 403 après plusieurs requêtes ; aucun test de 200 Mo. | `12_...txt`, `11_...json.txt`. | Aucun impact majeur : même le serveur local de Conakry plafonnait à 0,66 Mbit/s la nuit précédente et la box estime 0,24–0,82 Mbit/s. |
| **Trafic concurrent** | Applications ouvertes (Edge 21 connexions, ChatGPT 9, claude 9, codex 4, GoogleDriveFS 5, etc.), non fermées. | `Get-NetTCPConnection`. | Mettre en pause ces applications pendant les tests et les usages sensibles ; ne pas les fermer sans accord. |

---

## 7. Actions recommandées, dans l'ordre

### 1) Priorité absolue — rétablir un lien Ethernet 1 Gbit/s stable

1. Débrancher/rebrancher le câble aux deux bouts ; utiliser un **autre câble Cat 5e ou Cat 6 connu bon** et un **autre port LAN** de la Flybox (éviter un port TV/téléphone).
2. Vérifier :

   ```powershell
   Get-NetAdapter -Name 'Ethernet' | Select-Object Name, Status, LinkSpeed
   python -X utf8 main.py ethernet --watch 60
   ```

   Attendu : `Up` et `1 Gbps` (ou au moins `1000 Mbps`), sans coupure. Si le lien reste à `100 Mbps` avec un câble neuf sur plusieurs ports, la box est probablement limitée à 100 Mbit/s sur ses ports LAN : notez-le pour le ticket et pour le choix d'un équipement adapté.
3. Une fois le lien stable à 1 Gbit/s, si des microcoupures subsistent malgré le câble neuf, ouvrir un terminal **administrateur** et tester EEE :

   ```powershell
   python -X utf8 main.py tune --only ethernet-eee --apply --yes
   # mesurer avant/après avec main.py ethernet et main.py diagnose
   # retour arrière si besoin :
   python -X utf8 main.py restore --yes
   ```

   Ne pas désactiver EEE avant d'avoir changé le câble : le plafond 100 Mbit/s n'est pas causé par EEE.

### 2) Priorité 2 — traiter l'accès LTE Orange (demande FAI + vérifications locales)

- Vérifier dans l'interface de la box ou l'espace client Orange : consommation du forfait, éventuel bridage après quota, option 150 Mbit/s réellement associée à cette SIM/box, `limit_switch`.
- Redémarrer proprement la Flybox (débrancher 30 s, rebrancher), puis mesurer à nouveau `python main.py diagnose` et un téléchargement 1 Mo à 1 connexion. Action à faire par l'utilisateur, de préférence quand personne n'a besoin de la connexion.
- Déplacer la Flybox près d'une fenêtre, en hauteur, loin des murs épais/métal ; tester un autre emplacement et noter RSRP/RSRQ/SINR/débit estimé (`http://192.168.1.1`, lecture seule) avant/après. Ne pas ouvrir la box ni installer d'antenne non prévue.
- Ouvrir un ticket Orange Guinée avec le brouillon du §8 ; demander un contrôle de la couverture/cellule (eNodeB 1243, bandes 3/38) et du profil data. Si l'offre 150 Mbit/s n'est pas tenable en 4G à cet emplacement, demander une alternative (autre Flybox/antenne externe/offre fibre ou une box 5 GHz/Gigabit) par écrit.
- Ne pas flasher de firmware non officiel ; ne pas faire de reset usine sans sauvegarde et accord explicite. Toute mise à jour firmware doit se faire uniquement via l'interface officielle Orange, avec mesure avant/après.

### 3) Bufferbloat et QoS/SQM

- Aucune QoS/SQM n'a été trouvée sur cette Flybox. Sans SQM, la latence sous charge ne peut pas être maîtrisée durablement sur une ligne saturée : le bufferbloat mesuré est de **+304 ms** (p50 sous charge 336 ms, p95 946 ms).
- Si un routeur avec SQM (CAKE/fq_codel) est ajouté derrière la box, le régler **sur le débit réellement mesuré**, pas sur 150 Mbit/s : aujourd'hui ~0,8–2 Mbit/s descendant et ~0,06–0,12 Mbit/s montant, ce qui rendrait la connexion inutilisable ; d'abord corriger le LTE. Après correction, viser 90–95 % du débit montant/descendant réellement mesuré et vérifier la latence sous charge (objectif < +30 ms).
- En attendant : limiter les téléchargements simultanés, utiliser FastNet avec `--connections 1`, mettre en pause les applications de synchronisation/IA/streaming pendant les usages sensibles.

### 4) Wi-Fi 5 GHz et objectif 120 Mbit/s

- La Flybox `CONDE` n'émet qu'en 2,4 GHz (confirmé par le scan et les drapeaux de l'interface). **Aucun réglage PC ne permettra d'atteindre 120 Mbit/s en Wi-Fi 5 GHz avec cette box.**
- La carte Intel AC 8265 du PC gère le 802.11ac 5 GHz : si un point d'accès/routeur 5 GHz (idéalement Wi-Fi 5/6) est disponible ou si la box est remplacée, se placer à proximité (1–5 m, peu de murs) et mesurer 3 fois ; viser ≥ 120 Mbit/s seulement si l'accès Internet suit.
- Ne pas confondre le réseau voisin `SAGALANYA WIFI` (5 GHz ouvert) avec la box de l'utilisateur : ne pas s'y connecter sans autorisation.
- Mettre à jour le pilote Wi-Fi 20.70.25.2 (2021) via le site Dell/Intel officiel, puis mesurer avant/après ; gain attendu nul sur le goulot LTE actuel.

### 5) Applications et tests

- Pendant les tests : demander la mise en pause de Edge/ChatGPT/Claude/codex/OpenCode/GoogleDriveFS (non fermés pendant cette mission). Le trafic concurrent peut saturer une remontée à 0,06 Mbit/s et fausser les mesures.
- Toujours mesurer avant/après, à conditions équivalentes, et garder la médiane de 3 essais.

---

## 8. Brouillon de ticket FAI (Orange Guinée)

**Objet :** Débit 4G très inférieur à l'offre 150 Mbit/s et connexion instable — Flybox Orange Guinée (immatriculation SIM à compléter)

Bonjour,

Je rencontre des débits très faibles et une instabilité importante sur ma connexion Flybox 4G Orange, alors que mon offre est annoncée jusqu'à 150 Mbit/s.

**Équipement et configuration :**
- Flybox Orange, identifiant logiciel `CPE_S20_RR21S_CAN_B-P24U02`, plateforme `V3T` (modèle exact : à compléter depuis l'étiquette).
- Connexion LTE, bandes 3 et 38, eNodeB 1243, cell_id 51 et phy cell 21 (relevé 09:13).
- PC relié en Ethernet direct à la Flybox (câble et port à préciser) ; Wi-Fi déconnecté à partir de 08:51.
- IP publique : `197.149.245.159` (AS37461 Orange Guinée) ; WAN de la box : `10.63.216.251`.
- DNS de la box : `192.168.1.1` → `197.149.221.6` / `197.149.220.6`.

**Mesures effectuées le 30/12/2026 (heure locale, UTC+1) :**

*Via le Wi-Fi 2,4 GHz de la Flybox :*
- 08:44 : latence Internet correcte (Cloudflare p50 27 ms, 0 % de perte ; Google p50 105 ms).
- 08:50 : Cloudflare p50 1 226 ms avec 50 % de perte (3/6 paquets reçus), Google p50 1 678 ms avec 33 % de perte ; santé FastNet 0/100.

*Via Ethernet (lien négocié 100 Mbit/s full duplex) :*
- 08:51 : téléchargement Cloudflare 1,82 Mo à 2,16 Mbit/s ; latence sous charge p50 336 ms, p95 946 ms (+304 ms / repos) ; bufferbloat sévère.
- 08:52–08:57 : Cloudflare 2 Mo : 1 connexion 3 essais (21,64 / 9,97 / 21,24 s) ; mode auto (défaut) 47,74 / 23,95 / 28,38 s (médiane 0,564 Mbit/s) ; puis 1 connexion 94,73 s (0,169 Mbit/s) et HTTP 403.
- 08:58–09:03 : `ping.online.net/1Mo.dat`, 1 connexion : 3,69 Mbit/s médian (2,17 / 1,93 / 2,45 s ; soit 2,5 % de 150 Mbit/s) ; 4 connexions : 0,76 Mbit/s médian ; mode auto : 0,115 Mbit/s médian.
- 09:04 : 10 Mo en 85,26 s = 0,94 Mbit/s.
- 09:07–09:10 : téléversement 256 Kio (httpbin, 3 essais) : 33,87 / 36,03 / 36,93 s = 0,06 Mbit/s médian.
- 09:13 : Cloudflare 0/4 paquets (100 % de perte), Google p50 537 ms / p95 2 097 ms, première requête HTTPS en échec TLS.
- Pings 09:03 : `1.1.1.1` 10 % de perte (moy. 72 ms, max 190 ms), `8.8.8.8` 5 % de perte (moy. 275 ms, max 618 ms) ; passerelle locale 0 % de perte, 3 ms.

**Relevés radio lus dans la Flybox :**
- 09:07 : RSRP −94 dBm, RSRQ −13 dB, SINR 0,10 dB, MCS 3, CQI 5 ; débits LTE estimés par la box : 815 kbit/s descendant, 116 kbit/s montant.
- 09:13 : RSRP −94 dBm, RSRQ −12 dB, SINR 2,30 dB, MCS 20, CQI 9 ; débits estimés : 240 kbit/s descendant, 276 kbit/s montant.
- 7 stations Wi-Fi associées ; `limit_switch = 1` (limite/suivi data activé).

**Demandes :**
1. Vérifier l'état de la couverture et de la congestion de la cellule (eNodeB 1243, bandes 3/38) et la qualité radio côté réseau.
2. Vérifier que mon offre et ma SIM sont bien provisionnées pour le débit 150 Mbit/s et qu'aucun bridage de quota ni limite de données n'est actif ; me communiquer ma consommation.
3. Vérifier le bon fonctionnement de la Flybox et son remplacement si nécessaire ; m'indiquer si une antenne externe ou un autre emplacement est recommandé.
4. Confirmer les caractéristiques LAN de cette Flybox (le lien PC négocie 100 Mbit/s alors que la carte PC gère 1 Gbit/s) et, si l'offre 150 Mbit/s nécessite du Gigabit/5 GHz, me proposer une solution compatible.

Cordialement,
[Prénom NOM, numéro de ligne, date, captures et fichiers `docs/box-150/phase0/` à joindre]

---

## 9. Retour arrière et intégrité

- **Aucun réglage box, PC, DNS, TCP, pare-feu ou pilote n'a été modifié pendant cette mission.** Aucun retour arrière n'est donc nécessaire.
- Les seules écritures sont des fichiers de rapport/preuves sous `docs/box-150/` et des fichiers de test temporaires sous `C:\Users\KANDRAX\AppData\Local\Temp\opencode\fastnet_real\`.
- Sauvegarde de la carte Wi-Fi (avant les tests de la nuit) : `C:\Users\KANDRAX\AppData\Local\Temp\opencode\wifi_adapter_backup_20261230.json`. Aucune sauvegarde `tune` n'existe (`tune_backup=false`).
- Pour revenir sur l'ancien réglage hors mission `powercfg` Wi-Fi DC=0 → 2 : commande fournie au §4.2.
- Le code FastNet n'a pas été modifié.

---

## 10. Limites, anomalies et preuves

### Limites du diagnostic

- Pas de session administrateur box : modèle/firmware exacts, QoS/SQM dans les menus authentifiés, WPS, UPnP, DMZ, redirections de ports, administration distante, plage DHCP et éventuel quota data non vérifiés. Ne pas demander ni saisir de mot de passe dans le chat.
- Pas de test Wi-Fi 5 GHz possible avec cette Flybox (2,4 GHz uniquement) ; le test Wi-Fi 2,4 GHz a été fait avant que l'utilisateur ne branche l'Ethernet à 08:51, puis Wi-Fi déconnecté.
- Les mesures Internet ont été faites à des minutes différentes, avec des applications en arrière-plan non fermées ; les essais 1 / 4 / auto ne sont pas un A/B parfaitement contrôlé. La liaison LTE a varié de plus de deux ordres de grandeur pendant la matinée.
- Cloudflare a limité le débit des requêtes suivantes (HTTP 403) ; les essais 4 connexions Cloudflare n'ont pas pu être réalisés. Aucun test de fichier de 200–250 Mo n'a été lancé (débit trop faible, quota inconnu, consommation potentielle trop élevée).
- Les données `downlink_rate`/`uplink_rate` de la box sont des estimations internes LTE, pas des mesures de débit applicatif ; elles sont cohérentes avec les mesures réelles.
- `web_signal` (4–5 barres) est trompeur : se fier à RSRP/RSRQ/SINR et aux mesures de débit.
- L'horodatage local est UTC+1 ; les JSON FastNet `measured_at` sont en UTC (ex. 07:51:49 UTC = 08:51:49 local).

### Anomalie FastNet constatée (sans modification du code)

- `python main.py diagnose --json` et `python main.py diagnose --load --json` ont renvoyé **le code de sortie 0** alors que le diagnostic contenait des causes `error`/`warn` (ex. `unstable` en gravité `error`, `internet`, `bufferbloat`), alors que l'aide annonce le code `5` pour « problème de liaison détecté ». `python main.py ethernet` renvoie bien 5 en présence de l'anomalie. Le code n'a pas été modifié (hors périmètre de cette mission) ; à corriger dans FastNet si souhaité.
- Le script `benchmark.py` installé n'accepte pas `--size-mib`/`--rate-mib` ; ses scénarios réels sont ceux de `--list`. Les commandes du §5.1 sont les commandes exactes exécutées.

### Fichiers de preuve principaux

| Fichier (`docs/box-150/phase0/`) | Contenu |
|---|---|
| `00_help.txt`, `00_info.json`, `00_benchmark_list.txt` | Aide FastNet, info système, scénarios du benchmark |
| `01_ethernet.txt`, `07_ethernet_up.json`, `13_ethernet_now.json` | État Ethernet avant/après branchement, historique 30 j |
| `02_diagnose.json`, `08_diagnose_wifi_0850.json`, `20_diagnose_eth.json` | Diagnostics complets (Wi-Fi 08:44, Wi-Fi 08:50, Ethernet 09:13) |
| `10_diagnose_load.json` | Diagnostic Ethernet avec bufferbloat à 08:51 |
| `03_monitor_once.txt` | Sortie `daemon.py --once` |
| `04_bench_par_connexion_8m.*`, `05_bench_par_connexion_64m.*`, `06_bench_plafond_global.*` | Benchmarks locaux (JSON + texte) |
| `11_eth_fastnet_2mb_json.txt`, `11_eth_fastnet_c1.txt` | Essais Cloudflare 2 Mo (succès et 403) |
| `12_eth_fastnet_1mo_pingonline.txt`, `23_fastnet_summary.json` | 9 essais 1 Mo ping.online.net et résumé des médianes |
| `14_ping_gateway_eth.txt`, `15_ping_1111_eth.txt`, `16_ping_8888_eth.txt` | Pings ICMP Ethernet 20 paquets |
| `17_fastnet_10mb_loadtest.json`, `17_load_ping_samples.csv` | Test 10 Mo avec pings pendant le téléchargement |
| `18_upload_tests.json` | Essais de téléversement 256 Kio |
| `19_system_drivers.txt` | Modèle PC, OS, pilotes, `IsAdmin=False` |
| `21_tune_simulation.json` | Simulation `tune` (aucune application) |
| `22_flybox_snapshot.json` | Relevé lecture seule Flybox à 09:13 |
| `25_wifi_scan.txt` | Scan Wi-Fi (CONDE 2,4 GHz, absence de 5 GHz sur la Flybox) |

**Rapport complémentaire :** [`docs/DIAGNOSTIC-WIFI.md`](../DIAGNOSTIC-WIFI.md) (hotspot S24 et mesures de la nuit) et [`docs/DIAGNOSTIC-ETHERNET.md`](../DIAGNOSTIC-ETHERNET.md) (épisode Ethernet antérieur). Les chiffres de ces deux rapports concernent des moments et des interfaces différents ; ne pas les mélanger avec les médianes ci-dessus.
