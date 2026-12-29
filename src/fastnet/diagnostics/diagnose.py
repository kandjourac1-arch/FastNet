"""Diagnostic complet, borné dans le temps, avec verdict priorisé."""

import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import datetime, timezone
from typing import Any

from fastnet.core.autopilot import AutoPilot
from fastnet.core.health import HealthEngine

from . import link, probe

SCHEMA = "fastnet.diagnose/1"
INTERNET_TARGETS = (("cloudflare", "1.1.1.1"), ("google", "8.8.8.8"))
PUBLIC_DNS = (("cloudflare", "1.1.1.1"), ("google", "8.8.8.8"), ("quad9", "9.9.9.9"))
FIRST_REQUEST_URL = "https://www.cloudflare.com/"
LOAD_URL = "https://speed.cloudflare.com/__down?bytes={bytes}"

DISCLAIMER = (
    "Un logiciel ne peut pas dépasser le débit vendu par votre fournisseur. "
    "Les réglages Windows ont un effet limité ; les gains principaux viennent "
    "du câble, du Wi-Fi et du routeur."
)


def _best(internet: list[dict[str, Any]]) -> dict[str, Any] | None:
    answered = [t for t in internet if t["received"]]
    return min(answered, key=lambda t: (t["loss_pct"], t["p50_ms"])) if answered else None


def causes(report: dict[str, Any]) -> list[dict[str, str]]:
    """Causes probables, dans l'ordre où il faut les traiter.

    Priorité : lien physique utilisé, box, accès Internet, carte Ethernet
    inutilisée, DNS, bufferbloat. Une couche basse défaillante fausse les
    mesures des suivantes, mais un câble débranché n'explique pas une panne
    Internet quand la box répond bien par une autre carte.
    """
    found: list[dict[str, str]] = []
    unused: list[dict[str, str]] = []
    facts = report.get("link") or {"adapters": []}
    active = next((a for a in facts["adapters"] if a["default_route"]), None)

    for adapter in facts["adapters"]:
        if adapter["kind"] != "ethernet":
            continue
        for item in adapter.get("findings", []):
            # Un port vide sans historique récent n'est pas une panne.
            idle_port = item["code"] == "no_link" and not (adapter.get("history") or {}).get("down_24h")
            if item["severity"] == "ok" or (idle_port and active):
                continue
            target = unused if active and active is not adapter else found
            target.append({**item, "layer": "link"})

    if active and active["kind"] == "wifi":
        wifi = active.get("wifi") or {}
        signal, band = wifi.get("signal_pct"), wifi.get("band_ghz")
        if signal is not None and signal < 60:
            text = f"Signal Wi-Fi faible ({signal} %)."
            advice = "Rapprochez-vous de la box ou passez au câble."
            found.append({**link.finding("wifi_weak", "warn", text, advice), "layer": "link"})
        if band == 2:
            text = "Wi-Fi en 2,4 GHz : bande lente et encombrée."
            advice = "Utilisez le 5 GHz si la box le propose."
            found.append({**link.finding("wifi_24ghz", "warn", text, advice), "layer": "link"})

    gateway = report.get("gateway")
    box_ok = bool(gateway and gateway["received"])
    if gateway and box_ok and (gateway["loss_pct"] > 2 or (gateway["p50_ms"] or 0) > 20):
        text = f"Liaison PC-box dégradée : {gateway['p50_ms']} ms, {gateway['loss_pct']} % de perte."
        advice = "Le défaut est entre le PC et la box (câble, Wi-Fi, port), pas chez le fournisseur."
        found.append({**link.finding("lan", "warn", text, advice), "layer": "lan"})

    internet = report.get("internet") or []
    best = _best(internet)
    if internet and best is None:
        text = "Aucune cible Internet ne répond dans les délais."
        advice = (
            "La box répond : le défaut est derrière elle (4G, fibre, fournisseur). Redémarrez-la, puis réessayez."
            if box_ok
            else "Vérifiez le câble, le Wi-Fi et la box."
        )
        found.append({**link.finding("offline", "error", text, advice), "layer": "internet"})
    elif best and (best["loss_pct"] > 2 or best["p50_ms"] > 150):
        text = f"Accès Internet lent ou instable : {best['p50_ms']} ms, {best['loss_pct']} % de perte."
        advice = "Si la liaison PC-box est saine, le fournisseur ou la 4G est en cause."
        found.append({**link.finding("internet", "warn", text, advice), "layer": "internet"})

    found.extend(unused)

    dns = report.get("dns") or {}
    current = dns.get("system")
    others = [(n, v["median_ms"]) for n, v in dns.items() if n != "system" and v["median_ms"] is not None]
    if current and others:
        name, value = min(others, key=lambda item: item[1])
        if current["median_ms"] is None:
            text, advice = "Le DNS actuel ne répond pas.", f"Le DNS {name} répond : essayez-le."
            found.append({**link.finding("dns_down", "error", text, advice), "layer": "dns"})
        elif current["median_ms"] - value >= 20:
            text = f"DNS {name} plus rapide de {current['median_ms'] - value:.0f} ms."
            advice = "Gain à l'ouverture des sites uniquement, aucun effet sur le débit."
            found.append({**link.finding("dns_slow", "info", text, advice), "layer": "dns"})

    bloat = report.get("bufferbloat")
    if bloat and bloat["grade"] in ("moderate", "severe"):
        text = f"Bufferbloat : +{bloat['increase_ms']} ms de latence pendant un téléchargement."
        advice = "Activez la QoS/SQM de la box, ou limitez les gros transferts avec --limit."
        found.append({**link.finding("bufferbloat", "warn", text, advice), "layer": "bufferbloat"})
    return found


