import os


def _flag(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "yes", "on")


# SMS (Twilio) ve e-posta (SendGrid) varsayılan olarak KAPALI.
# Tekrar açmak için Cloud Run ortam değişkenine SMS_ENABLED=true / EMAIL_ENABLED=true ekleyin
# ve arayüzü REACT_APP_SMS_ENABLED / REACT_APP_EMAIL_ENABLED=true ile derleyin.
SMS_ENABLED = _flag("SMS_ENABLED")
EMAIL_ENABLED = _flag("EMAIL_ENABLED")
