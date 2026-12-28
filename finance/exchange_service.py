"""
External Exchange Rate Service with Graceful Degradation (Section 2.2 — Safety).
Fetches live TRY/USD/EUR conversion rates from an upstream REST API with strict timeouts.
If the upstream API is disconnected, times out, or returns malformed data (including during
live fault-injection demos), catches all exceptions, logs silently without stack trace leakage,
and degrades gracefully to verified fallback reference rates.
"""

import json
import logging
import urllib.error
import urllib.request
from datetime import datetime, timezone

from django.conf import settings

logger = logging.getLogger('finance.safety')

FALLBACK_RATES_FROM_TRY = {
    'TRY': 1.0,
    'USD': 0.0285,
    'EUR': 0.0265,
}

_RATE_CACHE = {
    'rates': dict(FALLBACK_RATES_FROM_TRY),
    'source': 'Önbellek / Yedek Kur',
    'status': 'degraded',
    'fetched_at': None,
    'message': 'Harici kur servisine henüz bağlanılmadı; güvenli yedek kurlar devrede.',
}


def get_exchange_rates(simulate_failure: bool = False, force_refresh: bool = False) -> dict:
    """
    Returns TRY -> {TRY, USD, EUR} rates with guaranteed graceful degradation.
    Never raises an unhandled exception to the caller.
    """
    api_url = getattr(settings, 'EXCHANGE_RATE_API_URL', 'https://open.er-api.com/v6/latest/TRY')
    timeout = getattr(settings, 'EXCHANGE_RATE_API_TIMEOUT', 2.0)

    if not simulate_failure and not force_refresh and _RATE_CACHE['fetched_at'] is not None:
        return dict(_RATE_CACHE)

    try:
        if simulate_failure:
            raise ConnectionError('Simulated upstream external API disconnect (Controlled Fault Injection)')

        req = urllib.request.Request(
            api_url,
            headers={'User-Agent': 'FinansTakip-SafeClient/1.0', 'Accept': 'application/json'},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_body = resp.read().decode('utf-8')
            payload = json.loads(raw_body)

        rates_obj = payload.get('rates') if isinstance(payload, dict) else None
        if not isinstance(rates_obj, dict) or 'USD' not in rates_obj or 'EUR' not in rates_obj:
            raise ValueError('Malformed upstream exchange rate JSON payload')

        usd_val = float(rates_obj['USD'])
        eur_val = float(rates_obj['EUR'])
        if usd_val <= 0 or eur_val <= 0:
            raise ValueError('Invalid non-positive exchange rate received from upstream API')

        live_result = {
            'rates': {'TRY': 1.0, 'USD': round(usd_val, 5), 'EUR': round(eur_val, 5)},
            'source': 'Canlı Kur API (open.er-api.com)',
            'status': 'live',
            'fetched_at': datetime.now(timezone.utc).strftime('%d.%m.%Y %H:%M UTC'),
            'message': 'Canlı döviz kurları harici API üzerinden başarıyla alındı.',
        }
        _RATE_CACHE.update(live_result)
        return dict(live_result)

    except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError, KeyError, json.JSONDecodeError) as exc:
        logger.warning(
            'GRACEFUL_DEGRADATION | component=exchange_rate_api | error_type=%s | action=fallback_to_cached_rates',
            type(exc).__name__,
        )
        degraded = {
            'rates': dict(_RATE_CACHE['rates']),
            'source': 'Güvenli Yedek Kur (Graceful Degradation)',
            'status': 'degraded',
            'fetched_at': _RATE_CACHE['fetched_at'] or 'Yedek Referans Kur',
            'message': 'Harici kur servisine şu an ulaşılamıyor. Sistem kesintisiz olarak güvenli yedek kurlarla çalışmaya devam ediyor.',
        }
        return degraded
    except Exception as exc:
        logger.error(
            'UNEXPECTED_UPSTREAM_FAULT | component=exchange_rate_api | error_type=%s | action=fallback_safe',
            type(exc).__name__,
        )
        return {
            'rates': dict(FALLBACK_RATES_FROM_TRY),
            'source': 'Güvenli Yedek Kur (Graceful Degradation)',
            'status': 'degraded',
            'fetched_at': 'Yedek Referans Kur',
            'message': 'Geçici servis kesintisi algılandı; güvenli yedek kurlar devreye alındı.',
        }
