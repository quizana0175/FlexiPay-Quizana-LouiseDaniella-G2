import datetime
from decimal import Decimal
from django.test import TestCase, Client, RequestFactory
from django.urls import reverse
from django.utils import timezone
from django.contrib.auth.models import AnonymousUser
from accounts.models import User
from credit.models import CreditLine, ProductCategory, PurchaseDrawdown, InstallmentSchedule, RepaymentTransaction
from credit.services import FinancingEngine
from flexipay_project.urls import custom_500


def create_active_loan(**kwargs):
    """Submit a drawdown and approve it, as a credit administrator would."""
    loan = FinancingEngine.create_drawdown(**kwargs)
    return FinancingEngine.approve_drawdown(loan)


class FinancingEngineTests(TestCase):
    def setUp(self):
        self.borrower = User.objects.create_user(
            username='engine_borrower',
            email='borrower@flexi.ph',
            password='Password123!',
            role='BORROWER',
            kyc_status='VERIFIED',
            repayment_score=700
        )
        self.credit_line, _ = CreditLine.objects.get_or_create(
            borrower=self.borrower,
            defaults={
                'credit_limit': Decimal('20000.00'),
                'utilized_balance': Decimal('0.00'),
                'status': 'ACTIVE',
            }
        )
        self.credit_line.credit_limit = Decimal('20000.00')
        self.credit_line.status = 'ACTIVE'
        self.credit_line.save()

        self.category = ProductCategory.objects.create(
            name='Gadgets',
            code='gadgets',
            icon='smartphone'
        )

    def test_amortization_simulation_calculation(self):
        """Simulation correctly calculates interest and monthly installment."""
        # 1 Month tenure: 0% promo interest, ₱50 fee
        sim_1 = FinancingEngine.calculate_simulation(10000.00, 1)
        self.assertEqual(sim_1['total_interest'], Decimal('0.00'))
        self.assertEqual(sim_1['processing_fee'], Decimal('50.00'))
        self.assertEqual(sim_1['total_payable'], Decimal('10050.00'))
        self.assertEqual(sim_1['monthly_installment'], Decimal('10050.00'))

        # 3 Month tenure: 2.5% per month, ₱150 fee
        sim_3 = FinancingEngine.calculate_simulation(10000.00, 3)
        # Interest = 10000 * 0.025 * 3 = 750.00
        self.assertEqual(sim_3['total_interest'], Decimal('750.00'))
        self.assertEqual(sim_3['processing_fee'], Decimal('150.00'))
        self.assertEqual(sim_3['total_payable'], Decimal('10900.00'))
        # Monthly = 10900 / 3 = 3633.33
        self.assertEqual(sim_3['monthly_installment'], Decimal('3633.33'))

    def test_create_drawdown_deducts_available_credit_in_real_time(self):
        """Creating a purchase loan immediately deducts drawn amount from available credit."""
        loan = create_active_loan(
            borrower=self.borrower,
            merchant_name='Shopee Mall',
            order_number='SP-12345',
            category=self.category,
            item_description='Wireless Headphones',
            purchase_amount=Decimal('6000.00'),
            tenure_months=3
        )
        self.credit_line.refresh_from_db()
        # Initial limit was 20000. Utilized is now 6000. Available must be 14000.
        self.assertEqual(self.credit_line.utilized_balance, Decimal('6000.00'))
        self.assertEqual(self.credit_line.available_credit, Decimal('14000.00'))

        # Check installments generation: 3 installments
        self.assertEqual(loan.installments.count(), 3)
        inst_1 = loan.installments.get(installment_number=1)
        self.assertEqual(inst_1.status, 'PENDING')
        self.assertGreater(inst_1.due_date, timezone.now().date())

    def test_drawdown_exceeding_credit_limit_fails(self):
        """Drawdown fails if order amount exceeds real-time available limit."""
        with self.assertRaises(ValueError):
            create_active_loan(
                borrower=self.borrower,
                merchant_name='Lazada PH',
                order_number='LZD-99999',
                category=self.category,
                item_description='High-End Laptop',
                purchase_amount=Decimal('25000.00'), # Exceeds 20,000 limit
                tenure_months=6
            )

    def test_repayment_settlement_and_balance_restoral(self):
        """Repayment settles installment, restores credit limit in real time, and boosts score."""
        loan = create_active_loan(
            borrower=self.borrower,
            merchant_name='Power Mac',
            order_number='PMC-888',
            category=self.category,
            item_description='Smart Watch',
            purchase_amount=Decimal('9000.00'),
            tenure_months=3
        )
        self.credit_line.refresh_from_db()
        self.assertEqual(self.credit_line.utilized_balance, Decimal('9000.00'))
        initial_score = self.borrower.repayment_score

        inst_1 = loan.installments.get(installment_number=1)
        # Settle installment 1
        txn = FinancingEngine.process_repayment(
            installment=inst_1,
            amount_paid=inst_1.total_due,
            payment_method='GCASH',
            payment_reference='GCASH-REF-001',
            logged_by=self.borrower
        )

        inst_1.refresh_from_db()
        self.assertEqual(inst_1.status, 'PAID')

        # Check real-time credit limit restoral: utilized balance must decrease by principal paid
        self.credit_line.refresh_from_db()
        self.assertEqual(self.credit_line.utilized_balance, Decimal('9000.00') - inst_1.principal_amount)
        self.assertEqual(self.credit_line.available_credit, Decimal('20000.00') - self.credit_line.utilized_balance)

        # Repayment score must increase on time (+15 points)
        self.borrower.refresh_from_db()
        self.assertEqual(self.borrower.repayment_score, initial_score + 15)

    def test_overdue_penalty_and_delinquency_handling(self):
        """Overdue installments calculate late penalty formula and adjust repayment score."""
        loan = create_active_loan(
            borrower=self.borrower,
            merchant_name='Merchant Test',
            order_number='ORD-OVERDUE-01',
            category=self.category,
            item_description='Test Product',
            purchase_amount=Decimal('3000.00'),
            tenure_months=1
        )
        inst = loan.installments.get(installment_number=1)
        # Backdate due date to 10 days ago
        inst.due_date = timezone.now().date() - datetime.timedelta(days=10)
        inst.save()

        self.assertTrue(inst.is_overdue)
        self.assertEqual(inst.days_overdue, 10)

        initial_score = self.borrower.repayment_score

        # Process repayment for overdue installment
        total_to_pay = inst.total_due + (inst.total_due * Decimal('0.05')) + Decimal(100.00)
        FinancingEngine.process_repayment(
            installment=inst,
            amount_paid=total_to_pay,
            payment_method='MAYA',
            payment_reference='MAYA-REF-99'
        )

        inst.refresh_from_db()
        self.assertEqual(inst.status, 'PAID')
        self.assertGreater(inst.late_penalty, Decimal('0.00'))

        # Score penalized for late payment (-20 points)
        self.borrower.refresh_from_db()
        self.assertEqual(self.borrower.repayment_score, initial_score - 20)


class CreditAdminViewsAndReportsTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(
            username='admin_reports',
            email='admin@reports.com',
            password='AdminPassword123!',
            role='ADMIN',
            is_staff=True
        )
        self.client.login(username='admin_reports', password='AdminPassword123!')

    def test_admin_dashboard_metrics_render(self):
        """Admin dashboard loads with portfolio and collection summaries."""
        response = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Credit Risk")

    def test_financial_reports_view_and_csv_export(self):
        """Financial reports page and CSV export work properly."""
        res_rep = self.client.get(reverse('admin_financial_reports'))
        self.assertEqual(res_rep.status_code, 200)

        # Test collections CSV export
        res_csv = self.client.get(reverse('export_collections_csv'))
        self.assertEqual(res_csv.status_code, 200)
        self.assertEqual(res_csv['Content-Type'], 'text/csv')

        # Test overdue CSV export
        res_overdue_csv = self.client.get(reverse('export_overdue_csv'))
        self.assertEqual(res_overdue_csv.status_code, 200)
        self.assertEqual(res_overdue_csv['Content-Type'], 'text/csv')


class DrawdownAndPaymentAccessTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.borrower = User.objects.create_user(
            username='drawdown_borrower',
            email='drawdown@example.com',
            password='StrongDistinctPassword8!',
            role='BORROWER',
            kyc_status='VERIFIED',
        )
        self.other_borrower = User.objects.create_user(
            username='other_borrower',
            email='other@example.com',
            password='StrongDistinctPassword8!',
            role='BORROWER',
        )
        self.credit_line = self.borrower.credit_line
        self.credit_line.credit_limit = Decimal('20000.00')
        self.credit_line.status = 'ACTIVE'
        self.credit_line.save()
        self.category = ProductCategory.objects.create(name='Home', code='home')

    def drawdown_data(self, **overrides):
        data = {
            'merchant_name': 'Example Merchant',
            'order_number': 'ORD-100',
            'category': self.category.pk,
            'item_description': 'A household item',
            'purchase_amount': '1000.00',
            'tenure_months': '3',
        }
        data.update(overrides)
        return data

    def create_loan(self, **overrides):
        return create_active_loan(
            borrower=self.borrower,
            merchant_name='Example Merchant',
            order_number='ORD-100',
            category=self.category,
            item_description='A household item',
            purchase_amount=Decimal('1000.00'),
            tenure_months=3,
            **overrides,
        )

    def test_valid_drawdown_form_creates_loan_and_redirects(self):
        self.client.force_login(self.borrower)
        response = self.client.post(reverse('drawdown_create'), self.drawdown_data())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(PurchaseDrawdown.objects.filter(borrower=self.borrower).count(), 1)

    def test_invalid_drawdown_amount_is_rejected_server_side(self):
        self.client.force_login(self.borrower)
        response = self.client.post(
            reverse('drawdown_create'),
            self.drawdown_data(purchase_amount='-10.00'),
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(PurchaseDrawdown.objects.filter(borrower=self.borrower).exists())
        self.assertTrue(response.context['form'].has_error('purchase_amount'))

    def test_duplicate_merchant_order_is_rejected(self):
        self.client.force_login(self.borrower)
        self.client.post(reverse('drawdown_create'), self.drawdown_data())
        response = self.client.post(
            reverse('drawdown_create'),
            self.drawdown_data(merchant_name='example merchant', order_number='ord-100'),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PurchaseDrawdown.objects.filter(borrower=self.borrower).count(), 1)
        self.assertContains(response, 'already been submitted')

    def test_drawdown_requires_login(self):
        response = self.client.get(reverse('drawdown_create'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

    def test_borrower_cannot_view_another_borrowers_loan(self):
        loan = self.create_loan()
        self.client.force_login(self.other_borrower)
        response = self.client.get(reverse('loan_detail', args=[loan.reference_number]))
        self.assertEqual(response.status_code, 404)

    def test_borrower_cannot_pay_another_borrowers_installment(self):
        loan = self.create_loan()
        installment = loan.installments.first()
        self.client.force_login(self.other_borrower)
        response = self.client.get(reverse('pay_installment', args=[installment.pk]))
        self.assertEqual(response.status_code, 404)

    def test_repayment_cannot_exceed_outstanding_balance(self):
        loan = self.create_loan()
        installment = loan.installments.first()
        with self.assertRaises(ValueError):
            FinancingEngine.process_repayment(
                installment=installment,
                amount_paid=installment.current_total_payable + Decimal('0.01'),
                payment_method='GCASH',
                payment_reference='OVERPAY-001',
            )
        self.assertFalse(RepaymentTransaction.objects.exists())

    def test_partial_repayments_settle_only_the_remaining_balance(self):
        loan = self.create_loan()
        installment = loan.installments.first()
        first_payment = (installment.total_due / 2).quantize(Decimal('0.01'))
        FinancingEngine.process_repayment(
            installment=installment,
            amount_paid=first_payment,
            payment_method='GCASH',
            payment_reference='PARTIAL-001',
        )
        installment.refresh_from_db()
        remaining = installment.current_total_payable
        FinancingEngine.process_repayment(
            installment=installment,
            amount_paid=remaining,
            payment_method='GCASH',
            payment_reference='PARTIAL-002',
        )
        installment.refresh_from_db()
        self.assertEqual(installment.status, 'PAID')
        self.assertEqual(installment.amount_paid, installment.total_due)

    def test_paid_installment_cannot_be_paid_twice(self):
        loan = self.create_loan()
        installment = loan.installments.first()
        FinancingEngine.process_repayment(
            installment=installment,
            amount_paid=installment.total_due,
            payment_method='GCASH',
            payment_reference='SETTLE-001',
        )
        with self.assertRaises(ValueError):
            FinancingEngine.process_repayment(
                installment=installment,
                amount_paid=Decimal('1.00'),
                payment_method='GCASH',
                payment_reference='SETTLE-002',
            )

    def test_unmatched_url_uses_custom_not_found_page(self):
        response = self.client.get('/not-a-real-route/')
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Can't Loan Here!", status_code=404)

    def test_server_error_handler_renders_custom_page(self):
        request = RequestFactory().get('/')
        request.user = AnonymousUser()
        response = custom_500(request)
        self.assertContains(response, 'Something went wrong', status_code=500)
