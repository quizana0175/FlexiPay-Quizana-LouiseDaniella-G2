import uuid
from decimal import Decimal
from django.db import models
from django.db.models import F, Q
from django.conf import settings
from django.utils import timezone
from django.core.validators import MinValueValidator


class ProductCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    code = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    icon = models.CharField(max_length=50, default='shopping-bag')

    class Meta:
        verbose_name = 'Product Category'
        verbose_name_plural = 'Product Categories'
        ordering = ['name']

    def __str__(self):
        return self.name


class CreditLine(models.Model):
    STATUS_CHOICES = (
        ('ACTIVE', 'Active & Good Standing'),
        ('SUSPENDED', 'Temporarily Suspended'),
        ('UNDER_REVIEW', 'Under Evaluation'),
        ('FROZEN', 'Frozen / Delinquent'),
    )

    TIER_CHOICES = (
        ('BRONZE', 'Bronze (Entry ₱10k)'),
        ('SILVER', 'Silver (₱25k)'),
        ('GOLD', 'Gold (₱50k)'),
        ('PLATINUM', 'Platinum (₱100k+)'),
    )

    borrower = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='credit_line'
    )
    credit_limit = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))]
    )
    utilized_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))]
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='UNDER_REVIEW')
    credit_tier = models.CharField(max_length=20, choices=TIER_CHOICES, default='BRONZE')
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_credit_lines'
    )
    notes = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Credit Line'
        verbose_name_plural = 'Credit Lines'
        ordering = ['-updated_at']
        constraints = [
            models.CheckConstraint(
                condition=Q(credit_limit__gte=0, utilized_balance__gte=0)
                & Q(credit_limit__gte=F('utilized_balance')),
                name='credit_line_utilized_within_limit',
            ),
        ]

    def __str__(self):
        return f"{self.borrower.username} - Limit: ₱{self.credit_limit:,.2f}"

    @property
    def available_credit(self):
        avail = self.credit_limit - self.utilized_balance
        return max(Decimal('0.00'), avail)

    @property
    def pending_hold_total(self):
        """Principal requested in drawdowns still awaiting admin approval."""
        total = PurchaseDrawdown.objects.filter(
            borrower_id=self.borrower_id, status='PENDING'
        ).aggregate(total=models.Sum('purchase_amount'))['total']
        return total or Decimal('0.00')

    @property
    def available_for_new_drawdown(self):
        """Available credit minus requests already waiting for approval."""
        return max(Decimal('0.00'), self.available_credit - self.pending_hold_total)

    @property
    def utilization_rate(self):
        if self.credit_limit > 0:
            rate = (self.utilized_balance / self.credit_limit) * Decimal('100.0')
            return min(Decimal('100.00'), round(rate, 1))
        return Decimal('0.0')

    @property
    def status_badge_class(self):
        badges = {
            'ACTIVE': 'bg-emerald-100 text-emerald-800 border-emerald-300',
            'SUSPENDED': 'bg-amber-100 text-amber-800 border-amber-300',
            'UNDER_REVIEW': 'bg-blue-100 text-blue-800 border-blue-300',
            'FROZEN': 'bg-rose-100 text-rose-800 border-rose-300',
        }
        return badges.get(self.status, 'bg-gray-100 text-gray-800')


