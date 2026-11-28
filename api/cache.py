import json
import logging

import httpx
from django.conf import settings

logger = logging.getLogger(__name__)


def _command(command):
    if not settings.UPSTASH_REDIS_REST_URL or not settings.UPSTASH_REDIS_REST_TOKEN:
        return None
    response = httpx.post(
        settings.UPSTASH_REDIS_REST_URL,
        json=command,
        headers={"Authorization": f"Bearer {settings.UPSTASH_REDIS_REST_TOKEN}"},
        timeout=3.0,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("error"):
        raise ValueError("Upstash rejected the Redis command.")
    return payload.get("result")


def cache_get(key):
    if not settings.UPSTASH_REDIS_REST_URL or not settings.UPSTASH_REDIS_REST_TOKEN:
        return None
    try:
        value = _command(["GET", key])
        return json.loads(value) if value is not None else None
    except (httpx.HTTPError, ValueError, json.JSONDecodeError):
        logger.warning("Redis cache read failed; using PostgreSQL.", exc_info=False)
        return None


def cache_set(key, value, ttl=300):
    if not settings.UPSTASH_REDIS_REST_URL or not settings.UPSTASH_REDIS_REST_TOKEN:
        return False
    command = [
        "SET",
        key,
        json.dumps(value, ensure_ascii=False, separators=(",", ":")),
    ]
    if ttl:
        command.extend(["EX", int(ttl)])
    try:
        _command(command)
        return True
    except (httpx.HTTPError, ValueError, TypeError):
        logger.warning("Redis cache write failed.", exc_info=False)
        return False


def invalidate_catalog_cache():
    if not settings.UPSTASH_REDIS_REST_URL or not settings.UPSTASH_REDIS_REST_TOKEN:
        return None
    try:
        return _command(["INCR", "catalog:version"])
    except (httpx.HTTPError, ValueError):
        logger.warning("Redis catalog invalidation failed.", exc_info=False)
        return None


def catalog_version():
    return cache_get("catalog:version") or 0


def build_catalog_cache_key(*, store, category, min_discount, sort_by, page, page_size, search):
    search_part = search.casefold().strip()
    return (
        f"catalog:v{catalog_version()}:{store}:{category}:{min_discount:g}:"
        f"{sort_by}:{page}:{page_size}:{search_part}"
    )
