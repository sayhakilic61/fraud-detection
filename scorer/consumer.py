# Gerçek Zamanlı Fraud Skorlama Sistemi — © 2026 Sayha Kılıç. Tüm hakları saklıdır.
# İzinsiz kopyalanamaz, değiştirilemez veya dağıtılamaz. Ayrıntı: LICENSE.
"""
SCORER — gerçek zamanlı fraud skorlama tüketicisi
=================================================
Redis Streams 'tx.raw' akışını bir consumer group ile tüketir; her işlem için
kartın davranış profilini okur, risk skorunu hesaplar, profili günceller,
kararı 'tx.scored' akışına yazar ve UI olayını yayınlar (Redis pub/sub).

Akış → topic, consumer group → consumer group: mimari Kafka'ya birebir taşınır.
"""
import asyncio
import os
import json
import time

import redis.asyncio as redis

from scoring.transactions import Transaction, CardState
from scoring.rules import assess

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
STREAM_IN = os.getenv("STREAM_IN", "tx.raw")
STREAM_OUT = os.getenv("STREAM_OUT", "tx.scored")
GROUP = os.getenv("SCORER_GROUP", "scorers")
CONSUMER = os.getenv("HOSTNAME", "scorer-1")
UI_CHANNEL = "ui:events"
VELOCITY_WINDOW = float(os.getenv("VELOCITY_WINDOW", "60"))  # saniye

r = redis.from_url(REDIS_URL, decode_responses=True)


async def ensure_group():
    try:
        await r.xgroup_create(STREAM_IN, GROUP, id="0", mkstream=True)
    except redis.ResponseError as e:
        if "BUSYGROUP" not in str(e):
            raise


async def load_state(pan, tx_ts):
    key = f"card:{pan}"
    h = await r.hgetall(key)
    st = CardState(
        count=int(h.get("count", 0)),
        amount_sum=float(h.get("sum", 0) or 0),
        amount_sqsum=float(h.get("sqsum", 0) or 0),
        last_ts=float(h.get("last_ts", 0) or 0),
        last_lat=float(h.get("last_lat", 0) or 0),
        last_lon=float(h.get("last_lon", 0) or 0),
        last_city=h.get("last_city", ""),
    )
    st.blacklisted = bool(await r.sismember("blacklist", pan))
    st.known_devices = set(await r.smembers(f"card:{pan}:devices"))
    # velocity: pencereyi güncelle ve say
    velkey = f"card:{pan}:vel"
    await r.zadd(velkey, {f"{tx_ts}:{time.time_ns()}": tx_ts})
    await r.zremrangebyscore(velkey, "-inf", tx_ts - VELOCITY_WINDOW)
    await r.expire(velkey, int(VELOCITY_WINDOW) + 5)
    st.recent_count = int(await r.zcard(velkey))
    return st


async def update_state(tx: Transaction):
    key = f"card:{tx.card}"
    pipe = r.pipeline()
    pipe.hincrby(key, "count", 1)
    pipe.hincrbyfloat(key, "sum", tx.amount)
    pipe.hincrbyfloat(key, "sqsum", tx.amount * tx.amount)
    pipe.hset(key, mapping={
        "last_ts": tx.ts, "last_lat": tx.lat, "last_lon": tx.lon, "last_city": tx.city,
    })
    if tx.device_id:
        pipe.sadd(f"card:{tx.card}:devices", tx.device_id)
    await pipe.execute()


async def bump_stats(assessment):
    pipe = r.pipeline()
    pipe.hincrby("stats", "total", 1)
    pipe.hincrby("stats", assessment.decision, 1)
    pipe.hincrbyfloat("stats", "score_sum", assessment.score)
    await pipe.execute()


async def process(msg_id, data):
    tx = Transaction.from_dict(data)
    state = await load_state(tx.card, tx.ts)
    a = assess(tx, state)
    await update_state(tx)
    await bump_stats(a)

    scored = {**tx.to_dict(), "score": str(a.score), "decision": a.decision,
              "reasons": json.dumps(a.reasons, ensure_ascii=False)}
    await r.xadd(STREAM_OUT, scored, maxlen=1000, approximate=True)

    from scoring.transactions import mask_pan, mcc_label
    await r.publish(UI_CHANNEL, json.dumps({
        "type": "scored",
        "id": tx.id, "ts": int(tx.ts * 1000),
        "card": mask_pan(tx.card), "amount": tx.amount, "currency": tx.currency,
        "merchant": tx.merchant, "mcc": tx.mcc, "mccLabel": mcc_label(tx.mcc),
        "city": tx.city, "channel": tx.channel,
        "score": a.score, "decision": a.decision, "reasons": a.reasons,
    }, ensure_ascii=False))
    await r.xack(STREAM_IN, GROUP, msg_id)


async def main():
    await ensure_group()
    print(f"[scorer] {CONSUMER} · {STREAM_IN} → {STREAM_OUT} dinleniyor")
    while True:
        try:
            resp = await r.xreadgroup(GROUP, CONSUMER, {STREAM_IN: ">"}, count=20, block=5000)
        except redis.ConnectionError:
            await asyncio.sleep(1)
            continue
        if not resp:
            continue
        for _stream, messages in resp:
            for msg_id, data in messages:
                try:
                    await process(msg_id, data)
                except Exception as e:
                    print(f"[scorer] hata {msg_id}: {e}")
                    await r.xack(STREAM_IN, GROUP, msg_id)


if __name__ == "__main__":
    asyncio.run(main())
