"""BarCode Studio Flask application factory with security hardening."""

from __future__ import annotations

from flask import Flask, jsonify, request
from werkzeug.middleware.proxy_fix import ProxyFix

from barcode_studio.routes import bp
from barcode_studio.security import validate_csrf_request
from config import Config, ProductionConfig, get_config

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data: blob:; "
    "media-src 'self' blob:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


def create_app(config_class: type[Config] | None = None) -> Flask:
    """Create and configure the Flask application instance."""
    resolved_config = config_class or get_config()
    if resolved_config is ProductionConfig or issubclass(resolved_config, ProductionConfig):
        ProductionConfig.validate()

    app = Flask(
        __name__,
        template_folder="../templates",
        static_folder="../static",
    )
    app.config.from_object(resolved_config)

    if resolved_config is ProductionConfig or issubclass(resolved_config, ProductionConfig):
        app.debug = False

    proxy_count = int(app.config.get("TRUST_PROXY_COUNT", 0) or 0)
    if proxy_count > 0:
        app.wsgi_app = ProxyFix(  # type: ignore[method-assign]
            app.wsgi_app,
            x_for=proxy_count,
            x_proto=proxy_count,
            x_host=proxy_count,
        )

    app.register_blueprint(bp)

    @app.before_request
    def enforce_csrf():
        if request.method in {"GET", "HEAD", "OPTIONS", "TRACE"}:
            return None
        if not app.config.get("CSRF_ENABLED", True):
            return None
        if not validate_csrf_request():
            return jsonify({"error": "Invalid or missing CSRF token."}), 403
        return None

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(self), microphone=(), geolocation=(), payment=(), usb=()",
        )
        if request.is_secure:
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        return response

    @app.errorhandler(413)
    def handle_payload_too_large(_error):
        return jsonify({"error": "Request payload exceeds the maximum allowed size."}), 413

    @app.errorhandler(404)
    def handle_not_found(_error):
        return jsonify({"error": "The requested resource was not found."}), 404

    return app
