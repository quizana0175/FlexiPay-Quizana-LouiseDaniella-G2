from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from .models import User
from decimal import Decimal


class UserRegistrationForm(forms.ModelForm):
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Create a secure password',
            'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150',
            'autocomplete': 'new-password'
        }),
        min_length=8,
        help_text='At least 8 characters with a mix of letters and numbers.'
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Confirm your password',
            'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150',
            'autocomplete': 'new-password'
        })
    )
    class Meta:
        model = User
        fields = [
            'username', 'email', 'first_name', 'last_name',
            'phone_number', 'employment_status', 'monthly_income',
            'id_type', 'id_number', 'address'
        ]
        widgets = {
            'username': forms.TextInput(attrs={
                'placeholder': 'Choose a unique username',
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150'
            }),
            'email': forms.EmailInput(attrs={
                'placeholder': 'you@example.com',
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150'
            }),
            'first_name': forms.TextInput(attrs={
                'placeholder': 'First Name',
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150'
            }),
            'last_name': forms.TextInput(attrs={
                'placeholder': 'Last Name',
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150'
            }),
            'phone_number': forms.TextInput(attrs={
                'placeholder': '+63 9XX XXX XXXX',
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150'
            }),
            'employment_status': forms.Select(attrs={
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150 bg-white'
            }),
            'monthly_income': forms.NumberInput(attrs={
                'placeholder': '25000.00',
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150'
            }),
            'id_type': forms.Select(attrs={
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150 bg-white'
            }),
            'id_number': forms.TextInput(attrs={
                'placeholder': 'e.g. 1234-5678-9012',
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150'
            }),
            'address': forms.TextInput(attrs={
                'placeholder': 'Barangay, City, Province, Postal Code',
                'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150'
            }),
        }

    def clean_username(self):
        username = self.cleaned_data.get('username')
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("This username is already taken. Please choose another.")
        return username

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if not email:
            raise ValidationError("A valid email address is required.")
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email address already exists.")
        return email.lower()

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')

        if password and confirm_password and password != confirm_password:
            self.add_error('confirm_password', "The two password fields didn't match.")
        if password:
            try:
                validate_password(password, user=self.instance)
            except ValidationError as error:
                self.add_error('password', error)

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        # Hashing password using Django's built-in cryptographic hasher
        user.set_password(self.cleaned_data['password'])
        user.role = 'BORROWER'
        user.is_staff = False
        user.kyc_status = 'PENDING'
        if commit:
            user.save()
        return user


class UserLoginForm(forms.Form):
    username_or_email = forms.CharField(
        widget=forms.TextInput(attrs={
            'placeholder': 'Enter your username or email',
            'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150',
            'autocomplete': 'username'
        })
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Enter your password',
            'class': 'w-full px-4 py-3 rounded-xl border border-gray-200 focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 transition duration-150',
            'autocomplete': 'current-password'
        })
    )

    def clean(self):
        cleaned_data = super().clean()
        login_input = cleaned_data.get('username_or_email')
        password = cleaned_data.get('password')

        if login_input and password:
            user = None
            # Check if input is email or username
            if '@' in login_input:
                try:
                    matched_user = User.objects.get(email__iexact=login_input)
                    user = authenticate(username=matched_user.username, password=password)
                except User.DoesNotExist:
                    user = None
            else:
                user = authenticate(username=login_input, password=password)

            if user is None:
                raise ValidationError("Invalid username/email or password. Please verify your credentials and try again.")
            if not user.is_active:
                raise ValidationError("This user account has been deactivated. Please contact support.")

            self.user_cache = user

        return cleaned_data

    def get_user(self):
        return getattr(self, 'user_cache', None)


