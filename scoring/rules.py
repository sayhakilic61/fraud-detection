# Gerçek Zamanlı Fraud Skorlama Sistemi — © 2026 Sayha Kılıç. Tüm hakları saklıdır.
# İzinsiz kopyalanamaz, değiştirilemez veya dağıtılamaz. Ayrıntı: LICENSE.
"""
Fraud risk skorlama motoru — açıklanabilir, ağırlıklı kural tabanlı.

assess(tx, state) saf bir fonksiyondur: aynı girdi → aynı çıktı. Redis G/Ç'si
dışarıda (scorer) yapılır; burada yalnızca karar mantığı vardır ve bu yüzden
birim testlerle tam kapsanabilir.

Skor 0–100. Bantlar:  <30 ONAY · 30–69 İNCELEME · ≥70 RED
"""
from dataclasses import dataclass, field
from typing import List, Dict

from .geo import implied_speed_kmh
from .transactions import Transaction, CardState, HIGH_RISK_MCC, mcc_label

APPROVE, REVIEW, DECLINE = "ONAY", "İNCELEME", "RED"

# eşikler
VELOCITY_WINDOW_N = 4        # son pencerede bu adede ulaşınca velocity
IMPOSSIBLE_SPEED_KMH = 900   # ticari uçak üstü → imkânsız seyahat
ZSCORE_HIGH = 4.0
ZSCORE_MED = 3.0
BIG_AMOUNT = 10000.0
NIGHT_HOURS = range(1, 6)    # 01:00–05:59


@dataclass
class RiskAssessment:
    score: int
    decision: str
    reasons: List[Dict] = field(default_factory=list)

    def to_public(self, tx: Transaction):
        return {
            "score": self.score,
            "decision": self.decision,
            "reasons": self.reasons,
        }


def _add(reasons, code, label, points):
    reasons.append({"code": code, "label": label, "points": points})


def assess(tx: Transaction, state: CardState, hour: int = None) -> RiskAssessment:
    reasons = []
    score = 0

    # 0) Kara liste — anında red
    if state.blacklisted:
        _add(reasons, "blacklist", "Kara listedeki kart", 100)
        return RiskAssessment(100, DECLINE, reasons)

    # 1) Hız (velocity) anomalisi
    if state.recent_count >= VELOCITY_WINDOW_N:
        pts = 30 + min((state.recent_count - VELOCITY_WINDOW_N) * 8, 25)
        _add(reasons, "velocity", f"Hız anomalisi ({state.recent_count} işlem/kısa süre)", pts)
        score += pts

    # 2) İmkânsız seyahat (geo-velocity)
    if state.last_ts and state.last_lat and state.last_lon:
        dt = tx.ts - state.last_ts
        speed = implied_speed_kmh(state.last_lat, state.last_lon, tx.lat, tx.lon, dt)
        if speed > IMPOSSIBLE_SPEED_KMH and dt >= 0:
            _add(reasons, "geo", f"İmkânsız seyahat ({state.last_city}→{tx.city}, ~{int(speed)} km/s)", 40)
            score += 40

    # 3) Tutar anomalisi (kartın geçmişine göre)
    if state.count >= 5 and state.std > 0:
        z = (tx.amount - state.mean) / state.std
        if z >= ZSCORE_HIGH:
            _add(reasons, "amount", f"Tutar anomalisi (ortalamanın {z:.1f}σ üstü)", 40)
            score += 40
        elif z >= ZSCORE_MED:
            _add(reasons, "amount", f"Yüksek tutar sapması ({z:.1f}σ)", 25)
            score += 25
    elif state.count < 5 and tx.amount >= BIG_AMOUNT:
        _add(reasons, "thin_history", "Yetersiz geçmiş + yüksek tutar", 20)
        score += 20

    # 4) Riskli işyeri kategorisi (MCC)
    if tx.mcc in HIGH_RISK_MCC:
        pts = 20
        _add(reasons, "mcc", f"Riskli kategori: {mcc_label(tx.mcc)}", pts)
        score += pts

    # 5) Gece saati + yüksek tutar
    h = hour if hour is not None else _hour_of(tx.ts)
    if h in NIGHT_HOURS and tx.amount >= BIG_AMOUNT:
        _add(reasons, "night", f"Gece saati yüksek tutar ({h:02d}:00)", 12)
        score += 12

    # 6) Kart sahibi olmayan işlem (CNP/ECOM) + yüksek tutar
    if tx.channel == "ECOM" and tx.amount >= BIG_AMOUNT:
        _add(reasons, "cnp", "Kart sahibi olmayan işlem (yüksek tutar)", 12)
        score += 12

    # 7) Yeni/bilinmeyen cihaz
    if tx.device_id and state.known_devices and tx.device_id not in state.known_devices:
        _add(reasons, "device", "Yeni/bilinmeyen cihaz", 15)
        score += 15

    score = min(score, 100)
    if score >= 65:
        decision = DECLINE
    elif score >= 30:
        decision = REVIEW
    else:
        decision = APPROVE
    if not reasons:
        _add(reasons, "clean", "Anormal sinyal yok", 0)
    return RiskAssessment(score, decision, reasons)


def _hour_of(ts):
    import datetime
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).hour
