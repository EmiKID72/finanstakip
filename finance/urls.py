from django.urls import path
from . import views

urlpatterns = [
    # Landing & Authentication
    path('', views.landing_view, name='landing'),
    path('kayit/', views.register_view, name='register'),
    path('giris/', views.login_view, name='login'),
    path('demo-giris/', views.demo_login_view, name='demo_login'),
    path('cikis/', views.logout_view, name='logout'),

    # Main Dashboard
    path('panel/', views.dashboard_view, name='dashboard'),

    # Transactions CRUD & CSV Export
    path('islemler/', views.transactions_view, name='transactions'),
    path('islemler/ekle/', views.transaction_create_view, name='transaction_create'),
    path('islemler/<int:transaction_id>/duzenle/', views.transaction_edit_view, name='transaction_edit'),
    path('islemler/<int:transaction_id>/sil/', views.transaction_delete_view, name='transaction_delete'),
    path('islemler/indir/csv/', views.transactions_export_csv_view, name='transactions_export_csv'),

    # Accounts / Wallets CRUD & Transfer
    path('hesaplar/', views.accounts_view, name='accounts'),
    path('hesaplar/ekle/', views.account_create_view, name='account_create'),
    path('hesaplar/<int:account_id>/duzenle/', views.account_edit_view, name='account_edit'),
    path('hesaplar/<int:account_id>/sil/', views.account_delete_view, name='account_delete'),
    path('hesaplar/transfer/', views.account_transfer_view, name='account_transfer'),

    # Budget Planning CRUD
    path('butceler/', views.budgets_view, name='budgets'),
    path('butceler/kaydet/', views.budget_save_view, name='budget_save'),
    path('butceler/<int:budget_id>/sil/', views.budget_delete_view, name='budget_delete'),

    # Categories CRUD
    path('kategoriler/', views.categories_view, name='categories'),
    path('kategoriler/ekle/', views.category_create_view, name='category_create'),
    path('kategoriler/<int:category_id>/duzenle/', views.category_edit_view, name='category_edit'),
    path('kategoriler/<int:category_id>/sil/', views.category_delete_view, name='category_delete'),

    # Analytics, Reports & Relational Schema Overview
    path('raporlar/', views.reports_view, name='reports'),

    # User Profile & Password Settings
    path('profil/', views.profile_view, name='profile'),
    path('para-birimi/', views.set_currency_view, name='set_currency'),

    # Savings Goals (Tasarruf Hedefleri / Birikim Kumbarası)
    path('hedefler/', views.goals_view, name='goals'),
    path('hedefler/ekle/', views.goal_create_view, name='goal_create'),
    path('hedefler/<int:goal_id>/birikim-ekle/', views.goal_add_funds_view, name='goal_add_funds'),
    path('hedefler/<int:goal_id>/sil/', views.goal_delete_view, name='goal_delete'),

    # Recurring Transactions & Subscriptions (Sabit İşlemler & Abonelikler)
    path('abonelikler/', views.recurring_view, name='recurring'),
    path('abonelikler/ekle/', views.recurring_create_view, name='recurring_create'),
    path('abonelikler/<int:recurring_id>/isle/', views.recurring_apply_view, name='recurring_apply'),
    path('abonelikler/tumunu-isle/', views.recurring_apply_all_view, name='recurring_apply_all'),
    path('abonelikler/<int:recurring_id>/sil/', views.recurring_delete_view, name='recurring_delete'),

    # Interactive Expense & Bill Calendar (Harcama ve Ödeme Takvimi)
    path('takvim/', views.calendar_view, name='calendar'),
]
