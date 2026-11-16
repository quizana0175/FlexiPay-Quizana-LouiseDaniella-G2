import datetime
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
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
        config = cls.TENURE_CONFIG.get(tenure, cls.TENURE_CONFIG[3])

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
        credit_line = borrower.credit_line
        amount = Decimal(str(purchase_amount))

        if amount > credit_line.available_credit:
            raise ValueError(f"Amount ₱{amount:,.2f} exceeds available credit limit ₱{credit_line.available_credit:,.2f}")

        if credit_line.status != 'ACTIVE':
            raise ValueError(f"Credit line is currently {credit_line.get_status_display()}. Purchases disabled.")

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
        borrower = installment.loan.borrower
        credit_line = borrower.credit_line
        today = timezone.now().date()

        # Check for late penalty if past due date
        late_penalty = Decimal('0.00')
        is_late = False
        if today > installment.due_date and installment.status != 'PAID':
            is_late = True
            days_late = (today - installment.due_date).days
            # Late penalty formula: 5% of installment due + ₱10/day overdue
            penalty_calc = (installment.total_due * Decimal('0.05')) + (Decimal(days_late) * Decimal('10.00'))
            late_penalty = penalty_calc.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            installment.late_penalty = late_penalty
            installment.status = 'OVERDUE'

        # Payment Waterfall Allocation: Penalty -> Interest -> Principal
        remaining_payment = amount

        # 1. Allocate to late penalty
        penalty_alloc = min(remaining_payment, installment.late_penalty)
        remaining_payment -= penalty_alloc

        # 2. Allocate to interest + fee
        interest_fee_due = installment.interest_amount + installment.fee_amount
        interest_alloc = min(remaining_payment, interest_fee_due)
        remaining_payment -= interest_alloc

        # 3. Remainder allocated to principal
        principal_alloc = min(remaining_payment, installment.principal_amount)
        remaining_payment -= principal_alloc

        # Update installment record
        installment.amount_paid += amount
        if installment.amount_paid >= (installment.total_due + installment.late_penalty):
            installment.status = 'PAID'
            installment.paid_date = timezone.now()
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

        # REAL-TIME BALANCE RESTORAL: Replenish credit line by principal repaid
        if principal_alloc > Decimal('0.00'):
            current_util = Decimal(str(credit_line.utilized_balance))
            credit_line.utilized_balance = max(Decimal('0.00'), current_util - principal_alloc)
            credit_line.save()

        # REPAYMENT SCORE ENGINE: Adjust borrower credit score based on repayment punctuality
        if is_late:
            # Delinquency penalty to repayment score (-20 points, min 300)
            borrower.repayment_score = max(300, borrower.repayment_score - 20)
        else:
            # On-time reward (+15 points, max 850)
            borrower.repayment_score = min(850, borrower.repayment_score + 15)
        borrower.save(update_fields=['repayment_score'])

        # Check if entire loan is completed
        loan = installment.loan
        all_paid = not loan.installments.exclude(status='PAID').exists()
        if all_paid:
            loan.status = 'COMPLETED'
            loan.completed_at = timezone.now()
            loan.save(update_fields=['status', 'completed_at'])

        return transaction_record
