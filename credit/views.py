import csv
from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.db import IntegrityError, transaction
from django.db.models import Sum, Count, Q, Avg, F, DecimalField, ExpressionWrapper, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.views.decorators.http import require_POST
import datetime

from accounts.models import User
from accounts.decorators import credit_admin_required, borrower_required
from accounts.forms import AdminKYCReviewForm
from .models import (
    CreditLine, PurchaseDrawdown, InstallmentSchedule,
    RepaymentTransaction, ProductCategory
)
from .forms import PurchaseDrawdownForm, RepaymentForm, AdjustCreditLimitForm, ProductCategoryForm, LoanReviewForm
from .services import FinancingEngine


def _parse_date(value):
    """Parse a YYYY-MM-DD query parameter; return None when missing or invalid."""
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


PROGRESS_BUCKETS = {
    'NOT_STARTED': 'Not started (0%)',
    'EARLY': 'Under halfway (1-49%)',
    'HALFWAY': 'Past halfway (50-99%)',
    'PAID': 'Fully paid (100%)',
}


# ==============================================================================
# BORROWER VIEWS
# ==============================================================================

@borrower_required
def borrower_dashboard(request):
    """
    Consumer Borrower Dashboard:
    Real-time revolving credit limit, available spending ceiling,
    active loan drawdowns, upcoming installment schedules, and repayment score.
    """
    FinancingEngine.sync_overdue_status()
    borrower = request.user
    borrower.refresh_from_db(fields=['repayment_score'])
    credit_line = getattr(borrower, 'credit_line', None)
    pending_loans = PurchaseDrawdown.objects.filter(borrower=borrower, status='PENDING')

    # Active loans
    active_loans = PurchaseDrawdown.objects.filter(
        borrower=borrower,
        status__in=['ACTIVE', 'DEFAULTED']
    ).select_related('category').prefetch_related('installments')[:5]

    # Upcoming installments (next 30 days)
    upcoming_installments = InstallmentSchedule.objects.filter(
        loan__borrower=borrower,
        status__in=['PENDING', 'OVERDUE']
    ).select_related('loan').order_by('due_date')[:6]

    # Recent payment transactions
    recent_payments = RepaymentTransaction.objects.filter(
        borrower=borrower
    ).select_related('installment__loan')[:5]

    # Calculate borrower totals
    total_active_drawn = active_loans.aggregate(total=Sum('purchase_amount'))['total'] or Decimal('0.00')

    context = {
        'borrower': borrower,
        'credit_line': credit_line,
        'active_loans': active_loans,
        'pending_loans': pending_loans,
        'upcoming_installments': upcoming_installments,
        'recent_payments': recent_payments,
        'total_active_drawn': total_active_drawn,
        'today': timezone.now().date(),
    }
    return render(request, 'credit/borrower_dashboard.html', context)


