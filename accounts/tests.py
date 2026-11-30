from decimal import Decimal
from io import BytesIO
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from PIL import Image
from accounts.models import User
from credit.models import CreditLine


class UserAccountRegistrationTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_successful_registration(self):
        """Users can register with valid fields; passwords must be hashed."""
        response = self.client.post(reverse('register'), {
            'username': 'new_borrower',
            'email': 'new_borrower@example.com',
            'first_name': 'New',
            'last_name': 'Borrower',
            'phone_number': '+639123456789',
            'role': 'BORROWER',
            'password': 'SecurePassword123!',
            'confirm_password': 'SecurePassword123!',
            'employment_status': 'EMPLOYED',
            'monthly_income': '30000.00',
            'id_type': 'NATIONAL_ID',
            'id_number': '1234-5678',
            'address': 'Manila, Philippines'
        })
        self.assertEqual(response.status_code, 302)
        self.assertRedirects(response, reverse('login'))

        user = User.objects.get(username='new_borrower')
        self.assertEqual(user.email, 'new_borrower@example.com')
        # Crucial check: password must be cryptographically hashed
        self.assertTrue(user.check_password('SecurePassword123!'))
        self.assertNotEqual(user.password, 'SecurePassword123!')
        self.assertEqual(user.kyc_status, 'PENDING')
        # Credit line auto-created
        self.assertTrue(hasattr(user, 'credit_line'))

    def test_registration_cannot_assign_admin_role(self):
        response = self.client.post(reverse('register'), {
            'username': 'untrusted_admin',
            'email': 'untrusted_admin@example.com',
            'first_name': 'New',
            'last_name': 'Borrower',
            'password': 'StrongDistinctPassword8!',
            'confirm_password': 'StrongDistinctPassword8!',
            'role': 'ADMIN',
            'employment_status': 'EMPLOYED',
            'monthly_income': '30000.00',
            'id_type': 'NATIONAL_ID',
        })
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username='untrusted_admin')
        self.assertEqual(user.role, 'BORROWER')
        self.assertFalse(user.is_staff)

    def test_registration_password_mismatch_fails(self):
        """Registration fails when password and confirm_password do not match."""
        response = self.client.post(reverse('register'), {
            'username': 'mismatch_user',
            'email': 'mismatch@example.com',
            'first_name': 'Test',
            'last_name': 'User',
            'phone_number': '+639123456789',
            'role': 'BORROWER',
            'password': 'Password123!',
            'confirm_password': 'DifferentPassword123!',
            'employment_status': 'EMPLOYED',
            'monthly_income': '20000.00',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='mismatch_user').exists())
        self.assertContains(response, "The two password fields didn&#x27;t match.")

    def test_duplicate_username_and_email_rejected(self):
        """User registration rejects duplicate username and duplicate email."""
        User.objects.create_user(
            username='existing_user',
            email='existing@example.com',
            password='Password123!'
        )

        response = self.client.post(reverse('register'), {
            'username': 'existing_user',
            'email': 'different@example.com',
            'password': 'Password123!',
            'confirm_password': 'Password123!',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This username is already taken")

        response2 = self.client.post(reverse('register'), {
            'username': 'unique_user',
            'email': 'existing@example.com',
            'password': 'Password123!',
            'confirm_password': 'Password123!',
        })
        self.assertEqual(response2.status_code, 200)
        self.assertContains(response2, "An account with this email address already exists")


class AuthenticationAndRoleDashboardTests(TestCase):
    def setUp(self):
        self.client = Client()
        # Admin User
        self.admin = User.objects.create_user(
            username='admin_test',
            email='admin@test.com',
            password='AdminPassword123!',
            role='ADMIN',
            is_staff=True
        )
        # Borrower User
        self.borrower = User.objects.create_user(
            username='borrower_test',
            email='borrower@test.com',
            password='BorrowerPassword123!',
            role='BORROWER'
        )

    def test_login_invalid_credentials_shows_error(self):
        """Invalid credentials show clear error message."""
        response = self.client.post(reverse('login'), {
            'username_or_email': 'borrower_test',
            'password': 'WrongPassword999!'
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Invalid username/email or password")

    def test_role_based_login_redirect(self):
        """After login, admin goes to admin dashboard and borrower goes to borrower dashboard."""
        # 1. Admin login
        self.client.login(username='admin_test', password='AdminPassword123!')
        res_admin = self.client.get(reverse('dashboard_redirect'), follow=True)
        self.assertRedirects(res_admin, reverse('admin_dashboard'))
        self.client.logout()

        # 2. Borrower login
        self.client.login(username='borrower_test', password='BorrowerPassword123!')
        res_borrower = self.client.get(reverse('dashboard_redirect'), follow=True)
        self.assertRedirects(res_borrower, reverse('borrower_dashboard'))

    def test_role_access_control_url_protection(self):
        """A user cannot open another role's dashboard by typing its URL."""
        # Borrower logs in and tries to access admin dashboard
        self.client.login(username='borrower_test', password='BorrowerPassword123!')
        response = self.client.get(reverse('admin_dashboard'), follow=True)
        # Must be redirected away from admin dashboard with error
        self.assertRedirects(response, reverse('borrower_dashboard'))
        self.assertContains(response, "Access Denied")

        self.client.logout()

        # Admin logs in and tries to access borrower dashboard
        self.client.login(username='admin_test', password='AdminPassword123!')
        response2 = self.client.get(reverse('borrower_dashboard'), follow=True)
        self.assertRedirects(response2, reverse('admin_dashboard'))
        self.assertContains(response2, "Access Denied")

    def test_unauthenticated_user_redirected_to_login(self):
        """Protected pages redirect logged-out users to login."""
        res1 = self.client.get(reverse('borrower_dashboard'))
        self.assertEqual(res1.status_code, 302)
        self.assertTrue(reverse('login') in res1.url)

        res2 = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(res2.status_code, 302)
        self.assertTrue(reverse('login') in res2.url)

    def test_logout_requires_post(self):
        self.client.force_login(self.borrower)
        response = self.client.get(reverse('logout'))
        self.assertEqual(response.status_code, 405)
        self.assertTrue('_auth_user_id' in self.client.session)

        response = self.client.post(reverse('logout'))
        self.assertEqual(response.status_code, 302)
        self.assertFalse('_auth_user_id' in self.client.session)


class UserProfileIsolationTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='profile_user',
            email='profile@test.com',
            password='Password123!',
            first_name='Original',
            last_name='Name',
            phone_number='09111111111',
            role='BORROWER'
        )

    def test_view_own_profile(self):
        """Logged-in user can view their profile."""
        self.client.login(username='profile_user', password='Password123!')
        response = self.client.get(reverse('profile'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "profile@test.com")
        self.assertContains(response, "Original Name")

    def test_update_own_profile(self):
        """User can update their own profile details."""
        self.client.login(username='profile_user', password='Password123!')
        response = self.client.post(reverse('profile_edit'), {
            'first_name': 'Updated',
            'last_name': 'ProfileName',
            'email': 'updated_email@test.com',
            'phone_number': '+639998887777',
            'address': 'Cebu City, Philippines',
            'employment_status': 'EMPLOYED',
            'monthly_income': '45000.00',
            'id_type': 'PASSPORT',
            'id_number': 'P1234567A',
        })
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Updated')
        self.assertEqual(self.user.email, 'updated_email@test.com')
        self.assertEqual(self.user.monthly_income, Decimal('45000.00'))

    def attach_test_upload(self, user, field_name, filename, content, content_type):
        temporary_media = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_media.cleanup)
        media_settings = override_settings(MEDIA_ROOT=temporary_media.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        getattr(user, field_name).save(
            filename,
            SimpleUploadedFile(filename, content, content_type=content_type),
            save=True,
        )

    def attach_test_document(self, user):
        self.attach_test_upload(
            user,
            'id_document',
            'identity.png',
            b'test image data',
            'image/png',
        )

    @staticmethod
    def create_test_png():
        image_buffer = BytesIO()
        Image.new('RGB', (1, 1), color='blue').save(image_buffer, format='PNG')
        return image_buffer.getvalue()

    def test_owner_can_view_uploaded_id_document(self):
        self.attach_test_document(self.user)
        self.client.force_login(self.user)

        response = self.client.get(reverse('view_id_document', args=[self.user.pk]))
        self.addCleanup(response.close)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertIn('inline', response['Content-Disposition'])
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(b''.join(response.streaming_content), b'test image data')

    def test_other_borrower_cannot_view_uploaded_id_document(self):
        self.attach_test_document(self.user)
        other_user = User.objects.create_user(
            username='other_profile_user',
            email='other-profile@test.com',
            password='Password123!',
            role='BORROWER',
        )
        self.client.force_login(other_user)

        response = self.client.get(reverse('view_id_document', args=[self.user.pk]))

        self.assertEqual(response.status_code, 404)

    def test_credit_admin_can_view_borrower_id_document(self):
        self.attach_test_document(self.user)
        admin = User.objects.create_user(
            username='document_admin',
            email='document-admin@test.com',
            password='Password123!',
            role='ADMIN',
            is_staff=True,
        )
        self.client.force_login(admin)

        response = self.client.get(reverse('view_id_document', args=[self.user.pk]))
        self.addCleanup(response.close)

        self.assertEqual(response.status_code, 200)

    def test_viewing_uploaded_document_requires_login(self):
        response = self.client.get(reverse('view_id_document', args=[self.user.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

    def test_missing_uploaded_document_returns_not_found(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('view_id_document', args=[self.user.pk]))

        self.assertEqual(response.status_code, 404)

    def test_owner_can_view_profile_photo(self):
        image_content = self.create_test_png()
        self.attach_test_upload(
            self.user,
            'profile_photo',
            'avatar.png',
            image_content,
            'image/png',
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse('view_profile_photo', args=[self.user.pk]))
        self.addCleanup(response.close)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertIn('inline', response['Content-Disposition'])
        self.assertEqual(b''.join(response.streaming_content), image_content)

    def test_other_borrower_cannot_view_profile_photo(self):
        self.attach_test_upload(
            self.user,
            'profile_photo',
            'avatar.png',
            self.create_test_png(),
            'image/png',
        )
        other_user = User.objects.create_user(
            username='other_photo_user',
            email='other-photo@test.com',
            password='Password123!',
            role='BORROWER',
        )
        self.client.force_login(other_user)

        response = self.client.get(reverse('view_profile_photo', args=[self.user.pk]))

        self.assertEqual(response.status_code, 404)
