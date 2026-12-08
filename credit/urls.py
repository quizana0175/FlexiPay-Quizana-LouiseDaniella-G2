from django.urls import path
from . import views

urlpatterns = [
    # Borrower Routes
    path('borrower/dashboard/', views.borrower_dashboard, name='borrower_dashboard'),
    path('borrower/drawdown/apply/', views.drawdown_create, name='drawdown_create'),
    path('borrower/loans/', views.borrower_loans_list, name='borrower_loans_list'),
    path('borrower/payments/', views.borrower_payment_history, name='borrower_payment_history'),

    # Shared Loan & Payment Routes
    path('loans/<str:reference_number>/', views.loan_detail, name='loan_detail'),
    path('installments/<int:installment_id>/pay/', views.pay_installment, name='pay_installment'),
    path('receipts/<str:reference_number>/', views.receipt_detail, name='receipt_detail'),

    # Administrator Routes
    path('admin-portal/dashboard/', views.admin_dashboard, name='admin_dashboard'),
    path('admin-portal/borrowers/', views.admin_borrower_directory, name='admin_borrower_directory'),
    path('admin-portal/borrowers/<int:user_id>/', views.admin_borrower_detail, name='admin_borrower_detail'),
    path('admin-portal/borrowers/<int:user_id>/kyc-review/', views.admin_kyc_review, name='admin_kyc_review'),
    path('admin-portal/borrowers/<int:user_id>/adjust-limit/', views.admin_adjust_credit_limit, name='admin_adjust_credit_limit'),
    path('admin-portal/loans/', views.admin_loans_directory, name='admin_loans_directory'),
    path('admin-portal/loans/<str:reference_number>/review/', views.admin_loan_review, name='admin_loan_review'),
    path('admin-portal/categories/', views.admin_categories, name='admin_categories'),
    path('admin-portal/categories/<int:category_id>/delete/', views.admin_category_delete, name='admin_category_delete'),
    path('admin-portal/repayments/', views.admin_repayments_ledger, name='admin_repayments_ledger'),
    path('admin-portal/reports/', views.admin_financial_reports, name='admin_financial_reports'),
    path('admin-portal/reports/export/collections/', views.export_collections_csv, name='export_collections_csv'),
    path('admin-portal/reports/export/overdue/', views.export_overdue_csv, name='export_overdue_csv'),
]
