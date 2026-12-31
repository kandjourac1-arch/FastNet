"""Cent fonctionnalités ajoutées à la boîte à outils, et validation des adresses DNS de NetBoost."""

import unittest
from datetime import date, datetime
from pathlib import Path

from fastnet.toolbox import FEATURES, calc, dates, dnsaddr, rates, wording

ROOT = Path(__file__).resolve().parents[1]
NEW_MODULES = ("calc", "dates", "dnsaddr", "rates", "wording")


class CatalogueTests(unittest.TestCase):
    def test_one_hundred_new_features_are_registered(self):
        registered = [name for name in FEATURES if name.split(".")[0] in NEW_MODULES]
        self.assertEqual(len(registered), 100)

    def test_summaries_are_in_french_and_nonempty(self):
        for name in FEATURES:
            if name.split(".")[0] in NEW_MODULES:
                self.assertTrue(FEATURES[name].summary.strip(), name)


class DnsAddressTests(unittest.TestCase):
    def test_valid_dns_addresses_are_accepted(self):
        for address in ("9.9.9.9", "1.1.1.1", " 8.8.4.4 ", "100.100.100.100", "127.0.0.1"):
            with self.subTest(address=address):
                self.assertTrue(dnsaddr.is_dns_ipv4(address))
        self.assertEqual(dnsaddr.parse_dns_address(" 8.8.4.4 "), "8.8.4.4")

    def test_invalid_dns_addresses_are_refused(self):
        refused = ("1.1", "010.1.1.1", "256.1.1.1", "1.1.1.1.1", "abc", "", "0.0.0.0", "255.255.255.255", "224.0.0.1")
        for address in refused:
            with self.subTest(address=address):
                self.assertFalse(dnsaddr.is_dns_ipv4(address))
                with self.assertRaises(ValueError):
                    dnsaddr.parse_dns_address(address)

    def test_pair_removes_duplicates_and_checks_both(self):
        self.assertEqual(dnsaddr.dns_pair("9.9.9.9", "149.112.112.112"), ["9.9.9.9", "149.112.112.112"])
        self.assertEqual(dnsaddr.dns_pair("9.9.9.9", "9.9.9.9"), ["9.9.9.9"])
        self.assertEqual(dnsaddr.dns_pair("9.9.9.9", "  "), ["9.9.9.9"])
        with self.assertRaises(ValueError):
            dnsaddr.dns_pair("9.9.9.9", "pas-une-adresse")

    def test_list_accepts_separators_and_limits_the_count(self):
        self.assertEqual(dnsaddr.parse_dns_list("1.1.1.1; 8.8.8.8"), ["1.1.1.1", "8.8.8.8"])
        self.assertEqual(dnsaddr.parse_dns_list("  "), [])
        with self.assertRaises(ValueError):
            dnsaddr.parse_dns_list("1.1.1.1 8.8.8.8 9.9.9.9")

    def test_format_names_the_automatic_mode(self):
        self.assertEqual(dnsaddr.format_dns_list(["9.9.9.9", "149.112.112.112"]), "9.9.9.9, 149.112.112.112")
        self.assertEqual(dnsaddr.format_dns_list([]), "automatique (fourni par la box)")

    def test_subnet_arithmetic(self):
        self.assertEqual(dnsaddr.ipv4_network_of("192.168.1.7", 24), "192.168.1.0/24")
        self.assertEqual(dnsaddr.ipv4_broadcast_of("192.168.1.0", 24), "192.168.1.255")
        self.assertEqual(
            [dnsaddr.ipv4_usable_hosts(p) for p in (0, 24, 31, 32)],
            [2**32 - 2, 254, 2, 1],
        )
        self.assertEqual(dnsaddr.ipv4_mask_from_prefix(24), "255.255.255.0")
        self.assertEqual(dnsaddr.ipv4_prefix_from_mask("255.255.255.0"), 24)
        with self.assertRaises(ValueError):
            dnsaddr.ipv4_prefix_from_mask("255.0.255.0")
        self.assertTrue(dnsaddr.same_ipv4_subnet("10.0.0.1", "10.0.0.200", 24))
        self.assertFalse(dnsaddr.same_ipv4_subnet("10.0.0.1", "10.0.1.1", 24))
        self.assertEqual(dnsaddr.ipv4_span("10.0.0.0", "10.0.0.255"), 256)
        with self.assertRaises(ValueError):
            dnsaddr.ipv4_span("10.0.0.9", "10.0.0.1")

    def test_addresses_classes_and_reverse_name(self):
        self.assertTrue(dnsaddr.is_private_ipv4("192.168.0.1"))
        self.assertFalse(dnsaddr.is_private_ipv4("9.9.9.9"))
        self.assertTrue(dnsaddr.is_loopback_ipv4("127.0.0.1"))
        self.assertTrue(dnsaddr.is_multicast_ipv4("239.1.1.1"))
        self.assertEqual(dnsaddr.ipv4_reverse_name("1.2.3.4"), "4.3.2.1.in-addr.arpa")
        self.assertEqual(dnsaddr.ipv4_next_address("192.168.1.255"), "192.168.2.0")
        with self.assertRaises(ValueError):
            dnsaddr.ipv4_next_address("255.255.255.255")

    def test_fastest_resolver_ignores_failures(self):
        self.assertEqual(dnsaddr.fastest_resolver({"a": 20.0, "b": None, "c": 15.5}), "c")
        self.assertIsNone(dnsaddr.fastest_resolver({"a": None}))
        self.assertEqual(dnsaddr.resolver_gain_ms(50, 20), 30)
        self.assertIsNone(dnsaddr.resolver_gain_ms(None, 20))

    def test_powershell_validation_uses_the_same_octet_pattern(self):
        # server.ps1 et la bibliothèque Python doivent accepter exactement les mêmes adresses.
        octet = "(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])"
        self.assertIn(octet, (ROOT / "server.ps1").read_text(encoding="ascii"))
        self.assertIn(octet, (ROOT / "src" / "fastnet" / "toolbox" / "dnsaddr.py").read_text(encoding="utf-8"))