def network_summary(report: dict[str, Any]) -> dict[str, Any]:
    """Résumé compatible avec HealthEngine et l'autopilote."""
    best = _best(report.get("internet") or [])
    if best is None:
        return {"online": False, "latency": None, "jitter": None, "packet_loss": 100.0, "probe": "none"}
    return {
        "online": True,
        "latency": best["p50_ms"],
        "jitter": best["jitter_ms"],
        "packet_loss": best["loss_pct"],
        "probe": best["method"],
    }


def run(
    load: bool = False,
    load_url: str | None = None,
    load_bytes: int = 5_000_000,
    samples: int = 20,
    budget: float = 45.0,
    days: int = 30,
    collect: Callable[[int], dict[str, Any]] = link.collect,
) -> dict[str, Any]:
    """Exécute les étapes en parallèle ; une étape en échec n'annule pas les autres."""
    started = time.monotonic()
    errors: list[str] = []
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "samples": samples,
    }
    pool = ThreadPoolExecutor(max_workers=10, thread_name_prefix="fastnet-diag")

    def get(future: "Future[Any]", label: str, default: Any = None) -> Any:
        remaining = max(0.1, budget - (time.monotonic() - started))
        try:
            return future.result(timeout=remaining)
        except FutureTimeout:
            errors.append(f"{label} : délai dépassé")
        except Exception as error:
            errors.append(f"{label} : {type(error).__name__}")
        return default

    try:
        facts_job = pool.submit(collect, days)
        internet_jobs = [(n, pool.submit(probe.latency, a, 443, samples)) for n, a in INTERNET_TARGETS]
        request_job = pool.submit(probe.first_request, FIRST_REQUEST_URL)
        dns_jobs = {n: pool.submit(probe.dns_server, a) for n, a in PUBLIC_DNS}

        report["internet"] = [
            {"target": n, **r} for n, j in internet_jobs if (r := get(j, f"internet {n}")) is not None
        ]
        report["first_request"] = get(request_job, "première requête")
        facts = get(facts_job, "lien physique", {"adapters": [], "gateway": None, "dns": []})
        for adapter in facts["adapters"]:
            if adapter["kind"] == "ethernet":
                adapter["findings"] = link.assess_ethernet(adapter)
        # Les adresses locales servent aux sondes mais ne sortent pas du rapport.
        report["link"] = {"adapters": facts["adapters"]}
        gateway_job = pool.submit(probe.latency, facts["gateway"], 80, samples) if facts["gateway"] else None
        if facts["dns"]:
            dns_jobs = {"system": pool.submit(probe.dns_server, facts["dns"][0]), **dns_jobs}
        report["gateway"] = get(gateway_job, "box") if gateway_job else None
        report["dns"] = {n: r for n, j in dns_jobs.items() if (r := get(j, f"DNS {n}")) is not None}

        report["bufferbloat"] = None
        if load:
            best = _best(report["internet"])
            address = dict(INTERNET_TARGETS)[best["target"]] if best else INTERNET_TARGETS[0][1]
            url = load_url or LOAD_URL.format(bytes=load_bytes)
            job = pool.submit(probe.bufferbloat, address, url, best["p50_ms"] if best else None, load_bytes)
            report["bufferbloat"] = get(job, "latence sous charge")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    report["network"] = network_summary(report)
    report["health"] = HealthEngine().evaluate(report["network"])
    report["mode"] = AutoPilot().choose_mode(report["health"])
    report["causes"] = causes(report)
    serious = [c for c in report["causes"] if c["severity"] in ("error", "warn")]
    report["verdict"] = serious[0]["code"] if serious else "ok"
    report["errors"] = errors
    report["partial"] = bool(errors)
    report["duration_s"] = round(time.monotonic() - started, 2)
    return report
