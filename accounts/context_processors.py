def user_credit_summary(request):
    """
    Context processor to inject current user's credit line summary and notifications.
    """
    if request.user.is_authenticated and request.user.role == 'BORROWER':
        try:
            credit_line = request.user.credit_line
            return {
                'nav_credit_line': credit_line,
                'nav_available_credit': credit_line.available_credit,
                'nav_credit_limit': credit_line.credit_limit,
                'nav_utilized_balance': credit_line.utilized_balance,
            }
        except Exception:
            return {
                'nav_credit_line': None,
                'nav_available_credit': 0,
                'nav_credit_limit': 0,
                'nav_utilized_balance': 0,
            }
    return {}