@borrower_required
def drawdown_create(request):
    """
    Purchase Financing Application:
    Drawdown against revolving credit limit simulating an e-commerce checkout.
    """
    borrower = request.user
    credit_line = getattr(borrower, 'credit_line', None)

    if not credit_line or credit_line.status != 'ACTIVE':
        messages.error(
            request,
            "Your credit line is not currently active for drawdowns. Please ensure your KYC is verified."
        )
        return redirect('borrower_dashboard')

    if request.method == 'POST':
        form = PurchaseDrawdownForm(request.POST, borrower=borrower)
        if form.is_valid():
            try:
                loan = FinancingEngine.create_drawdown(
                    borrower=borrower,
                    merchant_name=form.cleaned_data['merchant_name'],
                    order_number=form.cleaned_data['order_number'],
                    category=form.cleaned_data['category'],
                    item_description=form.cleaned_data['item_description'],
                    purchase_amount=form.cleaned_data['purchase_amount'],
                    tenure_months=form.cleaned_data['tenure_months']
                )
                messages.success(
                    request,
                    f"Financing request submitted! Reference #{loan.reference_number}. "
                    f"A credit administrator will review it; your installment schedule is "
                    f"generated and your credit line is charged once it is approved."
                )
                return redirect('loan_detail', reference_number=loan.reference_number)
            except ValueError as e:
                messages.error(request, f"Financing error: {str(e)}")
            except IntegrityError:
                messages.error(request, "This merchant order has already been submitted for financing.")
        else:
            messages.error(request, "Please check the form inputs and try again.")
    else:
        # Prepopulate sample purchase data if requested
        initial = {}
        if request.GET.get('sample') == 'electronics':
            initial = {
                'merchant_name': 'Power Mac Center Online',
                'order_number': f"PMC-{timezone.now().strftime('%y%m%d%H%M')}",
                'item_description': 'Apple iPad 10th Gen 64GB Wi-Fi - Space Gray',
                'purchase_amount': Decimal('24990.00'),
                'tenure_months': 3
            }
        form = PurchaseDrawdownForm(borrower=borrower, initial=initial)

    categories = ProductCategory.objects.all()

    context = {
        'form': form,
        'credit_line': credit_line,
        'categories': categories,
    }
    return render(request, 'credit/drawdown_create.html', context)


@borrower_required
def borrower_loans_list(request):
    """List all purchase financing drawdowns for current borrower."""
    borrower = request.user
    status_filter = request.GET.get('status', '')

    loans = PurchaseDrawdown.objects.filter(borrower=borrower).select_related('category')
    if status_filter:
        loans = loans.filter(status=status_filter)

    context = {
        'loans': loans,
        'status_filter': status_filter,
    }
    return render(request, 'credit/borrower_loans_list.html', context)


@login_required
def loan_detail(request, reference_number):
    """
    Detailed Amortization Schedule & Purchase Overview.
    Borrowers can only view their own loans; Admins can view any loan.
    """
    FinancingEngine.sync_overdue_status()
    if request.user.is_credit_admin:
        loan = get_object_or_404(PurchaseDrawdown, reference_number=reference_number)
    else:
        loan = get_object_or_404(PurchaseDrawdown, reference_number=reference_number, borrower=request.user)

    installments = loan.installments.all().order_by('installment_number')

    context = {
        'loan': loan,
        'installments': installments,
        'today': timezone.now().date(),
        'review_form': LoanReviewForm() if request.user.is_credit_admin and loan.status == 'PENDING' else None,
    }
    return render(request, 'credit/loan_detail.html', context)


@login_required
def pay_installment(request, installment_id):
    """
    Process Installment Repayment:
    Applies late penalties if overdue, allocates payment,
    restores revolving credit limit, and updates repayment score.
    """
    installments = InstallmentSchedule.objects.select_related('loan__borrower')
    if not request.user.is_credit_admin:
        installments = installments.filter(loan__borrower=request.user)
    installment = get_object_or_404(installments, id=installment_id)

    if installment.status == 'PAID':
        messages.info(request, "This installment has already been settled in full.")
        return redirect('loan_detail', reference_number=installment.loan.reference_number)

    # Calculate prospective late penalty if overdue
    today = timezone.now().date()
    days_late = max(0, (today - installment.due_date).days)
    prospective_penalty = FinancingEngine.prospective_penalty(installment, today)
    outstanding_due = installment.current_total_payable + max(
        Decimal('0.00'),
        prospective_penalty - installment.late_penalty,
    )

    if request.method == 'POST':
        form = RepaymentForm(
            request.POST,
            installment=installment,
            borrower=installment.loan.borrower,
            outstanding_due=outstanding_due,
        )
        if form.is_valid():
            try:
                txn = FinancingEngine.process_repayment(
                    installment=installment,
                    amount_paid=form.cleaned_data['amount_paid'],
                    payment_method=form.cleaned_data['payment_method'],
                    payment_reference=form.cleaned_data['payment_reference'],
                    logged_by=request.user,
                    notes=form.cleaned_data.get('notes')
                )
                messages.success(
                    request,
                    f"Repayment of ₱{txn.amount_paid:,.2f} logged successfully! "
                    f"Receipt #{txn.reference_number}. Available credit replenished."
                )
                return redirect('receipt_detail', reference_number=txn.reference_number)
            except ValueError as e:
                messages.error(request, f"Error processing repayment: {str(e)}")
            except IntegrityError:
                messages.error(request, "This payment reference has already been recorded.")
    else:
        form = RepaymentForm(
            installment=installment,
            borrower=installment.loan.borrower,
            outstanding_due=outstanding_due,
        )

    context = {
        'installment': installment,
        'form': form,
        'prospective_penalty': prospective_penalty,
        'days_late': days_late,
        'today': today,
    }
    return render(request, 'credit/pay_installment.html', context)


