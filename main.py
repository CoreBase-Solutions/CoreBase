"""ASGI entry point; deployment composition lives in corebase_application.

COREBASE_MODULES selects business modules. The shared platform and foundation
remain available; selected modules require tenant activation and authorization.
"""

from corebase_application import create_application

app = create_application()

if __name__ == "__main__":  # pragma: no cover - manual run helper
    from corebase_application.runtime import main

    main()
