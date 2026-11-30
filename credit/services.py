import datetime
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from .models import PurchaseDrawdown, InstallmentSchedule, RepaymentTransaction, CreditLine


class FinancingEngine:
    """
    Core financial calculation and ledger processing engine for FlexiPay BNPL.
    """

    # Tenure interest rates and standard processing fees
    TENURE_CONFIG = {
        1: {'rate': Decimal('0.0000'), 'fee': Decimal('50.00'), 'label': '1 Month (0% Interest Promo)'},
        3: {'rate': Decimal('0.0250'), 'fee': Decimal('150.00'), 'label': '3 Months (2.5% / month)'},
        6: {'rate': Decimal('0.0300'), 'fee': Decimal('250.00'), 'label': '6 Months (3.0% / month)'},
    }

    @classmethod
    def calculate_simulation(cls, purchase_amount, tenure_months):
        """
        Simulate loan figures without writing to database.
        Returns detailed financial breakdown.
        """
        amount = Decimal(str(purchase_amount))
        tenure = int(tenure_months)
        if tenure not in cls.TENURE_CONFIG:
            raise ValueError("Choose a supported financing tenure.")
        if amount < Decimal('100.00'):
            raise ValueError("Purchase amount must be at least ₱100.00.")
        config = cls.TENURE_CONFIG[tenure]

        rate = config['rate']
        fee = config['fee']

        total_interest = (amount * rate * Decimal(tenure)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        total_payable = amount + total_interest + fee
        monthly_installment = (total_payable / Decimal(tenure)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

        return {
            'purchase_amount': amount,
            'tenure_months': tenure,
            'monthly_interest_rate': rate,
            'monthly_interest_percentage': rate * Decimal('100.0'),
            'processing_fee': fee,
            'total_interest': total_interest,
            'total_payable': total_payable,
            'monthly_installment': monthly_installment,
        }

    @classmethod
    @transaction.atomic
    def create_drawdown(cls, borrower, merchant_name, order_number, category, item_description, purchase_amount, tenure_months):
        """
        Execute drawdown against revolving credit line, generate amortization schedules,
        and deduct drawn principal from real-time available credit limit.
        """
        try:
            credit_line = CreditLine.objects.select_for_update().get(borrower=borrower)
        except CreditLine.DoesNotExist as exc:
            raise ValueError("No credit line is assigned to this account.") from exc
        amount = Decimal(str(purchase_amount))

        if amount < Decimal('100.00'):
            raise ValueError("Purchase amount must be at least ₱100.00.")
        if amount != amount.quantize(Decimal('0.01')):
            raise ValueError("Purchase amount cannot have more than two decimal places.")
        if amount > credit_line.available_credit:
            raise ValueError(f"Amount ₱{amount:,.2f} exceeds available credit limit ₱{credit_line.available_credit:,.2f}")

        if credit_line.status != 'ACTIVE':
            raise ValueError(f"Credit line is currently {credit_line.get_status_display()}. Purchases disabled.")
        if borrower.kyc_status != 'VERIFIED':
            raise ValueError("Your KYC profile must be verified before you can use this credit line.")

        if PurchaseDrawdown.objects.filter(
            borrower=borrower,
            merchant_name__iexact=merchant_name.strip(),
            order_number__iexact=order_number.strip(),
        ).exists():
            raise ValueError("This merchant order has already been submitted for financing.")

        sim = cls.calculate_simulation(amount, tenure_months)

        # Create the PurchaseDrawdown record
        loan = PurchaseDrawdown.objects.create(
            borrower=borrower,
            merchant_name=merchant_name,
            order_number=order_number,
            category=category,
            item_description=item_description,
            purchase_amount=amount,
            tenure_months=sim['tenure_months'],
            monthly_interest_rate=sim['monthly_interest_rate'],
            processing_fee=sim['processing_fee'],
            total_interest=sim['total_interest'],
            total_payable_amount=sim['total_payable'],
            monthly_installment=sim['monthly_installment'],
            status='ACTIVE'
        )

        # Deduct drawn principal from revolving credit limit in real time
        credit_line.utilized_balance = Decimal(str(credit_line.utilized_balance)) + amount
        credit_line.save()

        # Generate Amortization Installments
        monthly_principal = (amount / Decimal(sim['tenure_months'])).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        monthly_interest = (sim['total_interest'] / Decimal(sim['tenure_months'])).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        monthly_fee = (sim['processing_fee'] / Decimal(sim['tenure_months'])).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

        accumulated_principal = Decimal('0.00')
        accumulated_interest = Decimal('0.00')
        accumulated_fee = Decimal('0.00')

        today = timezone.now().date()

        for i in range(1, sim['tenure_months'] + 1):
            due_date = today + datetime.timedelta(days=30 * i)

            # Rounding adjustment on last installment
            if i == sim['tenure_months']:
                p_due = amount - accumulated_principal
                int_due = sim['total_interest'] - accumulated_interest
                fee_due = sim['processing_fee'] - accumulated_fee
            else:
                p_due = monthly_principal
                int_due = monthly_interest
                fee_due = monthly_fee
                accumulated_principal += p_due
                accumulated_interest += int_due
                accumulated_fee += fee_due

            tot_due = p_due + int_due + fee_due

            InstallmentSchedule.objects.create(
                loan=loan,
                installment_number=i,
                due_date=due_date,
                principal_amount=p_due,
                interest_amount=int_due,
                fee_amount=fee_due,
                total_due=tot_due,
                amount_paid=Decimal('0.00'),
                status='PENDING'
            )

        return loan

    @classmethod
    @transaction.atomic
    def process_repayment(cls, installment, amount_paid, payment_method, payment_reference, logged_by=None, notes=None):
        """
        Record repayment transaction, calculate late penalties if overdue,
        allocate payment, and replenish revolving credit line balance in real time.
        """
        amount = Decimal(str(amount_paid))
        installment = InstallmentSchedule.objects.select_for_update().select_related(
            'loan__borrower'
        ).get(pk=installment.pk)
        loan = PurchaseDrawdown.objects.select_for_update().get(pk=installment.loan_id)
        borrower = loan.borrower
        try:
            credit_line = CreditLine.objects.select_for_update().get(borrower=borrower)
        except CreditLine.DoesNotExist as exc:
            raise ValueError("No credit line is assigned to this account.") from exc

        if amount <= 0:
            raise ValueError("Payment amount must be greater than zero.")
        if amount != amount.quantize(Decimal('0.01')):
            raise ValueError("Payment amount cannot have more than two decimal places.")
        if installment.status == 'PAID':
            raise ValueError("This installment has already been paid.")
        if RepaymentTransaction.objects.filter(
            borrower=borrower,
            payment_reference__iexact=payment_reference.strip(),
        ).exists():
            raise ValueError("This payment reference has already been recorded.")

        today = timezone.now().date()

        is_late = installment.due_date < today
        if is_late and installment.late_penalty == Decimal('0.00'):
            days_late = (today - installment.due_date).days
            penalty_calc = (installment.total_due * Decimal('0.05')) + (Decimal(days_late) * Decimal('10.00'))
            installment.late_penalty = penalty_calc.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

        outstanding = installment.current_total_payable
        if amount > outstanding:
            raise ValueError(f"Payment cannot exceed the outstanding balance of ₱{outstanding:,.2f}.")

        prior_transactions = RepaymentTransaction.objects.filter(installment=installment)
        prior_allocations = prior_transactions.aggregate(
            principal=Sum('principal_allocated'),
            interest=Sum('interest_allocated'),
            penalty=Sum('penalty_allocated'),
        )
        prior_payment_exists = prior_transactions.exists()

        # Apply each payment against the remaining balance in penalty-interest-principal order.
        penalty_due = max(
            Decimal('0.00'),
            installment.late_penalty - (prior_allocations['penalty'] or Decimal('0.00')),
        )
        interest_fee_due = max(
            Decimal('0.00'),
            installment.interest_amount + installment.fee_amount
            - (prior_allocations['interest'] or Decimal('0.00')),
        )
        principal_due = max(
            Decimal('0.00'),
            installment.principal_amount - (prior_allocations['principal'] or Decimal('0.00')),
        )
        remaining_payment = amount

        penalty_alloc = min(remaining_payment, penalty_due)
        remaining_payment -= penalty_alloc

        interest_alloc = min(remaining_payment, interest_fee_due)
        remaining_payment -= interest_alloc

        principal_alloc = min(remaining_payment, principal_due)
        remaining_payment -= principal_alloc

        if remaining_payment > Decimal('0.00'):
            raise ValueError("Payment exceeds the remaining installment balance.")

        installment.amount_paid += amount
        if installment.amount_paid >= (installment.total_due + installment.late_penalty):
            installment.status = 'PAID'
            installment.paid_date = timezone.now()
        elif is_late or installment.late_penalty > Decimal('0.00'):
            installment.status = 'OVERDUE'
        else:
            installment.status = 'PENDING'
        installment.save()

        # Create Ledger Transaction Record
        transaction_record = RepaymentTransaction.objects.create(
            installment=installment,
            borrower=borrower,
            amount_paid=amount,
            principal_allocated=principal_alloc,
            interest_allocated=interest_alloc,
            penalty_allocated=penalty_alloc,
            payment_method=payment_method,
            payment_reference=payment_reference,
            logged_by=logged_by,
            notes=notes
        )

        # Replenish only the principal actually paid.
        if principal_alloc > Decimal('0.00'):
            current_util = Decimal(str(credit_line.utilized_balance))
            if principal_alloc > current_util:
                raise ValueError("Repayment principal exceeds the outstanding utilized credit.")
            credit_line.utilized_balance = current_util - principal_alloc
            credit_line.save()

        if is_late and not prior_payment_exists:
            borrower.repayment_score = max(300, borrower.repayment_score - 20)
        elif installment.status == 'PAID' and installment.late_penalty == Decimal('0.00'):
            borrower.repayment_score = min(850, borrower.repayment_score + 15)
        if (is_late and not prior_payment_exists) or (
            installment.status == 'PAID' and installment.late_penalty == Decimal('0.00')
        ):
            borrower.save(update_fields=['repayment_score'])

        all_paid = not loan.installments.exclude(status='PAID').exists()
        if all_paid:
            loan.status = 'COMPLETED'
            loan.completed_at = timezone.now()
            loan.save(update_fields=['status', 'completed_at'])

        return transaction_record
