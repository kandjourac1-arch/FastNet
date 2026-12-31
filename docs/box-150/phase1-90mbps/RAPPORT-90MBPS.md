# Objectif 90 Mbit/s — constat du 30/12/2026 15:10–15:16 (UTC+1)

## Verdict

**L'objectif de 90 Mbit/s n'est pas atteignable sur l'accès Internet actuel : le goulot est la liaison radio LTE Orange, pas FastNet ni le PC.**
Le moteur FastNet dépasse largement 90 Mbit/s en local (365,7 Mbit/s avec 1 connexion, 313,7 Mbit/s en `auto`), ce qui élimine un plafond logiciel côté FastNet. En revanche, la box estime elle-même son débit LTE descendant à **0,956 Mbit/s** (bande 38, RSRP −91 dBm, SINR 6,8 dB, MCS 14), et les mesures réelles donnent **0,89 à 1,40 Mbit/s** — soit environ 65 à 100 fois moins que 90 Mbit/s.

## Mesures réelles (Ethernet, 30/12/2026 vers 15:10–15:16)

| Mesure | Résultat | Preuve |
|---|---|---|
| FastNet 2 Mo, 1 connexion (`performance`) | 2 000 000 octets en 17,91 s = **0,893 Mbit/s**, code 0 | `07_real_download.txt` (sortie vide car `--progress none`), durée mesurée |
| curl 2 Mo, Cloudflare | 2 000 000 octets en 11,47 s = **1,395 Mbit/s** (174 427 o/s), HTTP 200 | `08_real_curl.txt` |
| Estimation LTE de la box | descendant **955 993 bit/s**, montant 207 767 bit/s | `03_box_status.json` |
| Radio LTE | bande 38, eNodeB 1243, cell 62, RSRP −91 dBm, RSRQ −8 dB, SINR 6,80 dB, MCS 14, CQI 8 | `03_box_status.json` |
| FastNet `diagnose` | Cloudflare p50 119 ms / 5 % perte, Google p50 278 ms / 10 % perte, DNS système 596 ms, passerelle locale p50 2,9 ms / 0 % perte | `05_diagnose.json` |
| FastNet `ethernet` | lien **100 Mbit/s** full duplex (carte 1 Gbit/s), 25 coupures en 24 h, 16 half-duplex, meilleure vitesse 100 Mbit/s ; sortie 5 | `04_ethernet.json` |
| Benchmark local FastNet 64 Mio sans plafond | 1 connexion **43,597 MiB/s = 365,7 Mbit/s** ; `performance` 35,595 MiB/s = 298,6 Mbit/s ; `auto` 37,398 MiB/s = **313,7 Mbit/s** ; 0 erreur | `06_bench_local.json` |

Calculs : `MiB/s × 8,388608 = Mbit/s`. Le lien Ethernet 100 Mbit/s plafonne de toute façon autour de 94 Mbit/s utiles ; il faudrait un lien 1 Gbit/s pour avoir de la marge, mais il n'est pas la cause du débit actuel de ~1 Mbit/s.

## Contrôle complémentaire 15:22–15:24 (UTC+1)

La liaison LTE s'est encore dégradée pendant la vérification :

| Heure | RSRP | RSRQ | SINR | MCS | Estimation box descendante | Estimation box montante |
|---|---|---|---|---|---|---|
| 15:23:51 | −93 dBm | −8 dB | 3,0 dB | 15 | 405 368 bit/s | 85 998 bit/s |
| 15:23:57 | −93 dBm | −8 dB | 3,5 dB | 15 | 745 657 bit/s | 203 989 bit/s |
| 15:24:02 | −93 dBm | −9 dB | 2,0 dB | 15 | 920 782 bit/s | 363 982 bit/s |

- Relevé ponctuel à 15:22 : SINR 4,8 dB, MCS 15, estimation descendante 884 941 bit/s (`11_box_status_1522.json`).
- Téléchargement réel curl 1 Mo à 15:23:58 : 1 000 000 octets en 7,33 s = **1,091 Mbit/s**, HTTP 200 (`12_real_curl_1525.txt`).
- Côté PC : `*SpeedDuplex = Négociation automatique`, EEE désactivé, TCP en `normal` avec CUBIC/RSC/autotuning actifs, aucun réglage bridant identifié. Le lien reste à 100 Mbit/s faute de négociation 1 Gbit/s (câble/port), ce qui n'explique pas 1 Mbit/s.
- La baisse simultanée de SINR (2–4,8 dB) et des estimations box (0,40–0,92 Mbit/s) confirme que la limite est radio/cellulaire, pas logicielle.

## Alerte matérielle : le lien Ethernet décroche en boucle (15:33–15:38)

Le lien Ethernet n'est pas seulement limité à 100 Mbit/s : **il se coupe et se réinitialise toutes les 30 à 50 secondes**.

