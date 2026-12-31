# Diagnostic Ethernet et débit réel — 30 décembre 2026

Mesures effectuées sur la machine de travail (`C:\Users\KANDRAX\Downloads\FastNet`) avec
`fastnet 1.0.0`, sans droits administrateur et sans modification du système.

## Verdict

**La machine n'est pas connectée en Ethernet au moment des mesures.** La carte
Ethernet `Intel(R) Ethernet Connection (4) I219-LM` est `Disconnected` (`0 bps`),
et tout le trafic passe par `Wi-Fi 2` (SSID `FamilleCissoko`, 2,4 GHz, canal 1,
802.11n, signal 34–37 %, 19,5–28,9 Mb/s). La carte Ethernet conserve une ancienne
adresse DHCP et une route, mais aucun paquet ne peut passer : le lien physique est absent.

Trois causes se cumulent, dans cet ordre :

1. **Lien Ethernet absent puis instable** : 92 coupures en 30 jours, dont 23 en 24 h,
   13 négociations en half-duplex, 54 réinitialisations NDIS, meilleure vitesse
   observée 100 Mb/s pour une carte 1 Gb/s. Dernière coupure : `2026-12-30 01:02:28`.
2. **Wi-Fi 2,4 GHz faible** : 34–37 % de signal, ce qui dégrade la liaison PC → box
   (p50 48,92 ms, p95 522,96 ms, gigue 127,53 ms, 0 % de perte).
3. **Accès 4G Orange limité** : Flybox LTE avec `rssi = -88 dBm`, 4 stations
   connectées, 7,7 à 10 % de perte ICMP et DNS publics lents ou injoignables.

Le lien Ethernet local (100 Mb/s ou 1 Gb/s) n'est pas le goulot du débit Internet
4G mesuré ici (environ 0,6 Mb/s). Le rétablir reste la première action utile :
il supprimera les pertes et la gigue du Wi-Fi et permettra de mesurer la 4G dans de bonnes conditions.

## Preuves

### `python main.py ethernet` (extrait)

```text
Ethernet - Intel(R) Ethernet Connection (4) I219-LM
  État       : PAS DE LIEN
  Maximum    : 1000 Mb/s
  30 jours   : 92 coupures (dont 23 en 24 h), meilleure vitesse 100 Mb/s, 13 fois en half-duplex
  Dernière coupure : 2026-12-30 01:02:28

  [!!] Aucun lien physique : la carte ne détecte rien au bout du câble.
       -> Rebranchez les deux bouts jusqu'au clic, puis essayez un autre port de la box et un autre câble.
  [ !] Lien instable : 23 coupures en 24 h.
  [ !] Le lien n'a jamais dépassé 100 Mb/s alors que la carte gère 1 Gb/s.

Internet passe actuellement par le Wi-Fi.
```

Extraits du journal Windows (`e1dexpress`) :

```text
30/12/2026 01:02:28  27  Network link is disconnected.
30/12/2026 00:38:05  33  Network link has been established at 100Mbps full duplex.
30/12/2026 00:31:02  27  Network link is disconnected.
30/12/2026 00:31:02  33  Network link has been established at 100Mbps full duplex.
30/12/2026 00:30:57  27  Network link is disconnected.
30/12/2026 00:30:57  33  Network link has been established at 100Mbps full duplex.
```

### `python main.py diagnose --json` (30/12/2026 01:12, heure locale)

| Mesure | Résultat |
|---|---|
| Carte active | `Wi-Fi 2`, 2,4 GHz, canal 1, signal 37 %, 19,5 Mb/s |
| Ethernet | `up=false`, `ip=none`, `default_route=false`, 1000 Mb/s max |
| Box (passerelle) | p50 **48,92 ms**, p95 **522,96 ms**, gigue **127,53 ms**, perte 0 % |
| Internet `1.1.1.1` | p50 293,78 ms, p95 1510,42 ms, gigue 268,52 ms, **7,7 % de perte** (12/13) |
| Internet `8.8.8.8` | p50 383,97 ms, p95 1535,83 ms, gigue 421,89 ms, **10 % de perte** (9/10) |
| Première requête HTTPS | DNS 339,72 ms, TCP 1773,77 ms, **échec TLS** |
| DNS système | médiane 473,5 ms, 1 échec / 5 |
| DNS Cloudflare `1.1.1.1` | **aucune réponse, 5 échecs / 5** |
| DNS Google `8.8.8.8` | médiane 741,19 ms, 3 échecs / 5 |
| DNS Quad9 `9.9.9.9` | médiane 1190,49 ms, 3 échecs / 5 |
| Santé réseau | `poor`, score **20/100**, mode `eco` |
| Verdict | `wifi_weak` |

