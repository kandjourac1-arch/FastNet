"""Constantes du moteur. Aucun effet de bord à l'import."""

MODE = "auto"

# "timeout" est le délai de lecture (secondes). Il est volontairement
# généreux : sur une liaison 4G saturée (RTT 0,5 à 2,6 s, micro-coupures
# de plusieurs secondes), un délai de 10 s déclenche des reprises alors
# que la connexion est simplement lente. Le délai de connexion reste
# borné par CONNECT_TIMEOUT (15 s).
#
# "workers" est un plafond. "start" (mode auto) est le nombre de connexions
# de départ : le contrôleur n'en ouvre davantage que si le débit agrégé
# mesuré progresse réellement.
MODES = {
    "auto": {
        "workers": 16,
        "start": 4,
        "timeout": 40,
        "retries": 5,
    },
    "eco": {
        "workers": 2,
        "timeout": 45,
        "retries": 2,
    },
    "balanced": {
        "workers": 4,
        "timeout": 40,
        "retries": 3,
    },
    "performance": {
        "workers": 8,
        "timeout": 30,
        "retries": 5,
    },
}

# Hôtes utilisés pour la mesure de latence (le second sert de secours
# si le premier est bloqué ou injoignable).
TEST_HOST = "https://www.google.com"
TEST_HOSTS = (
    TEST_HOST,
    "https://www.cloudflare.com",
)

# Cibles TCP de secours pour distinguer « hors ligne » d'un simple
# blocage/timeout HTTP.
TCP_TEST_TARGETS = (
    ("1.1.1.1", 53),
    ("1.1.1.1", 443),
    ("8.8.8.8", 53),
)

# Délais (secondes). Le délai de connexion est distinct du délai de
# lecture : sur un réseau lent, un handshake TCP/TLS peut être long
# sans que la connexion soit morte.
CONNECT_TIMEOUT = 15
PING_TIMEOUT = 8
PING_SAMPLES = 20
PING_WARMUP = 2

# Durée maximale d'une campagne de mesure légère (daemon).
MEASURE_BUDGET = 10.0

MAX_REDIRECTS = 10

# Taille des blocs lus pendant un téléchargement. Sur une liaison lente,
# un bloc plus gros retarderait la progression et la mesure du débit.
CHUNK_SIZE = 64 * 1024

# En dessous de cette taille, le coût d'ouverture de plusieurs
# connexions dépasse le gain : téléchargement en un seul flux.
MIN_PARALLEL_SIZE = 1024 * 1024

# Granularité minimale d'une requête en fonction de la taille du fichier :
# (limite haute, taille du morceau). Le découpage ne dépend que de la
# taille du fichier, pas du nombre de connexions : la reprise reste
# donc valable si l'utilisateur change --connections entre deux essais.
PARALLEL_CHUNK_PROFILES = (
    (16 * 1024 * 1024, 256 * 1024),
    (128 * 1024 * 1024, 1024 * 1024),
    (1024 * 1024 * 1024, 4 * 1024 * 1024),
    (None, 8 * 1024 * 1024),
)

# Nombre maximal de morceaux (évite des dizaines de milliers de
# fichiers .parts pour les très gros fichiers).
MAX_CHUNKS = 4096

MAX_CONNECTIONS = 32
DAEMON_INTERVAL = 5