- Journal Windows `e1dexpress` / `NDIS` : coupures à 15:30:10, 15:33:53, 15:34:42, 15:35:33, 15:36:18, 15:37:04, 15:37:48 ; réétablissements à 100 Mbit/s full duplex à 15:30:12, 15:34:06, 15:34:57, 15:35:54, 15:36:39, 15:37:27, 15:38:12.
- Chaque cycle est précédé d'une réinitialisation NDIS demandée par le pilote Intel : « This network interface has been reinitialized 6 times since its last initialization ».
- `fastnet ethernet --json` confirme : **29 coupures en 24 h**, 61 réinitialisations, dernier décrochage `2026-12-30T15:36:18`, et bascule du trafic sur `Wi-Fi 2` (`active: wifi`).
- Pendant les coupures, `Wi-Fi 2` se connecte à `FamilleCissoko` (2,4 GHz, 19,5–43,3 Mbit/s, 32–45 % de signal), réseau distinct du SSID `CONDE` de la Flybox ; ce n'est pas une solution 90 Mbit/s.
- Côté pilote : négociation automatique, EEE et économie d'énergie désactivés ; le problème est donc physique (câble, connecteur, port de la box ou carte/port PC), pas un réglage de vitesse.

**Preuve : `13_ethernet_flap.txt`.** Tant que ce lien n'est pas stabilisé avec un câble Cat 5e/6 neuf sur un autre port LAN, les mesures Ethernet sont intermittentes et l'objectif 90 Mbit/s est encore plus inaccessible.

## Ce qui a été fait

- Relevé des cartes, de l'adressage, de l'état de la box (lecture seule, endpoint `proc_get?isTest=false&cmd=system_status`), du lien Ethernet et du diagnostic FastNet.
- Mesure réelle du débit Internet avec FastNet et curl.
- Mesure du moteur FastNet en boucle locale pour vérifier qu'il n'y a pas de plafond à 90 Mbit/s côté logiciel.
- Contrôle du trafic de fond : ~1,4–1,9 Mbit/s émis en continu sur l'Ethernet au repos, dont ~0,92 Mbit/s par GoogleDriveFS (synchronisation). Test A/B en suspendant GoogleDriveFS quelques secondes : **+12,7 %** (3,28 → 3,70 Mbit/s) puis **+10,5 %** (1,82 → 2,01 Mbit/s) de débit descendant, sans autre changement. Détail : `09_background_upload_ab.txt`.
- Aucun réglage système, DNS, box ou pilote n'a été modifié pendant cette passe ; aucune donnée de configuration n'a été supprimée. GoogleDriveFS a été repris immédiatement après chaque essai.

**À faire aussi côté PC :** suspendre la synchronisation Google Drive (et les applications de chat/IA en arrière-plan) pendant les téléchargements ou les tests ; cela libère la voie montante LTE, mais ne peut pas créer les ~88 Mbit/s manquants.

## Blocage et actions nécessaires (à faire par l'utilisateur ou l'opérateur)

1. **Vérifier le forfait et le quota auprès d'Orange** : la box indique `limit_switch=1` et un débit LTE estimé sous 1 Mbit/s. Vérifier dans l'espace client ou l'interface administrateur de la box (mot de passe saisi uniquement par l'utilisateur) si le quota est atteint, si le bridage est actif et si l'offre 150 Mbit/s est bien provisionnée.
2. **Redémarrer la box proprement** (débrancher 30 s), puis remesurer ; déplacer la box près d'une fenêtre / en hauteur et comparer RSRP, SINR et le débit estimé. La cellule actuelle (eNodeB 1243, bande 38) donne un signal faible.
3. **Ouvrir un ticket Orange** avec les mesures jointes (débit ~1 Mbit/s contre 150 Mbit/s annoncés, RSRP −91 dBm, SINR 6,8 dB, bande 38, eNodeB 1243) ; le brouillon détaillé est dans `../RAPPORT-FINAL.md` §8.
4. **Stabiliser puis passer le lien Ethernet à 1 Gbit/s (urgent)** : débrancher/rebrancher le câble aux deux bouts, remplacer-le par un **Cat 5e/6 neuf** et essayer un **autre port LAN** de la box. Le lien actuel décroche toutes les 30–50 s (29 coupures/24 h, 61 resets). Vérifier ensuite `Get-NetAdapter -Name Ethernet | Select Status,LinkSpeed` (attendu `Up` / `1 Gbps`, stable). Sans LTE ≥ 90 Mbit/s, cela ne suffira pas à atteindre 90 Mbit/s sur Internet, mais c'est nécessaire pour lever le plafond à ~94 Mbit/s et arrêter les coupures.
5. **Pour atteindre réellement ≥ 90 Mbit/s**, il faut une technologie d'accès capable de les délivrer à cet emplacement (fibre/FTTH, 5G fixe ou autre box/opérateur avec bonne couverture). Aucun réglage PC ni parallélisme FastNet ne peut créer de la bande radio manquante.

## Preuve après correction (à relancer)

```powershell
python -X utf8 main.py ethernet --json
curl.exe -sS --max-time 45 -o NUL -w "speed=%{speed_download} B/s\n" "https://speed.cloudflare.com/__down?bytes=10000000"
python -X utf8 main.py download "https://speed.cloudflare.com/__down?bytes=10000000" test.bin auto --progress none
```

Critère de réussite : `speed_download` ≥ 11 250 000 o/s (90 Mbit/s) et FastNet affichant ≥ 90 Mb/s, avec `LinkSpeed = 1 Gbps` et une box dont le débit LTE estimé est du même ordre.
