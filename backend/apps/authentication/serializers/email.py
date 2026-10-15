"""Email-flow integration with dj-rest-auth.

`FrontendPasswordResetSerializer` exists only to make the password-reset email
link point at the SPA instead of the API.
"""

from dj_rest_auth.serializers import PasswordResetSerializer

from apps.authentication.services.email_links import frontend_password_reset_url


class FrontendPasswordResetSerializer(PasswordResetSerializer):
    def get_email_options(self):
        return {
            **super().get_email_options(),
            "url_generator": frontend_password_reset_url,
        }