@borrower_required
def borrower_payment_history(request):
    """Full repayment ledger for borrower."""
    borrower = request.user
    payments = RepaymentTransaction.objects.filter(
        borrower=borrower
    ).select_related('installment__loan').order_by('-payment_date')

    context = {
        'payments': payments,
    }
    return render(request, 'credit/borrower_payment_history.html', context)


@login_required
def receipt_detail(request, reference_number):
    """
    Printable Official Repayment Receipt.
    Borrowers can only view their own; Admins can view any receipt.
    """
    if request.user.is_credit_admin:
        txn = get_object_or_404(
            RepaymentTransaction.objects.select_related('borrower', 'installment__loan'),
            reference_number=reference_number
        )
    else:
        txn = get_object_or_404(
            RepaymentTransaction.objects.select_related('borrower', 'installment__loan'),
            reference_number=reference_number,
            borrower=request.user
        )

    context = {
        'txn': txn,
        'loan': txn.installment.loan,
    }
    return render(request, 'credit/receipt_detail.html', context)


# ==============================================================================
# CREDIT EVALUATION ADMINISTRATOR VIEWS
# ==============================================================================

@credit_admin_required
def admin_dashboard(request):
    """
    Executive Credit Administrator Dashboard:
    Portfolio overview, revolving credit limits, collection summaries,
    pending KYC reviews, and delinquency monitoring.
    """
    FinancingEngine.sync_overdue_status()
    # 1. Portfolio Metrics
    total_borrowers = User.objects.filter(role='BORROWER').count()
    total_credit_limit = CreditLine.objects.aggregate(total=Sum('credit_limit'))['total'] or Decimal('0.00')
    total_utilized_balance = CreditLine.objects.aggregate(total=Sum('utilized_balance'))['total'] or Decimal('0.00')
    total_available_credit = max(Decimal('0.00'), total_credit_limit - total_utilized_balance)

    portfolio_utilization_rate = Decimal('0.0')
    if total_credit_limit > 0:
        portfolio_utilization_rate = round((total_utilized_balance / total_credit_limit) * Decimal('100.0'), 1)

    # 2. Daily Collection Summary
    today = timezone.now().date()
    today_payments = RepaymentTransaction.objects.filter(payment_date__date=today)
    today_collections = today_payments.aggregate(total=Sum('amount_paid'))['total'] or Decimal('0.00')

    # Total all-time collections
    total_all_time_collections = RepaymentTransaction.objects.aggregate(total=Sum('amount_paid'))['total'] or Decimal('0.00')

    # 3. Delinquency & Overdue Monitoring
    overdue_installments = InstallmentSchedule.objects.filter(
        status='OVERDUE'
    ).select_related('loan__borrower', 'loan')
    overdue_count = overdue_installments.count()
    overdue_principal = overdue_installments.aggregate(total=Sum('principal_amount'))['total'] or Decimal('0.00')

    # 4. Pending KYC Applications
    pending_kyc_users = User.objects.filter(role='BORROWER', kyc_status='PENDING').order_by('date_joined')
    pending_kyc_count = pending_kyc_users.count()

    # 4b. Loan conversions awaiting approval
    pending_loans = PurchaseDrawdown.objects.filter(status='PENDING').select_related('borrower', 'category').order_by('created_at')
    defaulted_loan_count = PurchaseDrawdown.objects.filter(status='DEFAULTED').count()

    # 5. Recent Drawdowns & Payments
    recent_drawdowns = PurchaseDrawdown.objects.select_related('borrower', 'category')[:6]
    recent_transactions = RepaymentTransaction.objects.select_related('borrower', 'installment__loan')[:6]

    context = {
        'total_borrowers': total_borrowers,
        'total_credit_limit': total_credit_limit,
        'total_utilized_balance': total_utilized_balance,
        'total_available_credit': total_available_credit,
        'portfolio_utilization_rate': portfolio_utilization_rate,
        'today_collections': today_collections,
        'total_all_time_collections': total_all_time_collections,
        'overdue_count': overdue_count,
        'overdue_principal': overdue_principal,
        'pending_kyc_count': pending_kyc_count,
        'pending_kyc_users': pending_kyc_users[:5],
        'pending_loans': pending_loans[:5],
        'pending_loan_count': pending_loans.count(),
        'defaulted_loan_count': defaulted_loan_count,
        'overdue_installments': overdue_installments[:5],
        'recent_drawdowns': recent_drawdowns,
        'recent_transactions': recent_transactions,
    }
    return render(request, 'credit/admin_dashboard.html', context)


