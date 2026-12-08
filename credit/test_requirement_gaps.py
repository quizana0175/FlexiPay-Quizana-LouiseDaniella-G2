"""Tests for the requirement gaps closed in December 2026:
overdue sweep, loan approval, proof of income, search filters, categories, report dates."""
import datetime
import io
import shutil
import tempfile
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from credit.models import CreditLine, InstallmentSchedule, ProductCategory, PurchaseDrawdown, RepaymentTransaction
from credit.services import FinancingEngine

PASSWORD = 'StrongDistinctPassword8!'


class GapTestBase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='gap_admin', email='gap_admin@example.com', password=PASSWORD, role='ADMIN', is_staff=True,
        )
        self.borrower = self.make_borrower('gap_borrower')
        self.category = ProductCategory.objects.create(name='Gadgets', code='gadgets')

    def make_borrower(self, username, limit=Decimal('20000.00')):
        user = User.objects.create_user(
            username=username, email=f'{username}@example.com', password=PASSWORD,
            role='BORROWER', kyc_status='VERIFIED', repayment_score=700,
        )
        credit_line, _ = CreditLine.objects.get_or_create(borrower=user)
        credit_line.credit_limit = limit
        credit_line.status = 'ACTIVE'
        credit_line.save()
        return user

    def submit(self, borrower=None, amount='3000.00', tenure=3, order='ORD-1'):
        return FinancingEngine.create_drawdown(
            borrower=borrower or self.borrower, merchant_name='Shop', order_number=order,
            category=self.category, item_description='Item', purchase_amount=Decimal(amount),
            tenure_months=tenure,
        )

    def active_loan(self, **kwargs):
        return FinancingEngine.approve_drawdown(self.submit(**kwargs), approved_by=self.admin)

    def backdate(self, installment, days):
        installment.due_date = timezone.now().date() - datetime.timedelta(days=days)
        installment.save(update_fields=['due_date'])

    def score(self, user=None):
        return User.objects.get(pk=(user or self.borrower).pk).repayment_score

    def login_admin(self):
        self.client.login(username='gap_admin', password=PASSWORD)