class PurchaseDrawdown(models.Model):
    TENURE_CHOICES = (
        (1, '1 Month (0% Interest Promo)'),
        (3, '3 Months (2.5% / month)'),
        (6, '6 Months (3.0% / month)'),
    )

    STATUS_CHOICES = (
        ('PENDING', 'Pending Approval'),
        ('ACTIVE', 'Active / Ongoing'),
        ('COMPLETED', 'Fully Paid'),
        ('DEFAULTED', 'Delinquent / Overdue'),
        ('REJECTED', 'Rejected'),
        ('CANCELLED', 'Cancelled'),
    )

    reference_number = models.CharField(max_length=32, unique=True, editable=False)
    borrower = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='loans'
    )
    merchant_name = models.CharField(max_length=150)
    order_number = models.CharField(max_length=100)
    category = models.ForeignKey(
        ProductCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='loans'
    )
    item_description = models.TextField()
    purchase_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('100.00'))]
    )
    tenure_months = models.IntegerField(choices=TENURE_CHOICES, default=3)
    monthly_interest_rate = models.DecimalField(
        max_digits=6,
        decimal_places=4,
        default=Decimal('0.0250'),
        validators=[MinValueValidator(Decimal('0.0000'))],
    )
    processing_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    total_interest = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    total_payable_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    monthly_installment = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_loans'
    )
    reviewed_at = models.DateTimeField(blank=True, null=True)
    review_notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        verbose_name = 'Purchase Drawdown'
        verbose_name_plural = 'Purchase Drawdowns'
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['borrower', 'merchant_name', 'order_number'],
                name='unique_borrower_merchant_order',
            ),
            models.CheckConstraint(
                condition=Q(purchase_amount__gte=Decimal('100.00')),
                name='drawdown_minimum_purchase_amount',
            ),
            models.CheckConstraint(
                condition=Q(
                    monthly_interest_rate__gte=0,
                    processing_fee__gte=0,
                    total_interest__gte=0,
                    total_payable_amount__gte=0,
                    monthly_installment__gte=0,
                ),
                name='drawdown_finance_amounts_nonnegative',
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.reference_number:
            date_prefix = timezone.now().strftime('%Y%m')
            random_suffix = uuid.uuid4().hex[:6].upper()
            self.reference_number = f"FP-{date_prefix}-{random_suffix}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference_number} - {self.merchant_name} (₱{self.purchase_amount:,.2f})"

    @property
    def total_paid(self):
        paid = sum(inst.amount_paid for inst in self.installments.all())
        return paid

    @property
    def remaining_balance(self):
        return max(Decimal('0.00'), self.total_payable_amount - self.total_paid)

    @property
    def progress_percentage(self):
        if self.total_payable_amount > 0:
            return min(100, int((self.total_paid / self.total_payable_amount) * 100))
        return 0

    @property
    def status_badge_class(self):
        badges = {
            'PENDING': 'bg-amber-100 text-amber-800 border-amber-300',
            'REJECTED': 'bg-slate-200 text-slate-700 border-slate-300',
            'ACTIVE': 'bg-blue-100 text-blue-800 border-blue-300',
            'COMPLETED': 'bg-emerald-100 text-emerald-800 border-emerald-300',
            'DEFAULTED': 'bg-rose-100 text-rose-800 border-rose-300',
            'CANCELLED': 'bg-gray-100 text-gray-800 border-gray-300',
        }
        return badges.get(self.status, 'bg-gray-100 text-gray-800')


class InstallmentSchedule(models.Model):
    STATUS_CHOICES = (
        ('PENDING', 'Pending Payment'),
        ('PAID', 'Settled / Paid'),
        ('OVERDUE', 'Overdue / Delinquent'),
    )

    loan = models.ForeignKey(
        PurchaseDrawdown,
        on_delete=models.CASCADE,
        related_name='installments'
    )
    installment_number = models.PositiveIntegerField()
    due_date = models.DateField()
    principal_amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0.00'))])
    interest_amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0.00'))])
    fee_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), validators=[MinValueValidator(Decimal('0.00'))])
    total_due = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0.00'))])
    late_penalty = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), validators=[MinValueValidator(Decimal('0.00'))])
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'), validators=[MinValueValidator(Decimal('0.00'))])
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    paid_date = models.DateTimeField(blank=True, null=True)
    # How many repayment-score deductions this installment has caused while unpaid
    # (one when it first goes overdue, one more for every further 30 days).
    score_penalty_steps = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = 'Installment Schedule'
        verbose_name_plural = 'Installment Schedules'
        ordering = ['loan', 'installment_number']
        unique_together = ('loan', 'installment_number')
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    principal_amount__gte=0,
                    interest_amount__gte=0,
                    fee_amount__gte=0,
                    total_due__gte=0,
                    late_penalty__gte=0,
                    amount_paid__gte=0,
                    amount_paid__lte=F('total_due') + F('late_penalty'),
                ),
                name='installment_amounts_nonnegative_and_capped',
            ),
        ]

    def __str__(self):
        return f"{self.loan.reference_number} - Inst #{self.installment_number} (₱{self.total_due:,.2f})"

    @property
    def is_overdue(self):
        if self.status != 'PAID' and self.due_date < timezone.now().date():
            return True
        return False

    @property
    def days_overdue(self):
        if self.status != 'PAID' and self.due_date < timezone.now().date():
            delta = timezone.now().date() - self.due_date
            return delta.days
        return 0

    @property
    def current_total_payable(self):
        """Total due plus late penalty minus any partial payment."""
        return max(Decimal('0.00'), (self.total_due + self.late_penalty) - self.amount_paid)

    @property
    def status_badge_class(self):
        if self.status == 'PAID':
            return 'bg-emerald-100 text-emerald-800 border-emerald-300'
        if self.is_overdue or self.status == 'OVERDUE':
            return 'bg-rose-100 text-rose-800 border-rose-300 animate-pulse'
        return 'bg-amber-100 text-amber-800 border-amber-300'


class RepaymentTransaction(models.Model):
    PAYMENT_METHOD_CHOICES = (
        ('GCASH', 'GCash E-Wallet'),
        ('MAYA', 'Maya (PayMaya)'),
        ('BANK_TRANSFER', 'Online Banking (InstaPay / PESONet)'),
        ('DEBIT_CARD', 'Visa / Mastercard Debit Card'),
        ('OVER_THE_COUNTER', 'Over-The-Counter (7-Eleven / Bayad Center)'),
    )

    reference_number = models.CharField(max_length=32, unique=True, editable=False)
    installment = models.ForeignKey(
        InstallmentSchedule,
        on_delete=models.CASCADE,
        related_name='repayments'
    )
    borrower = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='repayments'
    )
    amount_paid = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('1.00'))]
    )
    principal_allocated = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    interest_allocated = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    penalty_allocated = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    payment_method = models.CharField(
        max_length=30,
        choices=PAYMENT_METHOD_CHOICES,
        default='GCASH'
    )
    payment_reference = models.CharField(max_length=100)
    payment_date = models.DateTimeField(auto_now_add=True)
    logged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='logged_payments'
    )
    notes = models.TextField(blank=True, null=True)

    class Meta:
        verbose_name = 'Repayment Transaction'
        verbose_name_plural = 'Repayment Transactions'
        ordering = ['-payment_date']
        constraints = [
            models.UniqueConstraint(
                fields=['borrower', 'payment_reference'],
                name='unique_borrower_payment_reference',
            ),
            models.CheckConstraint(
                condition=Q(
                    amount_paid__gte=Decimal('1.00'),
                    principal_allocated__gte=0,
                    interest_allocated__gte=0,
                    penalty_allocated__gte=0,
                ),
                name='repayment_amounts_nonnegative',
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.reference_number:
            date_prefix = timezone.now().strftime('%Y%m')
            random_suffix = uuid.uuid4().hex[:6].upper()
            self.reference_number = f"PAY-{date_prefix}-{random_suffix}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference_number} - ₱{self.amount_paid:,.2f} by {self.borrower.username}"
