"""
Business Logic & Seed Service for Personal Finance and Expense Tracking Application.
Handles default category creation for new users and realistic demo dataset population.
"""

from datetime import date, timedelta
from decimal import Decimal
from django.db.models import Sum
from .models import User, Account, Category, Transaction, Budget, SavingsGoal, RecurringTransaction


DEFAULT_CATEGORIES = [
    # Gelir (Income) Kategorileri
    {'name': 'Maaş / Ücret', 'type': 'Income', 'icon': 'fa-briefcase', 'color': '#10b981'},
    {'name': 'KYK Burs / Harçlık', 'type': 'Income', 'icon': 'fa-graduation-cap', 'color': '#059669'},
    {'name': 'Freelance & Proje Geliri', 'type': 'Income', 'icon': 'fa-laptop-code', 'color': '#14b8a6'},
    {'name': 'Yatırım & Temettü Geliri', 'type': 'Income', 'icon': 'fa-chart-line', 'color': '#0d9488'},
    {'name': 'Diğer Gelirler', 'type': 'Income', 'icon': 'fa-hand-holding-dollar', 'color': '#34d399'},
    # Gider (Expense) Kategorileri
    {'name': 'Market & Gıda', 'type': 'Expense', 'icon': 'fa-basket-shopping', 'color': '#f59e0b'},
    {'name': 'Kira & Yurt / Aidat', 'type': 'Expense', 'icon': 'fa-house', 'color': '#ef4444'},
    {'name': 'Faturalar & İletişim', 'type': 'Expense', 'icon': 'fa-bolt', 'color': '#3b82f6'},
    {'name': 'Ulaşım & Yakıt', 'type': 'Expense', 'icon': 'fa-bus', 'color': '#6366f1'},
    {'name': 'Restoran & Kafe', 'type': 'Expense', 'icon': 'fa-mug-hot', 'color': '#ec4899'},
    {'name': 'Eğitim & Kitap / Kırtasiye', 'type': 'Expense', 'icon': 'fa-book-open', 'color': '#8b5cf6'},
    {'name': 'Eğlence & Dijital Abonelik', 'type': 'Expense', 'icon': 'fa-film', 'color': '#06b6d4'},
    {'name': 'Giyim & Kişisel Bakım', 'type': 'Expense', 'icon': 'fa-shirt', 'color': '#f97316'},
    {'name': 'Sağlık & Eczane', 'type': 'Expense', 'icon': 'fa-heart-pulse', 'color': '#e11d48'},
]


def setup_new_user_defaults(user: User) -> None:
    """
    Creates default Turkish income/expense categories and a starter wallet for a new user.
    """
    if not user.categories.exists():
        for cat in DEFAULT_CATEGORIES:
            Category.objects.create(
                user=user,
                category_name=cat['name'],
                type=cat['type'],
                icon=cat['icon'],
                color=cat['color'],
            )

    if not user.accounts.exists():
        Account.objects.create(
            user=user,
            account_name='Nakit Cüzdan',
            account_type='Nakit',
            initial_balance=Decimal('1500.00'),
            current_balance=Decimal('1500.00'),
            currency='TRY',
            color='#10b981',
            icon='fa-wallet',
        )
        Account.objects.create(
            user=user,
            account_name='Vadesiz Banka Hesabı',
            account_type='Banka Hesabı',
            initial_balance=Decimal('5000.00'),
            current_balance=Decimal('5000.00'),
            currency='TRY',
            color='#2563eb',
            icon='fa-building-columns',
        )