class OverdueSweepTests(GapTestBase):
    def test_sweep_marks_past_due_installment_overdue_with_penalty_and_score_drop(self):
        loan = self.active_loan()
        inst = loan.installments.get(installment_number=1)
        self.backdate(inst, 5)

        result = FinancingEngine.sync_overdue_status()

        inst.refresh_from_db()
        self.assertEqual(result['newly_overdue'], 1)
        self.assertEqual(inst.status, 'OVERDUE')
        self.assertEqual(inst.late_penalty, FinancingEngine.calculate_late_penalty(inst.total_due, 5))
        self.assertEqual(self.score(), 680)
        # Later installments are not touched.
        self.assertEqual(loan.installments.get(installment_number=2).status, 'PENDING')

    def test_sweep_is_idempotent(self):
        inst = self.active_loan().installments.get(installment_number=1)
        self.backdate(inst, 5)
        FinancingEngine.sync_overdue_status()
        FinancingEngine.sync_overdue_status()
        self.assertEqual(self.score(), 680)

    def test_score_keeps_dropping_every_30_days_unpaid(self):
        inst = self.active_loan().installments.get(installment_number=1)
        self.backdate(inst, 5)
        FinancingEngine.sync_overdue_status()
        self.assertEqual(self.score(), 680)
        self.backdate(inst, 35)
        FinancingEngine.sync_overdue_status()
        self.assertEqual(self.score(), 660)

    def test_penalty_grows_daily_until_paid(self):
        inst = self.active_loan().installments.get(installment_number=1)
        self.backdate(inst, 3)
        FinancingEngine.sync_overdue_status()
        inst.refresh_from_db()
        first = inst.late_penalty
        self.backdate(inst, 6)
        FinancingEngine.sync_overdue_status()
        inst.refresh_from_db()
        self.assertEqual(inst.late_penalty, first + Decimal('30.00'))

    def test_late_payment_after_sweep_does_not_double_penalize_score(self):
        inst = self.active_loan().installments.get(installment_number=1)
        self.backdate(inst, 5)
        FinancingEngine.sync_overdue_status()
        inst.refresh_from_db()
        FinancingEngine.process_repayment(inst, inst.current_total_payable, 'GCASH', 'REF-LATE-1')
        inst.refresh_from_db()
        self.assertEqual(inst.status, 'PAID')
        self.assertEqual(self.score(), 680)

    def test_late_payment_without_sweep_still_penalizes_once(self):
        inst = self.active_loan().installments.get(installment_number=1)
        self.backdate(inst, 5)
        total = inst.total_due + FinancingEngine.calculate_late_penalty(inst.total_due, 5)
        FinancingEngine.process_repayment(inst, total, 'GCASH', 'REF-LATE-2')
        self.assertEqual(self.score(), 680)
        FinancingEngine.sync_overdue_status()
        self.assertEqual(self.score(), 680)

    def test_loan_defaults_after_60_days_and_credit_line_freezes(self):
        loan = self.active_loan()
        inst = loan.installments.get(installment_number=1)
        self.backdate(inst, 59)
        FinancingEngine.sync_overdue_status()
        loan.refresh_from_db()
        self.assertEqual(loan.status, 'ACTIVE')

        self.backdate(inst, 60)
        result = FinancingEngine.sync_overdue_status()
        loan.refresh_from_db()
        self.assertEqual(result['loans_defaulted'], 1)
        self.assertEqual(loan.status, 'DEFAULTED')
        self.assertEqual(CreditLine.objects.get(borrower=self.borrower).status, 'FROZEN')

    def test_defaulted_loan_returns_to_active_when_caught_up(self):
        loan = self.active_loan()
        inst = loan.installments.get(installment_number=1)
        self.backdate(inst, 61)
        FinancingEngine.sync_overdue_status()
        inst.refresh_from_db()
        FinancingEngine.process_repayment(inst, inst.current_total_payable, 'MAYA', 'REF-CATCHUP')
        FinancingEngine.sync_overdue_status()
        loan.refresh_from_db()
        self.assertEqual(loan.status, 'ACTIVE')
        # The frozen line stays frozen until an administrator reactivates it.
        self.assertEqual(CreditLine.objects.get(borrower=self.borrower).status, 'FROZEN')

    def test_defaulted_loan_paid_in_full_is_completed(self):
        loan = self.active_loan(tenure=1)
        inst = loan.installments.get()
        self.backdate(inst, 70)
        FinancingEngine.sync_overdue_status()
        inst.refresh_from_db()
        FinancingEngine.process_repayment(inst, inst.current_total_payable, 'MAYA', 'REF-FULL')
        loan.refresh_from_db()
        self.assertEqual(loan.status, 'COMPLETED')

    def test_management_command_runs_sweep(self):
        inst = self.active_loan().installments.get(installment_number=1)
        self.backdate(inst, 2)
        call_command('mark_overdue', stdout=io.StringIO())
        inst.refresh_from_db()
        self.assertEqual(inst.status, 'OVERDUE')

    def test_reports_dashboard_and_filters_pick_up_swept_overdue_loans(self):
        loan = self.active_loan()
        self.backdate(loan.installments.get(installment_number=1), 4)
        self.login_admin()

        dashboard = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(dashboard.context['overdue_count'], 1)

        reports = self.client.get(reverse('admin_financial_reports'))
        self.assertEqual(reports.context['overdue_installments'].count(), 1)

        directory = self.client.get(reverse('admin_borrower_directory'), {'delinquency': 'DELINQUENT'})
        self.assertEqual(list(directory.context['borrowers']), [self.borrower])

        csv_response = self.client.get(reverse('export_overdue_csv'))
        self.assertIn(loan.reference_number, csv_response.content.decode())

    def test_borrower_directory_defaulted_filter(self):
        loan = self.active_loan()
        self.backdate(loan.installments.get(installment_number=1), 65)
        self.make_borrower('current_borrower')
        self.login_admin()
        response = self.client.get(reverse('admin_borrower_directory'), {'delinquency': 'DEFAULTED'})
        self.assertEqual(list(response.context['borrowers']), [self.borrower])


