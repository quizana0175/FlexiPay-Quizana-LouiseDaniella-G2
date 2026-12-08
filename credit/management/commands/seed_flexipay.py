import datetime
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.utils import timezone
from accounts.models import User
from credit.models import ProductCategory, CreditLine, PurchaseDrawdown, InstallmentSchedule, RepaymentTransaction
from credit.services import FinancingEngine


class Command(BaseCommand):
    help = 'Seeds initial demonstration data for FlexiPay Consumer Credit Line & Financing platform.'

    def handle(self, *args, **kwargs):
        self.stdout.write(self.style.NOTICE("Initializing FlexiPay Demonstration Data..."))

        # 1. Product Categories
        categories_data = [
            {'name': 'Electronics & Mobile', 'code': 'electronics', 'icon': 'smartphone', 'description': 'Smartphones, laptops, tablets, audio gear and smart home devices.'},
            {'name': 'Fashion & Apparel', 'code': 'fashion', 'icon': 'shopping-bag', 'description': 'Clothing, footwear, designer bags, and fashion accessories.'},
            {'name': 'Home Appliances', 'code': 'appliances', 'icon': 'tv', 'description': 'Refrigerators, air conditioners, microwaves, and home automation.'},
            {'name': 'Gadgets & Gaming', 'code': 'gaming', 'icon': 'gamepad-2', 'description': 'Gaming consoles, accessories, monitors, and mechanical keyboards.'},
            {'name': 'Health & Beauty', 'code': 'beauty', 'icon': 'sparkles', 'description': 'Skincare, wellness equipment, cosmetics, and organic supplements.'},
        ]

        created_categories = {}
        for cat in categories_data:
            obj, _ = ProductCategory.objects.get_or_create(
                code=cat['code'],
                defaults={
                    'name': cat['name'],
                    'icon': cat['icon'],
                    'description': cat['description']
                }
            )
            created_categories[cat['code']] = obj
        self.stdout.write(self.style.SUCCESS("✓ Product categories initialized."))

        # 2. Credit Evaluation Administrator
        admin_user, created = User.objects.get_or_create(
            username='credit_admin',
            defaults={
                'email': 'admin@flexipay.ph',
                'first_name': 'Chief Credit',
                'last_name': 'Administrator',
                'role': 'ADMIN',
                'is_staff': True,
                'is_superuser': True,
                'kyc_status': 'VERIFIED',
                'phone_number': '+63 917 800 1122'
            }
        )
        if created or not admin_user.check_password('AdminPassword123!'):
            admin_user.set_password('AdminPassword123!')
            admin_user.save()
        self.stdout.write(self.style.SUCCESS("✓ Credit Administrator created: credit_admin / AdminPassword123!"))

        # 3. Verified Consumer Borrower: Maria Santos
        maria, created = User.objects.get_or_create(
            username='maria_santos',
            defaults={
                'email': 'maria.santos@example.ph',
                'first_name': 'Maria',
                'last_name': 'Santos',
                'role': 'BORROWER',
                'employment_status': 'EMPLOYED',
                'employer_name': 'Accenture Philippines Global Delivery',
                'monthly_income': Decimal('45000.00'),
                'id_type': 'PASSPORT',
                'id_number': 'P9823412A',
                'kyc_status': 'VERIFIED',
                'kyc_reviewed_at': timezone.now(),
                'kyc_reviewed_by': admin_user,
                'repayment_score': 785,
                'phone_number': '+63 928 555 4321',
                'address': 'Unit 12B, Pioneer Woodlands Tower 2, Mandaluyong City'
            }
        )
        if created or not maria.check_password('Borrower123!'):
            maria.set_password('Borrower123!')
            maria.save()

        maria_cl, _ = CreditLine.objects.get_or_create(
            borrower=maria,
            defaults={
                'credit_limit': Decimal('35000.00'),
                'utilized_balance': Decimal('0.00'),
                'status': 'ACTIVE',
                'credit_tier': 'SILVER',
                'assigned_by': admin_user,
                'notes': 'Stable formal employment verified. Tier Silver approved with ₱35,000 credit limit.'
            }
        )
        maria_cl.credit_limit = Decimal('35000.00')
        maria_cl.status = 'ACTIVE'
        maria_cl.save()
        self.stdout.write(self.style.SUCCESS("✓ Verified Borrower created: maria_santos / Borrower123!"))

        # 4. Pending Consumer Borrower: Juan Dela Cruz
        juan, created = User.objects.get_or_create(
            username='juan_delacruz',
            defaults={
                'email': 'juan.delacruz@example.ph',
                'first_name': 'Juan',
                'last_name': 'Dela Cruz',
                'role': 'BORROWER',
                'employment_status': 'FREELANCE',
                'employer_name': 'Self-Employed Graphic Artist',
                'monthly_income': Decimal('28000.00'),
                'id_type': 'NATIONAL_ID',
                'id_number': '1092-4829-1029',
                'kyc_status': 'PENDING',
                'repayment_score': 650,
                'phone_number': '+63 919 444 3210',
                'address': 'Bgy. San Antonio, Pasig City'
            }
        )
        if created or not juan.check_password('Borrower123!'):
            juan.set_password('Borrower123!')
            juan.save()
        self.stdout.write(self.style.SUCCESS("✓ Pending Borrower created: juan_delacruz / Borrower123!"))

        # 5. Delinquent Borrower (for Overdue & Penalty Testing): Robert Lim
        robert, created = User.objects.get_or_create(
            username='robert_lim',
            defaults={
                'email': 'robert.lim@example.ph',
                'first_name': 'Robert',
                'last_name': 'Lim',
                'role': 'BORROWER',
                'employment_status': 'SELF_EMPLOYED',
                'employer_name': 'Lim Auto Accessories',
                'monthly_income': Decimal('35000.00'),
                'id_type': 'DRIVERS_LICENSE',
                'id_number': 'N02-18-984210',
                'kyc_status': 'VERIFIED',
                'kyc_reviewed_at': timezone.now(),
                'kyc_reviewed_by': admin_user,
                'repayment_score': 585,
                'phone_number': '+63 905 111 2233',
                'address': 'Quezon Avenue, Quezon City'
            }
        )
        if created or not robert.check_password('Borrower123!'):
            robert.set_password('Borrower123!')
            robert.save()

        robert_cl, _ = CreditLine.objects.get_or_create(
            borrower=robert,
            defaults={
                'credit_limit': Decimal('25000.00'),
                'utilized_balance': Decimal('0.00'),
                'status': 'ACTIVE',
                'credit_tier': 'BRONZE',
                'assigned_by': admin_user,
                'notes': 'Tier Bronze approved.'
            }
        )
        robert_cl.credit_limit = Decimal('25000.00')
        robert_cl.status = 'ACTIVE'
        robert_cl.save()
        self.stdout.write(self.style.SUCCESS("✓ Delinquent Borrower created: robert_lim / Borrower123!"))

        # 6. Create active loan for Maria Santos
        if not PurchaseDrawdown.objects.filter(borrower=maria).exists():
            loan_maria = FinancingEngine.create_drawdown(
                borrower=maria,
                merchant_name='Power Mac Center Online',
                order_number='PMC-202611-9842',
                category=created_categories['electronics'],
                item_description='Apple iPad 10th Gen 64GB Wi-Fi (Space Gray)',
                purchase_amount=Decimal('15000.00'),
                tenure_months=3
            )
            loan_maria = FinancingEngine.approve_drawdown(
                loan_maria, approved_by=admin_user, notes='Within limit; KYC verified.'
            )

            # Settle Installment #1 for Maria to test payment receipt & balance restoral
            inst_1 = loan_maria.installments.get(installment_number=1)
            FinancingEngine.process_repayment(
                installment=inst_1,
                amount_paid=inst_1.total_due,
                payment_method='GCASH',
                payment_reference='GCASH-98234120984',
                logged_by=maria,
                notes='Paid early via GCash Express'
            )
            self.stdout.write(self.style.SUCCESS("✓ Created loan for Maria Santos with 1 installment settled via GCash."))

            # A second request left pending so the admin approval queue has something to review
            FinancingEngine.create_drawdown(
                borrower=maria,
                merchant_name='Lazada Philippines',
                order_number='LZD-202612-5521',
                category=created_categories['electronics'],
                item_description='Logitech MX Master 3S Wireless Mouse',
                purchase_amount=Decimal('5490.00'),
                tenure_months=1
            )
            self.stdout.write(self.style.SUCCESS("✓ Created a pending financing request for Maria Santos (awaiting approval)."))

        # 7. Create overdue loan for Robert Lim (to demonstrate late penalty calculation & reports)
        if not PurchaseDrawdown.objects.filter(borrower=robert).exists():
            loan_robert = FinancingEngine.create_drawdown(
                borrower=robert,
                merchant_name='Abenson Appliance Store',
                order_number='ABN-884210',
                category=created_categories['appliances'],
                item_description='Samsung 43-inch 4K UHD Smart TV',
                purchase_amount=Decimal('14000.00'),
                tenure_months=3
            )
            loan_robert = FinancingEngine.approve_drawdown(
                loan_robert, approved_by=admin_user, notes='Approved at Bronze tier.'
            )

            # Backdate Installment #1 to 14 days ago to make it overdue
            inst_robert_1 = loan_robert.installments.get(installment_number=1)
            inst_robert_1.due_date = timezone.now().date() - datetime.timedelta(days=14)
            inst_robert_1.status = 'OVERDUE'
            # 5% of total due + ₱10/day overdue
            inst_robert_1.late_penalty = (inst_robert_1.total_due * Decimal('0.05')) + (Decimal(14) * Decimal('10.00'))
            inst_robert_1.save()
            # Let the delinquency sweep apply the score penalty and status rules
            FinancingEngine.sync_overdue_status()
            self.stdout.write(self.style.SUCCESS("✓ Created overdue delinquent loan for Robert Lim with late penalty."))

        self.stdout.write(self.style.SUCCESS("\n========================================================"))
        self.stdout.write(self.style.SUCCESS("FlexiPay Demonstration Data Seeded Successfully!"))
        self.stdout.write(self.style.SUCCESS("Credit Administrator: credit_admin / AdminPassword123!"))
        self.stdout.write(self.style.SUCCESS("Verified Borrower:    maria_santos / Borrower123!"))
        self.stdout.write(self.style.SUCCESS("Pending Borrower:     juan_delacruz / Borrower123!"))
        self.stdout.write(self.style.SUCCESS("Delinquent Borrower:  robert_lim / Borrower123!"))
        self.stdout.write(self.style.SUCCESS("========================================================\n"))
