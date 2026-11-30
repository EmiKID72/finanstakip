from decimal import Decimal
from datetime import date
from django.test import TestCase, Client
from django.urls import reverse
from .models import User, Account, Category, Transaction, Budget


class FinanceSystemTests(TestCase):
    """
    Automated test suite verifying the 5 relational tables (Users, Accounts, Categories,
    Transactions, Budgets), balance calculation integrity, budget alerts, and views.
    """

    def setUp(self):
        self.client = Client()
        self.user = User(full_name='Demo Kullanıcı', email='test@finanstakip.xyz')
        self.user.set_password('test1234')
        self.user.save()

        self.account = Account.objects.create(
            user=self.user,
            account_name='Test Banka Hesabı',
            account_type='Banka Hesabı',
            initial_balance=Decimal('1000.00'),
            current_balance=Decimal('1000.00'),
        )
        self.inc_cat = Category.objects.create(
            user=self.user,
            category_name='Maaş',
            type='Income',
        )
        self.exp_cat = Category.objects.create(
            user=self.user,
            category_name='Market',
            type='Expense',
        )

    def test_5_tables_and_balance_recalculation(self):
        # 1. Add Income (+2000) -> Balance should become 3000
        Transaction.objects.create(
            user=self.user,
            account=self.account,
            category=self.inc_cat,
            amount=Decimal('2000.00'),
            transaction_date=date.today(),
            note='Maaş ödemesi',
        )
        self.account.recalculate_balance()
        self.assertEqual(self.account.current_balance, Decimal('3000.00'))

        # 2. Add Expense (-900) -> Balance should become 2100
        Transaction.objects.create(
            user=self.user,
            account=self.account,
            category=self.exp_cat,
            amount=Decimal('900.00'),
            transaction_date=date.today(),
            note='Market alışverişi',
        )
        self.account.recalculate_balance()
        self.assertEqual(self.account.current_balance, Decimal('2100.00'))

        # 3. Budget Alert threshold check (900 spent out of 1000 limit = 90% -> warning)
        today = date.today()
        budget = Budget.objects.create(
            user=self.user,
            category=self.exp_cat,
            monthly_limit=Decimal('1000.00'),
            month=today.month,
            year=today.year,
        )
        info = budget.get_status_info()
        self.assertEqual(info['spent'], Decimal('900.00'))
        self.assertEqual(info['level'], 'warning')
        self.assertEqual(info['percentage'], 90.0)

    def test_demo_login_and_main_pages(self):
        resp = self.client.get(reverse('landing'))
        self.assertEqual(resp.status_code, 200)

        resp = self.client.get(reverse('demo_login'))
        self.assertEqual(resp.status_code, 302)

        for route_name in ('dashboard', 'transactions', 'accounts', 'budgets', 'goals', 'recurring', 'calendar', 'categories', 'reports', 'profile', 'transactions_export_csv'):
            r = self.client.get(reverse(route_name))
            self.assertEqual(r.status_code, 200, f"Route {route_name} failed with {r.status_code}")