class LoanApprovalTests(GapTestBase):
    def test_submission_is_pending_and_does_not_charge_credit(self):
        loan = self.submit(amount='5000.00')
        credit_line = CreditLine.objects.get(borrower=self.borrower)
        self.assertEqual(loan.status, 'PENDING')
        self.assertEqual(loan.installments.count(), 0)
        self.assertEqual(credit_line.utilized_balance, Decimal('0.00'))
        self.assertEqual(credit_line.pending_hold_total, Decimal('5000.00'))
        self.assertEqual(credit_line.available_for_new_drawdown, Decimal('15000.00'))

    def test_pending_requests_cannot_exceed_the_limit_together(self):
        self.submit(amount='15000.00', order='ORD-A')
        with self.assertRaises(ValueError):
            self.submit(amount='6000.00', order='ORD-B')

    def test_drawdown_form_counts_pending_holds(self):
        self.submit(amount='15000.00', order='ORD-A')
        self.client.login(username='gap_borrower', password=PASSWORD)
        response = self.client.post(reverse('drawdown_create'), {
            'merchant_name': 'Shop', 'order_number': 'ORD-B', 'category': self.category.pk,
            'item_description': 'Item', 'purchase_amount': '6000.00', 'tenure_months': '3',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PurchaseDrawdown.objects.filter(borrower=self.borrower).count(), 1)

    def test_admin_approves_loan_and_credit_is_deducted(self):
        loan = self.submit(amount='3000.00', tenure=3)
        self.login_admin()
        response = self.client.post(reverse('admin_loan_review', args=[loan.reference_number]), {'decision': 'APPROVE'})
        self.assertRedirects(response, reverse('loan_detail', args=[loan.reference_number]))
        loan.refresh_from_db()
        self.assertEqual(loan.status, 'ACTIVE')
        self.assertEqual(loan.reviewed_by, self.admin)
        self.assertEqual(loan.installments.count(), 3)
        self.assertEqual(CreditLine.objects.get(borrower=self.borrower).utilized_balance, Decimal('3000.00'))
        first_due = loan.installments.get(installment_number=1).due_date
        self.assertEqual(first_due, timezone.now().date() + datetime.timedelta(days=30))

    def test_reject_requires_reason_and_releases_hold(self):
        loan = self.submit(amount='3000.00')
        self.login_admin()
        url = reverse('admin_loan_review', args=[loan.reference_number])
        self.client.post(url, {'decision': 'REJECT', 'notes': ''})
        loan.refresh_from_db()
        self.assertEqual(loan.status, 'PENDING')

        self.client.post(url, {'decision': 'REJECT', 'notes': 'Income does not support this amount.'})
        loan.refresh_from_db()
        self.assertEqual(loan.status, 'REJECTED')
        self.assertEqual(loan.review_notes, 'Income does not support this amount.')
        self.assertEqual(CreditLine.objects.get(borrower=self.borrower).pending_hold_total, Decimal('0.00'))

    def test_approval_rechecks_available_credit(self):
        loan = self.submit(amount='3000.00')
        credit_line = CreditLine.objects.get(borrower=self.borrower)
        credit_line.credit_limit = Decimal('2000.00')
        credit_line.save()
        with self.assertRaises(ValueError):
            FinancingEngine.approve_drawdown(loan, approved_by=self.admin)

    def test_loan_cannot_be_approved_twice(self):
        loan = self.active_loan()
        with self.assertRaises(ValueError):
            FinancingEngine.approve_drawdown(loan, approved_by=self.admin)

    def test_borrower_cannot_review_loans(self):
        loan = self.submit()
        self.client.login(username='gap_borrower', password=PASSWORD)
        self.client.post(reverse('admin_loan_review', args=[loan.reference_number]), {'decision': 'APPROVE'})
        loan.refresh_from_db()
        self.assertEqual(loan.status, 'PENDING')

    def test_admin_dashboard_lists_pending_loans(self):
        loan = self.submit()
        self.login_admin()
        response = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(response.context['pending_loan_count'], 1)
        self.assertContains(response, loan.reference_number)


class ProofOfIncomeTests(GapTestBase):
    def setUp(self):
        super().setUp()
        self.media_dir = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media_dir)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media_dir, ignore_errors=True)
        super().tearDown()

    def profile_data(self, **extra):
        data = {
            'first_name': 'Gap', 'last_name': 'Borrower', 'email': 'gap_borrower@example.com',
            'employment_status': 'EMPLOYED', 'monthly_income': '30000.00', 'id_type': 'NATIONAL_ID',
        }
        data.update(extra)
        return data

    def test_borrower_uploads_proof_of_income_and_admin_can_view_it(self):
        self.client.login(username='gap_borrower', password=PASSWORD)
        upload = SimpleUploadedFile('payslip.pdf', b'%PDF-1.4 payslip', content_type='application/pdf')
        response = self.client.post(reverse('profile_edit'), self.profile_data(income_document=upload))
        self.assertRedirects(response, reverse('profile'))
        self.borrower.refresh_from_db()
        self.assertTrue(self.borrower.income_document.name.startswith('income_docs/'))

        own = self.client.get(reverse('view_income_document', args=[self.borrower.pk]))
        self.assertEqual(own.status_code, 200)

        self.login_admin()
        detail = self.client.get(reverse('admin_borrower_detail', args=[self.borrower.pk]))
        self.assertContains(detail, reverse('view_income_document', args=[self.borrower.pk]))
        as_admin = self.client.get(reverse('view_income_document', args=[self.borrower.pk]))
        self.assertEqual(as_admin.status_code, 200)

    def test_other_borrower_cannot_view_proof_of_income(self):
        self.borrower.income_document = SimpleUploadedFile('payslip.pdf', b'%PDF-1.4', content_type='application/pdf')
        self.borrower.save()
        self.make_borrower('nosy_borrower')
        self.client.login(username='nosy_borrower', password=PASSWORD)
        response = self.client.get(reverse('view_income_document', args=[self.borrower.pk]))
        self.assertEqual(response.status_code, 404)

    def test_unsupported_file_type_is_rejected(self):
        self.client.login(username='gap_borrower', password=PASSWORD)
        upload = SimpleUploadedFile('payslip.exe', b'MZ', content_type='application/octet-stream')
        response = self.client.post(reverse('profile_edit'), self.profile_data(income_document=upload))
        self.assertEqual(response.status_code, 200)
        self.borrower.refresh_from_db()
        self.assertFalse(self.borrower.income_document)


