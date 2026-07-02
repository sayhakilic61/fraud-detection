# Gerçek Zamanlı Fraud Skorlama Sistemi — © 2026 Sayha Kılıç. Tüm hakları saklıdır.
# İzinsiz kopyalanamaz, değiştirilemez veya dağıtılamaz. Ayrıntı: LICENSE.
"""
İşlem (Transaction) modeli, kart durumu (CardState) ve senaryolar.

Tutarlar TL cinsinden (float). Zaman epoch saniye.
"""
from dataclasses import dataclass, field, asdict
from typing import Optional
import time

from .geo import city_coords

# Yüksek riskli işyeri kategori kodları (MCC)
MCC_CATALOG = {
    "5411": "Market",
    "5812": "Restoran",
    "5541": "Akaryakıt",
    "5999": "Perakende",
    "4829": "Para Transferi",       # riskli
    "6051": "Kripto / Döviz",       # riskli
    "7995": "Kumar / Bahis",        # riskli
    "6011": "ATM Nakit",
    "5967": "Tele-pazarlama",       # riskli
}
HIGH_RISK_MCC = {"4829", "6051", "7995", "5967"}

CHANNELS = {"POS": "Fiziksel POS", "ECOM": "İnternet (CNP)", "ATM": "ATM"}


@dataclass
class Transaction:
    id: str
    ts: float
    card: str
    amount: float
    currency: str = "TRY"
    mcc: str = "5411"
    merchant: str = "SAYHA MARKET"
    city: str = "İstanbul"
    lat: float = 0.0
    lon: float = 0.0
    channel: str = "POS"
    device_id: str = "dev-known-1"
    country: str = "TR"

    def __post_init__(self):
        if not self.lat or not self.lon:
            self.lat, self.lon = city_coords(self.city)

    def to_dict(self):
        return {k: (f"{v}" if not isinstance(v, str) else v) for k, v in asdict(self).items()}

    @classmethod
    def from_dict(cls, d):
        return cls(
            id=d["id"], ts=float(d["ts"]), card=d["card"], amount=float(d["amount"]),
            currency=d.get("currency", "TRY"), mcc=d.get("mcc", "5411"),
            merchant=d.get("merchant", ""), city=d.get("city", "İstanbul"),
            lat=float(d.get("lat", 0) or 0), lon=float(d.get("lon", 0) or 0),
            channel=d.get("channel", "POS"), device_id=d.get("device_id", ""),
            country=d.get("country", "TR"),
        )


@dataclass
class CardState:
    """Kartın Redis'te tutulan davranış profili (skorlama için)."""
    count: int = 0
    amount_sum: float = 0.0
    amount_sqsum: float = 0.0
    last_ts: float = 0.0
    last_lat: float = 0.0
    last_lon: float = 0.0
    last_city: str = ""
    recent_count: int = 0            # son pencerede işlem adedi (velocity)
    known_devices: set = field(default_factory=set)
    blacklisted: bool = False

    @property
    def mean(self):
        return self.amount_sum / self.count if self.count else 0.0

    @property
    def std(self):
        if self.count < 2:
            return 0.0
        var = max(self.amount_sqsum / self.count - self.mean ** 2, 0.0)
        return var ** 0.5


def mask_pan(pan):
    if not pan or len(pan) < 10:
        return pan
    return pan[:6] + "*" * (len(pan) - 10) + pan[-4:]


def mcc_label(mcc):
    return MCC_CATALOG.get(mcc, f"MCC {mcc}")


# --------------------------------------------------------------------------
# Senaryolar — her biri bir veya birkaç işlem üretir (deterministik sonuç).
# Tür: "single" tek işlem, "burst" hızlı seri, "sequence" konumlu seri.
# --------------------------------------------------------------------------
SEEDED_CARDS = {
    # profili tohumlanan kartlar (tutar/coğrafya taban çizgisi olsun diye)
    "4111111111111111": {"avg": 250.0, "city": "İstanbul", "device": "dev-known-1"},
    "5555555555554444": {"avg": 1200.0, "city": "Ankara", "device": "dev-known-2"},
}
BLACKLIST = {"4000000000000911"}

SCENARIOS = [
    {"key": "normal", "name": "Normal Alışveriş",
     "kind": "single", "card": "4111111111111111", "amount": 260.0,
     "mcc": "5411", "city": "İstanbul", "channel": "POS", "merchant": "SAYHA MARKET"},

    {"key": "velocity", "name": "Hız Saldırısı (Velocity)",
     "kind": "burst", "card": "5555555555554444", "amount": 900.0, "n": 5,
     "mcc": "5999", "city": "Ankara", "channel": "ECOM", "merchant": "QUICKBUY ONLINE"},

    {"key": "geo", "name": "İmkânsız Seyahat",
     "kind": "sequence", "card": "4111111111111111", "amount": 3500.0,
     "mcc": "5999", "channel": "ECOM", "merchant": "GLOBAL STORE",
     "hops": [("İstanbul", 0), ("New York", 120)]},   # 2 dk arayla İstanbul→NY

    {"key": "amount", "name": "Tutar Anomalisi",
     "kind": "single", "card": "4111111111111111", "amount": 48000.0,
     "mcc": "5999", "city": "İstanbul", "channel": "ECOM", "merchant": "LUX ELECTRONICS"},

    {"key": "mcc_night", "name": "Riskli Kategori · Gece",
     "kind": "single", "card": "5555555555554444", "amount": 15000.0,
     "mcc": "6051", "city": "Ankara", "channel": "ECOM", "merchant": "CRYPTO EXCHANGE",
     "hour": 3},

    {"key": "cnp_device", "name": "Yeni Cihaz · CNP",
     "kind": "single", "card": "5555555555554444", "amount": 7500.0,
     "mcc": "5999", "city": "Ankara", "channel": "ECOM", "merchant": "APP STORE XYZ",
     "device_id": "dev-new-999"},

    {"key": "blacklist", "name": "Kara Liste Kartı",
     "kind": "single", "card": "4000000000000911", "amount": 500.0,
     "mcc": "5411", "city": "İstanbul", "channel": "POS", "merchant": "SAYHA MARKET"},
]


def scenario_by_key(key):
    for s in SCENARIOS:
        if s["key"] == key:
            return s
    return None
