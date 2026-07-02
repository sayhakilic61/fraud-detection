# Gerçek Zamanlı Fraud Skorlama Sistemi — © 2026 Sayha Kılıç. Tüm hakları saklıdır.
# İzinsiz kopyalanamaz, değiştirilemez veya dağıtılamaz. Ayrıntı: LICENSE.
"""
Fraud skorlama motoru birim testleri (stdlib unittest).
    python3 -m unittest scoring.test_scoring -v
"""
import unittest
import time

from scoring.transactions import Transaction, CardState
from scoring.geo import haversine_km, implied_speed_kmh, city_coords
from scoring.rules import assess, APPROVE, REVIEW, DECLINE


def base_state(**kw):
    s = CardState(count=40, amount_sum=40 * 250.0, amount_sqsum=40 * (250.0 ** 2 + 30 ** 2),
                  last_ts=0, last_city="İstanbul", known_devices={"dev-known-1"})
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def tx(**kw):
    d = dict(id="t1", ts=time.time(), card="4111111111111111", amount=260.0,
             mcc="5411", city="İstanbul", channel="POS", device_id="dev-known-1")
    d.update(kw)
    return Transaction(**d)


class TestGeo(unittest.TestCase):
    def test_haversine_known(self):
        la, lo = city_coords("İstanbul")
        lb, lc = city_coords("New York")
        d = haversine_km(la, lo, lb, lc)
        self.assertTrue(7800 < d < 8500, d)  # ~8050 km

    def test_impossible_speed(self):
        la, lo = city_coords("İstanbul")
        lb, lc = city_coords("New York")
        speed = implied_speed_kmh(la, lo, lb, lc, 120)  # 2 dakikada
        self.assertGreater(speed, 900)


class TestClean(unittest.TestCase):
    def test_normal_approved(self):
        r = assess(tx(), base_state(), hour=14)
        self.assertEqual(r.decision, APPROVE)
        self.assertLess(r.score, 30)


class TestSignals(unittest.TestCase):
    def test_blacklist_declines_immediately(self):
        r = assess(tx(amount=50.0), base_state(blacklisted=True), hour=14)
        self.assertEqual(r.decision, DECLINE)
        self.assertEqual(r.score, 100)
        self.assertEqual(r.reasons[0]["code"], "blacklist")

    def test_velocity(self):
        r = assess(tx(), base_state(recent_count=6), hour=14)
        self.assertTrue(any(x["code"] == "velocity" for x in r.reasons))
        self.assertGreaterEqual(r.score, 30)

    def test_impossible_travel(self):
        la, lo = city_coords("İstanbul")
        st = base_state(last_ts=time.time() - 120, last_lat=la, last_lon=lo, last_city="İstanbul")
        t = tx(city="New York", ts=time.time(), channel="ECOM", amount=3500.0)
        r = assess(t, st, hour=14)
        self.assertTrue(any(x["code"] == "geo" for x in r.reasons))
        self.assertGreaterEqual(r.score, 40)

    def test_amount_anomaly(self):
        r = assess(tx(amount=48000.0, channel="ECOM"), base_state(), hour=14)
        self.assertTrue(any(x["code"] == "amount" for x in r.reasons))
        # tek başına tutar anomalisi -> incele (hold); red için ek sinyal gerekir
        self.assertEqual(r.decision, REVIEW)

    def test_high_risk_mcc_night(self):
        r = assess(tx(amount=15000.0, mcc="6051", channel="ECOM"), base_state(), hour=3)
        codes = {x["code"] for x in r.reasons}
        self.assertIn("mcc", codes)
        self.assertIn("night", codes)
        self.assertIn(r.decision, (REVIEW, DECLINE))

    def test_new_device(self):
        r = assess(tx(device_id="dev-new-999", amount=7500.0, channel="ECOM"), base_state(), hour=14)
        self.assertTrue(any(x["code"] == "device" for x in r.reasons))

    def test_thin_history_big_amount(self):
        st = CardState(count=1, amount_sum=100, amount_sqsum=10000, known_devices=set())
        r = assess(tx(amount=12000.0), st, hour=14)
        self.assertTrue(any(x["code"] == "thin_history" for x in r.reasons))

    def test_score_capped_and_banded(self):
        la, lo = city_coords("İstanbul")
        st = base_state(recent_count=8, last_ts=time.time() - 60, last_lat=la, last_lon=lo)
        t = tx(city="Tokyo", amount=48000.0, mcc="7995", channel="ECOM", device_id="dev-x", ts=time.time())
        r = assess(t, st, hour=3)
        self.assertLessEqual(r.score, 100)
        self.assertEqual(r.decision, DECLINE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