@credit_admin_required
def admin_borrower_directory(request):
    """
    Dynamic Multi-Field Search and Filter for Borrower Accounts:
    Keyword search across name, email, phone, ID number,
    Filter by KYC Status, Credit Line Status, Delinquency, Score Range.
    """
    FinancingEngine.sync_overdue_status()
    query = request.GET.get('q', '').strip()
    kyc_filter = request.GET.get('kyc_status', '')
    credit_status_filter = request.GET.get('credit_status', '')
    tier_filter = request.GET.get('tier', '')
    delinquency_filter = request.GET.get('delinquency', '')

    borrowers = User.objects.filter(role='BORROWER').select_related('credit_line')

    if query:
        borrowers = borrowers.filter(
            Q(username__icontains=query) |
            Q(first_name__icontains=query) |
            Q(last_name__icontains=query) |
            Q(email__icontains=query) |
            Q(phone_number__icontains=query) |
            Q(id_number__icontains=query)
        )

    if kyc_filter:
        borrowers = borrowers.filter(kyc_status=kyc_filter)

    if credit_status_filter:
        borrowers = borrowers.filter(credit_line__status=credit_status_filter)

    if tier_filter:
        borrowers = borrowers.filter(credit_line__credit_tier=tier_filter)

    if delinquency_filter == 'DELINQUENT':
        borrowers = borrowers.filter(loans__installments__status='OVERDUE').distinct()
    elif delinquency_filter == 'DEFAULTED':
        borrowers = borrowers.filter(loans__status='DEFAULTED').distinct()
    elif delinquency_filter == 'CURRENT':
        borrowers = borrowers.exclude(loans__installments__status='OVERDUE').distinct()

    context = {
        'borrowers': borrowers,
        'query': query,
        'kyc_filter': kyc_filter,
        'credit_status_filter': credit_status_filter,
        'tier_filter': tier_filter,
        'delinquency_filter': delinquency_filter,
        'total_count': borrowers.count(),
    }
    return render(request, 'credit/admin_borrower_directory.html', context)


