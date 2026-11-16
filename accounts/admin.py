from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ('FlexiPay Role & KYC Profile', {
            'fields': (
                'role', 'phone_number', 'address', 'date_of_birth', 'profile_photo',
                'employment_status', 'employer_name', 'monthly_income',
                'id_type', 'id_number', 'id_document',
                'kyc_status', 'kyc_notes', 'kyc_reviewed_at', 'kyc_reviewed_by',
                'repayment_score'
            )
        }),
    )
    list_display = (
        'username', 'email', 'first_name', 'last_name',
        'role', 'kyc_status', 'repayment_score', 'is_staff'
    )
    list_filter = ('role', 'kyc_status', 'employment_status', 'is_staff', 'is_active')
    search_fields = ('username', 'email', 'first_name', 'last_name', 'phone_number', 'id_number')
