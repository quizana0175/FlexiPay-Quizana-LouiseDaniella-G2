from decimal import Decimal
from django import forms
from django.core.exceptions import ValidationError
from .models import PurchaseDrawdown, InstallmentSchedule, RepaymentTransaction, ProductCategory, CreditLine


class PurchaseDrawdownForm(forms.ModelForm):
    class Meta:
        model = PurchaseDrawdown
        fields = [
            'merchant_name', 'order_number', 'category',
            'item_description', 'purchase_amount', 'tenure_months'
        ]
        widgets = {
            'merchant_name': forms.TextInput(attrs={
                'placeholder': 'e.g., Shopee Philippines, Lazada, Power Mac Center',
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150'
            }),
            'order_number': forms.TextInput(attrs={
                'placeholder': 'e.g., ORD-202611-9842',
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150'
            }),
            'category': forms.Select(attrs={
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150 bg-white'
            }),
            'item_description': forms.Textarea(attrs={
                'rows': 2,
                'placeholder': 'Specify item(s) being purchased (e.g., Sony WH-1000XM5 Wireless Headphones)',
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150'
            }),
            'purchase_amount': forms.NumberInput(attrs={
                'placeholder': '5000.00',
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150 font-semibold text-lg text-gray-900',
                'step': '0.01',
                'id': 'id_purchase_amount'
            }),
            'tenure_months': forms.Select(attrs={
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150 bg-white font-semibold',
                'id': 'id_tenure_months'
            }),
        }

    def __init__(self, *args, **kwargs):
        self.borrower = kwargs.pop('borrower', None)
        super().__init__(*args, **kwargs)

    def clean_purchase_amount(self):
        amount = self.cleaned_data.get('purchase_amount')
        if not amount or amount <= 0:
            raise ValidationError("Please enter a valid purchase amount greater than zero.")

        if self.borrower:
            if self.borrower.kyc_status != 'VERIFIED':
                raise ValidationError("Your KYC profile must be verified before you can use this credit line.")
            try:
                credit_line = self.borrower.credit_line
            except CreditLine.DoesNotExist:
                raise ValidationError("You do not have an active credit line assigned yet.")

            if credit_line.status != 'ACTIVE':
                raise ValidationError(f"Your credit line is currently {credit_line.get_status_display()}. You cannot create new drawdowns at this time.")

            available = credit_line.available_for_new_drawdown
            if amount > available:
                held = credit_line.pending_hold_total
                held_note = f" (₱{held:,.2f} is held by requests awaiting approval)" if held else ""
                raise ValidationError(
                    f"Order amount (₱{amount:,.2f}) exceeds your available credit line (₱{available:,.2f}){held_note}. "
                    f"Please reduce the order amount or pay down outstanding balances to replenish your limit."
                )

        return amount

    def clean_order_number(self):
        order_number = self.cleaned_data['order_number'].strip()
        merchant_name = self.cleaned_data.get('merchant_name', '').strip()
        if self.borrower and merchant_name and PurchaseDrawdown.objects.filter(
            borrower=self.borrower,
            merchant_name__iexact=merchant_name,
            order_number__iexact=order_number,
        ).exists():
            raise ValidationError("This merchant order has already been submitted for financing.")
        return order_number


