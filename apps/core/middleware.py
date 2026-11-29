from django.utils import translation


class LanguageCookieMiddleware:
    """Apply the user's saved language preference on every request."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # An explicit switch (the language button sets this cookie) always wins;
        # otherwise fall back to the preference saved on the profile.
        lang = request.COOKIES.get("django_language")
        if lang not in ("en", "ar") and request.user.is_authenticated:
            profile = getattr(request.user, "profile", None)
            if profile and profile.preferred_language:
                lang = profile.preferred_language
        if lang in ("en", "ar"):
            translation.activate(lang)
            request.LANGUAGE_CODE = lang
        response = self.get_response(request)
        return response
