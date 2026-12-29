"""
Django settings for Personal Finance and Expense Tracking Web Application (FinansTakip).
Implements Secrets Isolation (.env / environment variables — zero hardcoded secrets),
Argon2id Password Hashing, and PII-Masked Structured Logging.
"""

import os
import secrets
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote

from .env_loader import load_dotenv_file

BASE_DIR = Path(__file__).resolve().parent.parent

# Load secrets from .env (excluded from Git via .gitignore)
load_dotenv_file(BASE_DIR / '.env')

# Secrets Isolation: strictly loaded from environment variable; ephemeral runtime fallback for tests
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY')
if not SECRET_KEY:
    SECRET_KEY = secrets.token_urlsafe(50)

DEBUG = os.environ.get('DJANGO_DEBUG', 'False').lower() in ('true', '1', 'yes')

ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', '*').split(',')

CSRF_TRUSTED_ORIGINS = [
    'http://localhost:8000',
    'http://127.0.0.1:8000',
    'https://finanstakip.xyz',
    'https://www.finanstakip.xyz',
    'http://finanstakip.xyz',
    'http://www.finanstakip.xyz',
    'https://*.xyz',
    'https://*.online',
    'https://*.onrender.com',
    'https://*.vercel.app',
    'https://*.railway.app',
    'https://*.herokuapp.com',
    'https://*.pythonanywhere.com',
]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    'finance',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

# Enable WhiteNoise automatically in production if installed
try:
    import whitenoise  # noqa: F401
    MIDDLEWARE.insert(1, 'whitenoise.middleware.WhiteNoiseMiddleware')
except ImportError:
    pass

ROOT_URLCONF = 'config.urls'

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
                'finance.context_processors.current_user_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Relational Database Configuration
# Supports PostgreSQL / MySQL via DATABASE_URL in production and SQLite locally
DATABASE_URL = os.environ.get('DATABASE_URL')

if DATABASE_URL:
    parsed = urlparse(DATABASE_URL)
    query_params = parse_qs(parsed.query)
    engine_map = {
        'postgres': 'django.db.backends.postgresql',
        'postgresql': 'django.db.backends.postgresql',
        'mysql': 'django.db.backends.mysql',
    }
    db_options = {}
    if 'sslmode' in query_params:
        db_options['sslmode'] = query_params['sslmode'][0]
    elif parsed.hostname and 'neon.tech' in parsed.hostname:
        db_options['sslmode'] = 'require'

    DATABASES = {
        'default': {
            'ENGINE': engine_map.get(parsed.scheme, 'django.db.backends.postgresql'),
            'NAME': parsed.path.lstrip('/'),
            'USER': unquote(parsed.username or ''),
            'PASSWORD': unquote(parsed.password or ''),
            'HOST': parsed.hostname or '',
            'PORT': str(parsed.port or 5432),
            'CONN_MAX_AGE': 60,
            'CONN_HEALTH_CHECKS': True,
            'OPTIONS': db_options,
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

# Cryptographic Password Hashing (Section 2.3 — Argon2id Primary Hasher)
PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.Argon2PasswordHasher',
    'django.contrib.auth.hashers.PBKDF2PasswordHasher',
    'django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher',
]

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
]

# Session & HTTP Security Hardening
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True

# External Exchange Rate API Settings (loaded from .env)
EXCHANGE_RATE_API_URL = os.environ.get(
    'EXCHANGE_RATE_API_URL',
    'https://open.er-api.com/v6/latest/TRY'
)
EXCHANGE_RATE_API_TIMEOUT = float(os.environ.get('EXCHANGE_RATE_API_TIMEOUT', '2.0'))

# Silent Structured Logging with PII Masking (Section 2.2 & 2.3)
LOGS_DIR = BASE_DIR / 'logs'
LOGS_DIR.mkdir(parents=True, exist_ok=True)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'pii_mask': {
            '()': 'finance.logging_utils.PIIMaskingFilter',
        },
    },
    'formatters': {
        'structured': {
            'format': '[{asctime}] {levelname} | {name} | {message}',
            'style': '{',
        },
    },
    'handlers': {
        'file_safe': {
            'level': 'INFO',
            'class': 'logging.FileHandler',
            'filename': str(LOGS_DIR / 'app_security_safety.log'),
            'encoding': 'utf-8',
            'formatter': 'structured',
            'filters': ['pii_mask'],
        },
    },
    'loggers': {
        'finance': {
            'handlers': ['file_safe'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}

LANGUAGE_CODE = 'tr-tr'
TIME_ZONE = 'Europe/Istanbul'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static'] if (BASE_DIR / 'static').exists() else []
STATIC_ROOT = BASE_DIR / 'staticfiles'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
