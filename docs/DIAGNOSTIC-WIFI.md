# Diagnostic Wi-Fi et partage S24 — 30 décembre 2026

Mesures effectuées sur la machine de travail (`C:\Users\KANDRAX\Downloads\FastNet`)
avec `fastnet 1.0.0`, sans élévation administrateur. Les heures ci-dessous sont
celles de l'horloge du PC (UTC+1) ; les horodatages `measured_at` du JSON FastNet
sont en UTC.

## Verdict

**La liaison Wi-Fi locale est saine ; le goulot est l'accès Internet mobile Orange
du partage de connexion `S24 de Kandrax`.**

- Carte : `Intel(R) Dual Band Wireless-AC 8265 #2`, 2,4 GHz, canal 6, 802.11n,
  144,4 Mb/s, signal 95–98 %, RSSI -45 dBm.
- Passerelle Wi-Fi `10.26.12.88` : p50 **3,07 ms**, p95 **13,3 ms**, gigue
  **4,45 ms**, **0 % de perte** (diagnostic FastNet de 02:11).
- Côté Orange (IP publique `197.149.242.82`, AS37461 Orange Guinée) : p50 Internet
  **1 324 ms** (Cloudflare) et **1 515 ms** (Google), DNS système **802 ms**,
  première requête HTTPS en échec TLS.
- Même un serveur Speedtest situé à Conakry (`speedtest.mounagroup.com`) ne
  dépasse pas **0,66 Mb/s** ; le téléchargement Paris `1Mo.dat` varie de
  **0,13 Mb/s** en mode `auto` (61,1 s, ~02:18) à **0,6–0,7 Mb/s** en forçant
  **1 connexion** (12–14 s, ~02:28–02:31).

Aucun réglage Wi-Fi du PC ne peut dépasser ce plafond Orange. Le Wi-Fi 2,4 GHz
n'est pas la cause de la latence de 1,3 s : la liaison PC → téléphone répond en
3 ms. Passer le partage S24 en 5 GHz peut fiabiliser la liaison locale, mais ne
corrigera pas la latence Orange.

## Preuves

### Diagnostic FastNet (Wi-Fi)

| Mesure | 01:52 (PC) | 02:11 (PC) |
|---|---|---|
| Carte active | Wi-Fi 2, 2,4 GHz, canal 6, signal 95 %, 144,4 Mb/s | Wi-Fi 2, 2,4 GHz, canal 6, signal 97 %, 144,4 Mb/s |
| Passerelle Wi-Fi | p50 2,32 ms, p95 10,33 ms, gigue 3,29 ms, 0 % perte | p50 3,07 ms, p95 13,3 ms, gigue 4,45 ms, 0 % perte |
| Internet `1.1.1.1` | p50 135,24 ms, p95 1 134,44 ms, gigue 293,55 ms, **10 % perte** | p50 **1 324,22 ms**, p95 1 801,8 ms, gigue 290,58 ms, 0 % perte |
| Internet `8.8.8.8` | p50 313,82 ms, p95 1 641,88 ms, gigue 378,76 ms, **6,7 % perte** | p50 **1 515,03 ms**, p95 1 722,51 ms, gigue 259,07 ms, 0 % perte |
| DNS système | 518,99 ms, 0 échec / 5 | 802,18 ms, 0 échec / 5 |
| DNS Cloudflare `1.1.1.1` | 5 échecs / 5 | 5 échecs / 5 |
| DNS Google `8.8.8.8` | 281,69 ms, 1 échec / 5 | 1 744,2 ms, 0 échec / 5 |
| DNS Quad9 `9.9.9.9` | 282,17 ms, 1 échec / 5 | 1 730,82 ms, 0 échec / 5 |
| Première requête HTTPS | DNS 238,56 ms, TCP 218,88 ms, TLS 590,12 ms, TTFB 361,08 ms (OK) | DNS 1 786,64 ms, TCP 1 614,26 ms, **échec TLS** |
| Santé FastNet | `poor`, 20/100, mode `eco` | `poor`, 0/100, mode `eco` |

Pings ICMP manuels vers 02:15 (PC) :

