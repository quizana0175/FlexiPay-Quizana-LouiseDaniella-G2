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
            try:
                credit_line = self.borrower.credit_line
            except CreditLine.DoesNotExist:
                raise ValidationError("You do not have an active credit line assigned yet.")

            if credit_line.status != 'ACTIVE':
                raise ValidationError(f"Your credit line is currently {credit_line.get_status_display()}. You cannot create new drawdowns at this time.")

            available = credit_line.available_credit
            if amount > available:
                raise ValidationError(
                    f"Order amount (₱{amount:,.2f}) exceeds your available credit line (₱{available:,.2f}). "
                    f"Please reduce the order amount or pay down outstanding balances to replenish your limit."
                )

        return amount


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
        super().__init__(*args, **kwargs)
        if self.installment:
            # Prepopulate with exact total payable
            self.fields['amount_paid'].initial = self.installment.current_total_payable

    def clean_amount_paid(self):
        amount = self.cleaned_data.get('amount_paid')
        if not amount or amount <= 0:
            raise ValidationError("Payment amount must be greater than zero.")
        if self.installment:
            due = self.installment.current_total_payable
            if amount > due + Decimal('1000.00'):
                raise ValidationError(f"Payment amount cannot exceed total balance due (₱{due:,.2f}).")
        return amount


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