def ensure_demo_user_seeded() -> User:
    """
    Creates or refreshes the demo account (Demo Kullanıcı - admin@finanstakip.xyz / demo1234)
    with rich 6-month transactions, multiple accounts, categories, and monthly budgets.
    """
    email = 'admin@finanstakip.xyz'
    old_user = User.objects.filter(email='emir@sbtu.edu.tr').first()
    if old_user:
        if not User.objects.filter(email=email).exists():
            old_user.full_name = 'Demo Kullanıcı'
            old_user.email = email
            old_user.save(update_fields=['full_name', 'email'])
        else:
            old_user.delete()

    user = User.objects.filter(email=email).first()
    if not user:
        user = User(full_name='Demo Kullanıcı', email=email, consent_accepted=True)
        user.set_password('demo1234')
        user.save()
    else:
        changed_fields = []
        if user.full_name != 'Demo Kullanıcı':
            user.full_name = 'Demo Kullanıcı'
            changed_fields.append('full_name')
        if not user.consent_accepted:
            user.consent_accepted = True
            changed_fields.append('consent_accepted')
        if not user.password_hash.startswith('argon2'):
            user.set_password('demo1234')
            changed_fields.append('password_hash')
        if changed_fields:
            user.save(update_fields=changed_fields)

    # Create categories if missing
    cat_map = {}
    for cat in DEFAULT_CATEGORIES:
        obj, _ = Category.objects.get_or_create(
            user=user,
            category_name=cat['name'],
            defaults={
                'type': cat['type'],
                'icon': cat['icon'],
                'color': cat['color'],
            }
        )
        cat_map[cat['name']] = obj

    # Create 4 accounts if missing
    acc_specs = [
        ('Ziraat Bankası Vadesiz', 'Banka Hesabı', Decimal('12500.00'), '#2563eb', 'fa-building-columns'),
        ('Nakit Cüzdanım', 'Nakit', Decimal('2400.00'), '#10b981', 'fa-wallet'),
        ('Bonus Kredi Kartı', 'Kredi Kartı', Decimal('0.00'), '#7c3aed', 'fa-credit-card'),
        ('Altın & Birikim Hesabı', 'Birikim', Decimal('18000.00'), '#f59e0b', 'fa-piggy-bank'),
    ]
    acc_map = {}
    for acc_name, acc_type, init_bal, color, icon in acc_specs:
        acc, _ = Account.objects.get_or_create(
            user=user,
            account_name=acc_name,
            defaults={
                'account_type': acc_type,
                'initial_balance': init_bal,
                'current_balance': init_bal,
                'currency': 'TRY',
                'color': color,
                'icon': icon,
            }
        )
        acc_map[acc_name] = acc

    today = date.today()
    cur_year = today.year
    cur_month = today.month

    # Populate realistic transactions if none exist yet
    if not user.transactions.exists():
        # Current month transactions
        def d_in_month(y, m, day_num):
            safe_day = min(day_num, 28)
            return date(y, m, safe_day)

        sample_txs = [
            # Current month
            (acc_map['Ziraat Bankası Vadesiz'], cat_map['Maaş / Ücret'], Decimal('24500.00'), d_in_month(cur_year, cur_month, 1), 'Aylık Yarı Zamanlı Yazılım Geliştirici Maaşı'),
            (acc_map['Ziraat Bankası Vadesiz'], cat_map['KYK Burs / Harçlık'], Decimal('3000.00'), d_in_month(cur_year, cur_month, 6), 'Aylık Öğrenim Bursu Ödemesi'),
            (acc_map['Ziraat Bankası Vadesiz'], cat_map['Freelance & Proje Geliri'], Decimal('6500.00'), d_in_month(cur_year, cur_month, 14), 'Kurumsal Web Arayüz Tasarım Projesi'),
            (acc_map['Altın & Birikim Hesabı'], cat_map['Yatırım & Temettü Geliri'], Decimal('1450.00'), d_in_month(cur_year, cur_month, 15), 'Aylık Fon & Mevduat Değerlenme Getirisi'),

            (acc_map['Ziraat Bankası Vadesiz'], cat_map['Kira & Yurt / Aidat'], Decimal('7500.00'), d_in_month(cur_year, cur_month, 2), 'Aylık Ev Kirası ve Apartman Aidatı Payı'),
            (acc_map['Bonus Kredi Kartı'], cat_map['Market & Gıda'], Decimal('1850.00'), d_in_month(cur_year, cur_month, 3), 'Migros Haftalık Mutfak ve Gıda Alışverişi'),
            (acc_map['Bonus Kredi Kartı'], cat_map['Market & Gıda'], Decimal('1620.00'), d_in_month(cur_year, cur_month, 10), 'BİM & Kasap Aylık Erzak Alışverişi'),
            (acc_map['Nakit Cüzdanım'], cat_map['Market & Gıda'], Decimal('940.00'), d_in_month(cur_year, cur_month, 18), 'Semt Pazarı Meyve & Sebze Harcaması'),
            (acc_map['Ziraat Bankası Vadesiz'], cat_map['Faturalar & İletişim'], Decimal('1380.00'), d_in_month(cur_year, cur_month, 8), 'Elektrik, Su ve Fiber İnternet Faturaları'),
            (acc_map['Bonus Kredi Kartı'], cat_map['Faturalar & İletişim'], Decimal('420.00'), d_in_month(cur_year, cur_month, 9), 'Mobil Hat Aylık Paket Faturası'),
            (acc_map['Nakit Cüzdanım'], cat_map['Ulaşım & Yakıt'], Decimal('780.00'), d_in_month(cur_year, cur_month, 5), 'Sivas Kentkart Dolumu & Şehir İçi Ulaşım'),
            (acc_map['Nakit Cüzdanım'], cat_map['Restoran & Kafe'], Decimal('640.00'), d_in_month(cur_year, cur_month, 7), 'Kampüs Kafe & Arkadaşlarla Öğle Yemeği'),
            (acc_map['Bonus Kredi Kartı'], cat_map['Restoran & Kafe'], Decimal('1150.00'), d_in_month(cur_year, cur_month, 12), 'Hafta Sonu Akşam Yemeği & Kahve'),
            (acc_map['Nakit Cüzdanım'], cat_map['Restoran & Kafe'], Decimal('560.00'), d_in_month(cur_year, cur_month, 19), 'Kahve Dünyası & Tatlı Molası'),
            (acc_map['Bonus Kredi Kartı'], cat_map['Eğitim & Kitap / Kırtasiye'], Decimal('850.00'), d_in_month(cur_year, cur_month, 11), 'Yazılım Mühendisliği Referans Kitapları'),
            (acc_map['Bonus Kredi Kartı'], cat_map['Eğitim & Kitap / Kırtasiye'], Decimal('400.00'), d_in_month(cur_year, cur_month, 17), 'Udemy İleri Seviye Sistem Tasarımı Kursu'),
            (acc_map['Bonus Kredi Kartı'], cat_map['Eğlence & Dijital Abonelik'], Decimal('220.00'), d_in_month(cur_year, cur_month, 4), 'Netflix Standart Paket Aylık Abonelik'),
            (acc_map['Bonus Kredi Kartı'], cat_map['Eğlence & Dijital Abonelik'], Decimal('60.00'), d_in_month(cur_year, cur_month, 5), 'Spotify Öğrenci Premium Üyeliği'),
            (acc_map['Nakit Cüzdanım'], cat_map['Eğlence & Dijital Abonelik'], Decimal('340.00'), d_in_month(cur_year, cur_month, 14), 'Sinema Bileti ve Patlamış Mısır'),
            (acc_map['Bonus Kredi Kartı'], cat_map['Eğlence & Dijital Abonelik'], Decimal('270.00'), d_in_month(cur_year, cur_month, 20), 'Steam Oyun ve Dijital İçerik Alışverişi'),
            (acc_map['Bonus Kredi Kartı'], cat_map['Giyim & Kişisel Bakım'], Decimal('1650.00'), d_in_month(cur_year, cur_month, 16), 'Kışlık Mont ve Kazak Alışverişi'),
            (acc_map['Nakit Cüzdanım'], cat_map['Giyim & Kişisel Bakım'], Decimal('500.00'), d_in_month(cur_year, cur_month, 21), 'Kuaför ve Kişisel Bakım Ürünleri'),
            (acc_map['Nakit Cüzdanım'], cat_map['Sağlık & Eczane'], Decimal('380.00'), d_in_month(cur_year, cur_month, 13), 'Vitamin Takviyesi & Eczane Harcaması'),
        ]

        # Previous 5 months historical summary transactions for rich 6-month trend charts
        for months_ago in range(1, 6):
            ref_date = (today.replace(day=15) - timedelta(days=30 * months_ago))
            y, m = ref_date.year, ref_date.month
            inc_base = Decimal('25000.00') + Decimal(str((5 - months_ago) * 1100))
            sample_txs.extend([
                (acc_map['Ziraat Bankası Vadesiz'], cat_map['Maaş / Ücret'], inc_base, d_in_month(y, m, 1), f'{m:02d}/{y} Dönemi Maaş ve Burs Geliri'),
                (acc_map['Ziraat Bankası Vadesiz'], cat_map['Freelance & Proje Geliri'], Decimal('3500.00') if months_ago % 2 == 0 else Decimal('2000.00'), d_in_month(y, m, 14), f'{m:02d}/{y} Ek Yazılım Danışmanlık Geliri'),
                (acc_map['Ziraat Bankası Vadesiz'], cat_map['Kira & Yurt / Aidat'], Decimal('7200.00'), d_in_month(y, m, 2), f'{m:02d}/{y} Kira ve Aidat Ödemesi'),
                (acc_map['Bonus Kredi Kartı'], cat_map['Market & Gıda'], Decimal('3800.00') + Decimal(str(months_ago * 180)), d_in_month(y, m, 8), f'{m:02d}/{y} Aylık Market & Mutfak Giderleri'),
                (acc_map['Ziraat Bankası Vadesiz'], cat_map['Faturalar & İletişim'], Decimal('1550.00'), d_in_month(y, m, 10), f'{m:02d}/{y} Elektrik, Su, İnternet Faturaları'),
                (acc_map['Nakit Cüzdanım'], cat_map['Restoran & Kafe'], Decimal('1650.00'), d_in_month(y, m, 16), f'{m:02d}/{y} Sosyal Yaşam ve Kafe Harcamaları'),
                (acc_map['Nakit Cüzdanım'], cat_map['Ulaşım & Yakıt'], Decimal('720.00'), d_in_month(y, m, 19), f'{m:02d}/{y} Şehir İçi Ulaşım Giderleri'),
                (acc_map['Bonus Kredi Kartı'], cat_map['Eğitim & Kitap / Kırtasiye'], Decimal('890.00'), d_in_month(y, m, 21), f'{m:02d}/{y} Eğitim Materyalleri'),
            ])

        for acc_obj, cat_obj, amt, tx_date, note in sample_txs:
            Transaction.objects.create(
                user=user,
                account=acc_obj,
                category=cat_obj,
                amount=amt,
                transaction_date=tx_date,
                note=note,
            )

        for acc_obj in user.accounts.all():
            acc_obj.recalculate_balance()
    else:
        # Upgrade old single entertainment demo item to detailed sub-items if present
        old_ent = Transaction.objects.filter(
            user=user,
            note='Spotify, Netflix ve Bulut Sunucu Abonelikleri'
        ).first()
        if old_ent and 'Eğlence & Dijital Abonelik' in cat_map:
            old_ent.delete()
            def d_in_m(y, m, day_num):
                return date(y, m, min(day_num, 28))
            extra_ent = [
                (acc_map['Bonus Kredi Kartı'], cat_map['Eğlence & Dijital Abonelik'], Decimal('220.00'), d_in_m(cur_year, cur_month, 4), 'Netflix Standart Paket Aylık Abonelik'),
                (acc_map['Bonus Kredi Kartı'], cat_map['Eğlence & Dijital Abonelik'], Decimal('60.00'), d_in_m(cur_year, cur_month, 5), 'Spotify Öğrenci Premium Üyeliği'),
                (acc_map['Nakit Cüzdanım'], cat_map['Eğlence & Dijital Abonelik'], Decimal('340.00'), d_in_m(cur_year, cur_month, 14), 'Sinema Bileti ve Patlamış Mısır'),
                (acc_map['Bonus Kredi Kartı'], cat_map['Eğlence & Dijital Abonelik'], Decimal('270.00'), d_in_m(cur_year, cur_month, 20), 'Steam Oyun ve Dijital İçerik Alışverişi'),
            ]
            for acc_obj, cat_obj, amt, tx_date, note in extra_ent:
                Transaction.objects.create(
                    user=user,
                    account=acc_obj,
                    category=cat_obj,
                    amount=amt,
                    transaction_date=tx_date,
                    note=note,
                )
            for acc_obj in user.accounts.all():
                acc_obj.recalculate_balance()

    # Populate current month budgets so dashboard shows Normal, Warning (80%+), and Exceeded (100%+) states
    budget_specs = [
        ('Market & Gıda', Decimal('5000.00')),            # Spent: 4,410 ₺ -> %88.2 (Limite Yaklaşıyor - Sarı Uyarı!)
        ('Restoran & Kafe', Decimal('2000.00')),          # Spent: 2,350 ₺ -> %117.5 (Limit Aşıldı! - Kırmızı Alarm!)
        ('Kira & Yurt / Aidat', Decimal('8000.00')),      # Spent: 7,500 ₺ -> %93.8 (Limite Yaklaşıyor - Sarı Uyarı!)
        ('Faturalar & İletişim', Decimal('2500.00')),     # Spent: 1,800 ₺ -> %72.0 (Normal Seviye - Yeşil)
        ('Ulaşım & Yakıt', Decimal('1500.00')),           # Spent: 780 ₺ -> %52.0 (Normal Seviye - Yeşil)
        ('Eğitim & Kitap / Kırtasiye', Decimal('2000.00')), # Spent: 1,250 ₺ -> %62.5 (Normal Seviye - Yeşil)
        ('Giyim & Kişisel Bakım', Decimal('3000.00')),    # Spent: 2,150 ₺ -> %71.7 (Normal Seviye - Yeşil)
        ('Eğlence & Dijital Abonelik', Decimal('1000.00')), # Spent: 490 ₺ -> %49.0 (Normal Seviye - Yeşil)
    ]
    for cat_name, limit_val in budget_specs:
        if cat_name in cat_map:
            Budget.objects.get_or_create(
                user=user,
                category=cat_map[cat_name],
                month=cur_month,
                year=cur_year,
                defaults={'monthly_limit': limit_val}
            )

    # Populate Savings Goals (Birikim Kumbarası / Tasarruf Hedefleri)
    if not user.savings_goals.exists():
        goals_specs = [
            ('Yeni Bilgisayar (RTX / MacBook Pro)', Decimal('45000.00'), Decimal('31500.00'), today + timedelta(days=90), '#2563eb', 'fa-laptop-code'),
            ('Acil Durum Güvence Fonu', Decimal('25000.00'), Decimal('19500.00'), today + timedelta(days=180), '#10b981', 'fa-shield-heart'),
            ('Yaz Tatili & Ege Turu Kumbarası', Decimal('20000.00'), Decimal('8400.00'), today + timedelta(days=150), '#f59e0b', 'fa-umbrella-beach'),
        ]
        for g_name, t_amt, c_amt, t_date, color, icon in goals_specs:
            SavingsGoal.objects.create(
                user=user,
                goal_name=g_name,
                target_amount=t_amt,
                current_amount=c_amt,
                target_date=t_date,
                color=color,
                icon=icon,
            )

    # Populate Recurring Transactions / Subscriptions (Sabit İşlemler & Abonelikler)
    if not user.recurring_transactions.exists():
        recurring_specs = [
            ('Aylık Yazılım Geliştirici Maaşı', acc_map['Ziraat Bankası Vadesiz'], cat_map['Maaş / Ücret'], Decimal('24500.00'), 1, cur_month, cur_year),
            ('KYK Öğrenim Bursu', acc_map['Ziraat Bankası Vadesiz'], cat_map['KYK Burs / Harçlık'], Decimal('3000.00'), 6, cur_month, cur_year),
            ('Ev Kirası ve Aidat Payı', acc_map['Ziraat Bankası Vadesiz'], cat_map['Kira & Yurt / Aidat'], Decimal('7500.00'), 2, cur_month, cur_year),
            ('Netflix Standart Paket Abonelik', acc_map['Bonus Kredi Kartı'], cat_map['Eğlence & Dijital Abonelik'], Decimal('220.00'), 4, cur_month, cur_year),
            ('Spotify Öğrenci Premium', acc_map['Bonus Kredi Kartı'], cat_map['Eğlence & Dijital Abonelik'], Decimal('60.00'), 5, cur_month, cur_year),
            ('Ev Fiber İnternet Aboneliği', acc_map['Bonus Kredi Kartı'], cat_map['Faturalar & İletişim'], Decimal('480.00'), 15, None, None),
            ('GitHub Copilot & Bulut Sunucu', acc_map['Bonus Kredi Kartı'], cat_map['Eğitim & Kitap / Kırtasiye'], Decimal('350.00'), 22, None, None),
        ]
        for title, acc_obj, cat_obj, amt, day_num, last_m, last_y in recurring_specs:
            RecurringTransaction.objects.create(
                user=user,
                account=acc_obj,
                category=cat_obj,
                title=title,
                amount=amt,
                day_of_month=day_num,
                last_processed_month=last_m,
                last_processed_year=last_y,
                is_active=True,
            )

    return user


