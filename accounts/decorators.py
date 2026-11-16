from functools import wraps
from django.contrib import messages
from django.shortcuts import redirect
from django.core.exceptions import PermissionDenied


def role_required(allowed_roles=None):
    """
    Decorator to restrict view access to specific roles.
    Allowed roles can be a list/tuple like ['ADMIN'] or ['BORROWER'].
    If an unauthorized user accesses the URL, deny permission.
    """
    if allowed_roles is None:
        allowed_roles = []

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')

            user_role = getattr(request.user, 'role', None)
            is_super = request.user.is_superuser

            # Superusers always have admin access
            if is_super and 'ADMIN' in allowed_roles:
                return view_func(request, *args, **kwargs)

            if user_role not in allowed_roles:
                messages.error(
                    request,
                    f"Access Denied: Your account role does not have permission to access that area."
                )
                if user_role == 'ADMIN' or is_super:
                    return redirect('admin_dashboard')
                elif user_role == 'BORROWER':
                    return redirect('borrower_dashboard')
                else:
                    raise PermissionDenied("You do not have access to this page.")

            return view_func(request, *args, **kwargs)
        return _wrapped_view
    return decorator


def credit_admin_required(view_func):
    """Convenience decorator for Credit Administrators."""
    return role_required(['ADMIN'])(view_func)


def borrower_required(view_func):
    """Convenience decorator for Consumer Borrowers."""
    return role_required(['BORROWER'])(view_func)
