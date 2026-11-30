import os
from dotenv import load_dotenv

# .env wins over inherited process variables, so edits to it take effect on restart instead of being
# masked by stale values (e.g. from the Flask reloader's parent process). Hosts without a .env file
# (Render etc.) keep using their dashboard environment variables.
load_dotenv(override=True)

class Config:
    """Base application configuration."""
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-scss-jnu-alumni-2026")
    FLASK_ENV = os.environ.get("FLASK_ENV", "development")
    DEBUG = os.environ.get("FLASK_DEBUG", "True").lower() in ("true", "1", "yes")

    # TiDB Database Configuration
    DB_HOST = os.environ.get("DB_HOST", "127.0.0.1")
    DB_PORT = int(os.environ.get("DB_PORT", 4000))
    DB_NAME = os.environ.get("DB_NAME", "alumni_meet")
    DB_USER = os.environ.get("DB_USER", "root")
    DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
    DB_SSL_CA = os.environ.get("DB_SSL_CA")

    # Google Form & Storage Integration
    ALUMNI_FORM_URL = (
        os.environ.get("ALUMNI_FORM_URL", "").strip() or 
        os.environ.get("GOOGLE_FORM_URL", "").strip() or 
        "https://forms.gle/rfHgUFHzHUtkBBhL8"
    )
    GOOGLE_FORM_URL = ALUMNI_FORM_URL
    GOOGLE_DRIVE_FOLDER_ID = os.environ.get("GOOGLE_DRIVE_FOLDER_ID", "")
    GOOGLE_SHEET_ID = os.environ.get("GOOGLE_SHEET_ID", "")
    GOOGLE_SHEET_NAME = os.environ.get("GOOGLE_SHEET_NAME", "Form Responses 1")
    GOOGLE_SHEET_CSV_URL = os.environ.get("GOOGLE_SHEET_CSV_URL", "")
    # Students' contribution form responses (separate sheet)
    STUDENT_SHEET_ID = os.environ.get("STUDENT_SHEET_ID", "")
    STUDENT_SHEET_NAME = os.environ.get("STUDENT_SHEET_NAME", "Form Responses 1")
    # Faculty / teacher contributions (separate sheet: name + amount)
    FACULTY_SHEET_ID = os.environ.get("FACULTY_SHEET_ID", "")
    FACULTY_SHEET_NAME = os.environ.get("FACULTY_SHEET_NAME", "Sheet1")
    GOOGLE_SERVICE_ACCOUNT_FILE = os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE", "")
    GOOGLE_SERVICE_ACCOUNT_JSON = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "")
    SYNC_INTERVAL_HOURS = int(os.environ.get("SYNC_INTERVAL_HOURS", 24))
    AUTO_SYNC_ENABLED = os.environ.get("AUTO_SYNC_ENABLED", "True").lower() in ("true", "1", "yes")

    # Default Event Context
    CURRENT_MEET_ID = int(os.environ.get("CURRENT_MEET_ID", 1))

    # Initial Admin Seed
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@scss.jnu.ac.in")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPassword2026!")
    ADMIN_NAME = os.environ.get("ADMIN_NAME", "SC&SS Organizer Admin")

    # Configurable Admin Path Prefix (e.g. /admin, /manage, /secret-portal)
    _raw_admin_path = os.environ.get("ADMIN_PATH_PREFIX", "/admin").strip()
    if not _raw_admin_path.startswith("/"):
        _raw_admin_path = "/" + _raw_admin_path
    if len(_raw_admin_path) > 1 and _raw_admin_path.endswith("/"):
        _raw_admin_path = _raw_admin_path.rstrip("/")
    ADMIN_PATH_PREFIX = _raw_admin_path
