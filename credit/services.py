import datetime
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from accounts.models import User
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

    # Delinquency rules
    DEFAULT_THRESHOLD_DAYS = 60      # a loan becomes DEFAULTED once any installment is this many days past due
    SCORE_PENALTY_POINTS = 20        # repayment score lost when an installment first goes overdue
    SCORE_PENALTY_INTERVAL_DAYS = 30 # ...and again for every further 30 days it stays unpaid
    MIN_SCORE = 300
    MAX_SCORE = 850

    @staticmethod
    def calculate_late_penalty(total_due, days_late):
        """Late penalty formula: 5% of the installment due plus ₱10 per day late."""
        penalty = (Decimal(total_due) * Decimal('0.05')) + (Decimal(days_late) * Decimal('10.00'))
        return penalty.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    @staticmethod
    def penalty_is_locked(installment):
        """True once a payment has been made after the due date (penalty is then fixed)."""
        return installment.repayments.filter(payment_date__date__gt=installment.due_date).exists()

    @classmethod
    def prospective_penalty(cls, installment, today=None):
        """Penalty that would apply if the installment were paid today."""
        today = today or timezone.now().date()
        days_late = (today - installment.due_date).days
        if days_late <= 0 or cls.penalty_is_locked(installment):
            return installment.late_penalty
        return max(installment.late_penalty, cls.calculate_late_penalty(installment.total_due, days_late))

    @classmethod
    @transaction.atomic
    def create_drawdown(cls, borrower, merchant_name, order_number, category, item_description, purchase_amount, tenure_months):
        """
        Submit a purchase financing request against the revolving credit line.
        The loan starts as PENDING (awaiting credit administrator approval). The amount is
        held against the available limit so the borrower cannot over-apply, but the credit
        line is only deducted and the amortization schedule only generated on approval.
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
        available = credit_line.available_for_new_drawdown
        if amount > available:
            raise ValueError(f"Amount ₱{amount:,.2f} exceeds available credit limit ₱{available:,.2f}")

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

        return PurchaseDrawdown.objects.create(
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
            status='PENDING'
        )

    @classmethod
    @transaction.atomic
    def approve_drawdown(cls, loan, approved_by=None, notes=''):
        """
        Approve a pending loan conversion: deduct the drawn principal from the revolving
        credit line in real time and generate the amortization schedule (due dates count
        from the approval date).
        """
        loan = PurchaseDrawdown.objects.select_for_update().get(pk=loan.pk)
        if loan.status != 'PENDING':
            raise ValueError(f"Only pending loans can be approved (this one is {loan.get_status_display()}).")
        try:
            credit_line = CreditLine.objects.select_for_update().get(borrower=loan.borrower)
        except CreditLine.DoesNotExist as exc:
            raise ValueError("No credit line is assigned to this account.") from exc
        if credit_line.status != 'ACTIVE':
            raise ValueError(f"Credit line is currently {credit_line.get_status_display()}. Approve after reactivating it.")
        amount = loan.purchase_amount
        if amount > credit_line.available_credit:
            raise ValueError(
                f"Amount ₱{amount:,.2f} exceeds the borrower's available credit ₱{credit_line.available_credit:,.2f}."
            )

        # Deduct drawn principal from revolving credit limit in real time
        credit_line.utilized_balance = Decimal(str(credit_line.utilized_balance)) + amount
        credit_line.save()

        # Generate Amortization Installments
        tenure = loan.tenure_months
        monthly_principal = (amount / Decimal(tenure)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        monthly_interest = (loan.total_interest / Decimal(tenure)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        monthly_fee = (loan.processing_fee / Decimal(tenure)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

        accumulated_principal = Decimal('0.00')
        accumulated_interest = Decimal('0.00')
        accumulated_fee = Decimal('0.00')

        today = timezone.now().date()

        for i in range(1, tenure + 1):
            due_date = today + datetime.timedelta(days=30 * i)

            # Rounding adjustment on last installment
            if i == tenure:
                p_due = amount - accumulated_principal
                int_due = loan.total_interest - accumulated_interest
                fee_due = loan.processing_fee - accumulated_fee
            else:
                p_due = monthly_principal
                int_due = monthly_interest
                fee_due = monthly_fee
                accumulated_principal += p_due
                accumulated_interest += int_due
                accumulated_fee += fee_due

            InstallmentSchedule.objects.create(
                loan=loan,
                installment_number=i,
                due_date=due_date,
                principal_amount=p_due,
                interest_amount=int_due,
                fee_amount=fee_due,
                total_due=p_due + int_due + fee_due,
                amount_paid=Decimal('0.00'),
                status='PENDING'
            )

        loan.status = 'ACTIVE'
        loan.reviewed_by = approved_by
        loan.reviewed_at = timezone.now()
        loan.review_notes = notes or ''
        loan.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'review_notes'])
        return loan

    @classmethod
    @transaction.atomic
    def reject_drawdown(cls, loan, rejected_by=None, notes=''):
        """Reject a pending loan conversion. Nothing was deducted, so the hold is simply released."""
        loan = PurchaseDrawdown.objects.select_for_update().get(pk=loan.pk)
        if loan.status != 'PENDING':
            raise ValueError(f"Only pending loans can be rejected (this one is {loan.get_status_display()}).")
        loan.status = 'REJECTED'
        loan.reviewed_by = rejected_by
        loan.reviewed_at = timezone.now()
        loan.review_notes = notes or ''
        loan.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'review_notes'])
        return loan

    @classmethod
    @transaction.atomic
    def sync_overdue_status(cls, today=None):
        """
        Delinquency sweep. Safe to run any number of times a day.
        1. Unpaid installments past their due date become OVERDUE.
        2. Late penalties on overdue installments are recalculated daily until the
           first late payment locks them in.
        3. Each overdue installment lowers the borrower's repayment score once when it
           goes overdue and again for every further 30 days it stays unpaid.
        4. Loans with an installment 60+ days past due become DEFAULTED and the
           borrower's credit line is FROZEN; loans that catch up return to ACTIVE.
        Returns a dict of counts for the management command.
        """
        today = today or timezone.now().date()
        result = {'newly_overdue': 0, 'penalties_updated': 0, 'score_deductions': 0,
                  'loans_defaulted': 0, 'loans_restored': 0}

        result['newly_overdue'] = InstallmentSchedule.objects.filter(
            status='PENDING', due_date__lt=today, loan__status__in=['ACTIVE', 'DEFAULTED'],
        ).update(status='OVERDUE')

        overdue = InstallmentSchedule.objects.select_for_update().filter(
            status='OVERDUE', due_date__lt=today,
        ).select_related('loan__borrower')
        score_changes = {}
        for inst in overdue:
            days_late = (today - inst.due_date).days
            changed = []

            if not cls.penalty_is_locked(inst):
                penalty = cls.calculate_late_penalty(inst.total_due, days_late)
                if penalty > inst.late_penalty:
                    inst.late_penalty = penalty
                    changed.append('late_penalty')
                    result['penalties_updated'] += 1

            steps_due = 1 + days_late // cls.SCORE_PENALTY_INTERVAL_DAYS
            if steps_due > inst.score_penalty_steps:
                new_steps = steps_due - inst.score_penalty_steps
                borrower_id = inst.loan.borrower_id
                score_changes[borrower_id] = score_changes.get(borrower_id, 0) + new_steps
                inst.score_penalty_steps = steps_due
                changed.append('score_penalty_steps')
                result['score_deductions'] += new_steps

            if changed:
                inst.save(update_fields=changed)

        if score_changes:
            for borrower in User.objects.select_for_update().filter(pk__in=score_changes):
                drop = score_changes[borrower.pk] * cls.SCORE_PENALTY_POINTS
                borrower.repayment_score = max(cls.MIN_SCORE, borrower.repayment_score - drop)
                borrower.save(update_fields=['repayment_score'])

        cutoff = today - datetime.timedelta(days=cls.DEFAULT_THRESHOLD_DAYS)
        seriously_late = InstallmentSchedule.objects.exclude(status='PAID').filter(due_date__lte=cutoff)

        late_loan_ids = set(seriously_late.values_list('loan_id', flat=True))

        to_default = PurchaseDrawdown.objects.filter(status='ACTIVE', pk__in=late_loan_ids)
        defaulted_borrowers = set(to_default.values_list('borrower_id', flat=True))
        result['loans_defaulted'] = to_default.update(status='DEFAULTED')
        if defaulted_borrowers:
            CreditLine.objects.filter(
                borrower_id__in=defaulted_borrowers, status='ACTIVE',
            ).update(status='FROZEN', updated_at=timezone.now())

        # A defaulted loan that has caught up (no installment 60+ days late) goes back to ACTIVE.
        # The frozen credit line stays frozen until an administrator reactivates it.
        result['loans_restored'] = PurchaseDrawdown.objects.filter(
            status='DEFAULTED',
        ).exclude(pk__in=late_loan_ids).update(status='ACTIVE')

        return result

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
        if is_late and not cls.penalty_is_locked(installment):
            # The penalty keeps growing daily until the first late payment locks it in.
            days_late = (today - installment.due_date).days
            installment.late_penalty = max(
                installment.late_penalty,
                cls.calculate_late_penalty(installment.total_due, days_late),
            )

        outstanding = installment.current_total_payable
        if amount > outstanding:
            raise ValueError(f"Payment cannot exceed the outstanding balance of ₱{outstanding:,.2f}.")

        prior_transactions = RepaymentTransaction.objects.filter(installment=installment)
        prior_allocations = prior_transactions.aggregate(
            principal=Sum('principal_allocated'),
            interest=Sum('interest_allocated'),
            penalty=Sum('penalty_allocated'),
        )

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
        # Late installments cost score once; skip if the overdue sweep already charged it.
        late_score_penalty = is_late and installment.score_penalty_steps == 0
        if late_score_penalty:
            installment.score_penalty_steps = 1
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

        if late_score_penalty:
            borrower.repayment_score = max(cls.MIN_SCORE, borrower.repayment_score - cls.SCORE_PENALTY_POINTS)
        elif installment.status == 'PAID' and installment.late_penalty == Decimal('0.00'):
            borrower.repayment_score = min(cls.MAX_SCORE, borrower.repayment_score + 15)
        if late_score_penalty or (
            installment.status == 'PAID' and installment.late_penalty == Decimal('0.00')
        ):
            borrower.save(update_fields=['repayment_score'])

        all_paid = not loan.installments.exclude(status='PAID').exists()
        if all_paid:
            loan.status = 'COMPLETED'
            loan.completed_at = timezone.now()
            loan.save(update_fields=['status', 'completed_at'])

        return transaction_record