```text
10.26.12.88 (téléphone) : 6/6 reçus, 3–9 ms, moyenne 4 ms
1.1.1.1                 : 1/6 reçu, 5 perdus (83 %), 2 147 ms
8.8.8.8                 : 6/6 reçus, 1 198–2 828 ms, moyenne 1 814 ms
```

Le diagnostic JSON complet de 02:11 est dans
`C:\Users\KANDRAX\AppData\Local\Temp\opencode\fastnet_diag_wifi2.json`.

### Débits réels mesurés

| Cible | Moment (PC) | Résultat |
|---|---|---|
| Paris `http://ping.online.net/1Mo.dat`, mode `auto` | ~01:28 | 1 000 000 octets en **22,9 s** ≈ **0,35 Mb/s**, SHA-256 vérifié |
| Paris `http://ping.online.net/1Mo.dat`, mode `auto` | ~02:18 | 1 000 000 octets en **61,1 s** ≈ **0,13 Mb/s**, SHA-256 vérifié |
| Paris `http://ping.online.net/1Mo.dat`, `auto --connections 1` | ~02:28 | 1 000 000 octets en **13,66 s** ≈ **0,6 Mb/s**, 0 tentative |
| Paris `http://ping.online.net/1Mo.dat`, `auto --connections 4` | ~02:29 | 1 000 000 octets en **27,47 s** ≈ **0,3 Mb/s**, 0 tentative |
| Paris `http://ping.online.net/1Mo.dat`, `auto` (défaut) | ~02:30 | 1 000 000 octets en **36,72 s** ≈ **0,2 Mb/s**, 0 tentative |
| Paris `http://ping.online.net/1Mo.dat`, `auto --connections 1` | ~02:31 | 1 000 000 octets en **12,12 s** ≈ **0,7 Mb/s**, 0 tentative |
| Speedtest Conakry Mouna Group `speedtest.mounagroup.com:8080`, 1 Mo | ~02:22 | **12,12 s** ≈ **0,66 Mb/s**, TTFB 0,99 s ; `latency.txt` en 0,34 s |
| Speedtest Conakry KAGNY `fast.kagnytechnology.com:8080` | ~02:22 | `latency.txt` en 4,54 s ; 1er transfert interrompu après 655 360 octets en 70,18 s (timeout) ; 2e : 1 Mo en 32,74 s ≈ 0,26 Mb/s |
| Mouna `random1000x1000.jpg` (1 MiB) | ~02:23 | 57,77 s ≈ 0,15 Mb/s |
| `www.orange.gn` (HTTP et HTTPS) | ~02:23 | timeout de connexion après 15 s |

Tous les téléchargements Paris portent le même SHA-256 :
`E94F07260E8945E4D7A2BA17254AF4A23635BE0DCEFEC49C3987984700C0965B`.

### 1 connexion bat le mode parallèle sur ce lien Orange

Les quatre essais de 02:28–02:31 ont été faits séquentiellement, même URL, même
taille et même hash. Les deux essais forcés à **1 connexion** ont été les plus
rapides (13,66 s puis 12,12 s), alors que `--connections 4` (27,47 s) et `auto`
(36,72 s) ont été deux à trois fois plus lents. Les sorties de progression de ces
deux derniers essais affichaient `1 connexion(s)` dans leur dernière partie : le
contrôleur adaptatif a donc réduit le parallélisme, mais après une phase initiale
qui a probablement encombré le lien (RTT élevé, pertes). La variabilité d'Orange
reste forte et ces essais ne sont pas un A/B parfaitement contrôlé, mais sur cette
fenêtre le réglage le plus rapide est clairement une seule connexion.

Pour un téléchargement FastNet sur le partage S24 actuel :

```powershell
python main.py download "<URL>" fichier.bin auto --connections 1
```

À réévaluer quand l'accès Orange redevient stable (ou une fois le Flybox/Ethernet
rétabli) : le parallélisme peut aider sur un lien sain, mais ici il dégrade le débit
utile.

### Réseau et configuration Wi-Fi

- Seul réseau visible au scan de 02:20 : `S24 de Kandrax`, BSSID
  `d2:2e:13:bf:8e:56`, 2,4 GHz, canal 6, 802.11n, 98 %. Le Flybox
  (`FamilleCissoko`) n'est plus visible et `192.168.1.1` n'est pas joignable
  depuis le sous-réseau du partage S24. L'API Flybox n'est donc pas interrogeable
  dans cet état.
