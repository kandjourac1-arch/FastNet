"""Nombre de connexions piloté par le débit réellement mesuré.

Hausse : par paliers, gardée seulement si le débit agrégé progresse
nettement. Le départ double comme le slow-start TCP, puis la hausse devient
additive. Baisse : division par deux sur 429, 503, délai dépassé ou coupure.
"""

import threading
import time
from collections.abc import Callable


class AdaptiveController:
    # Part du gain théorique exigée pour garder les connexions ajoutées :
    # doubler les connexions doit apporter au moins 30 % de débit.
    GAIN = 0.30
    # Plancher du gain exigé, au-dessus du bruit normal d'une fenêtre.
    GAIN_FLOOR = 0.10
    HOLD_MIN = 5.0
    HOLD_MAX = 60.0
    # Octets à recevoir avant toute décision. Les données arrivent par blocs de
    # 64 Kio : avec deux ou trois blocs par fenêtre, une ligne très lente semble
    # varier du simple au double, et ce bruit passait pour un gain.
    MIN_SAMPLE = 512 * 1024
    # Temps laissé à une connexion en trop pour finir sa requête.
    GRACE = 3.0

    def __init__(
        self,
        start: int,
        maximum: int,
        explore: bool = True,
        clock: Callable[[], float] = time.monotonic,
    ):
        if not 1 <= start <= maximum:
            raise ValueError("il faut 1 <= start <= maximum")
        self.maximum = maximum
        self.explore = explore
        self._clock = clock
        self._lock = threading.Lock()
        self._target = start
        self._slow_start = True
        self._baseline: tuple[int, float] | None = None
        self._hold = self.HOLD_MIN
        self._hold_until = 0.0
        self._pause_until = 0.0
        self._last_cut = float("-inf")
        self._ttfb = 0.0
        self._bytes = 0
        self._changed = clock()
        self._window_start: float | None = None
        self.history: list[tuple[int, str]] = [(start, "départ")]

    @property
    def target(self) -> int:
        return self._target

    @property
    def ttfb(self) -> float:
        return self._ttfb

    def pause_remaining(self) -> float:
        return max(0.0, self._pause_until - self._clock())

    def settled(self) -> bool:
        """Vrai si la cible n'a pas changé depuis ``GRACE`` secondes."""
        return self._clock() - self._changed >= self.GRACE

    def on_bytes(self, amount: int) -> None:
        with self._lock:
            if self._window_start is None:
                self._window_start = self._clock() + self._settle()
            elif self._clock() >= self._window_start:
                self._bytes += amount

    def on_first_byte(self, seconds: float) -> None:
        with self._lock:
            self._ttfb = seconds if not self._ttfb else self._ttfb + 0.25 * (seconds - self._ttfb)

    def on_congestion(self, retry_after: float | None = None) -> None:
        """Baisse multiplicative, une seule fois par rafale d'erreurs."""
        with self._lock:
            now = self._clock()
            if retry_after:
                self._pause_until = max(self._pause_until, now + retry_after)
            if now - self._last_cut < max(1.0, 2 * self._ttfb):
                return
            self._last_cut = now
            self._slow_start = False
            probe, self._baseline = self._baseline, None
            if probe is not None:
                # Refus pendant un essai : le nombre précédent convenait.
                self._hold_until = now + self._hold
                self._hold = min(self.HOLD_MAX, self._hold * 2)
                self._set(probe[0], "congestion")
                return
            self._hold_until = now + self.HOLD_MIN
            self._set(max(1, self._target // 2), "congestion")

    def tick(self) -> int:
        """À appeler régulièrement ; renvoie la cible courante."""
        with self._lock:
            now = self._clock()
            if self._window_start is None or now - self._window_start < self._window():
                return self._target
            if self._bytes < self.MIN_SAMPLE:
                return self._target
            rate = self._bytes / (now - self._window_start)

            if self._baseline is not None:
                previous, previous_rate = self._baseline
                needed = previous_rate * (1 + max(self.GAIN_FLOOR, self.GAIN * (self._target / previous - 1)))
                self._baseline = None
                if rate < needed:
                    # Plafond atteint : ces connexions n'apportent que de
                    # la latence. On revient en arrière et on attend.
                    self._slow_start = False
                    self._hold_until = now + self._hold
                    self._hold = min(self.HOLD_MAX, self._hold * 2)
                    self._set(previous, "plafond")
                    return self._target

            if now >= self._hold_until and self._target < self.maximum and self._may_grow():
                self._baseline = (self._target, rate)
                step = self._target if self._slow_start else max(1, self._target // 4)
                self._set(min(self.maximum, self._target + step), "hausse")
            else:
                self._restart(now)
            return self._target

    # Appelées sous verrou.

    def _may_grow(self) -> bool:
        # Sans exploration, on ne fait que remonter après une congestion.
        return self.explore or self._target < self.history[0][0]

    def _settle(self) -> float:
        return 0.1 + self._ttfb

    def _window(self) -> float:
        # Un palier additif rapporte peu : il faut une mesure plus longue,
        # sinon le bruit est pris pour un gain et le nombre dérive.
        return max(0.25 if self._slow_start else 1.0, 1.5 * self._ttfb)

    def _restart(self, now: float) -> None:
        self._bytes = 0
        self._window_start = now

    def _set(self, value: int, reason: str) -> None:
        if value != self._target:
            self._target = value
            self._changed = self._clock()
            self.history.append((value, reason))
        self._bytes = 0
        self._window_start = self._clock() + self._settle()