def calculate_financial_health(
    user: User,
    monthly_income: Decimal,
    monthly_expense: Decimal,
    budget_cards: list,
    savings_goals,
    currency_symbol: str = '₺'
) -> dict:
    """
    Calculates a 0-100 Financial Health Score and generates personalized Turkish financial recommendations.
    Breakdown:
      - Tasarruf Gücü (Savings Rate): max 40 pts (full points at >= 30% savings rate)
      - Bütçe Disiplini (Budget Compliance): max 35 pts
      - Birikim & Hedef İlerlemesi (Savings Goals): max 25 pts
    """
    # 1. Savings Rate Subscore (0..40)
    if monthly_income > Decimal('0.00'):
        savings_ratio = float((monthly_income - monthly_expense) / monthly_income)
        savings_pct = round(savings_ratio * 100.0, 1)
        savings_subscore = int(max(0.0, min(40.0, (savings_pct / 30.0) * 40.0)))
    else:
        savings_pct = 0.0
        savings_subscore = 15 if monthly_expense == Decimal('0.00') else 0

    # 2. Budget Compliance Subscore (0..35)
    if budget_cards:
        total_b = len(budget_cards)
        exceeded = [b for b in budget_cards if b['level'] == 'danger']
        warnings = [b for b in budget_cards if b['level'] == 'warning']
        penalty = (len(exceeded) * 10) + (len(warnings) * 4)
        budget_subscore = max(5, 35 - penalty)
    else:
        exceeded = []
        warnings = []
        budget_subscore = 25

    # 3. Savings Goals Subscore (0..25)
    goals_list = list(savings_goals)
    if goals_list:
        avg_goal_pct = sum(g.percentage for g in goals_list) / len(goals_list)
        goal_subscore = int(max(5.0, min(25.0, (avg_goal_pct / 100.0) * 25.0 + 6.0)))
    else:
        goal_subscore = 12

    total_score = max(0, min(100, savings_subscore + budget_subscore + goal_subscore))

    if total_score >= 85:
        grade_label = 'Mükemmel Finansal Sağlık'
        grade_color = 'success'
    elif total_score >= 70:
        grade_label = 'Çok İyi & Dengeli'
        grade_color = 'primary'
    elif total_score >= 55:
        grade_label = 'İyi (Geliştirilebilir)'
        grade_color = 'info'
    elif total_score >= 40:
        grade_label = 'Dikkat Edilmeli'
        grade_color = 'warning'
    else:
        grade_label = 'Kritik Harcama Riski'
        grade_color = 'danger'

    # Personalized Smart Turkish Tips
    tips = []
    first_goal = goals_list[0] if goals_list else None

    if exceeded:
        worst = exceeded[0]
        over_amt = worst['spent'] - worst['limit']
        cat_name = worst['budget'].category.category_name
        if first_goal:
            tips.append({
                'icon': 'fa-triangle-exclamation',
                'color': 'danger',
                'title': f'{cat_name} Bütçe Aşımı Analizi',
                'text': f'{cat_name} kategorisinde bütçenizi {over_amt:,.2f} {currency_symbol} (%{worst["percentage"]}) aştınız. Bu aşımı önleyerek "{first_goal.goal_name}" kumbaranıza doğrudan katkı sağlayabilirsiniz.'
            })
        else:
            tips.append({
                'icon': 'fa-triangle-exclamation',
                'color': 'danger',
                'title': f'{cat_name} Bütçe Aşımı Analizi',
                'text': f'{cat_name} kategorisinde aylık limitinizi {over_amt:,.2f} {currency_symbol} aştınız. Önümüzdeki hafta bu kategorideki harcamaları kısıtlamanız önerilir.'
            })

    if warnings:
        w_item = warnings[0]
        w_cat = w_item['budget'].category.category_name
        tips.append({
            'icon': 'fa-bell',
            'color': 'warning',
            'title': f'{w_cat} Kritik Eşikte (%{w_item["percentage"]})',
            'text': f'{w_cat} bütçenizin sonuna yaklaştınız. Ay sonuna kadar limit içinde kalmak için kalan kullanılabilir bütçeniz: {w_item["remaining"]:,.2f} {currency_symbol}.'
        })

    if savings_pct >= 20.0:
        tips.append({
            'icon': 'fa-award',
            'color': 'success',
            'title': f'Güçlü Tasarruf Oranı (%{savings_pct})',
            'text': f'Bu ay gelirinizin %{savings_pct} kadarını tasarruf ettiniz! İdeal kişisel finans kuralı olan 50/30/20 (%20 tasarruf) hedefinin üzerindesiniz.'
        })
    else:
        tips.append({
            'icon': 'fa-lightbulb',
            'color': 'info',
            'title': 'Tasarruf Oranını Artırma Önerisi',
            'text': f'Mevcut tasarruf oranınız %{savings_pct}. Sabit olmayan esnek giderlerinizi %10 azaltarak aylık birikim hızınızı önemli ölçüde artırabilirsiniz.'
        })

    if first_goal and not first_goal.is_completed:
        tips.append({
            'icon': 'fa-piggy-bank',
            'color': 'primary',
            'title': f'Hedef Takibi: {first_goal.goal_name}',
            'text': f'"{first_goal.goal_name}" hedefinizin %{first_goal.percentage} kadarı tamamlandı. Hedefe ulaşmak için yalnızca {first_goal.remaining_amount:,.2f} {currency_symbol} kaldı!'
        })

    # Ethical AI: Confidence Threshold & Bias Audit Metadata (Section 2.3)
    tx_sample_count = Transaction.objects.filter(user=user).count()
    if tx_sample_count >= 15:
        confidence_level = 'high'
        confidence_label = 'Yüksek Güven (%92)'
        confidence_pct = 92
        confidence_note = f'Skor, {tx_sample_count} adet doğrulanmış finansal işlem üzerinden hesaplanmıştır.'
    elif tx_sample_count >= 5:
        confidence_level = 'medium'
        confidence_label = 'Orta Güven (%70)'
        confidence_pct = 70
        confidence_note = f'{tx_sample_count} işlem analiz edildi. Daha yüksek hassasiyet için en az 15 işlem önerilir.'
    else:
        confidence_level = 'low'
        confidence_label = 'Düşük Güven Eşiği (<5 İşlem)'
        confidence_pct = 35
        confidence_note = 'Veri yetersizliği nedeniyle bu skor yalnızca başlangıç tahminidir; karar alırken daha fazla işlem birikmesini bekleyin.'

    return {
        'score': total_score,
        'grade_label': grade_label,
        'grade_color': grade_color,
        'savings_subscore': savings_subscore,
        'budget_subscore': budget_subscore,
        'goal_subscore': goal_subscore,
        'tips': tips[:3],
        'confidence_level': confidence_level,
        'confidence_label': confidence_label,
        'confidence_pct': confidence_pct,
        'confidence_note': confidence_note,
        'sample_size': tx_sample_count,
        'bias_audit_summary': (
            'Deterministik ve şeffaf ağırlıklandırma (Tasarruf %40, Bütçe %35, Hedef %25). '
            'Yaş, cinsiyet, konum veya demografik hiçbir kişisel özellik modele dahil edilmez (Sıfır Demografik Önyargı).'
        ),
        'hitl_disclaimer': (
            'İnsan Onaylı Karar (Human-in-the-Loop): Bu puan ve öneriler yalnızca kişisel bütçe farkındalığı '
            'amaçlıdır; kesin yatırım veya finansal danışmanlık yerine geçmez. Nihai karar her zaman kullanıcıya aittir.'
        ),
    }