- Le partage S24 sort sur `197.149.242.82` (Orange Guinée, AS37461).
- Ethernet : `Disconnected`, `0 bps` ; tout le trafic passe par Wi-Fi 2.
- IPv6 : aucune adresse sur Wi-Fi 2 ; DNS IPv4 unique `10.26.12.88`.
- Proxy utilisateur et WinHTTP : désactivés.
- `NlaSvc` (Network Location Awareness) est arrêté, sans effet sur le débit mesuré.
- Plusieurs applications réseau sont ouvertes en permanence (ChatGPT, Claude,
  codex, Edge, etc.). Pendant une fenêtre de 20 s où notre outil attendait,
  l'interface Wi-Fi a émis jusqu'à **663,7 Ko/s** en rafale pour une réception
  souvent inférieure à 10 Ko/s. Sur un lien Orange à ~0,5 Mb/s, ces émissions
  concurrentes peuvent saturer la remontée et augmenter la latence.

### Réglages de la carte Wi-Fi

| Propriété | Valeur | Commentaire |
|---|---|---|
| Mode sans fil | 802.11n (2,4 GHz, canal 6) | l'AP S24 n'émet pas en 5 GHz actuellement |
| 802.11n/ac | 802.11ac | la carte gère le 5 GHz |
| Bande privilégiée | Aucune préférence (`0`) | passage à « Préférer 5 GHz » (`2`) possible sous admin |
| MIMO Power Save | SMPS auto (`0`) | « SMPS désactivé » (`3`) possible sous admin |
| Throughput Booster | Désactivé (`0`) | activable (`1`) sous admin |
| U-APSD | Désactivé (`0`) | correct |
| Fusion de paquets | Activée (`1`) | sans effet en usage actif |
| Puissance d'émission | Maximale (`100`) | correct |
| Largeur de canal 2,4 / 5 GHz | Auto | correct |
| Économie d'énergie Wi-Fi (powercfg) | AC=`0`, DC=`0` | performances maximales, DC modifié (voir ci-dessous) |
| Autotuning TCP | `Normal` | correct |
| Proxy | Désactivé | correct |

## Ce qui a été appliqué

Sans droits administrateur, un seul réglage Wi-Fi était encore modifiable :

- **Économie d'énergie de la carte Wi-Fi** : secteur (AC) déjà à `0`
  (« Performances maximales ») ; batterie (DC) passée de `2` à `0` avec
  `powercfg /setdcvalueindex`, puis schéma réactivé. Sur secteur, cela ne change
  rien (AC était déjà au maximum) ; cela évite seulement la mise en veille Wi-Fi
  en cas de fonctionnement sur batterie. Retour arrière :

  ```powershell
  powercfg /setdcvalueindex SCHEME_CURRENT 19cbb8fa-5279-450e-9fac-8a3d5fedd0c1 12bbebe6-58d6-4636-95bb-3217ef867c1a 2
  powercfg /setactive SCHEME_CURRENT
  ```

- Sauvegarde des propriétés avancées de la carte :
  `C:\Users\KANDRAX\AppData\Local\Temp\opencode\wifi_adapter_backup_20261230.json`.

Aucun autre réglage n'a été modifié : DNS, TCP, proxy et propriétés avancées de
la carte sont inchangés. `IsAdmin=False` : `Set-NetAdapterAdvancedProperty` et
`netsh` système nécessitent une invite UAC.

## Actions recommandées

### 1. Côté téléphone S24 (action manuelle)

- Passer le partage de connexion en **5 GHz** si l'option existe : sur Samsung,
  `Paramètres > Connexions > Partage de connexion et modem > Partage de connexion
  > Bande > 5 GHz`. La carte AC 8265 gère le 802.11ac 5 GHz. Vérifier ensuite :

  ```powershell
  netsh wlan show interfaces
  ```

  Attendu : `Bande : 5 GHz` et `Type de radio : 802.11ac`. Effet limité à la
  liaison locale (déjà à 144,4 Mb/s et 3 ms) ; ne fera pas dépasser le débit Orange.
- Rapprocher le téléphone d'une fenêtre ou d'un point dégagé pour améliorer la
  réception Orange, et vérifier le crédit/forfait data (un bridage après épuisement
  du forfait donnerait aussi ~0,5 Mb/s).