@credit_admin_required
def admin_borrower_detail(request, user_id):
    """
    Comprehensive Borrower Dossier:
    Profile details, KYC documents, revolving credit status,
    historical drawdowns, and repayment ledger.
    """
    FinancingEngine.sync_overdue_status()
    borrower = get_object_or_404(User.objects.select_related('credit_line'), id=user_id, role='BORROWER')
    credit_line = getattr(borrower, 'credit_line', None)
    loans = borrower.loans.all().select_related('category').prefetch_related('installments')
    repayments = borrower.repayments.all().select_related('installment__loan')

    # Form for KYC review
    kyc_form = AdminKYCReviewForm(credit_line=credit_line, initial={
        'kyc_status': borrower.kyc_status,
        'credit_limit': credit_line.credit_limit if credit_line else Decimal('20000.00'),
        'credit_tier': credit_line.credit_tier if credit_line else 'BRONZE',
        'credit_status': credit_line.status if credit_line else 'ACTIVE',
        'notes': credit_line.notes if credit_line else '',
    })

    context = {
        'borrower': borrower,
        'credit_line': credit_line,
        'loans': loans,
        'repayments': repayments,
        'kyc_form': kyc_form,
    }
    return render(request, 'credit/admin_borrower_detail.html', context)


@credit_admin_required
@require_POST
def admin_kyc_review(request, user_id):
    """
    Evaluate borrower KYC, set approved revolving credit limit,
    assign credit tier, and update verification status.
    """
    borrower = get_object_or_404(User, id=user_id, role='BORROWER')
    credit_line, _ = CreditLine.objects.get_or_create(borrower=borrower)

    form = AdminKYCReviewForm(request.POST, credit_line=credit_line)
    if form.is_valid():
        with transaction.atomic():
            borrower.kyc_status = form.cleaned_data['kyc_status']
            borrower.kyc_notes = form.cleaned_data.get('notes', '')
            borrower.kyc_reviewed_at = timezone.now()
            borrower.kyc_reviewed_by = request.user
            borrower.save()

            credit_line.credit_limit = form.cleaned_data['credit_limit']
            credit_line.credit_tier = form.cleaned_data['credit_tier']
            credit_line.status = form.cleaned_data['credit_status']
            credit_line.notes = form.cleaned_data.get('notes', '')
            credit_line.assigned_by = request.user
            credit_line.save()

        messages.success(
            request,
            f"KYC & Credit Line evaluation for {borrower.username} updated! "
            f"Status: {borrower.get_kyc_status_display()}, Limit: ₱{credit_line.credit_limit:,.2f}."
        )
    else:
        messages.error(request, f"Review not saved:{form.errors.as_text()}")
    return redirect('admin_borrower_detail', user_id=borrower.id)


@credit_admin_required
@require_POST
def admin_adjust_credit_limit(request, user_id):
    """Quick adjust credit ceiling and tier."""
    borrower = get_object_or_404(User, id=user_id, role='BORROWER')
    credit_line, _ = CreditLine.objects.get_or_create(borrower=borrower)

    form = AdjustCreditLimitForm(request.POST, instance=credit_line)
    if form.is_valid():
        cl = form.save(commit=False)
        cl.assigned_by = request.user
        cl.save()
        messages.success(request, f"Credit line for {borrower.username} adjusted to ₱{cl.credit_limit:,.2f}.")
    else:
        messages.error(request, f"Credit limit was not changed:{form.errors.as_text()}")
    return redirect('admin_borrower_detail', user_id=borrower.id)