### Flybox Orange (API locale en lecture seule, sans authentification)

```text
network_type=LTE  network_provider=Orange  ppp_status=ppp_connected
web_signal=5  rssi=-88  sta_count=4  sim_plmn=61101
realtime_rx_thrpt=576904   (relevé instantané, pas un débit garanti)
```

Un RSSI de `-88 dBm` correspond à un signal LTE faible. La valeur instantanée
`realtime_rx_thrpt` ne reflète pas le débit stable observé ci-dessous.

### Débit réel mesuré

Téléchargement réel de `http://ping.online.net/1Mo.dat` (1 000 000 octets, Paris)
avec `python main.py download ... auto`, le 30/12/2026 :

```text
[FastNet] Terminé : 0.95 MiB reçus en 14.21 s (0.07 MiB/s, 0.6 Mb/s, 0 nouvelle(s) tentative(s)).
Taille : 1000000 octets
SHA-256 : E94F07260E8945E4D7A2BA17254AF4A23635BE0DCEFEC49C3987984700C0965B
```

Soit environ **0,6 Mb/s** utile, très loin du lien Ethernet 100 Mb/s.

### Réglages actuels de la carte Ethernet

| Propriété | Valeur | Commentaire |
|---|---|---|
| `*SpeedDuplex` | `{0}` | Négociation automatique, correct |
| `EEELinkAdvertisement` | `{1}` | EEE activé |
| `ULPMode` | `{1}` | Ultra Low Power activé |
| `EnableK1` | `{1}` | L1 PCIe activé |
| `ReduceSpeedOnPowerDown` | `{1}` | Réduction de vitesse en veille |
| `SipsEnabled` | `{0}` | Désactivé |
| `AutoPowerSaveModeEnabled` | `{0}` | Désactivé |
| PCI Express ASPM (secteur) | `2` | Économie d'énergie maximale |
| Autotuning TCP | `Normal` | Correct, rien à gagner |
| TCP congestion | `CUBIC`, ECN désactivé | Défauts Windows, corrects |

Aucun réglage TCP ne compense un câble absent ou un signal 4G faible. Les options
d'économie d'énergie peuvent toutefois expliquer une partie des coupures du lien
une fois le câble et le port vérifiés.

## Plan d'action priorisé

1. **Rétablir le lien physique (action manuelle indispensable).**
   Débrancher puis rebrancher les deux extrémités du câble RJ45 jusqu'au clic.
   Essayer un autre port LAN de la Flybox, puis un autre câble Cat 5e ou Cat 6.
   Pendant les essais :

   ```powershell
   python main.py ethernet --watch 60
   ```

   Attendu : `lien ACTIF à 1000 Mb/s, full duplex` (ou au minimum 100 Mb/s full duplex).
   Un lien à 100 Mb/s avec une carte gigabit peut indiquer un câble à 4 fils ou un
   port 100 Mb/s côté box ; ce n'est pas le goulot actuel du WAN 4G, mais un lien
   stable plein duplex est nécessaire.

2. **Vérifier que le trafic repasse bien par Ethernet.**
   `python main.py ethernet` doit afficher `lien actif (utilisée pour Internet)`.
   La métrique d'interface Ethernet (5) est déjà préférée au Wi-Fi (60) ; couper
   le Wi-Fi si Windows continue d'utiliser `Wi-Fi 2`. Puis relancer `python main.py diagnose`.
   Attendu côté box : latence de 1 à 5 ms et 0 % de perte, au lieu de 48,92 ms de médiane
   et 522,96 ms au p95.

3. **Stabiliser le lien si les coupures persistent après changement de câble et de port.**
   Dans un terminal **administrateur** (une invite UAC est nécessaire) :

   ```powershell
   python main.py tune --only ethernet-eee --apply --yes
   ```

   La commande sauvegarde d'abord la valeur d'origine, applique la désactivation de
   l'EEE et relit la valeur. Pour revenir en arrière :

   ```powershell
   python main.py restore --yes
   ```

   `ULPMode`, `EnableK1`, `ReduceSpeedOnPowerDown` et l'ASPM PCIe sont activés ;
   ils ne doivent être modifiés qu'après avoir écarté le câble et le port, et
   `fastnet tune` ne les modifie pas automatiquement.

4. **Améliorer la 4G (le vrai plafond de débit).**
   Rapprocher la Flybox d'une fenêtre ou d'un point haut, éviter les murs épais et
   les appareils électriques proches, débrancher les clients inutilisés (4 stations
   actuellement), redémarrer la box. Objectif : `rssi` meilleur que `-80 dBm`.
   Si le modèle de box possède une prise d'antenne externe, une antenne adaptée peut
   aider ; vérifier la compatibilité exacte du modèle avant achat.