- En cas de besoin de stabilité, le **partage par câble USB** est une alternative
  au Wi-Fi 2,4 GHz (action sur le téléphone et le câble USB).
- Si le Flybox (`FamilleCissoko`) est rallumé, le placer près d'une fenêtre et
  comparer avec le même test `1Mo.dat`. Au dernier relevé son RSSI était de
  `-88 dBm` (très faible).

### 2. Côté PC (sans administration)

- Pendant un téléchargement important ou un test, mettre en pause les autres
  applications réseau (ChatGPT, Claude, codex, Edge, etc.) : elles génèrent des
  rafales d'émission qui peuvent saturer la remontée Orange.
- Pour FastNet sur ce lien dégradé, utiliser **`--connections 1`** : mesuré à
  0,6–0,7 Mb/s contre 0,2–0,3 Mb/s avec `auto`/4 connexions vers 02:30. Refaire
  un essai `auto` quand la liaison Orange sera meilleure.
- Facultatif : dans `Paramètres > Réseau et Internet > Wi-Fi > Gérer les réseaux
  connus > S24 de Kandrax`, activer « Définir comme connexion limitée » pour
  réduire les téléchargements de fond Windows (OneDrive, Store, mises à jour).
- Ne pas changer le DNS : le DNS système reste le plus fiable (0 échec / 5) et
  `1.1.1.1` échoue 5 fois sur 5 ; Google et Quad9 sont variables (plus rapides à
  01:52, plus lents à 02:11).

### 3. Côté administrateur (facultatif, gain local attendu faible)

Dans un terminal **administrateur**, une fois le partage S24 passé en 5 GHz :

```powershell
Set-NetAdapterAdvancedProperty -Name 'Wi-Fi 2' -RegistryKeyword 'MIMOPowerSaveMode' -RegistryValue '3'
Set-NetAdapterAdvancedProperty -Name 'Wi-Fi 2' -RegistryKeyword 'ThroughputBoosterEnabled' -RegistryValue '1'
Set-NetAdapterAdvancedProperty -Name 'Wi-Fi 2' -RegistryKeyword 'RoamingPreferredBandType' -RegistryValue '2'
Restart-NetAdapter -Name 'Wi-Fi 2'
```

- `MIMOPowerSaveMode=3` : désactive l'économie MIMO (SMPS).
- `ThroughputBoosterEnabled=1` : active le « Throughput Booster » Intel.
- `RoamingPreferredBandType=2` : préfère le 5 GHz quand les deux bandes existent.

Retour aux valeurs d'origine :

```powershell
Set-NetAdapterAdvancedProperty -Name 'Wi-Fi 2' -RegistryKeyword 'MIMOPowerSaveMode' -RegistryValue '0'
Set-NetAdapterAdvancedProperty -Name 'Wi-Fi 2' -RegistryKeyword 'ThroughputBoosterEnabled' -RegistryValue '0'
Set-NetAdapterAdvancedProperty -Name 'Wi-Fi 2' -RegistryKeyword 'RoamingPreferredBandType' -RegistryValue '0'
Restart-NetAdapter -Name 'Wi-Fi 2'
```

Ces réglages n'agissent que sur la liaison locale PC → téléphone. La mesurer est
déjà excellente (144,4 Mb/s, 3 ms, 0 % perte) : le gain sur le débit Internet sera
nul tant que l'accès Orange restera à ~0,1–0,7 Mb/s et 0,8–1,8 s de latence.

## Limite honnête

Le Wi-Fi du PC n'est pas le facteur limitant. Les mesures montrent un accès
Orange Guinée très dégradé au moment du diagnostic : même un serveur de Conakry
plafonne à 0,66 Mb/s et la latence Internet varie de 135 ms à 1 515 ms selon les
minutes. Aucun réglage logiciel du PC ne peut corriger la couverture, la
congestion ou un éventuel bridage de l'abonnement mobile. Les actions utiles
restantes sont le changement de bande 5 GHz et le placement du téléphone/Flybox
côté matériel, la réduction du trafic concurrent et, si nécessaire, le recours à
une autre connexion (Flybox repositionnée ou autre opérateur).
