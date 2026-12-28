"""
Relational Database Schema for Personal Finance and Expense Tracking Web Application.
Strictly implements the 5 core tables defined in the CENG 371 Project Proposal (Figure 1 & Table 2):
1. Users (UserID, FullName, Email, PasswordHash, CreatedAt)
2. Accounts (AccountID, UserID, AccountName, InitialBalance, CurrentBalance, ...)
3. Categories (CategoryID, UserID, CategoryName, Type, ...)
4. Transactions (TransactionID, UserID, AccountID, CategoryID, Amount, TransactionDate, Note)
5. Budgets (BudgetID, UserID, CategoryID, MonthlyLimit, Month, Year)
"""

from decimal import Decimal
from django.db import models
from django.db.models import Sum
from django.contrib.auth.hashers import make_password, check_password


class User(models.Model):
    """
    Table 1: Users
    Stores system users' credentials (Argon2id hashed) and profile information.
    """
    user_id = models.AutoField(primary_key=True, db_column='UserID')
    full_name = models.CharField(max_length=150, db_column='FullName', verbose_name='Ad Soyad')
    email = models.EmailField(max_length=180, unique=True, db_column='Email', verbose_name='E-posta Adresi')
    password_hash = models.CharField(max_length=255, db_column='PasswordHash', verbose_name='Şifre Özeti (Argon2id Hash)')
    consent_accepted = models.BooleanField(default=False, db_column='ConsentAccepted', verbose_name='KVKK / Gizlilik Onayı')
    created_at = models.DateTimeField(auto_now_add=True, db_column='CreatedAt', verbose_name='Kayıt Tarihi')

    class Meta:
        db_table = 'Users'
        verbose_name = 'Kullanıcı'
        verbose_name_plural = 'Kullanıcılar'
        ordering = ['-created_at']

    def set_password(self, raw_password: str) -> None:
        self.password_hash = make_password(raw_password)

    def verify_password(self, raw_password: str) -> bool:
        def _upgrade(raw_pw: str) -> None:
            self.set_password(raw_pw)
            self.save(update_fields=['password_hash'])
        return check_password(raw_password, self.password_hash, setter=_upgrade)

    @property
    def hash_algorithm_label(self) -> str:
        if self.password_hash.startswith('argon2'):
            return 'Argon2id (OWASP Recommended)'
        if self.password_hash.startswith('pbkdf2_sha256'):
            return 'PBKDF2-SHA256 (Auto-Upgrades to Argon2id)'
        return 'Salted Cryptographic Hash'

    @property
    def initials(self) -> str:
        parts = [p for p in self.full_name.strip().split() if p]
        if not parts:
            return 'K'
        if len(parts) == 1:
            return parts[0][0].upper()
        return (parts[0][0] + parts[-1][0]).upper()

    def __str__(self) -> str:
        return f"{self.full_name} ({self.email})"