def get_upcoming_payments_and_reminders(user: User, ref_date: date = None) -> dict:
    """
    Builds upcoming bill / subscription reminders and credit card statement alerts.
    """
    today = ref_date or date.today()
    cur_month, cur_year = today.month, today.year

    recurring_items = RecurringTransaction.objects.filter(
        user=user,
        is_active=True,
    ).select_related('account', 'category').order_by('day_of_month')

    upcoming_bills = []
    urgent_count = 0

    for rec in recurring_items:
        processed = rec.is_processed_for(cur_month, cur_year)
        day_diff = rec.day_of_month - today.day

        if not processed:
            urgent_count += 1
            if day_diff < 0:
                status_badge = f'{abs(day_diff)} Gün Gecikti / Bekliyor'
                status_color = 'danger'
                priority = 1
            elif day_diff == 0:
                status_badge = 'Bugün Ödeme Günü!'
                status_color = 'danger'
                priority = 2
            elif day_diff <= 5:
                status_badge = f'{day_diff} Gün Kaldı'
                status_color = 'warning'
                priority = 3
            else:
                status_badge = f'Ayın {rec.day_of_month}. Günü ({day_diff} gün sonra)'
                status_color = 'info'
                priority = 4
        else:
            status_badge = 'Bu Ay İşlendi ✓'
            status_color = 'success'
            priority = 10

        upcoming_bills.append({
            'recurring': rec,
            'is_processed': processed,
            'day_diff': day_diff,
            'status_badge': status_badge,
            'status_color': status_color,
            'priority': priority,
        })

    upcoming_bills.sort(key=lambda x: (x['priority'], x['recurring'].day_of_month))

    # Credit Card Statement Reminders
    credit_cards = Account.objects.filter(user=user, account_type='Kredi Kartı')
    cc_reminders = []
    for cc in credit_cards:
        month_spent = Transaction.objects.filter(
            user=user,
            account=cc,
            category__type='Expense',
            transaction_date__year=cur_year,
            transaction_date__month=cur_month
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        debt_amount = abs(cc.current_balance) if cc.current_balance < 0 else month_spent
        cc_reminders.append({
            'account': cc,
            'month_spent': month_spent,
            'debt_amount': debt_amount,
            'statement_day': 25,
            'due_day': 5,
        })

    return {
        'upcoming_bills': upcoming_bills,
        'urgent_count': urgent_count,
        'cc_reminders': cc_reminders,
    }
