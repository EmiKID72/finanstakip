"""
Controllers / Views for Personal Finance and Expense Tracking Web Application (FinansTakip).
Implements MVC/MVT pattern for all 5 relational tables:
Users, Accounts, Categories, Transactions, Budgets.
"""

import calendar
import csv
import hashlib
import json
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.db import DatabaseError, IntegrityError, transaction as db_transaction
from django.db.models import Sum, Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_http_methods

from .context_processors import get_current_user
from .exchange_service import get_exchange_rates
from .logging_utils import mask_email
from .models import User, Account, Category, Transaction, Budget, SavingsGoal, RecurringTransaction
from .security import SecurityValidationError, detect_malicious_payload, validate_and_sanitize_text
from .services import (
    setup_new_user_defaults,
    ensure_demo_user_seeded,
    calculate_financial_health,
    get_upcoming_payments_and_reminders,
)

logger = logging.getLogger('finance.views')
from .templatetags.finance_tags import (
    CURRENCY_MAP,
    set_active_currency,
    get_active_currency_symbol,
)


def _check_and_emit_budget_toast(request, user: User, category: Category, tx_date) -> None:
    """
    Checks if an expense category's monthly budget has crossed 80% or 100%
    and queues a toast notification message.
    """
    if category.type != Category.TYPE_EXPENSE:
        return
    if isinstance(tx_date, str):
        try:
            parsed_date = date.fromisoformat(tx_date)
        except ValueError:
            parsed_date = date.today()
    else:
        parsed_date = tx_date

    budget_obj = Budget.objects.filter(
        user=user,
        category=category,
        month=parsed_date.month,
        year=parsed_date.year
    ).first()
    if not budget_obj:
        return

    info = budget_obj.get_status_info()
    if info['level'] == 'danger':
        messages.error(request, f"🚨 Bütçe Limiti Aşıldı! {info['alert_msg']}")
    elif info['level'] == 'warning':
        messages.warning(request, f"⚠️ Bütçe Uyarısı (%80+): {info['alert_msg']}")


def set_currency_view(request):
    """Allows the user to switch preferred currency symbol (₺ / $ / €) from the topbar or settings."""
    code = (request.POST.get('currency') or request.GET.get('currency') or 'TRY').upper()
    if code not in CURRENCY_MAP:
        code = 'TRY'
    request.session['preferred_currency'] = code
    set_active_currency(code)
    info = CURRENCY_MAP[code]
    messages.info(request, f"Tercih edilen para birimi {info['name']} olarak güncellendi.")
    next_url = request.POST.get('next') or request.GET.get('next') or request.META.get('HTTP_REFERER') or 'dashboard'
    return redirect(next_url)


MONTH_NAMES_TR = {
    1: 'Ocak', 2: 'Şubat', 3: 'Mart', 4: 'Nisan',
    5: 'Mayıs', 6: 'Haziran', 7: 'Temmuz', 8: 'Ağustos',
    9: 'Eylül', 10: 'Ekim', 11: 'Kasım', 12: 'Aralık'
}


def login_required_custom(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        user = get_current_user(request)
        if not user:
            messages.warning(request, 'Bu sayfayı görüntülemek için lütfen giriş yapın.')
            return redirect('login')
        request.finance_user = user
        return view_func(request, *args, **kwargs)
    return _wrapped


def parse_decimal(val_str: str, default: Decimal = Decimal('0.00')) -> Decimal:
    if not val_str:
        return default
    cleaned = str(val_str).strip().replace(',', '.')
    try:
        return Decimal(cleaned).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError):
        return default


# ============================================================================
# 1. LANDING & AUTHENTICATION VIEWS (Users Table)
# ============================================================================

def landing_view(request):
    user = get_current_user(request)
    if user:
        return redirect('dashboard')
    # Ensure demo dataset exists so visitors can inspect or click 1-click demo login
    ensure_demo_user_seeded()
    return render(request, 'finance/landing.html')


def register_view(request):
    if get_current_user(request):
        return redirect('dashboard')

    if request.method == 'POST':
        raw_full_name = request.POST.get('full_name', '')
        raw_email = request.POST.get('email', '')
        password = request.POST.get('password', '')
        password_confirm = request.POST.get('password_confirm', '')
        privacy_consent = request.POST.get('privacy_consent') == 'on'

        try:
            full_name = validate_and_sanitize_text(raw_full_name, 'Ad Soyad', max_length=150)
            email = validate_and_sanitize_text(raw_email, 'E-posta Adresi', max_length=180).lower()
        except SecurityValidationError as sec_err:
            messages.error(request, sec_err.user_message)
            return render(request, 'finance/register.html')

        if not privacy_consent:
            messages.error(
                request,
                'Kayıt olabilmek için KVKK ve Gizlilik Politikası açık rıza kutucuğunu kendi tercihinizle işaretlemelisiniz.'
            )
        elif not full_name or not email or not password:
            messages.error(request, 'Lütfen tüm zorunlu alanları doldurun.')
        elif len(password) < 6:
            messages.error(request, 'Şifreniz en az 6 karakter uzunluğunda olmalıdır.')
        elif password != password_confirm:
            messages.error(request, 'Girilen şifreler birbiriyle eşleşmiyor.')
        elif User.objects.filter(email=email).exists():
            messages.error(request, 'Bu e-posta adresi ile kayıtlı bir kullanıcı zaten mevcut.')
        else:
            try:
                with db_transaction.atomic():
                    new_user = User(full_name=full_name, email=email, consent_accepted=True)
                    new_user.set_password(password)
                    new_user.save()
                    setup_new_user_defaults(new_user)
                logger.info('USER_REGISTERED | email=%s | hasher=Argon2id', mask_email(email))
                request.session['finance_user_id'] = new_user.user_id
                messages.success(request, f'Hoş geldiniz, {new_user.full_name}! Hesabınız Argon2id şifrelemesi ile güvenle oluşturuldu.')
                return redirect('dashboard')
            except (DatabaseError, IntegrityError) as exc:
                logger.error('REGISTER_DB_ERROR | email=%s | error=%s', mask_email(email), type(exc).__name__)
                messages.error(request, 'Kayıt sırasında geçici bir veritabanı hatası oluştu. İşlem geri alındı; lütfen tekrar deneyin.')

    return render(request, 'finance/register.html')


def login_view(request):
    if get_current_user(request):
        return redirect('dashboard')

    ensure_demo_user_seeded()

    if request.method == 'POST':
        raw_email = request.POST.get('email', '')
        password = request.POST.get('password', '')

        # Section 2.1 Security Defense: Explicitly detect & reject SQLi / XSS attempts on login
        try:
            email = validate_and_sanitize_text(raw_email, 'E-posta Adresi', max_length=180).lower()
            pw_attack = detect_malicious_payload(password)
            if pw_attack:
                logger.warning('BLOCKED_LOGIN_%s_ATTEMPT | email=%s', pw_attack, mask_email(email))
                raise SecurityValidationError(
                    pw_attack,
                    'Şifre',
                    f'Güvenlik İhlali Engellendi ({pw_attack}): Giriş formunda zararlı ifade tespit edildi ve sunucu tarafından reddedildi.'
                )
        except SecurityValidationError as sec_err:
            messages.error(request, sec_err.user_message)
            return render(request, 'finance/login.html')

        user = User.objects.filter(email=email).first()
        if user and user.verify_password(password):
            request.session['finance_user_id'] = user.user_id
            logger.info('USER_LOGIN_SUCCESS | email=%s', mask_email(email))
            messages.success(request, f'Tekrar hoş geldiniz, {user.full_name}!')
            return redirect('dashboard')
        else:
            logger.warning('USER_LOGIN_FAILED | email=%s', mask_email(email))
            messages.error(request, 'Hatalı e-posta adresi veya şifre girdiniz.')

    return render(request, 'finance/login.html')


def demo_login_view(request):
    """One-click demo sign-in for instant evaluation."""
    demo_user = ensure_demo_user_seeded()
    request.session['finance_user_id'] = demo_user.user_id
    messages.success(
        request,
        f'Demo Hesabı ({demo_user.full_name}) ile giriş yapıldı. Tüm örnek finansal veriler yüklendi!'
    )
    return redirect('dashboard')


def logout_view(request):
    request.session.pop('finance_user_id', None)
    messages.info(request, 'Oturumunuz güvenli bir şekilde sonlandırıldı.')
    return redirect('landing')


# ============================================================================
# 2. DASHBOARD & VISUALIZATION VIEW
# ============================================================================