@credit_admin_required
def admin_loans_directory(request):
    """
    Search and Filter across all purchase financing drawdowns:
    Reference, borrower, merchant, tenure (1, 3, 6 mo), status, category.
    """
    FinancingEngine.sync_overdue_status()
    query = request.GET.get('q', '').strip()
    tenure_filter = request.GET.get('tenure', '')
    status_filter = request.GET.get('status', '')
    category_filter = request.GET.get('category', '')
    progress_filter = request.GET.get('progress', '')

    money = DecimalField(max_digits=14, decimal_places=2)
    loans = PurchaseDrawdown.objects.select_related('borrower', 'category').prefetch_related('installments').annotate(
        paid_total=Coalesce(Sum('installments__amount_paid'), Value(Decimal('0.00')), output_field=money),
    ).annotate(
        paid_pct=ExpressionWrapper(
            F('paid_total') * Value(Decimal('100')) / F('total_payable_amount'),
            output_field=DecimalField(max_digits=9, decimal_places=4),
        )
    )

    if query:
        loans = loans.filter(
            Q(reference_number__icontains=query) |
            Q(merchant_name__icontains=query) |
            Q(order_number__icontains=query) |
            Q(borrower__username__icontains=query) |
            Q(borrower__first_name__icontains=query) |
            Q(borrower__last_name__icontains=query)
        )

    if tenure_filter:
        loans = loans.filter(tenure_months=tenure_filter)

    if status_filter:
        loans = loans.filter(status=status_filter)

    if category_filter:
        loans = loans.filter(category_id=category_filter)

    if progress_filter == 'NOT_STARTED':
        loans = loans.filter(paid_total__lte=0)
    elif progress_filter == 'EARLY':
        loans = loans.filter(paid_total__gt=0, paid_pct__lt=50)
    elif progress_filter == 'HALFWAY':
        loans = loans.filter(paid_pct__gte=50, paid_pct__lt=100)
    elif progress_filter == 'PAID':
        loans = loans.filter(paid_pct__gte=100)

    categories = ProductCategory.objects.all()

    context = {
        'loans': loans,
        'categories': categories,
        'query': query,
        'tenure_filter': tenure_filter,
        'status_filter': status_filter,
        'category_filter': category_filter,
        'progress_filter': progress_filter,
        'progress_choices': list(PROGRESS_BUCKETS.items()),
        'status_choices': PurchaseDrawdown.STATUS_CHOICES,
        'total_count': loans.count(),
    }
    return render(request, 'credit/admin_loans_directory.html', context)


@credit_admin_required
def admin_repayments_ledger(request):
    """
    Comprehensive Repayment Ledger:
    Filter by payment method, date range, or borrower.
    """
    method_filter = request.GET.get('method', '')
    query = request.GET.get('q', '').strip()
    date_from = _parse_date(request.GET.get('date_from'))
    date_to = _parse_date(request.GET.get('date_to'))

    payments = RepaymentTransaction.objects.select_related(
        'borrower', 'installment__loan', 'logged_by'
    ).order_by('-payment_date')

    if method_filter:
        payments = payments.filter(payment_method=method_filter)

    if date_from:
        payments = payments.filter(payment_date__date__gte=date_from)
    if date_to:
        payments = payments.filter(payment_date__date__lte=date_to)

    if query:
        payments = payments.filter(
            Q(reference_number__icontains=query) |
            Q(payment_reference__icontains=query) |
            Q(borrower__username__icontains=query) |
            Q(borrower__first_name__icontains=query) |
            Q(borrower__last_name__icontains=query)
        )

    total_amount = payments.aggregate(total=Sum('amount_paid'))['total'] or Decimal('0.00')

    context = {
        'payments': payments,
        'method_filter': method_filter,
        'query': query,
        'date_from': date_from.isoformat() if date_from else '',
        'date_to': date_to.isoformat() if date_to else '',
        'total_amount': total_amount,
    }
    return render(request, 'credit/admin_repayments_ledger.html', context)


