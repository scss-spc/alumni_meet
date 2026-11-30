import os
import click
from flask import Flask, render_template, request, url_for
from config import Config
from routes.public import public_bp
from routes.admin import admin_bp
from routes.api import api_bp
from services.auth_service import ensure_seed_admin
from services.scheduler_service import start_scheduler
from services.sync_service import perform_sync
from services.section_service import ensure_sections_initialized
from services.gallery_service import ensure_gallery_initialized
from db.meets import ensure_attendance_status_column
from db.expenses import ensure_expenses_table
from db.students import ensure_student_contributions_table
from db.faculty import ensure_faculty_contributions_table
from db.sections import get_sections_dict
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)

def create_app(config_class=Config):
    """Application factory for SC&SS JNU Alumni Meet Platform."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Register Blueprints
    admin_prefix = app.config.get("ADMIN_PATH_PREFIX", "/admin")
    app.register_blueprint(public_bp)
    app.register_blueprint(admin_bp, url_prefix=admin_prefix)
    app.register_blueprint(api_bp)

    # Global Template Context Processor
    @app.context_processor
    def inject_globals():
        try:
            sections = get_sections_dict()
        except Exception:
            sections = {}
        form_link = app.config.get("ALUMNI_FORM_URL") or app.config.get("GOOGLE_FORM_URL") or "https://forms.gle/rfHgUFHzHUtkBBhL8"

        def absolute_url(endpoint, **values):
            """Full URL for sharing and link previews; keeps https when served behind a proxy (e.g. Render)."""
            url = url_for(endpoint, _external=True, **values)
            proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
            if proto in ("http", "https") and "://" in url:
                url = proto + url[url.index("://"):]
            return url

        return {
            "google_form_url": form_link,
            "alumni_form_url": form_link,
            "admin_path_prefix": app.config.get("ADMIN_PATH_PREFIX", "/admin"),
            "site_sections": sections,
            "absolute_url": absolute_url
        }


    # Template Filters
    @app.template_filter("currency_inr")
    def currency_inr_filter(value):
        """Format number as Indian Rupee (e.g. ₹10,000.00)."""
        try:
            val = float(value or 0)
            return f"₹{val:,.2f}"
        except (ValueError, TypeError):
            return "₹0.00"

    @app.template_filter("batch_label")
    def batch_label_filter(year, missing="Batch not specified"):
        """Standard batch display: 2015 -> 'Class of 2015'."""
        return f"Class of {year}" if year else missing

    @app.template_filter("format_date")
    def format_date_filter(value, fmt="%d %B %Y"):
        """Format datetime object."""
        if not value:
            return "TBD"
        if hasattr(value, "strftime"):
            return value.strftime(fmt)
        return str(value)

    # Error Handlers
    @app.errorhandler(404)
    def page_not_found(e):
        return render_template("base.html", error_title="Page Not Found", error_message="The page you requested could not be found."), 404

    @app.errorhandler(500)
    def internal_server_error(e):
        return render_template("base.html", error_title="System Error", error_message="An internal error occurred. Please try again shortly."), 500

    # Custom Flask CLI commands
    @app.cli.command("sync-sheets")
    def sync_sheets_command():
        """CLI command to manually trigger Google Sheet sync."""
        logger.info("Executing manual Google Sheets sync via Flask CLI...")
        result = perform_sync(triggered_by="flask_cli")
        if result.get("success"):
            print(f"Sync Successful: {result.get('message')}")
        else:
            print(f"Sync Failed: {result.get('error')}")

    @app.cli.command("purge-alumni")
    def purge_alumni_command():
        """CLI command to purge all alumni records, contributions, and responses."""
        from services.alumni_service import purge_all_alumni_records
        logger.warning("Executing alumni data purge via Flask CLI...")
        try:
            metrics = purge_all_alumni_records()
            print(f"Successfully purged database: {metrics['alumni_deleted']} alumni, {metrics['contributions_deleted']} contributions, {metrics['responses_deleted']} responses deleted.")
        except Exception as e:
            print(f"Purge failed: {e}")

    @app.cli.command("delete-alumnus")
    @click.argument("alumni_id", type=int)
    def delete_alumnus_command(alumni_id):
        """CLI command to delete a single alumnus record and related responses/contributions."""
        from services.alumni_service import delete_single_alumnus
        logger.warning(f"Executing deletion for alumnus ID #{alumni_id} via Flask CLI...")
        try:
            metrics = delete_single_alumnus(alumni_id)
            if not metrics:
                print(f"Alumnus ID #{alumni_id} not found.")
            else:
                print(f"Successfully deleted alumnus '{metrics['full_name']}' (ID #{alumni_id}): {metrics['responses_deleted']} responses, {metrics['contributions_deleted']} contributions deleted.")
        except Exception as e:
            print(f"Deletion failed: {e}")

    @app.cli.command("delete-contribution")
    @click.argument("contrib_id", type=int)
    def delete_contribution_command(contrib_id):
        """CLI command to delete a single duplicate or invalid contribution record."""
        from services.contribution_service import delete_single_contribution
        logger.warning(f"Executing deletion for contribution #{contrib_id} via Flask CLI...")
        try:
            contrib = delete_single_contribution(contrib_id)
            if not contrib:
                print(f"Contribution #{contrib_id} not found.")
            else:
                print(f"Successfully deleted contribution #{contrib_id} ({contrib.get('amount')} INR).")
        except Exception as e:
            print(f"Deletion failed: {e}")

    @app.cli.command("deduplicate-contributions")
    def deduplicate_contributions_command():
        """CLI command to scan and prune duplicate contribution records."""
        from services.contribution_service import clean_duplicate_contributions
        logger.info("Scanning for duplicate contributions via Flask CLI...")
        try:
            metrics = clean_duplicate_contributions()
            print(f"Cleanup finished: {metrics.get('duplicates_removed', 0)} duplicate contribution(s) removed.")
        except Exception as e:
            print(f"Deduplication failed: {e}")



    @app.cli.command("prune-sections")
    def prune_sections_command():
        """CLI command to delete website section rows that are no longer used by any page."""
        from db.sections import prune_retired_sections
        logger.warning("Pruning retired website sections via Flask CLI...")
        try:
            removed = prune_retired_sections()
            print(f"Removed {removed} retired website section row(s).")
        except Exception as e:
            print(f"Prune failed: {e}")

    # Initialize Seed Admin, Site Sections, and 24-Hour Sync Scheduler in background
    def run_startup_tasks(app_instance):
        with app_instance.app_context():
            try:
                ensure_seed_admin()
                ensure_sections_initialized()
                ensure_gallery_initialized()
                ensure_attendance_status_column()
                ensure_expenses_table()
                ensure_student_contributions_table()
                ensure_faculty_contributions_table()
            except Exception as e:
                logger.warning(f"Could not connect to database on startup (will connect on requests): {e}")

            try:
                start_scheduler(app_instance)
            except Exception as e:
                logger.warning(f"Could not start background sync scheduler: {e}")

    import threading
    startup_thread = threading.Thread(target=run_startup_tasks, args=(app,))
    startup_thread.daemon = True
    startup_thread.start()

    return app

app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