class Account(models.Model):
    """
    Table 2: Accounts
    Represents different financial accounts or wallets a user possesses
    (e.g., Cash, Credit Card, Checking Account, Savings).
    """
    ACCOUNT_TYPES = [
        ('Nakit', 'Nakit Cüzdan'),
        ('Banka Hesabı', 'Vadesiz Banka Hesabı'),
        ('Kredi Kartı', 'Kredi Kartı'),
        ('Birikim', 'Birikim / Mevduat Hesabı'),
        ('Yatırım', 'Yatırım / Altın / Döviz'),
        ('Dijital Cüzdan', 'Dijital Cüzdan / Ön Ödemeli'),
    ]

    account_id = models.AutoField(primary_key=True, db_column='AccountID')
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='accounts',
        db_column='UserID',
        verbose_name='Kullanıcı'
    )
    account_name = models.CharField(max_length=100, db_column='AccountName', verbose_name='Hesap / Cüzdan Adı')
    account_type = models.CharField(
        max_length=40,
        choices=ACCOUNT_TYPES,
        default='Banka Hesabı',
        db_column='AccountType',
        verbose_name='Hesap Türü'
    )
    initial_balance = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00'),
        db_column='InitialBalance',
        verbose_name='Başlangıç Bakiyesi'
    )
    current_balance = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00'),
        db_column='CurrentBalance',
        verbose_name='Güncel Bakiye'
    )
    currency = models.CharField(max_length=10, default='TRY', db_column='Currency', verbose_name='Para Birimi')
    color = models.CharField(max_length=20, default='#2563eb', db_column='Color', verbose_name='Renk Kodu')
    icon = models.CharField(max_length=40, default='fa-wallet', db_column='Icon', verbose_name='İkon')
    created_at = models.DateTimeField(auto_now_add=True, db_column='CreatedAt', verbose_name='Oluşturulma Tarihi')

    class Meta:
        db_table = 'Accounts'
        verbose_name = 'Hesap / Cüzdan'
        verbose_name_plural = 'Hesaplar / Cüzdanlar'
        ordering = ['account_id']

    def recalculate_balance(self) -> Decimal:
        """
        Recalculates and persists CurrentBalance from InitialBalance and all linked transactions.
        Ensures strict data consistency across CRUD operations.
        """
        income_sum = self.transactions.filter(category__type='Income').aggregate(
            total=Sum('amount')
        )['total'] or Decimal('0.00')
        expense_sum = self.transactions.filter(category__type='Expense').aggregate(
            total=Sum('amount')
        )['total'] or Decimal('0.00')

        self.current_balance = (self.initial_balance or Decimal('0.00')) + income_sum - expense_sum
        self.save(update_fields=['current_balance'])
        return self.current_balance

    def __str__(self) -> str:
        return f"{self.account_name} ({self.current_balance} ₺)"


class Category(models.Model):
    """
    Table 3: Categories
    Defines the types of transactions (Income/Expense) to enable structured filtering and budgeting.
    """
    TYPE_INCOME = 'Income'
    TYPE_EXPENSE = 'Expense'
    CATEGORY_TYPES = [
        (TYPE_INCOME, 'Gelir'),
        (TYPE_EXPENSE, 'Gider'),
    ]

    category_id = models.AutoField(primary_key=True, db_column='CategoryID')
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='categories',
        db_column='UserID',
        verbose_name='Kullanıcı'
    )
    category_name = models.CharField(max_length=100, db_column='CategoryName', verbose_name='Kategori Adı')
    type = models.CharField(
        max_length=10,
        choices=CATEGORY_TYPES,
        default=TYPE_EXPENSE,
        db_column='Type',
        verbose_name='Tür (Gelir/Gider)'
    )
    color = models.CharField(max_length=20, default='#6366f1', db_column='Color', verbose_name='Renk Kodu')
    icon = models.CharField(max_length=40, default='fa-tag', db_column='Icon', verbose_name='İkon')

    class Meta:
        db_table = 'Categories'
        verbose_name = 'Kategori'
        verbose_name_plural = 'Kategoriler'
        ordering = ['type', 'category_name']

    @property
    def type_display_tr(self) -> str:
        return 'Gelir' if self.type == self.TYPE_INCOME else 'Gider'

    def __str__(self) -> str:
        return f"{self.category_name} ({self.type_display_tr})"


class Transaction(models.Model):
    """
    Table 4: Transactions
    Records every financial movement with User, Account, Category, Amount, TransactionDate, and Note.
    """
    transaction_id = models.AutoField(primary_key=True, db_column='TransactionID')
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='transactions',
        db_column='UserID',
        verbose_name='Kullanıcı'
    )
    account = models.ForeignKey(
        Account,
        on_delete=models.CASCADE,
        related_name='transactions',
        db_column='AccountID',
        verbose_name='Hesap'
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name='transactions',
        db_column='CategoryID',
        verbose_name='Kategori'
    )
    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        db_column='Amount',
        verbose_name='Tutar (₺)'
    )
    transaction_date = models.DateField(db_column='TransactionDate', verbose_name='İşlem Tarihi')
    note = models.CharField(
        max_length=255,
        blank=True,
        default='',
        db_column='Note',
        verbose_name='Açıklama / Not'
    )
    created_at = models.DateTimeField(auto_now_add=True, db_column='CreatedAt', verbose_name='Kayıt Zamanı')

    class Meta:
        db_table = 'Transactions'
        verbose_name = 'Finansal İşlem'
        verbose_name_plural = 'Finansal İşlemler'
        ordering = ['-transaction_date', '-transaction_id']

    @property
    def is_income(self) -> bool:
        return self.category.type == Category.TYPE_INCOME

    def __str__(self) -> str:
        sign = '+' if self.is_income else '-'
        return f"{self.transaction_date} | {self.category.category_name}: {sign}{self.amount} ₺"


