"""
Comprehensive Test Suite Aligned with the Software Testing Pyramid
(Unit, Integration, System, and Acceptance Testing) covering Black-Box, White-Box,
and Gray-Box verification of Functional Requirements and Trustworthy Engineering
(Security 2.1, Safety 2.2, Ethics & Privacy 2.3).
"""

import json
from datetime import date
from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse

from .exchange_service import get_exchange_rates
from .logging_utils import mask_email, scrub_pii_text
from .models import User, Account, Category, Transaction, Budget, SavingsGoal, RecurringTransaction
from .security import SecurityValidationError, validate_and_sanitize_text
from .services import calculate_financial_health


class UnitTestingSuite(TestCase):
    """Testing Pyramid Base: White-Box Unit Tests for domain logic, hashing, sanitization, and PII masking."""

    def test_u01_argon2id_password_hashing(self):
        user = User(full_name='Unit Tester', email='unit@finanstakip.xyz', consent_accepted=True)
        user.set_password('StrongPass2026!')
        user.save()
        self.assertTrue(user.password_hash.startswith('argon2$argon2id$'))
        self.assertTrue(user.verify_password('StrongPass2026!'))
        self.assertFalse(user.verify_password('WrongPassword'))

    def test_u02_sqli_payload_rejected_server_side(self):
        with self.assertRaises(SecurityValidationError) as ctx:
            validate_and_sanitize_text("' OR '1'='1", 'Açıklama')
        self.assertEqual(ctx.exception.attack_type, 'SQL_INJECTION')

        with self.assertRaises(SecurityValidationError) as ctx2:
            validate_and_sanitize_text("test; DROP TABLE Users;--", 'Açıklama')
        self.assertEqual(ctx2.exception.attack_type, 'SQL_INJECTION')

    def test_u03_xss_payload_rejected_server_side(self):
        with self.assertRaises(SecurityValidationError) as ctx:
            validate_and_sanitize_text("<script>alert(1)</script>", 'Açıklama')
        self.assertEqual(ctx.exception.attack_type, 'XSS')

        with self.assertRaises(SecurityValidationError) as ctx2:
            validate_and_sanitize_text("<img src=x onerror=alert(1)>", 'Açıklama')
        self.assertEqual(ctx2.exception.attack_type, 'XSS')

    def test_u04_pii_log_masking_scrubs_sensitive_data(self):
        self.assertEqual(mask_email('emir.kidir@sbtu.edu.tr'), 'em***@sb***.edu.tr')
        raw_log = 'Login attempt email=emir@sbtu.edu.tr ip=192.168.1.42 token=ghp_1234567890abcdef'
        scrubbed = scrub_pii_text(raw_log)
        self.assertNotIn('emir@sbtu.edu.tr', scrubbed)
        self.assertNotIn('192.168.1.42', scrubbed)
        self.assertNotIn('ghp_1234567890abcdef', scrubbed)
        self.assertIn('[REDACTED_SECRET]', scrubbed)

    def test_u05_balance_recalculation_and_budget_thresholds(self):
        user = User(full_name='Balance User', email='bal@finanstakip.xyz', consent_accepted=True)
        user.set_password('test1234')
        user.save()
        acc = Account.objects.create(
            user=user, account_name='Checking', initial_balance=Decimal('1000.00'), current_balance=Decimal('1000.00')
        )
        inc_cat = Category.objects.create(user=user, category_name='Maaş', type='Income')
        exp_cat = Category.objects.create(user=user, category_name='Market', type='Expense')

        Transaction.objects.create(user=user, account=acc, category=inc_cat, amount=Decimal('2000.00'), transaction_date=date.today(), note='Maaş')
        Transaction.objects.create(user=user, account=acc, category=exp_cat, amount=Decimal('900.00'), transaction_date=date.today(), note='Market')
        acc.recalculate_balance()
        self.assertEqual(acc.current_balance, Decimal('2100.00'))

        today = date.today()
        budget = Budget.objects.create(user=user, category=exp_cat, monthly_limit=Decimal('1000.00'), month=today.month, year=today.year)
        info = budget.get_status_info()
        self.assertEqual(info['percentage'], 90.0)
        self.assertEqual(info['level'], 'warning')

    def test_u06_financial_health_confidence_threshold_and_bias_audit(self):
        user = User(full_name='Score User', email='score@finanstakip.xyz', consent_accepted=True)
        user.set_password('test1234')
        user.save()
        health = calculate_financial_health(user, Decimal('10000.00'), Decimal('5000.00'), [], [])
        self.assertEqual(health['confidence_level'], 'low')
        self.assertIn('Human-in-the-Loop', health['hitl_disclaimer'])
        self.assertIn('Sıfır Demografik Önyargı', health['bias_audit_summary'])


