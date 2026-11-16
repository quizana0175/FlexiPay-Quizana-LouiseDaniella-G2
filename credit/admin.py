from django.contrib import admin
from .models import ProductCategory, CreditLine, PurchaseDrawdown, InstallmentSchedule, RepaymentTransaction


@admin.register(ProductCategory)
class ProductCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'icon')
    prepopulated_fields = {'code': ('name',)}


@admin.register(CreditLine)
class CreditLineAdmin(admin.ModelAdmin):
    list_display = ('borrower', 'credit_limit', 'utilized_balance', 'available_credit', 'status', 'credit_tier', 'updated_at')
    list_filter = ('status', 'credit_tier')
    search_fields = ('borrower__username', 'borrower__email', 'borrower__first_name', 'borrower__last_name')


class InstallmentScheduleInline(admin.TabularInline):
    model = InstallmentSchedule
    extra = 0
    readonly_fields = ('installment_number', 'due_date', 'principal_amount', 'interest_amount', 'fee_amount', 'total_due')


@admin.register(PurchaseDrawdown)
class PurchaseDrawdownAdmin(admin.ModelAdmin):
    list_display = ('reference_number', 'borrower', 'merchant_name', 'purchase_amount', 'tenure_months', 'monthly_installment', 'status', 'created_at')
    list_filter = ('status', 'tenure_months', 'category')
    search_fields = ('reference_number', 'borrower__username', 'merchant_name', 'order_number')
    inlines = [InstallmentScheduleInline]


@admin.register(InstallmentSchedule)
class InstallmentScheduleAdmin(admin.ModelAdmin):
    list_display = ('loan', 'installment_number', 'due_date', 'total_due', 'amount_paid', 'late_penalty', 'status', 'paid_date')
    list_filter = ('status', 'due_date')
    search_fields = ('loan__reference_number', 'loan__borrower__username')


@admin.register(RepaymentTransaction)
class RepaymentTransactionAdmin(admin.ModelAdmin):
    list_display = ('reference_number', 'borrower', 'amount_paid', 'payment_method', 'payment_reference', 'payment_date')
    list_filter = ('payment_method', 'payment_date')
    search_fields = ('reference_number', 'payment_reference', 'borrower__username')
