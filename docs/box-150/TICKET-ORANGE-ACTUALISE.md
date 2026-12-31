# Brouillon de demande au support Orange Guinée

**Objet :** débit Flybox très inférieur à l’offre et liaison LTE instable

Bonjour,

Je demande la vérification de ma connexion Flybox Orange Guinée. Mon offre est annoncée jusqu’à 150 Mbit/s (merci de confirmer le débit provisionné pour ma SIM et ma Flybox). Le quota de données est encore disponible.

Mesures du 30 décembre 2026, PC relié directement à la Flybox :

- Téléchargements de fichiers publics en Ethernet : 2 Mo avec curl/Cloudflare à **1,395 Mbit/s** (11,47 s), puis 1 Mo avec curl/Cloudflare à **1,091 Mbit/s** (7,33 s); HTTP 200. Le débit est calculé à partir du débit transféré en octets/s × 8.
- Diagnostic Internet vers 15:10 : Cloudflare p50 **119 ms** avec **5 %** de perte; Google p50 **278 ms** avec **10 %** de perte; passerelle locale p50 2,9 ms sans perte. Un relevé antérieur avait une latence p50 de 853 ms et p95 de 2 375 ms.
- État LTE relevé vers 15:22–15:24 : bande 38, cellule 62 / eNodeB 1243, RSRP **−92 à −93 dBm**, RSRQ **−8 à −9 dB**, SINR **2,0 à 4,8 dB**; débit descendant estimé par la Flybox **0,405 à 0,921 Mbit/s**, montant **0,086 à 0,364 Mbit/s**.
- Le quota de données est encore disponible. La Flybox ne peut pas être déplacée.
- Le PC négocie Ethernet à **100 Mbit/s full duplex** alors que sa carte supporte 1 Gbit/s. Le lien décroche et se réinitialise; FastNet relève **29 coupures et 61 réinitialisations en 24 h** vers 15:38.
- Je ne peux pas déplacer la Flybox.

Merci de vérifier :

1. Le profil de débit associé à mon offre et à ma SIM, ainsi que l’absence de bridage alors que le quota reste disponible.
2. La couverture et la congestion LTE à mon emplacement, et la qualité de la cellule desservant la Flybox.
3. Si la Flybox fonctionne correctement et si son port Ethernet devrait négocier à 1 Gbit/s avec un câble Cat 5e ou supérieur; le lien actuel décroche régulièrement.
4. La solution compatible avec cet emplacement fixe pour obtenir au moins 90 Mbit/s, ou la limite technique réelle de l’offre ici.

Je peux joindre le rapport actualisé `docs/box-150/phase1-90mbps/RAPPORT-90MBPS.md` et ses mesures brutes. Je compléterai moi-même le numéro de ligne, le numéro de série et le modèle exact de l’étiquette avant envoi.

Cordialement,

[Nom et numéro de ligne]