@credit_admin_required
def admin_financial_reports(request):
    """
    Executive Financial Reports:
    - Daily Collection Summary (by payment method & allocation)
    - Revolving Credit Portfolio Utilization
    - Overdue Loan Register & Delinquency Tracking
    - Exportable to CSV & Printable Layout
    """
    FinancingEngine.sync_overdue_status()
    today = timezone.now().date()
    report_date = _parse_date(request.GET.get('date')) or today
    if report_date > today:
        report_date = today

    # 1. Daily Collection Summary (for the selected date, default today)
    today_txns = RepaymentTransaction.objects.filter(payment_date__date=report_date)
    today_total = today_txns.aggregate(total=Sum('amount_paid'))['total'] or Decimal('0.00')
    today_principal = today_txns.aggregate(total=Sum('principal_allocated'))['total'] or Decimal('0.00')
    today_interest = today_txns.aggregate(total=Sum('interest_allocated'))['total'] or Decimal('0.00')
    today_penalties = today_txns.aggregate(total=Sum('penalty_allocated'))['total'] or Decimal('0.00')

    # Breakdown by payment method today
    methods_breakdown = today_txns.values('payment_method').annotate(
        total=Sum('amount_paid'),
        count=Count('id')
    ).order_by('-total')

    # 2. Revolving Credit Portfolio Utilization
    portfolio_approved = CreditLine.objects.aggregate(total=Sum('credit_limit'))['total'] or Decimal('0.00')
    portfolio_drawn = CreditLine.objects.aggregate(total=Sum('utilized_balance'))['total'] or Decimal('0.00')
    portfolio_available = max(Decimal('0.00'), portfolio_approved - portfolio_drawn)
    portfolio_util_pct = (portfolio_drawn / portfolio_approved * Decimal('100.0')) if portfolio_approved > 0 else Decimal('0.0')

    # 3. Overdue Loan Register (Delinquency)
    overdue_installments = InstallmentSchedule.objects.filter(
        status='OVERDUE'
    ).select_related('loan__borrower', 'loan').order_by('due_date')

    total_overdue_principal = overdue_installments.aggregate(total=Sum('principal_amount'))['total'] or Decimal('0.00')
    total_accrued_penalties = overdue_installments.aggregate(total=Sum('late_penalty'))['total'] or Decimal('0.00')

    # 7-day collection trend ending on the selected date
    seven_days_ago = report_date - datetime.timedelta(days=6)
    recent_collections_daily = []
    for d in range(7):
        cur_day = seven_days_ago + datetime.timedelta(days=d)
        day_sum = RepaymentTransaction.objects.filter(payment_date__date=cur_day).aggregate(total=Sum('amount_paid'))['total'] or Decimal('0.00')
        recent_collections_daily.append({
            'date': cur_day.strftime('%b %d'),
            'amount': float(day_sum)
        })

    context = {
        'today': today,
        'report_date': report_date,
        'is_today': report_date == today,
        'today_total': today_total,
        'today_principal': today_principal,
        'today_interest': today_interest,
        'today_penalties': today_penalties,
        'methods_breakdown': methods_breakdown,
        'portfolio_approved': portfolio_approved,
        'portfolio_drawn': portfolio_drawn,
        'portfolio_available': portfolio_available,
        'portfolio_util_pct': round(portfolio_util_pct, 1),
        'overdue_installments': overdue_installments,
        'total_overdue_principal': total_overdue_principal,
        'total_accrued_penalties': total_accrued_penalties,
        'recent_collections_daily': recent_collections_daily,
    }
    return render(request, 'credit/admin_financial_reports.html', context)


@credit_admin_required
def export_collections_csv(request):
    """Export daily collections ledger to CSV."""
    report_date = _parse_date(request.GET.get('date'))
    stamp = report_date.strftime("%Y%m%d") if report_date else timezone.now().strftime("%Y%m%d")
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="FlexiPay_Collections_{stamp}.csv"'

    writer = csv.writer(response)
    writer.writerow([
        'Receipt Reference', 'Payment Date', 'Borrower Username', 'Borrower Full Name',
        'Loan Reference', 'Installment #', 'Payment Method', 'External Ref ID',
        'Amount Paid (PHP)', 'Principal (PHP)', 'Interest/Fee (PHP)', 'Late Penalty (PHP)'
    ])

    payments = RepaymentTransaction.objects.select_related('borrower', 'installment__loan').order_by('-payment_date')
    if report_date:
        payments = payments.filter(payment_date__date=report_date)
    for p in payments:
        writer.writerow([
            p.reference_number,
            p.payment_date.strftime('%Y-%m-%d %H:%M'),
            p.borrower.username,
            f"{p.borrower.first_name} {p.borrower.last_name}",
            p.installment.loan.reference_number,
            p.installment.installment_number,
            p.get_payment_method_display(),
            p.payment_reference,
            f"{p.amount_paid:.2f}",
            f"{p.principal_allocated:.2f}",
            f"{p.interest_allocated:.2f}",
            f"{p.penalty_allocated:.2f}"
        ])

    return response


