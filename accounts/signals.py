from decimal import Decimal
from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import User


@receiver(post_save, sender=User)
def create_borrower_credit_line(sender, instance, created, **kwargs):
    """
    Ensure each borrower automatically has a linked revolving credit line.
    """
    if created and instance.role == 'BORROWER':
        from credit.models import CreditLine
        # If user was created with VERIFIED status, assign initial tier limit; else 0 until evaluated
        initial_limit = Decimal('20000.00') if instance.kyc_status == 'VERIFIED' else Decimal('0.00')
        initial_status = 'ACTIVE' if instance.kyc_status == 'VERIFIED' else 'UNDER_REVIEW'
        CreditLine.objects.get_or_create(
            borrower=instance,
            defaults={
                'credit_limit': initial_limit,
                'utilized_balance': Decimal('0.00'),
                'status': initial_status,
                'credit_tier': 'BRONZE',
            }
        )
