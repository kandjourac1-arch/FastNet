"""Dates, durées et libellés en français. Calculs purs : la date du jour est toujours passée en argument."""

import calendar
import re
from datetime import date, datetime, timedelta, timezone

from fastnet.toolbox.registry import feature

_WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_MONTHS = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)  # fmt: skip
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_SECONDS_PER_MONTH = 30 * 86400


def _count(number: int, singular: str, plural: str | None = None) -> str:
    word = singular if number == 1 else (plural or singular + "s")
    return f"{number} {word}"


@feature("Âge d'un événement en français (« il y a 3 minutes », « à l'instant ») ; refuse une durée négative")
def humanize_age_fr(seconds: float) -> str:
    if seconds < 0:
        raise ValueError("durée négative")
    total = int(seconds)
    if total < 5:
        return "à l'instant"
    if total < 60:
        return f"il y a {_count(total, 'seconde')}"
    if total < 3600:
        return f"il y a {_count(total // 60, 'minute')}"
    if total < 86400:
        return f"il y a {_count(total // 3600, 'heure')}"
    if total < _SECONDS_PER_MONTH:
        return f"il y a {_count(total // 86400, 'jour')}"
    return f"il y a {_count(total // _SECONDS_PER_MONTH, 'mois', 'mois')}"


@feature("Date et heure en français, « 30/12/2026 à 09:43 »")
def format_datetime_fr(moment: datetime) -> str:
    return f"{moment:%d/%m/%Y à %H:%M}"


@feature("Nombre de jours entre deux dates (négatif si la seconde est antérieure)")
def days_between(first: date, second: date) -> int:
    return (second - first).days


@feature("Ajoute des jours ouvrés (lundi à vendredi) à une date ; négatif pour reculer ; sans jours fériés")
def add_business_days(day: date, count: int) -> date:
    step = 1 if count >= 0 else -1
    remaining = abs(count)
    current = day
    while remaining:
        current += timedelta(days=step)
        if current.weekday() < 5:
            remaining -= 1
    return current


@feature("Semaine ISO d'une date, au format « 2026-S01 »")
def iso_week_label(day: date) -> str:
    iso = day.isocalendar()
    return f"{iso.year}-S{iso.week:02d}"


@feature("Lundi de la semaine qui contient la date")
def start_of_week(day: date) -> date:
    return day - timedelta(days=day.weekday())


@feature("Dernier jour du mois qui contient la date")
def end_of_month(day: date) -> date:
    return date(day.year, day.month, calendar.monthrange(day.year, day.month)[1])


@feature("Trimestre de l'année (1 à 4) pour une date")
def quarter_of(day: date) -> int:
    return (day.month - 1) // 3 + 1


@feature("Âge en années entières à une date donnée ; refuse une date de naissance future")
def age_in_years(birth: date, today: date) -> int:
    if birth > today:
        raise ValueError("la date de naissance est dans le futur")
    years = today.year - birth.year
    if (today.month, today.day) < (birth.month, birth.day):
        years -= 1
    return years


@feature("Durée en secondes au format HH:MM:SS (3725 donne 01:02:05)")
def seconds_to_hms(seconds: float) -> str:
    if seconds < 0:
        raise ValueError("durée négative")
    hours, rest = divmod(round(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


@feature("Lit une durée écrite en SS, MM:SS ou HH:MM:SS et la donne en secondes")
def hms_to_seconds(text: str) -> int:
    parts = text.strip().split(":")
    if not 1 <= len(parts) <= 3 or not all(part.isascii() and part.isdigit() for part in parts):
        raise ValueError("durée attendue : SS, MM:SS ou HH:MM:SS")
    if any(int(part) >= 60 for part in parts[1:]):
        raise ValueError("minutes et secondes doivent être inférieures à 60")
    total = 0
    for part in parts:
        total = total * 60 + int(part)
    return total


@feature("Lit une date au format ISO strict AAAA-MM-JJ (refuse le 30 février et les autres formes)")
def parse_iso_date(text: str) -> date:
    raw = text.strip()
    if _ISO_DATE.fullmatch(raw) is None:
        raise ValueError("date attendue au format AAAA-MM-JJ")
    try:
        return date.fromisoformat(raw)
    except ValueError as err:
        raise ValueError(f"date inexistante : {raw}") from err


@feature("Dit si une année est bissextile (divisible par 4, sauf les siècles non divisibles par 400)")
def is_leap_year(year: int) -> bool:
    return calendar.isleap(year)


@feature("Nombre de jours d'un mois donné, février bissextile compris")
def days_in_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


@feature("Horodatage Unix converti en UTC au format ISO, « 2026-12-30T09:43:00Z »")
def utc_iso_from_epoch(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@feature("Date-heure ISO (suffixe Z ou décalage, UTC si absent) converti en horodatage Unix entier")
def epoch_from_iso(text: str) -> int:
    raw = text.strip()
    if raw[-1:] in ("Z", "z"):
        raw = raw[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError as err:
        raise ValueError("date-heure ISO attendue, par exemple 2026-12-30T09:43:00Z") from err
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


@feature("Position d'un jour par rapport à aujourd'hui (« hier », « demain », « dans 3 jours »)")
def relative_day_fr(day: date, today: date) -> str:
    delta = (day - today).days
    if delta == 0:
        return "aujourd'hui"
    if delta == -1:
        return "hier"
    if delta == 1:
        return "demain"
    if delta < 0:
        return f"il y a {-delta} jours"
    return f"dans {delta} jours"


@feature("Prochaine date strictement postérieure tombant un jour donné (0 = lundi, 6 = dimanche)")
def next_weekday(day: date, weekday: int) -> date:
    if not 0 <= weekday <= 6:
        raise ValueError("jour attendu entre 0 (lundi) et 6 (dimanche)")
    ahead = (weekday - day.weekday()) % 7 or 7
    return day + timedelta(days=ahead)


@feature("Nom français du jour de la semaine d'une date (« mercredi »)")
def weekday_name_fr(day: date) -> str:
    return _WEEKDAYS[day.weekday()]


@feature("Nom français d'un mois, de 1 (« janvier ») à 12 (« décembre »)")
def month_name_fr(month: int) -> str:
    if not 1 <= month <= 12:
        raise ValueError("mois attendu entre 1 et 12")
    return _MONTHS[month - 1]
