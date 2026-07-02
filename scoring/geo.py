# Gerçek Zamanlı Fraud Skorlama Sistemi — © 2026 Sayha Kılıç. Tüm hakları saklıdır.
# İzinsiz kopyalanamaz, değiştirilemez veya dağıtılamaz. Ayrıntı: LICENSE.
"""Coğrafi yardımcılar — haversine mesafe ve senaryolar için şehir koordinatları."""
from math import radians, sin, cos, asin, sqrt

# (enlem, boylam)
CITIES = {
    "İstanbul": (41.0082, 28.9784),
    "Ankara":   (39.9334, 32.8597),
    "İzmir":    (38.4237, 27.1428),
    "Antalya":  (36.8969, 30.7133),
    "Londra":   (51.5074, -0.1278),
    "New York": (40.7128, -74.0060),
    "Moskova":  (55.7558, 37.6173),
    "Tokyo":    (35.6762, 139.6503),
    "Lagos":    (6.5244, 3.3792),
    "Dubai":    (25.2048, 55.2708),
}


def haversine_km(lat1, lon1, lat2, lon2):
    """İki nokta arasındaki büyük çember mesafesi (km)."""
    lat1, lon1, lat2, lon2 = map(radians, (lat1, lon1, lat2, lon2))
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 2 * 6371.0 * asin(sqrt(a))


def implied_speed_kmh(lat1, lon1, lat2, lon2, seconds):
    """İki işlem arasındaki zorunlu (implied) hız — km/saat."""
    if seconds <= 0:
        return float("inf")
    dist = haversine_km(lat1, lon1, lat2, lon2)
    return dist / (seconds / 3600.0)


def city_coords(name):
    return CITIES.get(name, CITIES["İstanbul"])
