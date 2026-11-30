import threading
from decimal import Decimal
from django import template

register = template.Library()

_thread_locals = threading.local()

CURRENCY_MAP = {
    'TRY': {'symbol': '₺', 'name': 'Türk Lirası (₺)', 'code': 'TRY'},
    'USD': {'symbol': '$', 'name': 'ABD Doları ($)', 'code': 'USD'},
    'EUR': {'symbol': '€', 'name': 'Euro (€)', 'code': 'EUR'},
}


def set_active_currency(code: str) -> None:
    if code not in CURRENCY_MAP:
        code = 'TRY'
    _thread_locals.currency_code = code


def get_active_currency_code() -> str:
    return getattr(_thread_locals, 'currency_code', 'TRY')


def get_active_currency_symbol() -> str:
    code = get_active_currency_code()
    return CURRENCY_MAP.get(code, CURRENCY_MAP['TRY'])['symbol']


@register.filter(name='tr_currency')
def tr_currency(value):
    """Formats a numeric value with the user's preferred currency symbol (₺, $, or €): 12.450,75 ₺"""
    symbol = get_active_currency_symbol()
    if value is None or value == '':
        value = Decimal('0.00')
    try:
        num = float(value)
    except (ValueError, TypeError):
        return f"{value} {symbol}"

    formatted = f"{abs(num):,.2f}"
    formatted = formatted.replace(',', 'X').replace('.', ',').replace('X', '.')
    if num < 0:
        return f"-{formatted} {symbol}"
    return f"{formatted} {symbol}"


@register.filter(name='tr_number')
def tr_number(value):
    """Formats a numeric value without currency symbol: 12.450,75"""
    if value is None or value == '':
        value = Decimal('0.00')
    try:
        num = float(value)
    except (ValueError, TypeError):
        return str(value)

    formatted = f"{num:,.2f}"
    return formatted.replace(',', 'X').replace('.', ',').replace('X', '.')
