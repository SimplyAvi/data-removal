from django.apps import AppConfig


class PortalConfig(AppConfig):
    name = 'family_site.portal'
    label = 'portal'

    def ready(self):
        from . import security  # noqa: F401  (connects the sign-in signal that sets how long a session lasts)