class SearchFilterTests(GapTestBase):
    def test_loans_filter_by_payment_progress(self):
        untouched = self.active_loan(order='ORD-NONE')
        partly = self.active_loan(order='ORD-PART')
        inst = partly.installments.get(installment_number=1)
        FinancingEngine.process_repayment(inst, inst.total_due, 'GCASH', 'REF-P1')
        settled = self.active_loan(order='ORD-DONE', tenure=1, amount='1000.00')
        inst = settled.installments.get()
        FinancingEngine.process_repayment(inst, inst.total_due, 'GCASH', 'REF-D1')

        self.login_admin()
        url = reverse('admin_loans_directory')

        def refs(progress):
            response = self.client.get(url, {'progress': progress})
            return {loan.reference_number for loan in response.context['loans']}

        self.assertEqual(refs('NOT_STARTED'), {untouched.reference_number})
        self.assertEqual(refs('EARLY'), {partly.reference_number})
        self.assertEqual(refs('HALFWAY'), set())
        self.assertEqual(refs('PAID'), {settled.reference_number})

    def test_loans_filter_by_pending_status(self):
        pending = self.submit(order='ORD-PEND')
        self.active_loan(order='ORD-ACT')
        self.login_admin()
        response = self.client.get(reverse('admin_loans_directory'), {'status': 'PENDING'})
        self.assertEqual([loan.pk for loan in response.context['loans']], [pending.pk])

    def test_repayments_ledger_filters_by_date_range(self):
        loan = self.active_loan()
        old = FinancingEngine.process_repayment(loan.installments.get(installment_number=1), Decimal('100.00'), 'GCASH', 'REF-OLD')
        new = FinancingEngine.process_repayment(loan.installments.get(installment_number=1), Decimal('100.00'), 'GCASH', 'REF-NEW')
        RepaymentTransaction.objects.filter(pk=old.pk).update(payment_date=timezone.now() - datetime.timedelta(days=10))

        self.login_admin()
        url = reverse('admin_repayments_ledger')
        today = timezone.now().date()
        recent = self.client.get(url, {'date_from': (today - datetime.timedelta(days=2)).isoformat()})
        self.assertEqual([p.pk for p in recent.context['payments']], [new.pk])
        older = self.client.get(url, {'date_to': (today - datetime.timedelta(days=5)).isoformat()})
        self.assertEqual([p.pk for p in older.context['payments']], [old.pk])
        bad = self.client.get(url, {'date_from': 'not-a-date'})
        self.assertEqual(bad.context['payments'].count(), 2)