@login_required_custom
def dashboard_view(request):
    user = request.finance_user
    if user.email in ('admin@finanstakip.xyz', 'emir@sbtu.edu.tr'):
        user = ensure_demo_user_seeded()
        request.finance_user = user
    today = date.today()

    selected_month = int(request.GET.get('month', today.month))
    selected_year = int(request.GET.get('year', today.year))
    if selected_month < 1 or selected_month > 12:
        selected_month = today.month

    accounts = Account.objects.filter(user=user)
    total_balance = accounts.aggregate(total=Sum('current_balance'))['total'] or Decimal('0.00')

    month_txs = Transaction.objects.filter(
        user=user,
        transaction_date__year=selected_year,
        transaction_date__month=selected_month
    ).select_related('account', 'category')

    monthly_income = month_txs.filter(category__type='Income').aggregate(
        total=Sum('amount')
    )['total'] or Decimal('0.00')
    monthly_expense = month_txs.filter(category__type='Expense').aggregate(
        total=Sum('amount')
    )['total'] or Decimal('0.00')
    net_savings = monthly_income - monthly_expense

    if monthly_income > 0:
        savings_rate = round(float((net_savings / monthly_income) * Decimal('100.0')), 1)
    else:
        savings_rate = 0.0

    # Expense breakdown by category for Pie / Doughnut chart
    expense_by_cat = (
        month_txs.filter(category__type='Expense')
        .values('category__category_id', 'category__category_name', 'category__color', 'category__icon')
        .annotate(total=Sum('amount'), tx_count=Count('transaction_id'))
        .order_by('-total')
    )
    pie_cat_ids = [item['category__category_id'] for item in expense_by_cat]
    pie_labels = [item['category__category_name'] for item in expense_by_cat]
    pie_data = [float(item['total']) for item in expense_by_cat]
    pie_colors = [item['category__color'] or '#6366f1' for item in expense_by_cat]

    # Last 6 months Income vs Expense for Bar chart
    bar_labels = []
    bar_income_data = []
    bar_expense_data = []
    ref_first = date(selected_year, selected_month, 1)
    for i in range(5, -1, -1):
        # Step back i months accurately
        m = ref_first.month - i
        y = ref_first.year
        while m <= 0:
            m += 12
            y -= 1
        bar_labels.append(f"{MONTH_NAMES_TR[m]} {y}")
        inc_val = Transaction.objects.filter(
            user=user,
            category__type='Income',
            transaction_date__year=y,
            transaction_date__month=m
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        exp_val = Transaction.objects.filter(
            user=user,
            category__type='Expense',
            transaction_date__year=y,
            transaction_date__month=m
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        bar_income_data.append(float(inc_val))
        bar_expense_data.append(float(exp_val))

    # Budgets and Alerts for selected month
    budgets_qs = Budget.objects.filter(
        user=user,
        month=selected_month,
        year=selected_year
    ).select_related('category')

    budget_cards = []
    budget_alerts = []
    total_budget_limit = Decimal('0.00')
    total_budget_spent = Decimal('0.00')

    for b in budgets_qs:
        info = b.get_status_info()
        card = {
            'budget': b,
            **info,
        }
        budget_cards.append(card)
        total_budget_limit += b.monthly_limit
        total_budget_spent += info['spent']
        if info['level'] in ('danger', 'warning'):
            budget_alerts.append(card)

    budget_cards.sort(key=lambda x: x['percentage'], reverse=True)
    budget_alerts.sort(key=lambda x: x['percentage'], reverse=True)

    recent_transactions = Transaction.objects.filter(user=user).select_related(
        'account', 'category'
    )[:8]

    income_categories = Category.objects.filter(user=user, type='Income')
    expense_categories = Category.objects.filter(user=user, type='Expense')

    savings_goals = SavingsGoal.objects.filter(user=user)[:4]
    recurring_qs = RecurringTransaction.objects.filter(user=user, is_active=True).select_related('account', 'category')
    recurring_dashboard_list = []
    pending_recurring_count = 0
    for rec in recurring_qs:
        processed = rec.is_processed_for(selected_month, selected_year)
        if not processed:
            pending_recurring_count += 1
        recurring_dashboard_list.append({
            'item': rec,
            'is_processed': processed,
        })

    financial_health = calculate_financial_health(
        user=user,
        monthly_income=monthly_income,
        monthly_expense=monthly_expense,
        budget_cards=budget_cards,
        savings_goals=savings_goals,
        currency_symbol=get_active_currency_symbol(),
    )
    payment_reminders = get_upcoming_payments_and_reminders(user=user, ref_date=today)

    context = {
        'active_page': 'dashboard',
        'selected_month': selected_month,
        'selected_year': selected_year,
        'selected_month_name': MONTH_NAMES_TR.get(selected_month, ''),
        'months_list': [(k, v) for k, v in MONTH_NAMES_TR.items()],
        'years_list': [today.year - 1, today.year, today.year + 1],
        'today_iso': today.isoformat(),
        'accounts': accounts,
        'total_balance': total_balance,
        'monthly_income': monthly_income,
        'monthly_expense': monthly_expense,
        'net_savings': net_savings,
        'savings_rate': savings_rate,
        'budget_cards': budget_cards,
        'budget_alerts': budget_alerts,
        'total_budget_limit': total_budget_limit,
        'total_budget_spent': total_budget_spent,
        'recent_transactions': recent_transactions,
        'expense_by_cat': expense_by_cat,
        'income_categories': income_categories,
        'expense_categories': expense_categories,
        'savings_goals': savings_goals,
        'recurring_dashboard_list': recurring_dashboard_list,
        'pending_recurring_count': pending_recurring_count,
        'financial_health': financial_health,
        'payment_reminders': payment_reminders,
        'pie_cat_ids_json': json.dumps(pie_cat_ids),
        'pie_labels_json': json.dumps(pie_labels, ensure_ascii=False),
        'pie_data_json': json.dumps(pie_data),
        'pie_colors_json': json.dumps(pie_colors),
        'bar_labels_json': json.dumps(bar_labels, ensure_ascii=False),
        'bar_income_json': json.dumps(bar_income_data),
        'bar_expense_json': json.dumps(bar_expense_data),
    }
    return render(request, 'finance/dashboard.html', context)


# ============================================================================
# 3. TRANSACTION MANAGEMENT VIEWS (Transactions Table CRUD + CSV Export)
# ============================================================================

@login_required_custom
def transactions_view(request):
    user = request.finance_user
    today = date.today()

    tx_qs = Transaction.objects.filter(user=user).select_related('account', 'category')

    # Filtering parameters with server-side SQLi / XSS protection
    raw_q_search = request.GET.get('q', '').strip()
    q_search = ''
    if raw_q_search:
        try:
            q_search = validate_and_sanitize_text(raw_q_search, 'Arama Kutusu', max_length=120, allow_empty=True)
        except SecurityValidationError as sec_err:
            messages.error(request, sec_err.user_message)
            q_search = ''
    f_type = request.GET.get('type', '').strip()
    f_account = request.GET.get('account', '').strip()
    f_category = request.GET.get('category', '').strip()
    f_date_from = request.GET.get('date_from', '').strip()
    f_date_to = request.GET.get('date_to', '').strip()
    f_month = request.GET.get('month', '').strip()
    f_year = request.GET.get('year', '').strip()

    if q_search:
        tx_qs = tx_qs.filter(
            Q(note__icontains=q_search) |
            Q(category__category_name__icontains=q_search) |
            Q(account__account_name__icontains=q_search)
        )
    if f_type in ('Income', 'Expense'):
        tx_qs = tx_qs.filter(category__type=f_type)
    if f_account.isdigit():
        tx_qs = tx_qs.filter(account_id=int(f_account))
    if f_category.isdigit():
        tx_qs = tx_qs.filter(category_id=int(f_category))
    if f_month.isdigit() and 1 <= int(f_month) <= 12:
        tx_qs = tx_qs.filter(transaction_date__month=int(f_month))
    if f_year.isdigit():
        tx_qs = tx_qs.filter(transaction_date__year=int(f_year))
    if f_date_from:
        tx_qs = tx_qs.filter(transaction_date__gte=f_date_from)
    if f_date_to:
        tx_qs = tx_qs.filter(transaction_date__lte=f_date_to)

    filtered_income = tx_qs.filter(category__type='Income').aggregate(
        total=Sum('amount')
    )['total'] or Decimal('0.00')
    filtered_expense = tx_qs.filter(category__type='Expense').aggregate(
        total=Sum('amount')
    )['total'] or Decimal('0.00')

    selected_category = None
    category_breakdown_items = []
    selected_period_label = 'Tüm Dönemler'
    if f_month.isdigit() and f_year.isdigit():
        selected_period_label = f"{MONTH_NAMES_TR.get(int(f_month), '')} {f_year}"
    elif f_year.isdigit():
        selected_period_label = f"{f_year} Yılı"

    if f_category.isdigit():
        selected_category = Category.objects.filter(user=user, category_id=int(f_category)).first()
        if selected_category:
            cat_total = filtered_income if selected_category.type == 'Income' else filtered_expense
            for tx in tx_qs.order_by('-amount', '-transaction_date'):
                pct = round(float((tx.amount / cat_total) * Decimal('100.0')), 1) if cat_total > 0 else 0.0
                category_breakdown_items.append({
                    'tx': tx,
                    'percentage': pct,
                    'bar_width': min(pct, 100),
                })

    accounts = Account.objects.filter(user=user)
    categories = Category.objects.filter(user=user)
    income_categories = categories.filter(type='Income')
    expense_categories = categories.filter(type='Expense')

    context = {
        'active_page': 'transactions',
        'transactions': tx_qs,
        'tx_count': tx_qs.count(),
        'filtered_income': filtered_income,
        'filtered_expense': filtered_expense,
        'filtered_net': filtered_income - filtered_expense,
        'selected_category': selected_category,
        'selected_period_label': selected_period_label,
        'category_breakdown_items': category_breakdown_items,
        'accounts': accounts,
        'categories': categories,
        'income_categories': income_categories,
        'expense_categories': expense_categories,
        'today_iso': today.isoformat(),
        'filters': {
            'q': q_search,
            'type': f_type,
            'account': f_account,
            'category': f_category,
            'date_from': f_date_from,
            'date_to': f_date_to,
            'month': f_month,
            'year': f_year,
        }
    }
    return render(request, 'finance/transactions.html', context)


@login_required_custom
def transaction_create_view(request):
    user = request.finance_user
    if request.method == 'POST':
        account_id = request.POST.get('account_id')
        category_id = request.POST.get('category_id')
        amount = parse_decimal(request.POST.get('amount'))
        tx_date_str = request.POST.get('transaction_date') or date.today().isoformat()
        raw_note = request.POST.get('note', '')
        next_url = request.POST.get('next', 'transactions')
        simulate_fault = request.POST.get('simulate_fault') in ('1', 'true', 'on')

        try:
            note = validate_and_sanitize_text(raw_note, 'Açıklama / Not', max_length=255, allow_empty=True)
        except SecurityValidationError as sec_err:
            messages.error(request, sec_err.user_message)
            return redirect(next_url)

        account = Account.objects.filter(user=user, account_id=account_id).first()
        category = Category.objects.filter(user=user, category_id=category_id).first()

        if not account or not category:
            messages.error(request, 'Lütfen geçerli bir hesap ve kategori seçin.')
        elif amount <= Decimal('0.00'):
            messages.error(request, 'İşlem tutarı 0,00 değerinden büyük olmalıdır.')
        else:
            try:
                with db_transaction.atomic():
                    Transaction.objects.create(
                        user=user,
                        account=account,
                        category=category,
                        amount=amount,
                        transaction_date=tx_date_str,
                        note=note or f"{category.category_name} işlemi",
                    )
                    if simulate_fault:
                        raise DatabaseError('Controlled mid-transaction fault injection triggered before commit')
                    account.recalculate_balance()

                sym = get_active_currency_symbol()
                messages.success(
                    request,
                    f'İşlem kaydedildi: {category.category_name} ({amount:,.2f} {sym}). Hesap bakiyesi güncellendi.'
                )
                _check_and_emit_budget_toast(request, user, category, tx_date_str)
                return redirect(next_url)
            except (DatabaseError, IntegrityError, ValueError) as exc:
                # Section 2.2 Safety: Full transaction rollback executed automatically by Django atomic()
                logger.error(
                    'TRANSACTION_ROLLBACK | user=%s | error_type=%s | action=rollback_complete',
                    mask_email(user.email),
                    type(exc).__name__,
                )
                messages.error(
                    request,
                    'Güvenli Hata Kurtarma (Rollback): İşlem sırasında veritabanı hatası algılandı. '
                    'Yarım veya bozuk kayıt oluşmaması için işlem tamamen geri alındı; bakiyeniz korundu.'
                )
                return redirect(next_url)

    return redirect('transactions')


@login_required_custom
def transaction_edit_view(request, transaction_id: int):
    user = request.finance_user
    tx = get_object_or_404(Transaction, transaction_id=transaction_id, user=user)

    if request.method == 'POST':
        old_account = tx.account
        account_id = request.POST.get('account_id')
        category_id = request.POST.get('category_id')
        amount = parse_decimal(request.POST.get('amount'))
        tx_date_str = request.POST.get('transaction_date') or tx.transaction_date.isoformat()
        raw_note = request.POST.get('note', '')

        try:
            note = validate_and_sanitize_text(raw_note, 'Açıklama / Not', max_length=255, allow_empty=True)
        except SecurityValidationError as sec_err:
            messages.error(request, sec_err.user_message)
            return redirect('transactions')

        new_account = Account.objects.filter(user=user, account_id=account_id).first()
        new_category = Category.objects.filter(user=user, category_id=category_id).first()

        if not new_account or not new_category:
            messages.error(request, 'Geçerli bir hesap ve kategori seçmelisiniz.')
        elif amount <= Decimal('0.00'):
            messages.error(request, 'İşlem tutarı 0,00 değerinden büyük olmalıdır.')
        else:
            try:
                with db_transaction.atomic():
                    tx.account = new_account
                    tx.category = new_category
                    tx.amount = amount
                    tx.transaction_date = tx_date_str
                    tx.note = note
                    tx.save()

                    old_account.recalculate_balance()
                    if new_account.account_id != old_account.account_id:
                        new_account.recalculate_balance()

                messages.success(request, 'Finansal işlem ve hesap bakiyesi başarıyla güncellendi.')
                _check_and_emit_budget_toast(request, user, new_category, tx_date_str)
            except (DatabaseError, IntegrityError, ValueError) as exc:
                logger.error(
                    'TRANSACTION_EDIT_ROLLBACK | user=%s | error_type=%s',
                    mask_email(user.email),
                    type(exc).__name__,
                )
                messages.error(request, 'İşlem güncellenirken veritabanı hatası oluştu; değişiklikler güvenle geri alındı.')

    return redirect('transactions')


@login_required_custom
def transaction_delete_view(request, transaction_id: int):
    user = request.finance_user
    tx = get_object_or_404(Transaction, transaction_id=transaction_id, user=user)
    if request.method == 'POST':
        acc = tx.account
        with db_transaction.atomic():
            tx.delete()
            acc.recalculate_balance()
        messages.info(request, 'Finansal işlem silindi ve hesap bakiyesi yeniden hesaplandı.')
    return redirect(request.POST.get('next', 'transactions'))


@login_required_custom
def transactions_export_csv_view(request):
    """Exports the user's transactions as an Excel-compatible UTF-8 BOM CSV file."""
    user = request.finance_user
    txs = Transaction.objects.filter(user=user).select_related('account', 'category')

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="finans_islemleri_{date.today().isoformat()}.csv"'
    response.write('\ufeff')  # UTF-8 BOM for Microsoft Excel Turkish characters support

    writer = csv.writer(response, delimiter=';')
    writer.writerow(['İşlem No (TransactionID)', 'Tarih', 'Hesap / Cüzdan', 'Kategori', 'Tür', 'Tutar (TRY)', 'Açıklama / Not'])

    for tx in txs:
        writer.writerow([
            tx.transaction_id,
            tx.transaction_date.strftime('%d.%m.%Y'),
            tx.account.account_name,
            tx.category.category_name,
            tx.category.type_display_tr,
            str(tx.amount).replace('.', ','),
            tx.note,
        ])

    return response


# ============================================================================
# 4. ACCOUNT / WALLET MANAGEMENT VIEWS (Accounts Table CRUD + Transfer)
# ============================================================================

@login_required_custom
def accounts_view(request):
    user = request.finance_user
    accounts_qs = Account.objects.filter(user=user)

    account_cards = []
    total_assets = Decimal('0.00')
    total_initial = Decimal('0.00')

    for acc in accounts_qs:
        inc = acc.transactions.filter(category__type='Income').aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        exp = acc.transactions.filter(category__type='Expense').aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        tx_count = acc.transactions.count()
        total_assets += acc.current_balance
        total_initial += acc.initial_balance
        account_cards.append({
            'account': acc,
            'income_sum': inc,
            'expense_sum': exp,
            'tx_count': tx_count,
        })

    context = {
        'active_page': 'accounts',
        'account_cards': account_cards,
        'accounts': accounts_qs,
        'total_assets': total_assets,
        'total_initial': total_initial,
        'net_change': total_assets - total_initial,
        'account_types': Account.ACCOUNT_TYPES,
    }
    return render(request, 'finance/accounts.html', context)


@login_required_custom
def account_create_view(request):
    user = request.finance_user
    if request.method == 'POST':
        account_name = request.POST.get('account_name', '').strip()
        account_type = request.POST.get('account_type', 'Banka Hesabı')
        initial_balance = parse_decimal(request.POST.get('initial_balance', '0'))
        color = request.POST.get('color', '#2563eb')
        icon = request.POST.get('icon', 'fa-wallet')

        if not account_name:
            messages.error(request, 'Lütfen hesap / cüzdan adını girin.')
        else:
            Account.objects.create(
                user=user,
                account_name=account_name,
                account_type=account_type,
                initial_balance=initial_balance,
                current_balance=initial_balance,
                currency='TRY',
                color=color,
                icon=icon,
            )
            messages.success(request, f'"{account_name}" hesabı başarıyla oluşturuldu.')
    return redirect('accounts')


@login_required_custom
def account_edit_view(request, account_id: int):
    user = request.finance_user
    acc = get_object_or_404(Account, account_id=account_id, user=user)
    if request.method == 'POST':
        account_name = request.POST.get('account_name', '').strip()
        account_type = request.POST.get('account_type', acc.account_type)
        initial_balance = parse_decimal(request.POST.get('initial_balance'), acc.initial_balance)
        color = request.POST.get('color', acc.color)
        icon = request.POST.get('icon', acc.icon)

        if account_name:
            acc.account_name = account_name
            acc.account_type = account_type
            acc.initial_balance = initial_balance
            acc.color = color
            acc.icon = icon
            acc.save()
            acc.recalculate_balance()
            messages.success(request, f'"{acc.account_name}" hesap bilgileri ve bakiyesi güncellendi.')
    return redirect('accounts')


@login_required_custom
def account_delete_view(request, account_id: int):
    user = request.finance_user
    acc = get_object_or_404(Account, account_id=account_id, user=user)
    if request.method == 'POST':
        if Account.objects.filter(user=user).count() <= 1:
            messages.warning(request, 'Sistemde en az bir aktif hesap/cüzdan bulunmalıdır.')
        else:
            name = acc.account_name
            acc.delete()
            messages.info(request, f'"{name}" hesabı ve ilişkili işlemleri silindi.')
    return redirect('accounts')


@login_required_custom
def account_transfer_view(request):
    """
    Transfers money between two user accounts inside an atomic DB transaction.
    Supports controlled mid-operation fault injection (simulate_fault=1) to prove
    ACID rollback guarantees zero partial/corrupted balances (Section 2.2 Safety).
    """
    user = request.finance_user
    next_url = request.POST.get('next', 'accounts')
    if request.method == 'POST':
        from_id = request.POST.get('from_account_id')
        to_id = request.POST.get('to_account_id')
        amount = parse_decimal(request.POST.get('amount'))
        raw_note = request.POST.get('note', '')
        simulate_fault = request.POST.get('simulate_fault') in ('1', 'true', 'on')

        try:
            note = validate_and_sanitize_text(raw_note, 'Transfer Notu', max_length=200, allow_empty=True)
        except SecurityValidationError as sec_err:
            messages.error(request, sec_err.user_message)
            return redirect(next_url)

        from_acc = Account.objects.filter(user=user, account_id=from_id).first()
        to_acc = Account.objects.filter(user=user, account_id=to_id).first()

        if not from_acc or not to_acc:
            messages.error(request, 'Lütfen gönderen ve alıcı hesapları seçin.')
        elif from_acc.account_id == to_acc.account_id:
            messages.error(request, 'Gönderen ve alıcı hesap aynı olamaz.')
        elif amount <= Decimal('0.00'):
            messages.error(request, 'Transfer tutarı 0,00 değerinden büyük olmalıdır.')
        else:
            try:
                with db_transaction.atomic():
                    # Step 1: Deduct from source account
                    from_acc.initial_balance -= amount
                    from_acc.save(update_fields=['initial_balance'])
                    from_acc.recalculate_balance()

                    # Controlled Fault Injection point (simulates DB crash mid-transfer!)
                    if simulate_fault:
                        raise DatabaseError(
                            'Controlled Fault Injection: Simulated DB interruption after source debit, before destination credit'
                        )

                    # Step 2: Credit destination account
                    to_acc.initial_balance += amount
                    to_acc.save(update_fields=['initial_balance'])
                    to_acc.recalculate_balance()

                desc = f" ({note})" if note else ""
                sym = get_active_currency_symbol()
                messages.success(
                    request,
                    f'💸 Hesaplar Arası Transfer: {from_acc.account_name} → {to_acc.account_name} ({amount:,.2f} {sym}){desc}. Gider olarak sayılmadan bakiyeler güncellendi.'
                )
            except (DatabaseError, IntegrityError, ValueError) as exc:
                logger.error(
                    'TRANSFER_ROLLBACK_CONTAINED | user=%s | error_type=%s | result=zero_partial_debit',
                    mask_email(user.email),
                    type(exc).__name__,
                )
                messages.error(
                    request,
                    '🛡️ Güvenli Hata Kurtarma (ACID Rollback): Transfer sırasında veritabanı kesintisi algılandı! '
                    'Gönderen hesaptan düşülen tutar otomatik olarak geri alındı (ROLLBACK); hiçbir veri kaybı veya kısmi kayıt oluşmadı.'
                )
    return redirect(next_url)


# ============================================================================
# 5. BUDGET PLANNING VIEWS (Budgets Table CRUD + Limit Alerts)
# ============================================================================

@login_required_custom
def budgets_view(request):
    user = request.finance_user
    today = date.today()
    selected_month = int(request.GET.get('month', today.month))
    selected_year = int(request.GET.get('year', today.year))
    if selected_month < 1 or selected_month > 12:
        selected_month = today.month

    budgets_qs = Budget.objects.filter(
        user=user,
        month=selected_month,
        year=selected_year
    ).select_related('category')

    budget_items = []
    total_limit = Decimal('0.00')
    total_spent = Decimal('0.00')
    exceeded_count = 0
    warning_count = 0

    for b in budgets_qs:
        info = b.get_status_info()
        total_limit += b.monthly_limit
        total_spent += info['spent']
        if info['level'] == 'danger':
            exceeded_count += 1
        elif info['level'] == 'warning':
            warning_count += 1
        budget_items.append({
            'budget': b,
            **info,
        })

    budget_items.sort(key=lambda x: x['percentage'], reverse=True)
    expense_categories = Category.objects.filter(user=user, type='Expense')

    overall_pct = round(float((total_spent / total_limit) * Decimal('100.0')), 1) if total_limit > 0 else 0.0

    context = {
        'active_page': 'budgets',
        'selected_month': selected_month,
        'selected_year': selected_year,
        'selected_month_name': MONTH_NAMES_TR.get(selected_month, ''),
        'months_list': [(k, v) for k, v in MONTH_NAMES_TR.items()],
        'years_list': [today.year - 1, today.year, today.year + 1],
        'budget_items': budget_items,
        'expense_categories': expense_categories,
        'total_limit': total_limit,
        'total_spent': total_spent,
        'total_remaining': total_limit - total_spent,
        'overall_pct': overall_pct,
        'overall_progress': min(overall_pct, 100),
        'exceeded_count': exceeded_count,
        'warning_count': warning_count,
    }
    return render(request, 'finance/budgets.html', context)


@login_required_custom
def budget_save_view(request):
    user = request.finance_user
    if request.method == 'POST':
        category_id = request.POST.get('category_id')
        monthly_limit = parse_decimal(request.POST.get('monthly_limit'))
        month = int(request.POST.get('month', date.today().month))
        year = int(request.POST.get('year', date.today().year))

        category = Category.objects.filter(user=user, category_id=category_id, type='Expense').first()
        if not category:
            messages.error(request, 'Lütfen geçerli bir gider kategorisi seçin.')
        elif monthly_limit <= Decimal('0.00'):
            messages.error(request, 'Aylık bütçe limiti 0,00 ₺ değerinden büyük olmalıdır.')
        else:
            budget_obj, created = Budget.objects.update_or_create(
                user=user,
                category=category,
                month=month,
                year=year,
                defaults={'monthly_limit': monthly_limit}
            )
            sym = get_active_currency_symbol()
            action_word = 'oluşturuldu' if created else 'güncellendi'
            messages.success(
                request,
                f'{category.category_name} kategorisi için {MONTH_NAMES_TR.get(month)} {year} bütçe limiti ({monthly_limit:,.2f} {sym}) {action_word}.'
            )
            info = budget_obj.get_status_info()
            if info['level'] == 'danger':
                messages.error(request, f"🚨 Bütçe Limiti Aşıldı! {info['alert_msg']}")
            elif info['level'] == 'warning':
                messages.warning(request, f"⚠️ Bütçe Uyarısı (%80+): {info['alert_msg']}")
            return redirect(f'/butceler/?month={month}&year={year}')
    return redirect('budgets')


@login_required_custom
def budget_delete_view(request, budget_id: int):
    user = request.finance_user
    budget_obj = get_object_or_404(Budget, budget_id=budget_id, user=user)
    m, y = budget_obj.month, budget_obj.year
    if request.method == 'POST':
        cat_name = budget_obj.category.category_name
        budget_obj.delete()
        messages.info(request, f'{cat_name} kategorisine ait aylık bütçe planı silindi.')
    return redirect(f'/butceler/?month={m}&year={y}')


# ============================================================================
# 6. CATEGORY MANAGEMENT VIEWS (Categories Table CRUD)
# ============================================================================

@login_required_custom
def categories_view(request):
    user = request.finance_user
    categories_qs = Category.objects.filter(user=user).annotate(
        tx_count=Count('transactions'),
        total_amount=Sum('transactions__amount')
    )

    income_cats = [c for c in categories_qs if c.type == 'Income']
    expense_cats = [c for c in categories_qs if c.type == 'Expense']

    context = {
        'active_page': 'categories',
        'income_cats': income_cats,
        'expense_cats': expense_cats,
    }
    return render(request, 'finance/categories.html', context)


@login_required_custom
def category_create_view(request):
    user = request.finance_user
    if request.method == 'POST':
        category_name = request.POST.get('category_name', '').strip()
        cat_type = request.POST.get('type', 'Expense')
        color = request.POST.get('color', '#6366f1')
        icon = request.POST.get('icon', 'fa-tag')

        if not category_name:
            messages.error(request, 'Lütfen kategori adını girin.')
        elif Category.objects.filter(user=user, category_name__iexact=category_name, type=cat_type).exists():
            messages.warning(request, 'Bu isimde bir kategori zaten mevcut.')
        else:
            Category.objects.create(
                user=user,
                category_name=category_name,
                type=cat_type if cat_type in ('Income', 'Expense') else 'Expense',
                color=color,
                icon=icon,
            )
            messages.success(request, f'"{category_name}" kategorisi eklendi.')
    return redirect('categories')


@login_required_custom
def category_edit_view(request, category_id: int):
    user = request.finance_user
    cat = get_object_or_404(Category, category_id=category_id, user=user)
    if request.method == 'POST':
        category_name = request.POST.get('category_name', '').strip()
        color = request.POST.get('color', cat.color)
        icon = request.POST.get('icon', cat.icon)
        if category_name:
            cat.category_name = category_name
            cat.color = color
            cat.icon = icon
            cat.save()
            messages.success(request, f'"{cat.category_name}" kategorisi güncellendi.')
    return redirect('categories')


@login_required_custom
def category_delete_view(request, category_id: int):
    user = request.finance_user
    cat = get_object_or_404(Category, category_id=category_id, user=user)
    if request.method == 'POST':
        if cat.transactions.exists():
            messages.warning(
                request,
                f'"{cat.category_name}" kategorisine bağlı {cat.transactions.count()} işlem bulunduğu için silinemedi. Önce işlemleri taşıyın veya silin.'
            )
        else:
            name = cat.category_name
            cat.delete()
            messages.info(request, f'"{name}" kategorisi silindi.')
    return redirect('categories')


# ============================================================================
# 7. ANALYTICS, REPORTS & DATABASE ARCHITECTURE VIEW
# ============================================================================

@login_required_custom
def reports_view(request):
    user = request.finance_user
    today = date.today()

    all_txs = Transaction.objects.filter(user=user).select_related('account', 'category')
    total_income_all = all_txs.filter(category__type='Income').aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    total_expense_all = all_txs.filter(category__type='Expense').aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

    # Category ranking (Expenses)
    cat_expenses = (
        all_txs.filter(category__type='Expense')
        .values('category__category_name', 'category__color', 'category__icon')
        .annotate(total=Sum('amount'), count=Count('transaction_id'))
        .order_by('-total')
    )
    cat_breakdown = []
    for item in cat_expenses:
        share = round(float((item['total'] / total_expense_all) * Decimal('100.0')), 1) if total_expense_all > 0 else 0.0
        cat_breakdown.append({
            **item,
            'share': share,
        })

    # Category ranking (Incomes)
    cat_incomes = (
        all_txs.filter(category__type='Income')
        .values('category__category_name', 'category__color', 'category__icon')
        .annotate(total=Sum('amount'), count=Count('transaction_id'))
        .order_by('-total')
    )

    # Daily spending trend for current month
    cur_month_txs = all_txs.filter(
        category__type='Expense',
        transaction_date__year=today.year,
        transaction_date__month=today.month
    )
    daily_map = {}
    for d in range(1, 29):
        daily_map[d] = 0.0
    for tx in cur_month_txs:
        day_key = tx.transaction_date.day
        daily_map[day_key] = daily_map.get(day_key, 0.0) + float(tx.amount)

    daily_labels = [f"{d} {MONTH_NAMES_TR[today.month][:3]}" for d in sorted(daily_map.keys())]
    daily_values = [daily_map[d] for d in sorted(daily_map.keys())]

    # Database schema live stats (5 Relational Tables from Proposal Section 3)
    db_tables_summary = [
        {
            'table_name': 'Users',
            'pk': 'UserID',
            'fk': '-',
            'fields': 'UserID (PK), FullName, Email, PasswordHash, CreatedAt',
            'record_count': User.objects.count(),
            'user_record_count': 1,
            'description': 'Sistem kullanıcılarının kimlik doğrulama ve profil bilgilerini saklar.',
        },
        {
            'table_name': 'Accounts',
            'pk': 'AccountID',
            'fk': 'UserID -> Users(UserID)',
            'fields': 'AccountID (PK), UserID (FK), AccountName, AccountType, InitialBalance, CurrentBalance, Currency',
            'record_count': Account.objects.count(),
            'user_record_count': Account.objects.filter(user=user).count(),
            'description': 'Kullanıcının sahip olduğu nakit, banka, kredi kartı ve birikim hesaplarını temsil eder.',
        },
        {
            'table_name': 'Categories',
            'pk': 'CategoryID',
            'fk': 'UserID -> Users(UserID)',
            'fields': 'CategoryID (PK), UserID (FK), CategoryName, Type (Income/Expense), Icon, Color',
            'record_count': Category.objects.count(),
            'user_record_count': Category.objects.filter(user=user).count(),
            'description': 'Gelir ve gider işlemlerinin yapılandırılmış şekilde sınıflandırılmasını sağlar.',
        },
        {
            'table_name': 'Transactions',
            'pk': 'TransactionID',
            'fk': 'UserID -> Users, AccountID -> Accounts, CategoryID -> Categories',
            'fields': 'TransactionID (PK), UserID (FK), AccountID (FK), CategoryID (FK), Amount, TransactionDate, Note',
            'record_count': Transaction.objects.count(),
            'user_record_count': Transaction.objects.filter(user=user).count(),
            'description': 'Her bir finansal gelir ve gider hareketini tarih, tutar ve hesap ilişkisiyle kaydeder.',
        },
        {
            'table_name': 'Budgets',
            'pk': 'BudgetID',
            'fk': 'UserID -> Users(UserID), CategoryID -> Categories(CategoryID)',
            'fields': 'BudgetID (PK), UserID (FK), CategoryID (FK), MonthlyLimit, Month, Year',
            'record_count': Budget.objects.count(),
            'user_record_count': Budget.objects.filter(user=user).count(),
            'description': 'Belirli gider kategorileri için aylık harcama limitlerini ve uyarı eşiklerini tutar.',
        },
        {
            'table_name': 'SavingsGoals',
            'pk': 'GoalID',
            'fk': 'UserID -> Users(UserID)',
            'fields': 'GoalID (PK), UserID (FK), GoalName, TargetAmount, CurrentAmount, TargetDate, Icon, Color',
            'record_count': SavingsGoal.objects.count(),
            'user_record_count': SavingsGoal.objects.filter(user=user).count(),
            'description': 'Kullanıcının tasarruf hedeflerini (Birikim Kumbarası) ve hedef ilerleme durumunu saklar.',
        },
        {
            'table_name': 'RecurringTransactions',
            'pk': 'RecurringID',
            'fk': 'UserID -> Users, AccountID -> Accounts, CategoryID -> Categories',
            'fields': 'RecurringID (PK), UserID (FK), AccountID (FK), CategoryID (FK), Title, Amount, DayOfMonth',
            'record_count': RecurringTransaction.objects.count(),
            'user_record_count': RecurringTransaction.objects.filter(user=user).count(),
            'description': 'Her ay düzenli tekrarlanan sabit gelir/gider ve abonelik şablonlarını tutar.',
        },
    ]

    context = {
        'active_page': 'reports',
        'total_income_all': total_income_all,
        'total_expense_all': total_expense_all,
        'net_all': total_income_all - total_expense_all,
        'tx_total_count': all_txs.count(),
        'cat_breakdown': cat_breakdown,
        'cat_incomes': cat_incomes,
        'daily_labels_json': json.dumps(daily_labels, ensure_ascii=False),
        'daily_values_json': json.dumps(daily_values),
        'db_tables_summary': db_tables_summary,
        'current_month_name': MONTH_NAMES_TR[today.month],
        'current_year': today.year,
    }
    return render(request, 'finance/reports.html', context)


# ============================================================================
# 8. USER PROFILE & SETTINGS VIEW
# ============================================================================

@login_required_custom
def profile_view(request):
    user = request.finance_user
    if request.method == 'POST':
        action = request.POST.get('action', 'update_profile')
        if action == 'update_profile':
            full_name = request.POST.get('full_name', '').strip()
            email = request.POST.get('email', '').strip().lower()
            if not full_name or not email:
                messages.error(request, 'Ad Soyad ve E-posta alanları boş bırakılamaz.')
            elif User.objects.filter(email=email).exclude(user_id=user.user_id).exists():
                messages.error(request, 'Bu e-posta adresi başka bir kullanıcı tarafından kullanılıyor.')
            else:
                user.full_name = full_name
                user.email = email
                user.save()
                messages.success(request, 'Profil bilgileriniz başarıyla güncellendi.')

        elif action == 'change_password':
            current_pw = request.POST.get('current_password', '')
            new_pw = request.POST.get('new_password', '')
            confirm_pw = request.POST.get('confirm_password', '')

            if not user.verify_password(current_pw):
                messages.error(request, 'Mevcut şifrenizi hatalı girdiniz.')
            elif len(new_pw) < 6:
                messages.error(request, 'Yeni şifreniz en az 6 karakter olmalıdır.')
            elif new_pw != confirm_pw:
                messages.error(request, 'Yeni şifreler birbiriyle eşleşmiyor.')
            else:
                user.set_password(new_pw)
                user.save()
                messages.success(request, 'Şifreniz güvenli bir şekilde değiştirildi.')

        return redirect('profile')

    context = {
        'active_page': 'profile',
        'accounts_count': user.accounts.count(),
        'categories_count': user.categories.count(),
        'transactions_count': user.transactions.count(),
        'budgets_count': user.budgets.count(),
    }
    return render(request, 'finance/profile.html', context)


# ============================================================================
# 9. SAVINGS GOALS (Tasarruf Hedefleri / Birikim Kumbarası) VIEWS
# ============================================================================

@login_required_custom
def goals_view(request):
    user = request.finance_user
    goals = SavingsGoal.objects.filter(user=user)
    accounts = Account.objects.filter(user=user)

    total_target = goals.aggregate(total=Sum('target_amount'))['total'] or Decimal('0.00')
    total_saved = goals.aggregate(total=Sum('current_amount'))['total'] or Decimal('0.00')
    overall_goal_pct = round(float((total_saved / total_target) * Decimal('100.0')), 1) if total_target > 0 else 0.0

    context = {
        'active_page': 'goals',
        'goals': goals,
        'accounts': accounts,
        'total_target': total_target,
        'total_saved': total_saved,
        'total_remaining': max(total_target - total_saved, Decimal('0.00')),
        'overall_goal_pct': overall_goal_pct,
    }
    return render(request, 'finance/goals.html', context)


@login_required_custom
def goal_create_view(request):
    user = request.finance_user
    if request.method == 'POST':
        goal_name = request.POST.get('goal_name', '').strip()
        target_amount = parse_decimal(request.POST.get('target_amount'))
        current_amount = parse_decimal(request.POST.get('current_amount', '0'))
        target_date = request.POST.get('target_date') or None
        color = request.POST.get('color', '#10b981')
        icon = request.POST.get('icon', 'fa-piggy-bank')

        if not goal_name or target_amount <= Decimal('0.00'):
            messages.error(request, 'Lütfen geçerli bir hedef adı ve hedef tutar girin.')
        else:
            SavingsGoal.objects.create(
                user=user,
                goal_name=goal_name,
                target_amount=target_amount,
                current_amount=current_amount,
                target_date=target_date,
                color=color,
                icon=icon,
            )
            sym = get_active_currency_symbol()
            messages.success(request, f'🎯 "{goal_name}" birikim kumbarası ({target_amount:,.2f} {sym}) oluşturuldu!')
    return redirect(request.POST.get('next', 'goals'))


@login_required_custom
def goal_add_funds_view(request, goal_id: int):
    user = request.finance_user
    goal = get_object_or_404(SavingsGoal, goal_id=goal_id, user=user)
    if request.method == 'POST':
        amount = parse_decimal(request.POST.get('amount'))
        from_account_id = request.POST.get('from_account_id', '').strip()
        sym = get_active_currency_symbol()

        if amount <= Decimal('0.00'):
            messages.error(request, 'Eklenecek birikim tutarı 0,00 değerinden büyük olmalıdır.')
        else:
            with db_transaction.atomic():
                goal.current_amount += amount
                goal.save(update_fields=['current_amount'])

                # Optionally transfer from a selected wallet without counting as an expense
                if from_account_id.isdigit():
                    acc = Account.objects.filter(user=user, account_id=int(from_account_id)).first()
                    if acc:
                        acc.initial_balance -= amount
                        acc.save(update_fields=['initial_balance'])
                        acc.recalculate_balance()

            if goal.is_completed:
                messages.success(
                    request,
                    f'🎉 Tebrikler! "{goal.goal_name}" kumbarasına {amount:,.2f} {sym} eklendi ve hedefinizin %100\'üne ulaştınız!'
                )
            else:
                messages.success(
                    request,
                    f'🐷 "{goal.goal_name}" kumbarasına +{amount:,.2f} {sym} eklendi! Yeni ilerleme: %{goal.percentage}'
                )
    return redirect(request.POST.get('next', 'goals'))


@login_required_custom
def goal_delete_view(request, goal_id: int):
    user = request.finance_user
    goal = get_object_or_404(SavingsGoal, goal_id=goal_id, user=user)
    if request.method == 'POST':
        name = goal.goal_name
        goal.delete()
        messages.info(request, f'"{name}" tasarruf hedefi silindi.')
    return redirect(request.POST.get('next', 'goals'))


# ============================================================================
# 10. RECURRING TRANSACTIONS / SUBSCRIPTIONS (Sabit İşlemler & Abonelikler)
# ============================================================================

@login_required_custom
def recurring_view(request):
    user = request.finance_user
    today = date.today()
    cur_month, cur_year = today.month, today.year

    items_qs = RecurringTransaction.objects.filter(user=user).select_related('account', 'category')
    recurring_list = []
    monthly_fixed_income = Decimal('0.00')
    monthly_fixed_expense = Decimal('0.00')
    pending_count = 0

    for item in items_qs:
        processed = item.is_processed_for(cur_month, cur_year)
        if not processed:
            pending_count += 1
        if item.category.type == 'Income':
            monthly_fixed_income += item.amount
        else:
            monthly_fixed_expense += item.amount
        recurring_list.append({
            'item': item,
            'is_processed': processed,
        })

    accounts = Account.objects.filter(user=user)
    categories = Category.objects.filter(user=user)
    income_categories = categories.filter(type='Income')
    expense_categories = categories.filter(type='Expense')

    context = {
        'active_page': 'recurring',
        'recurring_list': recurring_list,
        'monthly_fixed_income': monthly_fixed_income,
        'monthly_fixed_expense': monthly_fixed_expense,
        'pending_count': pending_count,
        'current_month_name': MONTH_NAMES_TR[cur_month],
        'current_year': cur_year,
        'accounts': accounts,
        'income_categories': income_categories,
        'expense_categories': expense_categories,
    }
    return render(request, 'finance/recurring.html', context)


@login_required_custom
def recurring_create_view(request):
    user = request.finance_user
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        account_id = request.POST.get('account_id')
        category_id = request.POST.get('category_id')
        amount = parse_decimal(request.POST.get('amount'))
        day_of_month = int(request.POST.get('day_of_month', 1))
        day_of_month = max(1, min(day_of_month, 28))

        account = Account.objects.filter(user=user, account_id=account_id).first()
        category = Category.objects.filter(user=user, category_id=category_id).first()

        if not title or not account or not category or amount <= Decimal('0.00'):
            messages.error(request, 'Lütfen tüm sabit işlem / abonelik bilgilerini eksiksiz doldurun.')
        else:
            RecurringTransaction.objects.create(
                user=user,
                account=account,
                category=category,
                title=title,
                amount=amount,
                day_of_month=day_of_month,
            )
            sym = get_active_currency_symbol()
            messages.success(request, f'🔄 "{title}" ({amount:,.2f} {sym}) sabit işlemler listesine eklendi.')
    return redirect(request.POST.get('next', 'recurring'))


@login_required_custom
def recurring_apply_view(request, recurring_id: int):
    """One-click 'Bu Aya İşle' action: records the recurring transaction for the current month."""
    user = request.finance_user
    rec = get_object_or_404(RecurringTransaction, recurring_id=recurring_id, user=user)
    today = date.today()
    target_month = int(request.POST.get('month', today.month))
    target_year = int(request.POST.get('year', today.year))

    if request.method == 'POST':
        safe_day = min(rec.day_of_month, 28)
        tx_date = date(target_year, target_month, safe_day)
        with db_transaction.atomic():
            Transaction.objects.create(
                user=user,
                account=rec.account,
                category=rec.category,
                amount=rec.amount,
                transaction_date=tx_date,
                note=f"{rec.title} (Sabit İşlem / Abonelik)",
            )
            rec.account.recalculate_balance()
            rec.last_processed_month = target_month
            rec.last_processed_year = target_year
            rec.save(update_fields=['last_processed_month', 'last_processed_year'])

        sym = get_active_currency_symbol()
        messages.success(
            request,
            f'✅ "{rec.title}" ({rec.amount:,.2f} {sym}) {MONTH_NAMES_TR.get(target_month)} {target_year} dönemine işlendi ve {rec.account.account_name} bakiyesi güncellendi!'
        )
        _check_and_emit_budget_toast(request, user, rec.category, tx_date)

    return redirect(request.POST.get('next', 'recurring'))


@login_required_custom
def recurring_apply_all_view(request):
    """Processes all pending recurring transactions for the current month in one click."""
    user = request.finance_user
    today = date.today()
    cur_month, cur_year = today.month, today.year

    if request.method == 'POST':
        pending_items = [
            r for r in RecurringTransaction.objects.filter(user=user, is_active=True).select_related('account', 'category')
            if not r.is_processed_for(cur_month, cur_year)
        ]
        if not pending_items:
            messages.info(request, 'Bu ay için bekleyen sabit işlem veya abonelik bulunmuyor.')
        else:
            count = 0
            with db_transaction.atomic():
                for rec in pending_items:
                    safe_day = min(rec.day_of_month, 28)
                    tx_date = date(cur_year, cur_month, safe_day)
                    Transaction.objects.create(
                        user=user,
                        account=rec.account,
                        category=rec.category,
                        amount=rec.amount,
                        transaction_date=tx_date,
                        note=f"{rec.title} (Sabit İşlem / Abonelik)",
                    )
                    rec.account.recalculate_balance()
                    rec.last_processed_month = cur_month
                    rec.last_processed_year = cur_year
                    rec.save(update_fields=['last_processed_month', 'last_processed_year'])
                    _check_and_emit_budget_toast(request, user, rec.category, tx_date)
                    count += 1
            messages.success(request, f'🚀 Bekleyen {count} adet sabit işlem bu aya başarıyla işlendi!')
    return redirect(request.POST.get('next', 'recurring'))


@login_required_custom
def recurring_delete_view(request, recurring_id: int):
    user = request.finance_user
    rec = get_object_or_404(RecurringTransaction, recurring_id=recurring_id, user=user)
    if request.method == 'POST':
        title = rec.title
        rec.delete()
        messages.info(request, f'"{title}" sabit işlemi silindi.')
    return redirect(request.POST.get('next', 'recurring'))


# ============================================================================
# 11. INTERACTIVE EXPENSE & BILL CALENDAR VIEW (Harcama ve Ödeme Takvimi)
# ============================================================================

@login_required_custom
def calendar_view(request):
    user = request.finance_user
    today = date.today()
    selected_month = int(request.GET.get('month', today.month))
    selected_year = int(request.GET.get('year', today.year))
    if selected_month < 1 or selected_month > 12:
        selected_month = today.month

    month_txs = Transaction.objects.filter(
        user=user,
        transaction_date__year=selected_year,
        transaction_date__month=selected_month
    ).select_related('account', 'category').order_by('transaction_date', '-transaction_id')

    tx_by_day = {}
    for tx in month_txs:
        d = tx.transaction_date.day
        tx_by_day.setdefault(d, []).append(tx)

    recurring_items = RecurringTransaction.objects.filter(
        user=user, is_active=True
    ).select_related('account', 'category')
    rec_by_day = {}
    for rec in recurring_items:
        rec_by_day.setdefault(rec.day_of_month, []).append({
            'item': rec,
            'is_processed': rec.is_processed_for(selected_month, selected_year),
        })

    cal = calendar.Calendar(firstweekday=0)  # Pazartesi başlangıçlı
    month_days_matrix = cal.monthdayscalendar(selected_year, selected_month)

    calendar_weeks = []
    active_spending_days = 0
    highest_spending_day = {'day': None, 'amount': Decimal('0.00')}

    for week in month_days_matrix:
        week_cells = []
        for day_num in week:
            if day_num == 0:
                week_cells.append({'day': 0})
            else:
                day_txs = tx_by_day.get(day_num, [])
                day_recs = rec_by_day.get(day_num, [])
                inc_sum = sum((t.amount for t in day_txs if t.category.type == 'Income'), Decimal('0.00'))
                exp_sum = sum((t.amount for t in day_txs if t.category.type == 'Expense'), Decimal('0.00'))
                if exp_sum > Decimal('0.00'):
                    active_spending_days += 1
                    if exp_sum > highest_spending_day['amount']:
                        highest_spending_day = {'day': day_num, 'amount': exp_sum}

                is_today = (day_num == today.day and selected_month == today.month and selected_year == today.year)
                date_iso = date(selected_year, selected_month, day_num).isoformat()

                week_cells.append({
                    'day': day_num,
                    'date_iso': date_iso,
                    'is_today': is_today,
                    'transactions': day_txs,
                    'recurring_list': day_recs,
                    'income_sum': inc_sum,
                    'expense_sum': exp_sum,
                    'is_cc_statement_day': (day_num == 25),
                    'is_cc_due_day': (day_num == 5),
                })
        calendar_weeks.append(week_cells)

    monthly_income = month_txs.filter(category__type='Income').aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    monthly_expense = month_txs.filter(category__type='Expense').aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    payment_reminders = get_upcoming_payments_and_reminders(user=user, ref_date=today)

    accounts = Account.objects.filter(user=user)
    categories = Category.objects.filter(user=user)
    income_categories = categories.filter(type='Income')
    expense_categories = categories.filter(type='Expense')

    context = {
        'active_page': 'calendar',
        'selected_month': selected_month,
        'selected_year': selected_year,
        'selected_month_name': MONTH_NAMES_TR.get(selected_month, ''),
        'months_list': [(k, v) for k, v in MONTH_NAMES_TR.items()],
        'years_list': [today.year - 1, today.year, today.year + 1],
        'calendar_weeks': calendar_weeks,
        'monthly_income': monthly_income,
        'monthly_expense': monthly_expense,
        'active_spending_days': active_spending_days,
        'highest_spending_day': highest_spending_day,
        'payment_reminders': payment_reminders,
        'accounts': accounts,
        'income_categories': income_categories,
        'expense_categories': expense_categories,
    }
    return render(request, 'finance/calendar.html', context)


# ============================================================================
# 12. ETHICAL PRIVACY ACTIONS (Data Export & One-Click Account Deletion)
#     & TRUSTWORTHY ENGINEERING DEFENSE CENTER (Section 2.1, 2.2, 2.3)
# ============================================================================

@login_required_custom
def export_my_data_json_view(request):
    """
    GDPR / KVKK Data Portability Export (Section 2.3 — Ethics & Privacy).
    Exports all personal records in clean JSON format while strictly excluding PasswordHash.
    """
    user = request.finance_user
    payload = {
        'exported_at': datetime.now().isoformat(),
        'user_profile': {
            'user_id': user.user_id,
            'full_name': user.full_name,
            'email': user.email,
            'consent_accepted': user.consent_accepted,
            'password_hash_algorithm': user.hash_algorithm_label,
            'created_at': user.created_at.isoformat(),
        },
        'accounts': list(user.accounts.values(
            'account_id', 'account_name', 'account_type', 'initial_balance', 'current_balance', 'currency'
        )),
        'categories': list(user.categories.values('category_id', 'category_name', 'type')),
        'transactions': list(user.transactions.values(
            'transaction_id', 'account_id', 'category_id', 'amount', 'transaction_date', 'note'
        )),
        'budgets': list(user.budgets.values('budget_id', 'category_id', 'monthly_limit', 'month', 'year')),
        'savings_goals': list(user.savings_goals.values(
            'goal_id', 'goal_name', 'target_amount', 'current_amount', 'target_date'
        )),
        'recurring_transactions': list(user.recurring_transactions.values(
            'recurring_id', 'title', 'amount', 'day_of_month', 'is_active'
        )),
    }
    response = HttpResponse(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        content_type='application/json; charset=utf-8',
    )
    response['Content-Disposition'] = f'attachment; filename="finanstakip_verilerim_{date.today().isoformat()}.json"'
    logger.info('USER_DATA_EXPORTED_JSON | user=%s', mask_email(user.email))
    return response


@login_required_custom
def delete_my_account_view(request):
    """
    Straightforward, zero-dark-pattern permanent account and cascading data deletion (Section 2.3).
    """
    user = request.finance_user
    if request.method == 'POST':
        confirm_word = request.POST.get('confirm_delete', '').strip().upper()
        if confirm_word != 'SIL':
            messages.error(request, 'Kalıcı silme işlemini onaylamak için kutucuğa SIL yazmalısınız.')
            return redirect('profile')
        try:
            masked = mask_email(user.email)
            with db_transaction.atomic():
                user.delete()  # Cascades across Accounts, Categories, Transactions, Budgets, Goals, Recurring
            request.session.flush()
            logger.info('USER_ACCOUNT_PERMANENTLY_DELETED | user=%s', masked)
            messages.info(request, 'Hesabınız ve ilişkili tüm finansal verileriniz kalıcı olarak silindi.')
            return redirect('landing')
        except DatabaseError as exc:
            logger.error('ACCOUNT_DELETE_ROLLBACK | user=%s | error=%s', mask_email(user.email), type(exc).__name__)
            messages.error(request, 'Hesap silme işlemi sırasında bir hata oluştu ve işlem geri alındı.')
    return redirect('profile')


@login_required_custom
def security_center_view(request):
    """
    Interactive Trustworthy Engineering Defense Center (Section 2.1, 2.2, 2.3).
    Displays live Argon2id verification, Secrets Isolation status, PII-masked logs,
    live Exchange Rate Graceful Degradation check, and interactive SQLi/XSS & Rollback test tools.
    """
    user = request.finance_user
    simulate_api_fail = request.GET.get('simulate_api_fail') == '1'
    exchange_info = get_exchange_rates(simulate_failure=simulate_api_fail, force_refresh=simulate_api_fail)

    log_path = settings.BASE_DIR / 'logs' / 'app_security_safety.log'
    recent_logs = []
    if log_path.exists():
        lines = log_path.read_text(encoding='utf-8', errors='ignore').splitlines()
        recent_logs = lines[-12:][::-1]

    accounts = Account.objects.filter(user=user)
    context = {
        'active_page': 'security_center',
        'exchange_info': exchange_info,
        'recent_logs': recent_logs,
        'accounts': accounts,
        'env_file_exists': (settings.BASE_DIR / '.env').exists(),
        'env_example_exists': (settings.BASE_DIR / '.env.example').exists(),
        'primary_hasher': settings.PASSWORD_HASHERS[0].split('.')[-1],
        'masked_user_email': mask_email(user.email),
    }
    return render(request, 'finance/security_center.html', context)


# ============================================================================
# 13. REST JSON API v1 ENDPOINTS (Documented in Technical Report Section 3)
# ============================================================================

@require_http_methods(["GET"])
def api_health_view(request):
    """Public health & architecture verification endpoint."""
    return JsonResponse({
        'status': 'healthy',
        'service': 'FinansTakip Personal Finance API v1',
        'security': {
            'password_hasher': settings.PASSWORD_HASHERS[0].split('.')[-1],
            'secrets_isolated': True,
            'sqli_xss_guard': 'active',
        },
        'database_tables': 7,
    })


@require_http_methods(["GET"])
def api_exchange_rates_view(request):
    """
    Returns live TRY/USD/EUR exchange rates with graceful degradation fallback.
    Supports ?simulate_failure=1 for controlled fault-injection testing.
    """
    sim = request.GET.get('simulate_failure') in ('1', 'true', 'yes')
    result = get_exchange_rates(simulate_failure=sim, force_refresh=sim)
    return JsonResponse(result, status=200)


@require_http_methods(["GET"])
def api_summary_view(request):
    """Authenticated JSON summary of user balances, monthly totals, and 0-100 health score."""
    user = get_current_user(request)
    if not user:
        return JsonResponse({'error': 'Authentication required'}, status=401)

    today = date.today()
    accounts = Account.objects.filter(user=user)
    total_balance = accounts.aggregate(total=Sum('current_balance'))['total'] or Decimal('0.00')
    month_txs = Transaction.objects.filter(
        user=user,
        transaction_date__year=today.year,
        transaction_date__month=today.month,
    )
    monthly_income = month_txs.filter(category__type='Income').aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    monthly_expense = month_txs.filter(category__type='Expense').aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

    budgets_qs = Budget.objects.filter(user=user, month=today.month, year=today.year).select_related('category')
    budget_cards = [{'budget': b, **b.get_status_info()} for b in budgets_qs]
    health = calculate_financial_health(user, monthly_income, monthly_expense, budget_cards, user.savings_goals.all())

    return JsonResponse({
        'user_masked': mask_email(user.email),
        'total_balance': float(total_balance),
        'monthly_income': float(monthly_income),
        'monthly_expense': float(monthly_expense),
        'financial_health_score': health['score'],
        'confidence_level': health['confidence_level'],
        'accounts_count': accounts.count(),
    })


@require_http_methods(["GET", "POST"])
def api_transactions_view(request):
    """
    Authenticated REST API for listing and creating transactions with strict SQLi/XSS
    validation and ACID rollback containment on injected/upstream database failures.
    """
    user = get_current_user(request)
    if not user:
        return JsonResponse({'error': 'Authentication required'}, status=401)

    if request.method == 'GET':
        txs = Transaction.objects.filter(user=user).select_related('account', 'category')[:50]
        data = [
            {
                'transaction_id': t.transaction_id,
                'date': t.transaction_date.isoformat(),
                'account': t.account.account_name,
                'category': t.category.category_name,
                'type': t.category.type,
                'amount': float(t.amount),
                'note': t.note,
            }
            for t in txs
        ]
        return JsonResponse({'count': len(data), 'results': data})

    # POST: create transaction via JSON payload
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, json.JSONDecodeError):
        return JsonResponse({'error': 'Malformed JSON payload rejected safely.'}, status=400)

    try:
        note = validate_and_sanitize_text(payload.get('note', ''), 'note', max_length=255, allow_empty=True)
    except SecurityValidationError as sec_err:
        return JsonResponse({
            'error': sec_err.user_message,
            'blocked_attack_type': sec_err.attack_type,
        }, status=400)

    account = Account.objects.filter(user=user, account_id=payload.get('account_id')).first()
    category = Category.objects.filter(user=user, category_id=payload.get('category_id')).first()
    amount = parse_decimal(payload.get('amount'))
    tx_date_str = payload.get('transaction_date') or date.today().isoformat()
    simulate_fault = bool(payload.get('simulate_fault')) or request.headers.get('X-Simulate-DB-Fault') == 'true'

    if not account or not category or amount <= Decimal('0.00'):
        return JsonResponse({'error': 'Valid account_id, category_id, and positive amount are required.'}, status=400)

    try:
        with db_transaction.atomic():
            tx = Transaction.objects.create(
                user=user,
                account=account,
                category=category,
                amount=amount,
                transaction_date=tx_date_str,
                note=note or f"{category.category_name} API işlemi",
            )
            if simulate_fault:
                raise DatabaseError('Controlled API mid-transaction DB fault injected')
            account.recalculate_balance()

        return JsonResponse({
            'status': 'created',
            'transaction_id': tx.transaction_id,
            'updated_balance': float(account.current_balance),
        }, status=201)
    except (DatabaseError, IntegrityError, ValueError) as exc:
        logger.error(
            'API_TRANSACTION_ROLLBACK | user=%s | error_type=%s',
            mask_email(user.email),
            type(exc).__name__,
        )
        return JsonResponse({
            'status': 'rolled_back',
            'error': 'A database error occurred; transaction was cleanly rolled back with zero partial data persisted.',
        }, status=503)


@login_required_custom
def live_database_view(request):
    """
    Real-Time Live Database Table Inspector (/canli-veritabani/).
    Displays all 7 relational tables with automatic 2-second live synchronization
    so any change made in another tab updates rows & counts instantaneously without F5.
    """
    db_engine_raw = settings.DATABASES['default']['ENGINE']
    db_engine_label = 'PostgreSQL (Cloud)' if 'postgresql' in db_engine_raw else 'SQLite 3 (RDBMS)'
    context = {
        'active_page': 'live_database',
        'db_engine_label': db_engine_label,
    }
    return render(request, 'finance/live_database.html', context)


@require_http_methods(["GET"])
def api_live_tables_view(request):
    """
    Real-Time Live Database Sync Endpoint (/api/v1/live-tables/).
    Works seamlessly on Render.com WSGI (Gunicorn) without blocking workers.
    Supports ?meta_only=1 for ultra-lightweight cross-tab change detection.
    """
    user = get_current_user(request)
    if not user:
        return JsonResponse({'error': 'Authentication required'}, status=401)

    meta_only = request.GET.get('meta_only') in ('1', 'true', 'yes')
    db_engine_raw = settings.DATABASES['default']['ENGINE']
    db_engine_label = 'PostgreSQL (Cloud)' if 'postgresql' in db_engine_raw else 'SQLite 3 (RDBMS)'

    accounts_qs = Account.objects.filter(user=user).order_by('account_id')
    categories_qs = Category.objects.filter(user=user).order_by('type', 'category_id')
    txs_qs = Transaction.objects.filter(user=user).select_related('account', 'category').order_by('-transaction_id')
    budgets_qs = Budget.objects.filter(user=user).select_related('category').order_by('-year', '-month', 'budget_id')
    goals_qs = SavingsGoal.objects.filter(user=user).order_by('-goal_id')
    recurring_qs = RecurringTransaction.objects.filter(user=user).select_related('account', 'category').order_by('day_of_month', 'recurring_id')

    counts = {
        'Users': User.objects.count(),
        'Accounts': accounts_qs.count(),
        'Categories': categories_qs.count(),
        'Transactions': txs_qs.count(),
        'Budgets': budgets_qs.count(),
        'SavingsGoals': goals_qs.count(),
        'RecurringTransactions': recurring_qs.count(),
    }

    total_balance = accounts_qs.aggregate(total=Sum('current_balance'))['total'] or Decimal('0.00')
    tx_sum = txs_qs.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    latest_tx_id = txs_qs.values_list('transaction_id', flat=True).first() or 0
    goals_saved_sum = goals_qs.aggregate(total=Sum('current_amount'))['total'] or Decimal('0.00')
    budget_limit_sum = budgets_qs.aggregate(total=Sum('monthly_limit'))['total'] or Decimal('0.00')

    rev_source = (
        f"{counts}|{total_balance}|{tx_sum}|{latest_tx_id}|{goals_saved_sum}|{budget_limit_sum}|"
        f"{user.full_name}|{user.email}|{get_active_currency_symbol()}"
    )
    revision_hash = hashlib.sha256(rev_source.encode('utf-8')).hexdigest()[:16]

    payload = {
        'status': 'synced',
        'db_engine': db_engine_label,
        'currency_symbol': get_active_currency_symbol(),
        'server_time': datetime.now().strftime('%H:%M:%S'),
        'revision_hash': revision_hash,
        'counts': counts,
        'total_balance': float(total_balance),
    }

    if meta_only:
        return JsonResponse(payload)

    payload['tables'] = {
        'Transactions': [
            {
                'TransactionID': t.transaction_id,
                'TransactionDate': t.transaction_date.strftime('%d.%m.%Y'),
                'Account': t.account.account_name,
                'Category': t.category.category_name,
                'Type': t.category.type_display_tr,
                'Amount': float(t.amount),
                'Note': t.note,
            }
            for t in txs_qs[:100]
        ],
        'Accounts': [
            {
                'AccountID': a.account_id,
                'AccountName': a.account_name,
                'AccountType': a.account_type,
                'InitialBalance': float(a.initial_balance),
                'CurrentBalance': float(a.current_balance),
                'Currency': a.currency,
            }
            for a in accounts_qs
        ],
        'Budgets': [
            {
                'BudgetID': b.budget_id,
                'Category': b.category.category_name,
                'Period': f'{b.month_name_tr} {b.year}',
                'MonthlyLimit': float(b.monthly_limit),
                'Spent': float(b.get_status_info()['spent']),
                'UsagePct': b.get_status_info()['percentage'],
                'Status': b.get_status_info()['badge_text'],
            }
            for b in budgets_qs
        ],
        'Categories': [
            {
                'CategoryID': c.category_id,
                'CategoryName': c.category_name,
                'Type': c.type_display_tr,
                'Color': c.color,
                'Icon': c.icon,
            }
            for c in categories_qs
        ],
        'SavingsGoals': [
            {
                'GoalID': g.goal_id,
                'GoalName': g.goal_name,
                'CurrentAmount': float(g.current_amount),
                'TargetAmount': float(g.target_amount),
                'Percentage': g.percentage,
                'TargetDate': g.target_date.strftime('%d.%m.%Y') if g.target_date else '-',
            }
            for g in goals_qs
        ],
        'RecurringTransactions': [
            {
                'RecurringID': r.recurring_id,
                'Title': r.title,
                'Account': r.account.account_name,
                'Category': r.category.category_name,
                'Amount': float(r.amount),
                'DayOfMonth': f'Her ayın {r.day_of_month}. günü',
                'Status': 'Aktif' if r.is_active else 'Pasif',
            }
            for r in recurring_qs
        ],
        'Users': [
            {
                'UserID': user.user_id,
                'FullName': user.full_name,
                'Email': user.email,
                'PasswordHash': user.hash_algorithm_label,
                'ConsentAccepted': 'Onaylandı (Opt-In)' if user.consent_accepted else 'Bekliyor',
                'CreatedAt': user.created_at.strftime('%d.%m.%Y %H:%M'),
            }
        ],
    }

    response = JsonResponse(payload)
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return response