@credit_admin_required
def export_overdue_csv(request):
    """Export overdue delinquency register to CSV."""
    FinancingEngine.sync_overdue_status()
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="FlexiPay_Overdue_Register_{timezone.now().strftime("%Y%m%d")}.csv"'

    writer = csv.writer(response)
    writer.writerow([
        'Loan Reference', 'Borrower Username', 'Borrower Full Name', 'Phone Number',
        'Email', 'Merchant', 'Installment #', 'Due Date', 'Days Past Due',
        'Principal Due (PHP)', 'Interest Due (PHP)', 'Late Penalty (PHP)', 'Total Outstanding (PHP)'
    ])

    overdue_items = InstallmentSchedule.objects.filter(status='OVERDUE').select_related('loan__borrower', 'loan')
    for item in overdue_items:
        writer.writerow([
            item.loan.reference_number,
            item.loan.borrower.username,
            f"{item.loan.borrower.first_name} {item.loan.borrower.last_name}",
            item.loan.borrower.phone_number or 'N/A',
            item.loan.borrower.email,
            item.loan.merchant_name,
            item.installment_number,
            item.due_date.strftime('%Y-%m-%d'),
            item.days_overdue,
            f"{item.principal_amount:.2f}",
            f"{item.interest_amount:.2f}",
            f"{item.late_penalty:.2f}",
            f"{item.current_total_payable:.2f}"
        ])

    return response


@credit_admin_required
@require_POST
def admin_loan_review(request, reference_number):
    """Approve or reject a pending loan conversion."""
    loan = get_object_or_404(PurchaseDrawdown, reference_number=reference_number)
    form = LoanReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request, f"Review not saved:{form.errors.as_text()}")
        return redirect('loan_detail', reference_number=loan.reference_number)
    decision = form.cleaned_data['decision']
    notes = form.cleaned_data.get('notes', '')
    try:
        if decision == 'APPROVE':
            FinancingEngine.approve_drawdown(loan, approved_by=request.user, notes=notes)
            messages.success(
                request,
                f"Loan {loan.reference_number} approved. ₱{loan.purchase_amount:,.2f} was drawn from "
                f"{loan.borrower.username}'s credit line and the installment schedule was generated."
            )
        else:
            FinancingEngine.reject_drawdown(loan, rejected_by=request.user, notes=notes)
            messages.success(request, f"Loan {loan.reference_number} rejected. The credit hold was released.")
    except ValueError as e:
        messages.error(request, f"Could not review loan: {e}")
    return redirect('loan_detail', reference_number=loan.reference_number)


@credit_admin_required
def admin_categories(request):
    """Manage product financing categories from the admin portal."""
    edit_id = request.GET.get('edit') or request.POST.get('category_id')
    instance = get_object_or_404(ProductCategory, pk=edit_id) if edit_id else None

    if request.method == 'POST':
        form = ProductCategoryForm(request.POST, instance=instance)
        if form.is_valid():
            category = form.save()
            messages.success(request, f"Category '{category.name}' {'updated' if instance else 'created'}.")
            return redirect('admin_categories')
        messages.error(request, "Please correct the category details below.")
    else:
        form = ProductCategoryForm(instance=instance)

    categories = ProductCategory.objects.annotate(loan_count=Count('loans'))
    return render(request, 'credit/admin_categories.html', {
        'form': form,
        'editing': instance,
        'categories': categories,
    })


@credit_admin_required
@require_POST
def admin_category_delete(request, category_id):
    category = get_object_or_404(ProductCategory, pk=category_id)
    if category.loans.exists():
        messages.error(
            request,
            f"'{category.name}' is used by {category.loans.count()} loan(s) and cannot be deleted. Rename it instead."
        )
    else:
        name = category.name
        category.delete()
        messages.success(request, f"Category '{name}' deleted.")
    return redirect('admin_categories')
