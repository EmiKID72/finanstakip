from datetime import date
from .models import User, Budget, RecurringTransaction
from .templatetags.finance_tags import (
    CURRENCY_MAP,
    set_active_currency,
    get_active_currency_symbol,
)


def get_current_user(request):
    user_id = request.session.get('finance_user_id')
    if not user_id:
        return None
    return User.objects.filter(user_id=user_id).first()


def current_user_context(request):
    currency_code = request.session.get('preferred_currency', 'TRY')
    if currency_code not in CURRENCY_MAP:
        currency_code = 'TRY'
    set_active_currency(currency_code)
    symbol = get_active_currency_symbol()

    user = get_current_user(request)
    navbar_notifications = []

    if user:
        today = date.today()
        # 1. Pending recurring bills / subscriptions for current month
        pending_recs = RecurringTransaction.objects.filter(
            user=user, is_active=True
        ).select_related('category', 'account')
        for rec in pending_recs:
            if not rec.is_processed_for(today.month, today.year):
                navbar_notifications.append({
                    'type': 'bill',
                    'level': 'warning',
                    'icon': 'fa-clock',
                    'title': f'Bekleyen Sabit İşlem: {rec.title}',
                    'subtitle': f'Her ayın {rec.day_of_month}. günü • {rec.amount:,.2f} {symbol}',
                    'url': '/abonelikler/',
                })

        # 2. Active budget alerts (>= 80%) for current month
        budgets = Budget.objects.filter(
            user=user, month=today.month, year=today.year
        ).select_related('category')
        for b in budgets:
            info = b.get_status_info()
            if info['level'] in ('danger', 'warning'):
                navbar_notifications.append({
                    'type': 'budget',
                    'level': info['level'],
                    'icon': 'fa-triangle-exclamation' if info['level'] == 'warning' else 'fa-circle-exclamation',
                    'title': f"{b.category.category_name}: {info['badge_text']} (%{info['percentage']})",
                    'subtitle': f"Harcanan: {info['spent']:,.2f} {symbol} / Limit: {info['limit']:,.2f} {symbol}",
                    'url': '/butceler/',
                })

    return {
        'current_user': user,
        'active_currency_code': currency_code,
        'active_currency_symbol': symbol,
        'available_currencies': list(CURRENCY_MAP.values()),
        'navbar_notifications': navbar_notifications,
        'navbar_notification_count': len(navbar_notifications),
    }
