def ui_context(request):
    lang = getattr(request, "LANGUAGE_CODE", "en")
    unread = 0
    if request.user.is_authenticated:
        unread = request.user.notifications.filter(is_read=False).count()
    from services.inference import backend_status

    return {
        "ui_lang": lang,
        "ui_dir": "rtl" if lang == "ar" else "ltr",
        "unread_notifications": unread,
        "engine": backend_status(),
    }