class UserProfileUpdateForm(forms.ModelForm):
    class Meta:
        model = User
        fields = [
            'first_name', 'last_name', 'email', 'phone_number',
            'address', 'date_of_birth', 'profile_photo',
            'employment_status', 'employer_name', 'monthly_income',
            'id_type', 'id_number', 'id_document', 'income_document'
        ]
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-indigo-500'}),
            'last_name': forms.TextInput(attrs={'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-indigo-500'}),
            'email': forms.EmailInput(attrs={'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-indigo-500'}),
            'phone_number': forms.TextInput(attrs={'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-indigo-500'}),
            'address': forms.Textarea(attrs={'rows': 2, 'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-indigo-500'}),
            'date_of_birth': forms.DateInput(attrs={'type': 'date', 'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-indigo-500'}),
            'profile_photo': forms.FileInput(attrs={'class': 'w-full px-3 py-2 border border-gray-300 rounded-lg text-sm text-gray-500 file:mr-4 file:py-2 file:px-4 file:rounded-md file:border-0 file:text-sm file:font-semibold file:bg-indigo-50 file:text-indigo-700 hover:file:bg-indigo-100'}),
            'employment_status': forms.Select(attrs={'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-indigo-500 bg-white'}),
            'employer_name': forms.TextInput(attrs={'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-indigo-500'}),
            'monthly_income': forms.NumberInput(attrs={'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-indigo-500'}),
            'id_type': forms.Select(attrs={'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-indigo-500 bg-white'}),
            'id_number': forms.TextInput(attrs={'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-indigo-500'}),
            'id_document': forms.FileInput(attrs={'class': 'w-full px-3 py-2 border border-gray-300 rounded-lg text-sm text-gray-500 file:mr-4 file:py-2 file:px-4 file:rounded-md file:border-0 file:text-sm file:font-semibold file:bg-indigo-50 file:text-indigo-700 hover:file:bg-indigo-100'}),
            'income_document': forms.FileInput(attrs={'accept': '.pdf,.jpg,.jpeg,.png,.webp', 'class': 'w-full px-3 py-2 border border-gray-300 rounded-lg text-sm text-gray-500 file:mr-4 file:py-2 file:px-4 file:rounded-md file:border-0 file:text-sm file:font-semibold file:bg-indigo-50 file:text-indigo-700 hover:file:bg-indigo-100'}),
        }

    MAX_UPLOAD_BYTES = 5 * 1024 * 1024

    def clean_income_document(self):
        document = self.cleaned_data.get('income_document')
        if document and getattr(document, 'size', 0) > self.MAX_UPLOAD_BYTES:
            raise ValidationError("Proof of income must be 5 MB or smaller.")
        return document

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if not email:
            raise ValidationError("Email is required.")
        # Ensure email is unique across other users
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("This email is already in use by another account.")
        return email.lower()


class AdminKYCReviewForm(forms.Form):
    kyc_status = forms.ChoiceField(
        choices=User.KYC_STATUS_CHOICES,
        widget=forms.Select(attrs={'class': 'w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-indigo-500 focus:border-indigo-500 bg-white'})
    )
    credit_limit = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.00'),
        widget=forms.NumberInput(attrs={'class': 'w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-indigo-500 focus:border-indigo-500'})
    )
    credit_tier = forms.ChoiceField(
        choices=[
            ('BRONZE', 'Bronze (₱10k - ₱20k)'),
            ('SILVER', 'Silver (₱25k - ₱45k)'),
            ('GOLD', 'Gold (₱50k - ₱95k)'),
            ('PLATINUM', 'Platinum (₱100k+)'),
        ],
        widget=forms.Select(attrs={'class': 'w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-indigo-500 focus:border-indigo-500 bg-white'})
    )
    credit_status = forms.ChoiceField(
        choices=[
            ('ACTIVE', 'Active & Good Standing'),
            ('SUSPENDED', 'Temporarily Suspended'),
            ('UNDER_REVIEW', 'Under Evaluation'),
            ('FROZEN', 'Frozen / Delinquent'),
        ],
        widget=forms.Select(attrs={'class': 'w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-indigo-500 focus:border-indigo-500 bg-white'})
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'rows': 3, 'placeholder': 'Enter evaluation remarks or review rationale...', 'class': 'w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-indigo-500 focus:border-indigo-500'})
    )

    def __init__(self, *args, **kwargs):
        self.credit_line = kwargs.pop('credit_line', None)
        super().__init__(*args, **kwargs)

    def clean_credit_limit(self):
        credit_limit = self.cleaned_data['credit_limit']
        if self.credit_line and credit_limit < self.credit_line.utilized_balance:
            raise ValidationError("The credit limit cannot be lower than the currently utilized balance.")
        return credit_limit

    def clean(self):
        cleaned_data = super().clean()
        if (
            cleaned_data.get('credit_status') == 'ACTIVE'
            and cleaned_data.get('kyc_status') != 'VERIFIED'
        ):
            self.add_error('credit_status', "An active credit line requires verified KYC.")
        return cleaned_data