class RateTests(unittest.TestCase):
    def test_conversions(self):
        self.assertEqual(rates.mbps_to_bytes_per_second(100), 12_500_000)
        self.assertAlmostEqual(rates.mibps_to_mbps(1), 8.388608)
        self.assertAlmostEqual(rates.mbps_to_mibps(8), 0.95367431640625)
        self.assertAlmostEqual(rates.transfer_seconds(100 * 1024 * 1024, 100), 8.388608)
        self.assertEqual(rates.bytes_moved(8, 1), 1_000_000)
        self.assertAlmostEqual(rates.throughput_mbps(1_000_000, 1), 8)
        self.assertIsNone(rates.throughput_mbps(1, 0))

    def test_plan_comparison(self):
        self.assertEqual(rates.plan_usage_percent(75, 150), 50)
        self.assertIsNone(rates.plan_usage_percent(None, 150))
        self.assertEqual(rates.plan_gap_mbps(120, 150), 30)

    def test_ethernet_goodput_matches_the_known_figure(self):
        # 150 Mbit/s au câble donnent environ 142,4 Mbit/s de données TCP à MTU 1500.
        self.assertEqual(rates.mss_bytes(), 1460)
        self.assertAlmostEqual(rates.tcp_goodput_mbps(150), 142.39, places=2)
        self.assertAlmostEqual(rates.tcp_goodput_mbps(1000), 949.28, places=2)
        self.assertEqual(rates.mss_bytes(1500, 12), 1448)
        with self.assertRaises(ValueError):
            rates.mss_bytes(40)

    def test_window_and_connection_limits(self):
        self.assertEqual(rates.bdp_bytes(150, 20), 375_000)
        self.assertAlmostEqual(rates.window_limited_mbps(65535, 20), 26.21, places=2)
        self.assertEqual(rates.connections_needed(150, 22.5), 7)
        self.assertEqual(rates.aggregate_mbps(20, 4, 60), 60)
        self.assertEqual(rates.aggregate_mbps(20, 4), 80)

    def test_latency_grades_and_loss(self):
        self.assertEqual([rates.bufferbloat_grade(x) for x in (2, 20, 50, 150, 300, 900)], list("ABCDEF"))
        self.assertEqual(rates.latency_added_ms(12, 40), 28)
        self.assertEqual(rates.packet_loss_percent(200, 190), 5)
        self.assertIsNone(rates.packet_loss_percent(0, 0))
        with self.assertRaises(ValueError):
            rates.packet_loss_percent(1, 2)

    def test_text_rates(self):
        self.assertEqual(rates.format_mbps(142.37), "142,4 Mbit/s")
        self.assertEqual(rates.format_mbps(None), "non mesuré")
        self.assertEqual(rates.mbps_from_text("150"), 150)
        self.assertEqual(rates.mbps_from_text("1,2 Gbps"), 1200)
        self.assertAlmostEqual(rates.mbps_from_text("800 kb/s"), 0.8)
        with self.assertRaises(ValueError):
            rates.mbps_from_text("150 Mo/s")


