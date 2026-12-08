"""
Django settings for flexipay_project project.
Consumer Credit Line and Installment Financing System for Online Shoppers (FlexiPay)
"""

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv
import dj_database_url
from django.contrib.messages import constants as messages

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment variables from .env file
load_dotenv(BASE_DIR / '.env')

# Quick-start development settings - unsuitable for production
SECRET_KEY = os.getenv('SECRET_KEY') or secrets.token_urlsafe(50)

DEBUG = os.getenv('DEBUG', 'False').strip().lower() in {'1', 'true', 'yes', 'on'}

allowed_hosts_raw = os.getenv('ALLOWED_HOSTS', 'localhost,127.0.0.1')
ALLOWED_HOSTS = [h.strip() for h in allowed_hosts_raw.split(',') if h.strip()]
ALLOWED_HOSTS.extend(['127.0.0.1', 'localhost', 'testserver'])

# Origins allowed to submit forms (needed for HTTPS deployments, e.g. https://myapp.onrender.com)
CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',') if o.strip()
]

# Render sets RENDER_EXTERNAL_HOSTNAME automatically (e.g. flexipay.onrender.com)
RENDER_EXTERNAL_HOSTNAME = os.getenv('RENDER_EXTERNAL_HOSTNAME')
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
    CSRF_TRUSTED_ORIGINS.append(f'https://{RENDER_EXTERNAL_HOSTNAME}')

# Production security (active whenever DEBUG is off)
if not DEBUG:
    # Render terminates HTTPS at its proxy and forwards this header
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# Custom User Model
AUTH_USER_MODEL = 'accounts.User'

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    # Local Apps
    'accounts.apps.AccountsConfig',
    'credit.apps.CreditConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # Serves collected static files in production (must stay right after SecurityMiddleware)
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    # Shows errors/404.html even with DEBUG=True (must stay above CommonMiddleware)
    'flexipay_project.middleware.FriendlyNotFoundMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'flexipay_project.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'accounts.context_processors.user_credit_summary',
            ],
        },
    },
]

WSGI_APPLICATION = 'flexipay_project.wsgi.application'

# ==============================================================================
# Database Configuration
# Technology Stack (required): PostgreSQL or Supabase (Supabase uses PostgreSQL)
# Final Setup strictly uses PostgreSQL backend (django.db.backends.postgresql)
# ==============================================================================
import sys

DATABASE_URL = os.getenv('DATABASE_URL')
RUNNING_TESTS = 'test' in sys.argv or os.getenv('USE_SQLITE_FOR_TESTS') == 'True'

if RUNNING_TESTS and (os.getenv('TEST_WITH_POSTGRES') != 'True'):
    # In-memory test runner for local testing suite
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        }
    }
elif DATABASE_URL:
    DATABASES = {
        'default': dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=600,
            conn_health_checks=True,
            ssl_require=False if ('localhost' in DATABASE_URL or '127.0.0.1' in DATABASE_URL) else True
        )
    }
elif os.getenv('PGDATABASE'):
    # Individual PG* variables (alternative to DATABASE_URL).
    # Credentials come only from the environment: nothing is hard-coded here.
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.getenv('PGDATABASE'),
            'USER': os.getenv('PGUSER'),
            'PASSWORD': os.getenv('PGPASSWORD'),
            'HOST': os.getenv('PGHOST', 'localhost'),
            'PORT': os.getenv('PGPORT', '5432'),
        }
    }
else:
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured(
        'No database configured. Set DATABASE_URL (or PGDATABASE, PGUSER, PGPASSWORD) '
        'in your .env file or hosting environment. See .env.sample.'
    )

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {
            'min_length': 8,
        }
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Manila'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static'] if (BASE_DIR / 'static').is_dir() else []
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Media files (KYC uploads, Profile pictures)
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# ------------------------------------------------------------------------------
# File storage
#  - Static files: WhiteNoise (compressed, served by Django itself)
#  - Uploads: Supabase Storage (S3-compatible) when SUPABASE_STORAGE_BUCKET is set,
#    otherwise the local media/ folder. Render's disk is wiped on every deploy,
#    so production MUST use Supabase Storage.
#  Uploads are always served through FlexiPay's own permission-checked views,
#  so the bucket should stay PRIVATE.
# ------------------------------------------------------------------------------
SUPABASE_STORAGE_BUCKET = os.getenv('SUPABASE_STORAGE_BUCKET')
USE_SUPABASE_STORAGE = bool(SUPABASE_STORAGE_BUCKET) and not RUNNING_TESTS

if USE_SUPABASE_STORAGE:
    _default_storage = {
        'BACKEND': 'storages.backends.s3.S3Storage',
        'OPTIONS': {
            'bucket_name': SUPABASE_STORAGE_BUCKET,
            'endpoint_url': os.getenv('SUPABASE_S3_ENDPOINT'),
            'region_name': os.getenv('SUPABASE_S3_REGION'),
            'access_key': os.getenv('SUPABASE_S3_ACCESS_KEY_ID'),
            'secret_key': os.getenv('SUPABASE_S3_SECRET_ACCESS_KEY'),
            'addressing_style': 'path',
            'signature_version': 's3v4',
            'default_acl': None,
            'file_overwrite': False,
            'querystring_auth': True,
        },
    }
else:
    _default_storage = {'BACKEND': 'django.core.files.storage.FileSystemStorage'}

STORAGES = {
    'default': _default_storage,
    'staticfiles': {
        'BACKEND': (
            'django.contrib.staticfiles.storage.StaticFilesStorage'
            if RUNNING_TESTS
            else 'whitenoise.storage.CompressedStaticFilesStorage'
        ),
    },
}

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Authentication URLs & Redirects
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard_redirect'
LOGOUT_REDIRECT_URL = 'login'

# Message Tags styled for Tailwind alerts
MESSAGE_TAGS = {
    messages.DEBUG: 'bg-gray-100 text-gray-800 border-gray-300',
    messages.INFO: 'bg-blue-100 text-blue-800 border-blue-300',
    messages.SUCCESS: 'bg-emerald-100 text-emerald-800 border-emerald-300',
    messages.WARNING: 'bg-amber-100 text-amber-800 border-amber-300',
    messages.ERROR: 'bg-rose-100 text-rose-800 border-rose-300',
}