class IntegrationAndSafetyTestingSuite(TestCase):
    """Testing Pyramid Middle: Gray-Box Integration Tests for ACID Rollback and Graceful Degradation."""

    def setUp(self):
        self.client = Client()
        self.user = User(full_name='Safety Tester', email='safety@finanstakip.xyz', consent_accepted=True)
        self.user.set_password('SafetyPass1')
        self.user.save()
        self.acc_a = Account.objects.create(
            user=self.user, account_name='Banka A', initial_balance=Decimal('5000.00'), current_balance=Decimal('5000.00')
        )
        self.acc_b = Account.objects.create(
            user=self.user, account_name='Nakit B', initial_balance=Decimal('1000.00'), current_balance=Decimal('1000.00')
        )
        self.exp_cat = Category.objects.create(user=self.user, category_name='Market', type='Expense')
        session = self.client.session
        session['finance_user_id'] = self.user.user_id
        session.save()

    def test_i01_transfer_mid_operation_fault_triggers_acid_rollback(self):
        resp = self.client.post(reverse('account_transfer'), {
            'from_account_id': self.acc_a.account_id,
            'to_account_id': self.acc_b.account_id,
            'amount': '1500.00',
            'note': 'Rollback test',
            'simulate_fault': '1',
            'next': 'security_center',
        })
        self.assertEqual(resp.status_code, 302)
        self.acc_a.refresh_from_db()
        self.acc_b.refresh_from_db()
        # Prove ZERO partial debit occurred after injected mid-transaction DB error
        self.assertEqual(self.acc_a.current_balance, Decimal('5000.00'))
        self.assertEqual(self.acc_b.current_balance, Decimal('1000.00'))

    def test_i02_api_transaction_fault_injection_rolls_back_cleanly(self):
        before_count = Transaction.objects.filter(user=self.user).count()
        resp = self.client.post(
            reverse('api_transactions'),
            data=json.dumps({
                'account_id': self.acc_a.account_id,
                'category_id': self.exp_cat.category_id,
                'amount': '250.00',
                'note': 'API Fault Test',
                'simulate_fault': True,
            }),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json()['status'], 'rolled_back')
        self.assertEqual(Transaction.objects.filter(user=self.user).count(), before_count)
        self.acc_a.refresh_from_db()
        self.assertEqual(self.acc_a.current_balance, Decimal('5000.00'))

    def test_i03_external_exchange_api_graceful_degradation(self):
        degraded = get_exchange_rates(simulate_failure=True, force_refresh=True)
        self.assertEqual(degraded['status'], 'degraded')
        self.assertIn('USD', degraded['rates'])
        self.assertIn('EUR', degraded['rates'])

        resp = self.client.get(reverse('api_exchange_rates') + '?simulate_failure=1')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['status'], 'degraded')


class SystemAndAcceptanceTestingSuite(TestCase):
    """Testing Pyramid Top: Black-Box System & End-to-End Acceptance Tests."""

    def setUp(self):
        self.client = Client()

    def test_s01_registration_enforces_unchecked_opt_in_consent(self):
        resp = self.client.post(reverse('register'), {
            'full_name': 'No Consent User',
            'email': 'noconsent@finanstakip.xyz',
            'password': 'Password123',
            'password_confirm': 'Password123',
            # privacy_consent intentionally omitted
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.filter(email='noconsent@finanstakip.xyz').exists())

        resp_ok = self.client.post(reverse('register'), {
            'full_name': 'Consent User',
            'email': 'consent@finanstakip.xyz',
            'password': 'Password123',
            'password_confirm': 'Password123',
            'privacy_consent': 'on',
        })
        self.assertEqual(resp_ok.status_code, 302)
        created = User.objects.get(email='consent@finanstakip.xyz')
        self.assertTrue(created.consent_accepted)
        self.assertTrue(created.password_hash.startswith('argon2$'))

    def test_s02_live_sqli_and_xss_rejected_on_web_and_api(self):
        # SQLi on login form
        r_login = self.client.post(reverse('login'), {
            'email': "' OR '1'='1",
            'password': "' OR '1'='1",
        })
        self.assertEqual(r_login.status_code, 200)
        self.assertNotIn('finance_user_id', self.client.session)

        # Log into demo and attempt XSS via REST API
        self.client.get(reverse('demo_login'))
        demo = User.objects.get(email='admin@finanstakip.xyz')
        r_xss = self.client.post(
            reverse('api_transactions'),
            data=json.dumps({
                'account_id': demo.accounts.first().account_id,
                'category_id': demo.categories.first().category_id,
                'amount': '50.00',
                'note': '<script>alert(1)</script>',
            }),
            content_type='application/json',
        )
        self.assertEqual(r_xss.status_code, 400)
        self.assertEqual(r_xss.json()['blocked_attack_type'], 'XSS')

    def test_s03_straightforward_data_export_and_permanent_deletion(self):
        self.client.post(reverse('register'), {
            'full_name': 'Delete Me',
            'email': 'deleteme@finanstakip.xyz',
            'password': 'DeletePass1',
            'password_confirm': 'DeletePass1',
            'privacy_consent': 'on',
        })
        exp_resp = self.client.get(reverse('export_my_data_json'))
        self.assertEqual(exp_resp.status_code, 200)
        exported = json.loads(exp_resp.content.decode('utf-8'))
        self.assertNotIn('password_hash', exported['user_profile'])

        del_resp = self.client.post(reverse('delete_my_account'), {'confirm_delete': 'SIL'})
        self.assertEqual(del_resp.status_code, 302)
        self.assertFalse(User.objects.filter(email='deleteme@finanstakip.xyz').exists())

    def test_s04_all_application_routes_and_api_endpoints_operational(self):
        self.assertEqual(self.client.get(reverse('landing')).status_code, 200)
        self.assertEqual(self.client.get(reverse('api_health')).status_code, 200)
        self.assertEqual(self.client.get(reverse('demo_login')).status_code, 302)

        routes = (
            'dashboard', 'transactions', 'accounts', 'budgets', 'goals',
            'recurring', 'calendar', 'categories', 'reports', 'profile',
            'live_database', 'security_center', 'transactions_export_csv',
            'api_summary', 'api_transactions', 'api_live_tables',
        )
        for route_name in routes:
            r = self.client.get(reverse(route_name))
            self.assertEqual(r.status_code, 200, f'Route {route_name} returned {r.status_code}')