class CategoryManagementTests(GapTestBase):
    def test_admin_creates_edits_and_deletes_category(self):
        self.login_admin()
        url = reverse('admin_categories')
        self.client.post(url, {'name': 'Furniture', 'code': 'furniture', 'description': '', 'icon': 'sofa'})
        category = ProductCategory.objects.get(code='furniture')

        self.client.post(url, {'category_id': category.pk, 'name': 'Home Furniture', 'code': 'furniture', 'description': '', 'icon': 'sofa'})
        category.refresh_from_db()
        self.assertEqual(category.name, 'Home Furniture')

        self.client.post(reverse('admin_category_delete', args=[category.pk]))
        self.assertFalse(ProductCategory.objects.filter(pk=category.pk).exists())

    def test_category_in_use_cannot_be_deleted(self):
        self.submit()
        self.login_admin()
        self.client.post(reverse('admin_category_delete', args=[self.category.pk]))
        self.assertTrue(ProductCategory.objects.filter(pk=self.category.pk).exists())

    def test_borrower_cannot_manage_categories(self):
        self.client.login(username='gap_borrower', password=PASSWORD)
        self.client.post(reverse('admin_categories'), {'name': 'Hack', 'code': 'hack', 'icon': 'x'})
        self.assertFalse(ProductCategory.objects.filter(code='hack').exists())


class DailyCollectionDateTests(GapTestBase):
    def test_collection_summary_for_a_chosen_date(self):
        loan = self.active_loan()
        inst = loan.installments.get(installment_number=1)
        txn = FinancingEngine.process_repayment(inst, Decimal('250.00'), 'GCASH', 'REF-DAY')
        three_days_ago = timezone.now() - datetime.timedelta(days=3)
        RepaymentTransaction.objects.filter(pk=txn.pk).update(payment_date=three_days_ago)

        self.login_admin()
        url = reverse('admin_financial_reports')
        self.assertEqual(self.client.get(url).context['today_total'], Decimal('0.00'))
        past = self.client.get(url, {'date': three_days_ago.date().isoformat()})
        self.assertEqual(past.context['today_total'], Decimal('250.00'))
        self.assertFalse(past.context['is_today'])

        csv_day = self.client.get(reverse('export_collections_csv'), {'date': three_days_ago.date().isoformat()})
        self.assertIn(txn.reference_number, csv_day.content.decode())
        csv_today = self.client.get(reverse('export_collections_csv'), {'date': timezone.now().date().isoformat()})
        self.assertNotIn(txn.reference_number, csv_today.content.decode())

    def test_future_date_falls_back_to_today(self):
        self.login_admin()
        future = (timezone.now().date() + datetime.timedelta(days=5)).isoformat()
        response = self.client.get(reverse('admin_financial_reports'), {'date': future})
        self.assertEqual(response.context['report_date'], timezone.now().date())
