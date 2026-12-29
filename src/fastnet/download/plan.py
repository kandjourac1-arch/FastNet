"""Répartition des octets restants entre les connexions."""

import threading
from dataclasses import dataclass, field

Interval = tuple[int, int]


def merge(intervals: list[Interval]) -> list[Interval]:
    """Fusionne des intervalles [début, fin[."""
    result: list[Interval] = []
    for start, end in sorted(i for i in intervals if i[1] > i[0]):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def gaps(size: int, done: list[Interval]) -> list[Interval]:
    result = []
    cursor = 0
    for start, end in merge(done):
        if start > cursor:
            result.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < size:
        result.append((cursor, size))
    return result


@dataclass(eq=False)
class Segment:
    start: int
    end: int
    pos: int = field(init=False)
    reserved: int = field(init=False)

    def __post_init__(self) -> None:
        self.pos = self.reserved = self.start


class SegmentPlan:
    """File des octets manquants, avec tailles guidées et vol de travail.

    Les requêtes grossissent avec le débit mesuré (moins d'allers-retours
    perdus) puis rétrécissent vers la fin. Quand la file est vide, une
    connexion libre reprend la moitié du plus gros segment restant.
    """

    # En dessous, ouvrir une requête coûte plus que ce qu'elle fait gagner.
    MIN_STEAL = 512 * 1024

    def __init__(self, size: int, chunk: int, done: list[Interval] | None = None):
        self.size = size
        self.chunk = chunk
        self._lock = threading.Lock()
        self._done = merge(list(done or []))
        self._pending = gaps(size, self._done)
        self._active: set[Segment] = set()
        self.steals = 0

    def take(self, wanted: int | None, workers: int) -> Segment | None:
        """Prochain segment ; ``wanted`` vaut ``None`` tant que le débit est inconnu."""
        with self._lock:
            if self._pending:
                total = sum(end - start for start, end in self._pending)
                # Une part égale par connexion encore libre ; le vol de travail
                # corrige ensuite les écarts de vitesse.
                share = -(-total // max(1, workers - len(self._active)))
                length = share if wanted is None else min(wanted, share)
                length = max(1, -(-length // self.chunk)) * self.chunk
                start, end = self._pending[0]
                stop = min(end, start + length)
                # Évite de laisser un reliquat minuscule derrière soi.
                if end - stop < self.chunk // 2:
                    stop = end
                if stop == end:
                    self._pending.pop(0)
                else:
                    self._pending[0] = (stop, end)
                segment = Segment(start, stop)
            else:
                victim = max(self._active, key=lambda s: s.end - s.reserved, default=None)
                if victim is None or victim.end - victim.reserved < 2 * self.MIN_STEAL:
                    return None
                middle = victim.reserved + (victim.end - victim.reserved + 1) // 2
                segment = Segment(middle, victim.end)
                victim.end = middle
                self.steals += 1
            self._active.add(segment)
            return segment

    def reserve(self, segment: Segment, amount: int) -> int:
        """Octets que le segment peut encore écrire (0 si volé ou terminé)."""
        with self._lock:
            allowed = max(0, min(amount, segment.end - segment.pos))
            segment.reserved = segment.pos + allowed
            return allowed

    def commit(self, segment: Segment, amount: int) -> None:
        with self._lock:
            segment.pos += amount
            segment.reserved = segment.pos

    def release(self, segment: Segment) -> None:
        """Rend un segment ; ce qui manque retourne en file."""
        with self._lock:
            self._active.discard(segment)
            if segment.pos > segment.start:
                self._done = merge([*self._done, (segment.start, segment.pos)])
            if segment.pos < segment.end:
                self._pending = merge([*self._pending, (segment.pos, segment.end)])

    def done(self) -> list[Interval]:
        with self._lock:
            return merge([*self._done, *((s.start, s.pos) for s in self._active)])

    @property
    def finished(self) -> bool:
        with self._lock:
            return not self._pending and not self._active
