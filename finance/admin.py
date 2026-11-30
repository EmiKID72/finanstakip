from django.contrib import admin
from .models import User, Account, Category, Transaction, Budget, SavingsGoal, RecurringTransaction


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ('user_id', 'full_name', 'email', 'created_at')
    search_fields = ('full_name', 'email')


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ('account_id', 'account_name', 'account_type', 'user', 'initial_balance', 'current_balance', 'currency')
    list_filter = ('account_type', 'currency')
    search_fields = ('account_name', 'user__full_name')


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('category_id', 'category_name', 'type', 'user', 'icon', 'color')
    list_filter = ('type',)
    search_fields = ('category_name', 'user__full_name')


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ('transaction_id', 'transaction_date', 'user', 'account', 'category', 'amount', 'note')
    list_filter = ('transaction_date', 'category__type')
    search_fields = ('note', 'category__category_name', 'account__account_name')


@admin.register(Budget)
class BudgetAdmin(admin.ModelAdmin):
    list_display = ('budget_id', 'user', 'category', 'monthly_limit', 'month', 'year')
    list_filter = ('year', 'month')
    search_fields = ('category__category_name', 'user__full_name')


@admin.register(SavingsGoal)
class SavingsGoalAdmin(admin.ModelAdmin):
    list_display = ('goal_id', 'goal_name', 'user', 'current_amount', 'target_amount', 'target_date')
    search_fields = ('goal_name', 'user__full_name')


@admin.register(RecurringTransaction)
class RecurringTransactionAdmin(admin.ModelAdmin):
    list_display = ('recurring_id', 'title', 'user', 'account', 'category', 'amount', 'day_of_month', 'is_active')
    list_filter = ('is_active', 'category__type')
