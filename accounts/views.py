import mimetypes

from django.shortcuts import render, redirect, get_object_or_404
from django.http import FileResponse, Http404
from django.contrib.auth import login as auth_login, logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.views.decorators.http import require_GET, require_POST
from .models import User
from .forms import UserRegistrationForm, UserLoginForm, UserProfileUpdateForm
from credit.models import CreditLine


def home_view(request):
    """
    Public Landing Page showcasing FlexiPay BNPL Consumer Financing.
    Redirects authenticated users to their designated role dashboard.
    """
    if request.user.is_authenticated:
        return redirect('dashboard_redirect')
    return render(request, 'landing.html')


def register_view(request):
    """
    User Account Registration with input validation, password confirmation matching,
    and secure Django password hashing.
    """
    if request.user.is_authenticated:
        return redirect('dashboard_redirect')

    if request.method == 'POST':
        form = UserRegistrationForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                user = form.save()
            messages.success(
                request,
                f"Welcome to FlexiPay, {user.first_name or user.username}! Your account has been registered successfully. You can now log in."
            )
            return redirect('login')
        else:
            messages.error(request, "Please correct the errors in the registration form below.")
    else:
        form = UserRegistrationForm()

    return render(request, 'accounts/register.html', {'form': form})


def login_view(request):
    """
    User Authentication and Session initialization.
    Validates credentials and redirects based on assigned role.
    """
    if request.user.is_authenticated:
        return redirect('dashboard_redirect')

    if request.method == 'POST':
        form = UserLoginForm(request.POST)
        if form.is_valid():
            user = form.get_user()
            auth_login(request, user)
            messages.success(request, f"Welcome back, {user.first_name or user.username}!")
            return redirect('dashboard_redirect')
        else:
            messages.error(request, "Invalid username/email or password. Please try again.")
    else:
        form = UserLoginForm()

    return render(request, 'accounts/login.html', {'form': form})


@login_required
@require_POST
def logout_view(request):
    """
    Ends user session and redirects to login with confirmation message.
    """
    auth_logout(request)
    messages.info(request, "You have been logged out securely.")
    return redirect('login')


@login_required
def dashboard_redirect(request):
    """
    Role-Based Gateway:
    Directs user strictly to their role's specific dashboard upon login.
    """
    if request.user.is_credit_admin:
        return redirect('admin_dashboard')
    elif request.user.is_borrower:
        return redirect('borrower_dashboard')
    else:
        messages.warning(request, "No dashboard role detected for your profile.")
        return redirect('profile')


@login_required
def profile_view(request):
    """
    User Profile View:
    Logged-in users can only view their own profile information.
    """
    user = request.user
    credit_line = getattr(user, 'credit_line', None)

    context = {
        'profile_user': user,
        'credit_line': credit_line,
    }
    return render(request, 'accounts/profile.html', context)


def _serve_user_upload(request, user_id, field_name, allowed_content_types):
    document_owner = get_object_or_404(User, pk=user_id)
    if document_owner.pk != request.user.pk and not request.user.is_credit_admin:
        raise Http404

    uploaded_file = getattr(document_owner, field_name)
    if not uploaded_file:
        raise Http404

    content_type, _ = mimetypes.guess_type(uploaded_file.name)
    if content_type not in allowed_content_types:
        raise Http404

    # exists() works for both the local disk and Supabase Storage (S3)
    if not uploaded_file.storage.exists(uploaded_file.name):
        raise Http404
    try:
        document_file = uploaded_file.open('rb')
    except OSError:
        raise Http404

    response = FileResponse(
        document_file,
        content_type=content_type,
        as_attachment=False,
        filename=uploaded_file.name.rsplit('/', 1)[-1],
    )
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
@require_GET
def view_id_document(request, user_id):
    return _serve_user_upload(
        request,
        user_id,
        'id_document',
        {'application/pdf', 'image/jpeg', 'image/png', 'image/webp'},
    )


@login_required
@require_GET
def view_income_document(request, user_id):
    return _serve_user_upload(
        request,
        user_id,
        'income_document',
        {'application/pdf', 'image/jpeg', 'image/png', 'image/webp'},
    )


@login_required
@require_GET
def view_profile_photo(request, user_id):
    return _serve_user_upload(
        request,
        user_id,
        'profile_photo',
        {'image/jpeg', 'image/png', 'image/webp'},
    )


@login_required
def profile_edit_view(request):
    """
    User Profile Edit View:
    Users can strictly update only their own profile details.
    """
    user = request.user
    if request.method == 'POST':
        form = UserProfileUpdateForm(request.POST, request.FILES, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile details have been updated successfully.")
            return redirect('profile')
        else:
            messages.error(request, "Please correct the highlighted errors below.")
    else:
        form = UserProfileUpdateForm(instance=user)

    return render(request, 'accounts/profile_edit.html', {'form': form})