class RepaymentForm(forms.ModelForm):
    class Meta:
        model = RepaymentTransaction
        fields = ['amount_paid', 'payment_method', 'payment_reference', 'notes']
        widgets = {
            'amount_paid': forms.NumberInput(attrs={
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 transition duration-150 font-bold text-lg',
                'step': '0.01',
                'placeholder': '0.00'
            }),
            'payment_method': forms.Select(attrs={
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 transition duration-150 bg-white font-medium'
            }),
            'payment_reference': forms.TextInput(attrs={
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 transition duration-150',
                'placeholder': 'e.g., GCash Ref # 900281923019 or Bank Trx ID'
            }),
            'notes': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 rounded-xl border border-gray-200 focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 transition duration-150',
                'placeholder': 'Optional payment notes or remarks'
            }),
        }

    def __init__(self, *args, **kwargs):
        self.installment = kwargs.pop('installment', None)
        self.borrower = kwargs.pop('borrower', None)
        self.outstanding_due = kwargs.pop('outstanding_due', None)
        super().__init__(*args, **kwargs)
        if self.installment:
            self.fields['amount_paid'].initial = (
                self.outstanding_due or self.installment.current_total_payable
            )

    def clean_amount_paid(self):
        amount = self.cleaned_data.get('amount_paid')
        if amount is None or amount <= 0:
            raise ValidationError("Payment amount must be greater than zero.")
        if self.installment:
            due = self.outstanding_due or self.installment.current_total_payable
            if amount > due:
                raise ValidationError(f"Payment amount cannot exceed total balance due (₱{due:,.2f}).")
        return amount

    def clean_payment_reference(self):
        reference = self.cleaned_data['payment_reference'].strip()
        if self.borrower and RepaymentTransaction.objects.filter(
            borrower=self.borrower,
            payment_reference__iexact=reference,
        ).exists():
            raise ValidationError("This payment reference has already been recorded.")
        return reference


class AdjustCreditLimitForm(forms.ModelForm):
    class Meta:
        model = CreditLine
        fields = ['credit_limit', 'status', 'credit_tier', 'notes']
        widgets = {
            'credit_limit': forms.NumberInput(attrs={
                'class': 'w-full px-4 py-2.5 border border-gray-300 rounded-lg focus:ring-indigo-500 focus:border-indigo-500 font-semibold',
                'step': '500.00'
            }),
            'status': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 border border-gray-300 rounded-lg focus:ring-indigo-500 focus:border-indigo-500 bg-white'
            }),
            'credit_tier': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 border border-gray-300 rounded-lg focus:ring-indigo-500 focus:border-indigo-500 bg-white'
            }),
            'notes': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'State reasons for credit line increase, limit adjustment, or account suspension...',
                'class': 'w-full px-4 py-2.5 border border-gray-300 rounded-lg focus:ring-indigo-500 focus:border-indigo-500'
            }),
        }

    def clean_credit_limit(self):
        credit_limit = self.cleaned_data['credit_limit']
        if self.instance.pk and credit_limit < self.instance.utilized_balance:
            raise ValidationError("The credit limit cannot be lower than the currently utilized balance.")
        return credit_limit


INPUT_CLASS = 'w-full px-4 py-2.5 border border-gray-300 rounded-lg focus:ring-indigo-500 focus:border-indigo-500'


class ProductCategoryForm(forms.ModelForm):
    class Meta:
        model = ProductCategory
        fields = ['name', 'code', 'description', 'icon']
        widgets = {
            'name': forms.TextInput(attrs={'class': INPUT_CLASS, 'placeholder': 'e.g., Mobile Phones'}),
            'code': forms.TextInput(attrs={'class': INPUT_CLASS, 'placeholder': 'e.g., mobile-phones'}),
            'description': forms.Textarea(attrs={'class': INPUT_CLASS, 'rows': 2}),
            'icon': forms.TextInput(attrs={'class': INPUT_CLASS, 'placeholder': 'Lucide icon name, e.g., smartphone'}),
        }
        help_texts = {
            'code': 'Short unique code (letters, numbers, hyphens).',
        }


class LoanReviewForm(forms.Form):
    DECISIONS = (('APPROVE', 'Approve'), ('REJECT', 'Reject'))
    decision = forms.ChoiceField(choices=DECISIONS)
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'rows': 2,
            'class': INPUT_CLASS,
            'placeholder': 'Evaluation remarks (required when rejecting)',
        }),
    )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('decision') == 'REJECT' and not cleaned.get('notes', '').strip():
            self.add_error('notes', "Please give a reason for rejecting this loan.")
        return cleaned
