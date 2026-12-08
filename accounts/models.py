import os
from django.db import models
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator, MaxValueValidator, FileExtensionValidator


class User(AbstractUser):
    ROLE_CHOICES = (
        ('ADMIN', 'Credit Evaluation Administrator'),
        ('BORROWER', 'Consumer Borrower'),
    )

    KYC_STATUS_CHOICES = (
        ('PENDING', 'Pending Verification'),
        ('VERIFIED', 'Verified'),
        ('REJECTED', 'Rejected'),
        ('INCOMPLETE', 'Incomplete Information'),
    )

    EMPLOYMENT_STATUS_CHOICES = (
        ('EMPLOYED', 'Formally Employed'),
        ('SELF_EMPLOYED', 'Self-Employed / Business Owner'),
        ('FREELANCE', 'Freelancer / Gig Economy'),
        ('STUDENT', 'Student / Part-Time'),
        ('UNEMPLOYED', 'Unemployed'),
    )

    ID_TYPE_CHOICES = (
        ('NATIONAL_ID', 'Philippine National ID (PhilSys)'),
        ('PASSPORT', 'Philippine Passport'),
        ('DRIVERS_LICENSE', "Driver's License"),
        ('UMID', 'Unified Multi-Purpose ID (UMID)'),
        ('SSS', 'SSS ID / E-6'),
        ('POSTAL_ID', 'Digital Postal ID'),
        ('PRC', 'PRC License'),
    )

    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='BORROWER')
    phone_number = models.CharField(max_length=20, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    date_of_birth = models.DateField(blank=True, null=True)
    profile_photo = models.ImageField(upload_to='profiles/', blank=True, null=True)

    # KYC & Employment Fields
    employment_status = models.CharField(
        max_length=20,
        choices=EMPLOYMENT_STATUS_CHOICES,
        default='EMPLOYED'
    )
    employer_name = models.CharField(max_length=150, blank=True, null=True)
    monthly_income = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0.00,
        validators=[MinValueValidator(0.00)]
    )
    id_type = models.CharField(
        max_length=30,
        choices=ID_TYPE_CHOICES,
        default='NATIONAL_ID'
    )
    id_number = models.CharField(max_length=50, blank=True, null=True)
    id_document = models.FileField(upload_to='kyc_docs/', blank=True, null=True)
    income_document = models.FileField(
        upload_to='income_docs/',
        blank=True,
        null=True,
        validators=[FileExtensionValidator(['pdf', 'jpg', 'jpeg', 'png', 'webp'])],
        help_text='Proof of income: payslip, certificate of employment, ITR, or bank statement.'
    )
    kyc_status = models.CharField(
        max_length=20,
        choices=KYC_STATUS_CHOICES,
        default='PENDING'
    )
    kyc_notes = models.TextField(blank=True, null=True)
    kyc_reviewed_at = models.DateTimeField(blank=True, null=True)
    kyc_reviewed_by = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_users'
    )

    # Credit Repayment Score (FICO-like 300-850)
    repayment_score = models.IntegerField(
        default=650,
        validators=[MinValueValidator(300), MaxValueValidator(850)]
    )

    class Meta:
        verbose_name = 'User'
        verbose_name_plural = 'Users'
        ordering = ['-date_joined']

    def __str__(self):
        full_name = f"{self.first_name} {self.last_name}".strip()
        return full_name if full_name else self.username

    @property
    def is_credit_admin(self):
        return self.role == 'ADMIN' or self.is_superuser

    @property
    def is_borrower(self):
        return self.role == 'BORROWER'

    @property
    def kyc_badge_class(self):
        classes = {
            'VERIFIED': 'bg-emerald-100 text-emerald-800 border-emerald-300',
            'PENDING': 'bg-amber-100 text-amber-800 border-amber-300',
            'REJECTED': 'bg-rose-100 text-rose-800 border-rose-300',
            'INCOMPLETE': 'bg-gray-100 text-gray-800 border-gray-300',
        }
        return classes.get(self.kyc_status, 'bg-gray-100 text-gray-800')

    @property
    def score_rating_label(self):
        if self.repayment_score >= 750:
            return 'Excellent'
        elif self.repayment_score >= 700:
            return 'Good'
        elif self.repayment_score >= 650:
            return 'Fair'
        elif self.repayment_score >= 580:
            return 'Poor'
        return 'Very Poor'

    @property
    def score_color_class(self):
        if self.repayment_score >= 750:
            return 'text-emerald-600'
        elif self.repayment_score >= 700:
            return 'text-blue-600'
        elif self.repayment_score >= 650:
            return 'text-amber-600'
        return 'text-rose-600'