class Budget(models.Model):
    """
    Table 5: Budgets
    Allows users to set monthly spending limits for specific expense categories
    with system alerts when approaching or exceeding the limits.
    """
    budget_id = models.AutoField(primary_key=True, db_column='BudgetID')
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='budgets',
        db_column='UserID',
        verbose_name='Kullanıcı'
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name='budgets',
        db_column='CategoryID',
        verbose_name='Kategori'
    )
    monthly_limit = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        db_column='MonthlyLimit',
        verbose_name='Aylık Limit (₺)'
    )
    month = models.PositiveSmallIntegerField(db_column='Month', verbose_name='Ay (1-12)')
    year = models.PositiveSmallIntegerField(db_column='Year', verbose_name='Yıl')

    class Meta:
        db_table = 'Budgets'
        verbose_name = 'Aylık Bütçe Planı'
        verbose_name_plural = 'Aylık Bütçe Planları'
        unique_together = ('user', 'category', 'month', 'year')
        ordering = ['-year', '-month', 'category__category_name']

    MONTH_NAMES_TR = {
        1: 'Ocak', 2: 'Şubat', 3: 'Mart', 4: 'Nisan',
        5: 'Mayıs', 6: 'Haziran', 7: 'Temmuz', 8: 'Ağustos',
        9: 'Eylül', 10: 'Ekim', 11: 'Kasım', 12: 'Aralık'
    }

    @property
    def month_name_tr(self) -> str:
        return self.MONTH_NAMES_TR.get(self.month, str(self.month))

    def get_spent_amount(self) -> Decimal:
        spent = Transaction.objects.filter(
            user=self.user,
            category=self.category,
            transaction_date__year=self.year,
            transaction_date__month=self.month
        ).aggregate(total=Sum('amount'))['total']
        return spent or Decimal('0.00')

    def get_status_info(self) -> dict:
        from .templatetags.finance_tags import get_active_currency_symbol
        sym = get_active_currency_symbol()
        spent = self.get_spent_amount()
        limit_val = self.monthly_limit if self.monthly_limit > 0 else Decimal('1.00')
        percentage = float((spent / limit_val) * Decimal('100.0'))
        remaining = self.monthly_limit - spent

        if percentage >= 100.0:
            level = 'danger'
            badge_text = 'Limit Aşıldı!'
            alert_msg = f"{self.category.category_name} kategorisinde aylık bütçe limitinizi ({self.monthly_limit:,.2f} {sym}) aştınız! Harcanan: {spent:,.2f} {sym} (%{percentage:.0f})"
        elif percentage >= 80.0:
            level = 'warning'
            badge_text = 'Limite Yaklaşıyor'
            alert_msg = f"{self.category.category_name} bütçenizin %{percentage:.0f}'ine ulaştınız ({spent:,.2f} {sym} / {self.monthly_limit:,.2f} {sym})."
        else:
            level = 'success'
            badge_text = 'Normal Seviye'
            alert_msg = ''

        return {
            'spent': spent,
            'limit': self.monthly_limit,
            'remaining': remaining,
            'percentage': round(percentage, 1),
            'progress_width': min(round(percentage, 1), 100),
            'level': level,
            'badge_text': badge_text,
            'alert_msg': alert_msg,
        }

    def __str__(self) -> str:
        return f"{self.category.category_name} - {self.month_name_tr} {self.year}: {self.monthly_limit} ₺"