5. **Adapter FastNet au réseau dégradé.**
   En mode `auto`, FastNet démarre à 4 connexions et réduit automatiquement de moitié
   en cas de congestion ou de coupure. Sur la 4G actuelle, forcer 1 ou 2 connexions
   est plus prudent qu'en ouvrir 8 :

   ```powershell
   python main.py download http://ping.online.net/10Mo.dat test.bin auto --sha256 913B7F3971878921A8E743A71730B70A4DE1A6242A00C0963A1C7B84F4108001
   python main.py download http://ping.online.net/10Mo.dat test-2.bin auto --connections 2 --sha256 913B7F3971878921A8E743A71730B70A4DE1A6242A00C0963A1C7B84F4108001
   ```

   Comparer uniquement des mesures de même taille, même URL et même heure ; ne pas
   comparer un test Wi-Fi à un test Ethernet.

6. **Ne pas imposer `1.1.1.1` comme DNS pour l'instant.**
   Le DNS système répond en 473,5 ms de médiane, Google en 741,19 ms, et Cloudflare
   échoue 5 fois sur 5. Garder le DNS fourni par la box/DHCP.

## Limite honnête

Aucun réglage logiciel ne peut dépasser le débit vendu par Orange ni compenser un
câble débranché. Les actions 1 et 4 demandent une intervention physique. Tant que
le lien Ethernet est `Disconnected` et que la 4G reste à `-88 dBm`, un gain durable
de débit ne peut pas être garanti ni chiffré.

## Mise à jour — 30/12/2026 à 01:30

Le réseau actif a changé pendant les essais : la machine est maintenant connectée
au partage de connexion **`S24 de Kandrax`** (Wi-Fi 2, 2,4 GHz, canal 6, 802.11n,
signal 95–98 %, 144,4 Mb/s), et non plus à `FamilleCissoko`. Ethernet reste
`Disconnected` (`0 bps`).

### Nouvel épisode Ethernet

```text
01:25:15  NDIS 10400 : réinitialisation demandée par le pilote (8e depuis la dernière initialisation)
01:25:18  e1dexpress 33 : lien établi à 100 Mbps full duplex
01:26:43  e1dexpress 27 : lien déconnecté
```

Le lien a donc tenu **1 min 25 s** avant de retomber, juste après une réinitialisation
du pilote. Sur 60 s de suivi `python main.py ethernet --watch 60` ensuite : aucun lien.
Cela confirme un problème physique ou d'alimentation de la carte (câble, connecteur,
port de la box, EEE/ULP/PCIe) plutôt qu'une simple erreur de configuration IP.

### Partage de connexion S24 (relevé à 01:28)

| Mesure | Résultat |
|---|---|
| Box / téléphone (passerelle) | p50 14,23 ms, p95 48,21 ms, gigue 13,86 ms, 0 % de perte |
| Internet `1.1.1.1` | p50 689,87 ms, p95 1466,71 ms, gigue 356,64 ms, 0 % de perte |
| Internet `8.8.8.8` | p50 926,92 ms, p95 1497,8 ms, gigue 369,42 ms, **11,1 % de perte** |
| Première requête HTTPS | DNS 2102,18 ms, TCP 1156,64 ms, TLS 2455,22 ms, TTFB 2288,23 ms (réussie) |
| DNS système | 89,97 ms, 0 échec / 5 |
| DNS Cloudflare `1.1.1.1` | aucune réponse, 5 échecs / 5 |
| DNS Google `8.8.8.8` | 1161,54 ms, 1 échec / 5 |
| DNS Quad9 `9.9.9.9` | 1332,63 ms, 1 échec / 5 |
| Santé réseau | `poor`, score 5/100, mode `eco` |

Débit réel sur ce partage (même fichier `1Mo.dat`, mode `auto`, SHA-256 vérifié) :

```text
0.95 MiB en 22,9 s (durée totale de la commande), soit environ 0,04 MiB/s (~0,35 Mb/s)
SHA-256 : E94F07260E8945E4D7A2BA17254AF4A23635BE0DCEFEC49C3987984700C0965B
```

C'est plus lent que le test précédent sur la Flybox (~0,07 MiB/s), mais il s'agit de
deux mesures ponctuelles à des moments différents, pas d'un A/B contrôlé. Le partage
S24 a une meilleure liaison locale (signal 95–98 %, passerelle à 14 ms) mais un
accès Internet mobile à forte latence (690–927 ms de p50). Il ne remplace pas
Ethernet et ne permet pas de conclure à un meilleur débit stable.

Voir aussi le diagnostic Wi-Fi détaillé et les actions associées :
[`docs/DIAGNOSTIC-WIFI.md`](DIAGNOSTIC-WIFI.md).
