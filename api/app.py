# Gerçek Zamanlı Fraud Skorlama Sistemi — © 2026 Sayha Kılıç. Tüm hakları saklıdır.
# İzinsiz kopyalanamaz, değiştirilemez veya dağıtılamaz. Ayrıntı: LICENSE.
"""
API / ÜRETİCİ (Producer) + Dashboard köprüsü
============================================
- POST /api/simulate {scenario} : senaryonun işlem(ler)ini 'tx.raw' akışına üretir.
- POST /api/reset               : kart durumu + istatistikleri sıfırlar, profilleri tohumlar.
- GET  /api/scenarios / /api/stats / /health
- WS   /ws                      : Redis 'ui:events' → tarayıcı (skorlanan işlemler).

Kart numaraları panelde maskelenir; yalnızca test PAN'ları kullanılır.
"""
import asyncio
import os
import json
import time
import uuid
import datetime

import redis.asyncio as redis
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from scoring.transactions import (
    Transaction, SCENARIOS, SEEDED_CARDS, BLACKLIST, scenario_by_key,
    mask_pan, mcc_label, CHANNELS,
)
from scoring.geo import city_coords

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
STREAM_IN = os.getenv("STREAM_IN", "tx.raw")
UI_CHANNEL = "ui:events"

app = FastAPI(title="Fraud Skorlama API")
r = redis.from_url(REDIS_URL, decode_responses=True)


async def seed(force=False):
    for pan, p in SEEDED_CARDS.items():
        key = f"card:{pan}"
        if force or not await r.exists(key):
            avg = p["avg"]
            std = avg * 0.7
            n = 40
            lat, lon = city_coords(p["city"])
            await r.delete(key, f"card:{pan}:devices", f"card:{pan}:vel")
            await r.hset(key, mapping={
                "count": n, "sum": n * avg, "sqsum": n * (avg ** 2 + std ** 2),
                "last_ts": time.time() - 86400, "last_lat": lat, "last_lon": lon,
                "last_city": p["city"],
            })
            await r.sadd(f"card:{pan}:devices", p["device"])
    for pan in BLACKLIST:
        await r.sadd("blacklist", pan)


def _night_ts():
    now = datetime.datetime.now(datetime.timezone.utc)
    return now.replace(hour=3, minute=30, second=0, microsecond=0).timestamp()


def build_scenario(s):
    """Senaryodan işlem listesi üretir."""
    txs = []
    base_kw = dict(card=s["card"], amount=s["amount"], mcc=s.get("mcc", "5411"),
                   merchant=s.get("merchant", "SAYHA"), channel=s.get("channel", "POS"),
                   device_id=s.get("device_id", "dev-known-1"))
    if s["kind"] == "single":
        ts = _night_ts() if s.get("hour") == 3 else time.time()
        city = s.get("city", "İstanbul")
        txs.append(Transaction(id=_id(), ts=ts, city=city, **base_kw))
    elif s["kind"] == "burst":
        now = time.time()
        for i in range(s.get("n", 5)):
            txs.append(Transaction(id=_id(), ts=now + i * 2, city=s.get("city", "İstanbul"), **base_kw))
    elif s["kind"] == "sequence":
        base = time.time()
        for city, off in s["hops"]:
            txs.append(Transaction(id=_id(), ts=base + off, city=city, **base_kw))
    return txs


def _id():
    return "tx_" + uuid.uuid4().hex[:12]


async def produce(txs):
    for t in txs:
        await r.xadd(STREAM_IN, t.to_dict(), maxlen=2000, approximate=True)
        await r.publish(UI_CHANNEL, json.dumps({
            "type": "ingested", "id": t.id, "card": mask_pan(t.card),
            "amount": t.amount, "city": t.city, "merchant": t.merchant,
        }, ensure_ascii=False))
        await asyncio.sleep(0.15)  # akışı gözle takip edilebilir kıl


@app.on_event("startup")
async def _startup():
    await seed()


@app.get("/health")
async def health():
    try:
        await r.ping()
        return {"ok": True}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=503)


@app.get("/api/scenarios")
async def scenarios():
    return [{"key": s["key"], "name": s["name"], "kind": s["kind"],
             "card": mask_pan(s["card"]), "amount": s["amount"]} for s in SCENARIOS]


@app.post("/api/simulate")
async def simulate(body: dict | None = None):
    key = (body or {}).get("scenario")
    s = scenario_by_key(key) if key else None
    if s is None:
        import random
        s = random.choice(SCENARIOS)
    txs = build_scenario(s)
    asyncio.create_task(produce(txs))
    return {"ok": True, "scenario": s["name"], "count": len(txs)}


@app.post("/api/reset")
async def reset():
    async for k in r.scan_iter("card:*"):
        await r.delete(k)
    await r.delete("stats", "blacklist", STREAM_IN, "tx.scored")
    await seed(force=True)
    await r.publish(UI_CHANNEL, json.dumps({"type": "reset"}))
    return {"ok": True}


@app.get("/api/stats")
async def stats():
    h = await r.hgetall("stats")
    total = int(h.get("total", 0) or 0)
    return {
        "total": total,
        "ONAY": int(h.get("ONAY", 0) or 0),
        "İNCELEME": int(h.get("İNCELEME", 0) or 0),
        "RED": int(h.get("RED", 0) or 0),
        "avgScore": round(float(h.get("score_sum", 0) or 0) / total, 1) if total else 0,
    }


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    pubsub = r.pubsub()
    await pubsub.subscribe(UI_CHANNEL)
    try:
        async for m in pubsub.listen():
            if m.get("type") == "message":
                await websocket.send_text(m["data"])
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await pubsub.unsubscribe(UI_CHANNEL)
        await pubsub.close()