class SavingsGoal(models.Model):
    """
    Table 6: SavingsGoals (Tasarruf Hedefleri / Birikim Kumbarası)
    Allows users to define financial targets (e.g., Yeni Bilgisayar, Tatil, Acil Durum Fonu)
    and track progress towards their goals.
    """
    goal_id = models.AutoField(primary_key=True, db_column='GoalID')
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='savings_goals',
        db_column='UserID',
        verbose_name='Kullanıcı'
    )
    goal_name = models.CharField(max_length=120, db_column='GoalName', verbose_name='Hedef Adı')
    target_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        db_column='TargetAmount',
        verbose_name='Hedef Tutar'
    )
    current_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal('0.00'),
        db_column='CurrentAmount',
        verbose_name='Mevcut Birikim'
    )
    target_date = models.DateField(
        null=True,
        blank=True,
        db_column='TargetDate',
        verbose_name='Hedef Tarihi'
    )
    color = models.CharField(max_length=20, default='#10b981', db_column='Color', verbose_name='Renk')
    icon = models.CharField(max_length=40, default='fa-piggy-bank', db_column='Icon', verbose_name='İkon')
    created_at = models.DateTimeField(auto_now_add=True, db_column='CreatedAt')

    class Meta:
        db_table = 'SavingsGoals'
        verbose_name = 'Tasarruf Hedefi'
        verbose_name_plural = 'Tasarruf Hedefleri'
        ordering = ['goal_id']

    @property
    def percentage(self) -> float:
        if not self.target_amount or self.target_amount <= 0:
            return 0.0
        return round(float((self.current_amount / self.target_amount) * Decimal('100.0')), 1)

    @property
    def progress_width(self) -> float:
        return min(self.percentage, 100.0)

    @property
    def remaining_amount(self) -> Decimal:
        rem = self.target_amount - self.current_amount
        return rem if rem > Decimal('0.00') else Decimal('0.00')

    @property
    def is_completed(self) -> bool:
        return self.current_amount >= self.target_amount

    def __str__(self) -> str:
        return f"{self.goal_name} (%{self.percentage})"


class RecurringTransaction(models.Model):
    """
    Table 7: RecurringTransactions (Sabit / Tekrarlanan İşlemler ve Abonelikler)
    Stores monthly recurring incomes/expenses (e.g., Kira, Burs, Maaş, Spotify, Netflix)
    for one-click monthly posting ('Bu Aya İşle').
    """
    recurring_id = models.AutoField(primary_key=True, db_column='RecurringID')
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='recurring_transactions',
        db_column='UserID',
        verbose_name='Kullanıcı'
    )
    account = models.ForeignKey(
        Account,
        on_delete=models.CASCADE,
        related_name='recurring_transactions',
        db_column='AccountID',
        verbose_name='Hesap / Cüzdan'
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name='recurring_transactions',
        db_column='CategoryID',
        verbose_name='Kategori'
    )
    title = models.CharField(max_length=150, db_column='Title', verbose_name='Sabit İşlem / Abonelik Adı')
    amount = models.DecimalField(max_digits=14, decimal_places=2, db_column='Amount', verbose_name='Aylık Tutar')
    day_of_month = models.PositiveSmallIntegerField(default=1, db_column='DayOfMonth', verbose_name='Ödeme Günü (1-28)')
    last_processed_month = models.PositiveSmallIntegerField(null=True, blank=True, db_column='LastProcessedMonth')
    last_processed_year = models.PositiveSmallIntegerField(null=True, blank=True, db_column='LastProcessedYear')
    is_active = models.BooleanField(default=True, db_column='IsActive')

    class Meta:
        db_table = 'RecurringTransactions'
        verbose_name = 'Sabit / Tekrarlanan İşlem'
        verbose_name_plural = 'Sabit / Tekrarlanan İşlemler'
        ordering = ['day_of_month', 'title']

    def is_processed_for(self, month: int, year: int) -> bool:
        return self.last_processed_month == month and self.last_processed_year == year

    def __str__(self) -> str:
        return f"{self.title} (Her ayın {self.day_of_month}. günü - {self.amount})"