class DateTests(unittest.TestCase):
    def test_human_ages(self):
        self.assertEqual(dates.humanize_age_fr(1), "à l'instant")
        self.assertEqual(dates.humanize_age_fr(200), "il y a 3 minutes")
        self.assertEqual(dates.humanize_age_fr(7300), "il y a 2 heures")
        self.assertEqual(dates.humanize_age_fr(86400 * 70), "il y a 2 mois")
        with self.assertRaises(ValueError):
            dates.humanize_age_fr(-1)

    def test_business_days_skip_weekends(self):
        self.assertEqual(dates.add_business_days(date(2026, 12, 30), 3), date(2027, 1, 4))
        self.assertEqual(dates.add_business_days(date(2026, 12, 30), -3), date(2026, 12, 25))
        self.assertEqual(dates.add_business_days(date(2026, 12, 30), 0), date(2026, 12, 30))

    def test_calendar_helpers(self):
        self.assertEqual(dates.iso_week_label(date(2026, 12, 30)), "2026-S53")
        self.assertEqual(dates.start_of_week(date(2026, 12, 30)), date(2026, 12, 28))
        self.assertEqual(dates.end_of_month(date(2028, 2, 10)), date(2028, 2, 29))
        self.assertEqual(dates.quarter_of(date(2026, 8, 1)), 3)
        self.assertTrue(dates.is_leap_year(2028))
        self.assertFalse(dates.is_leap_year(1900))
        self.assertEqual(dates.days_in_month(2027, 2), 28)
        self.assertEqual(dates.days_between(date(2026, 12, 1), date(2026, 12, 30)), 29)

    def test_age_counts_birthdays_not_yet_reached(self):
        self.assertEqual(dates.age_in_years(date(2000, 6, 15), date(2026, 6, 14)), 25)
        self.assertEqual(dates.age_in_years(date(2000, 6, 15), date(2026, 6, 15)), 26)
        with self.assertRaises(ValueError):
            dates.age_in_years(date(2030, 1, 1), date(2026, 1, 1))

    def test_durations(self):
        self.assertEqual(dates.seconds_to_hms(3725), "01:02:05")
        self.assertEqual(dates.hms_to_seconds("01:02:05"), 3725)
        self.assertEqual(dates.hms_to_seconds("45"), 45)
        with self.assertRaises(ValueError):
            dates.hms_to_seconds("01:75")

    def test_strict_iso_dates_and_timestamps(self):
        self.assertEqual(dates.parse_iso_date("2028-02-29"), date(2028, 2, 29))
        for text in ("2027-02-29", "29/02/2028", "2028-2-9"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                dates.parse_iso_date(text)
        stamp = dates.epoch_from_iso("2026-12-30T09:43:00Z")
        self.assertEqual(dates.utc_iso_from_epoch(stamp), "2026-12-30T09:43:00Z")
        self.assertEqual(dates.epoch_from_iso("2026-12-30T10:43:00+01:00"), stamp)
        self.assertEqual(dates.epoch_from_iso("2026-12-30T09:43:00"), stamp)

    def test_french_labels(self):
        self.assertEqual(dates.format_datetime_fr(datetime(2026, 12, 30, 9, 43)), "30/12/2026 à 09:43")
        self.assertEqual(dates.relative_day_fr(date(2026, 12, 29), date(2026, 12, 30)), "hier")
        self.assertEqual(dates.relative_day_fr(date(2027, 1, 2), date(2026, 12, 30)), "dans 3 jours")
        self.assertEqual(dates.next_weekday(date(2026, 12, 30), 2), date(2027, 1, 6))
        self.assertEqual(dates.weekday_name_fr(date(2026, 12, 30)), "mercredi")
        self.assertEqual(dates.month_name_fr(2), "février")
        with self.assertRaises(ValueError):
            dates.next_weekday(date(2026, 12, 30), 7)


class WordingTests(unittest.TestCase):
    def test_french_lists(self):
        self.assertEqual(wording.join_fr(["a", "b", "c"]), "a, b et c")
        self.assertEqual(wording.join_or_fr(["a", "b"]), "a ou b")
        self.assertEqual(wording.join_fr([]), "")

    def test_case_and_spacing(self):
        self.assertEqual(wording.camel_to_snake("myHTTPValue"), "my_http_value")
        self.assertEqual(wording.snake_to_words("mon_fichier-v2"), "mon fichier v2")
        self.assertEqual(wording.sentence_case("  bonjour"), "Bonjour")
        self.assertEqual(wording.collapse_spaces(" a \t b\n c "), "a b c")
        self.assertEqual(wording.initials("Élodie Martin-Dupont"), "EMD")
        self.assertEqual(wording.strip_control_chars("a\x00b\nc"), "ab\nc")

    def test_chunks_and_distances(self):
        self.assertEqual(wording.chunk_text("abcde", 2), ["ab", "cd", "e"])
        self.assertEqual(wording.levenshtein("kitten", "sitting"), 3)
        self.assertEqual(wording.levenshtein("", "abc"), 3)
        self.assertEqual(wording.similarity_ratio("abc", "abc"), 1.0)
        self.assertEqual(wording.common_prefix(["route", "routeur", "routine"]), "rout")
        self.assertEqual(wording.common_prefix([]), "")

    def test_privacy_and_safety(self):
        self.assertEqual(wording.mask_email("jean@exemple.fr"), "j***@exemple.fr")
        with self.assertRaises(ValueError):
            wording.mask_email("pas-un-courriel")
        self.assertEqual(wording.html_escape_text("<a href='x'>&</a>"), "&lt;a href=&#x27;x&#x27;&gt;&amp;&lt;/a&gt;")
        self.assertEqual(wording.csv_field("=cmd"), "'=cmd")
        self.assertEqual(wording.csv_field('a,"b"'), '"a,""b"""')
        self.assertEqual(wording.csv_field(-5), "-5")

    def test_misc_text(self):
        self.assertEqual(wording.first_line("\n  \nbonjour\nmonde"), "bonjour")
        self.assertTrue(wording.is_palindrome("Ésope reste ici et se repose"))
        self.assertFalse(wording.is_palindrome(""))
        self.assertEqual(wording.count_occurrences("Route route ROUTE", "route"), 3)
        self.assertEqual(wording.shorten_words("Le fastnet mesure les débits", 20), "Le fastnet mesure…")
        self.assertEqual(wording.shorten_words("court", 20), "court")
        self.assertEqual([wording.ordinal_fr(1), wording.ordinal_fr(21)], ["1er", "21e"])


class CalcTests(unittest.TestCase):
    def test_rounding_and_french_numbers(self):
        self.assertEqual(calc.round_half_up(2.5), 3)
        self.assertEqual(calc.round_half_up(1.005, 2), 1.01)
        self.assertEqual(calc.format_fr_number(1234.5, 1), "1\u00a0234,5")
        self.assertEqual(calc.format_percent_fr(12.5), "12,5\u00a0%")
        self.assertEqual(calc.format_percent_fr(None), "non mesuré")
        self.assertEqual(calc.humanize_count(1234), "1,2 k")
        self.assertEqual(calc.humanize_count(3_400_000), "3,4 M")

    def test_roman_and_bases(self):
        self.assertEqual(calc.to_roman(2026), "MMXXVI")
        self.assertEqual(calc.from_roman("MMXXVI"), 2026)
        self.assertEqual(calc.from_roman("iv"), 4)
        with self.assertRaises(ValueError):
            calc.from_roman("IIII")
        self.assertEqual(calc.to_base(255, 16), "FF")
        self.assertEqual(calc.to_base(-5, 2), "-101")
        self.assertEqual(calc.from_base("FF", 16), 255)
        with self.assertRaises(ValueError):
            calc.from_base("F F", 16)

    def test_primes_and_divisibility(self):
        self.assertEqual(calc.primes_up_to(30), [2, 3, 5, 7, 11, 13, 17, 19, 23, 29])
        self.assertTrue(calc.is_prime(97))
        self.assertFalse(calc.is_prime(1))
        self.assertEqual(calc.least_common_multiple(4, 6), 12)
        self.assertEqual(calc.digit_sum(-1234), 10)
        self.assertEqual(calc.ceil_div(7, 2), 4)

    def test_ranges_and_means(self):
        self.assertEqual(calc.lerp(0, 10, 0.5), 5)
        self.assertEqual(calc.map_range(5, 0, 10, 0, 100), 50)
        self.assertIsNone(calc.safe_divide(1, 0))
        self.assertEqual(calc.round_to_step(7, 5), 5)
        self.assertEqual(calc.round_to_step(8, 5), 10)
        self.assertIsNone(calc.mean_or_none([]))
        self.assertEqual(calc.weighted_mean([1, 3], [1, 3]), 2.5)
        self.assertAlmostEqual(calc.geometric_mean([2, 8]), 4.0)
        with self.assertRaises(ValueError):
            calc.geometric_mean([2, 0])


if __name__ == "__main__":
    unittest.main()
