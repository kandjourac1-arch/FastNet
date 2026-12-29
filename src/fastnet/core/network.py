import socket
import time

import requests

from fastnet.config import (
    CONNECT_TIMEOUT,
    MEASURE_BUDGET,
    PING_SAMPLES,
    PING_TIMEOUT,
    PING_WARMUP,
    TCP_TEST_TARGETS,
    TEST_HOSTS,
)
from fastnet.diagnostics.probe import percentile


class NetworkEngine:
    """Mesure HTTP légère et répétable, utilisée par la surveillance continue.

    Le diagnostic détaillé (lien, box, DNS, bufferbloat) est dans
    ``fastnet.diagnostics``.
    """

    def __init__(self, hosts=None, tcp_targets=None, timeout=None, samples=None):

        self.hosts = tuple(hosts) if hosts else tuple(TEST_HOSTS)
        self.tcp_targets = tuple(tcp_targets) if tcp_targets else tuple(TCP_TEST_TARGETS)
        self.timeout = timeout or PING_TIMEOUT
        self.samples = samples or PING_SAMPLES

        # Session persistante : les connexions HTTP sont réutilisées
        # d'une mesure à l'autre (pas de nouveau handshake TCP/TLS).
        self.session = requests.Session()
        self.session.headers.update({"Connection": "keep-alive"})

        self._warmed_up = False
        # Dernier hôte HTTP ayant répondu : essayé en premier aux
        # mesures suivantes (évite de repayer un timeout si un hôte
        # est bloqué et que le second fonctionne).
        self._preferred_host = None

    # ------------------------------------------------------------------
    # Outils
    # ------------------------------------------------------------------

    @staticmethod
    def _tcp_connect(host, port, timeout):
        """Ouvre puis referme une connexion TCP, et renvoie sa durée en ms."""
        start = time.perf_counter()

        # Le « with » garantit la fermeture du socket (l'ancienne version
        # gardait le socket ouvert jusqu'au ramassage de piles).
        with socket.create_connection((host, port), timeout=timeout):
            return round((time.perf_counter() - start) * 1000, 2)

    def _tcp_latency(self, timeout=3):
        for host, port in self.tcp_targets:
            try:
                return self._tcp_connect(host, port, timeout)
            except OSError:
                continue
        return None

    def internet_available(self):
        """Vrai si au moins une cible TCP répond (test indépendant de HTTP)."""
        for host, port in self.tcp_targets:
            try:
                with socket.create_connection((host, port), timeout=3):
                    return True
            except OSError:
                continue
        return False

    def ping(self, host=None):
        """Temps d'un HEAD HTTP en ms, ou None si aucun hôte ne répond."""
        if host:
            targets: tuple[str, ...] = (host,)
        else:
            targets = self.hosts
            if self._preferred_host in targets:
                targets = (
                    self._preferred_host,
                    *(target for target in targets if target != self._preferred_host),
                )

        connect_timeout = min(CONNECT_TIMEOUT, self.timeout)

        for target in targets:
            try:
                start = time.perf_counter()

                # HEAD : pas de corps à télécharger, et la réponse est
                # toujours fermée pour libérer/recycler la connexion.
                # Un code 3xx/4xx prouve aussi que l'hôte est joignable.
                response = self.session.head(
                    target,
                    timeout=(connect_timeout, self.timeout),
                    allow_redirects=False,
                )

                elapsed = (time.perf_counter() - start) * 1000

                response.close()

                if not host:
                    self._preferred_host = target

                return round(elapsed, 2)

            except requests.RequestException:
                continue

        return None

    # ------------------------------------------------------------------
    # Mesure
    # ------------------------------------------------------------------

    def measure(self):
        samples: list[float] = []
        attempts = 0
        deadline = time.monotonic() + MEASURE_BUDGET

        # Premières requêtes ignorées : elles paient la négociation TCP/TLS.
        if not self._warmed_up:
            for _ in range(PING_WARMUP):
                self.ping()
            self._warmed_up = True

        for index in range(self.samples):
            # Réseau lent : au moins 3 mesures, puis arrêt au budget.
            if index >= 3 and (time.monotonic() > deadline or not samples):
                break

            attempts += 1
            value = self.ping()

            if value is not None:
                samples.append(value)

            if index < self.samples - 1:
                time.sleep(0.05)

        probe = "http"

        if not samples:
            # HTTP peut échouer alors que la connexion fonctionne
            # (latence extrême, HEAD bloqué, portail captif...).
            # On vérifie alors en TCP avant de déclarer « hors ligne ».
            tcp_samples = []

            for index in range(min(3, self.samples)):
                value = self._tcp_latency(timeout=3)
                if value is None:
                    # Toutes les cibles TCP sont injoignables : inutile
                    # de refaire le tour complet, le réseau est coupé.
                    break
                tcp_samples.append(value)
                if index < 2:
                    time.sleep(0.1)

            if not tcp_samples:
                return {
                    "online": False,
                    "latency": None,
                    "jitter": None,
                    "packet_loss": 100.0,
                    "probe": "none",
                    "optimization": "offline",
                }

            samples = tcp_samples
            probe = "tcp"

        latency = sum(samples) / len(samples)

        jitter = 0.0

        if len(samples) > 1:
            differences = [abs(samples[i] - samples[i - 1]) for i in range(1, len(samples))]
            jitter = sum(differences) / len(differences)

        if probe == "http":
            packet_loss = round((attempts - len(samples)) / attempts * 100.0, 1) if attempts else 0.0
        else:
            # Les sondes HTTP ont toutes échoué : la connectivité TCP
            # existe mais la couche HTTP est inutilisable.
            packet_loss = 100.0

        if latency > 500 or jitter > 100 or packet_loss > 10:
            optimization = "poor: parallélisme adaptatif + reprise + timeouts séparés"
        else:
            optimization = "normal"

        return {
            "online": True,
            "latency": round(latency, 2),
            "jitter": round(jitter, 2),
            "p50": round(percentile(samples, 0.50), 2),
            "p95": round(percentile(samples, 0.95), 2),
            "samples": attempts,
            "packet_loss": packet_loss,
            "probe": probe,
            "optimization": optimization,
        }

    def close(self):
        self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
