// SMS ve e-posta varsayılan olarak kapalı. Açmak için derlemede
// REACT_APP_SMS_ENABLED=true / REACT_APP_EMAIL_ENABLED=true verin (backend'de de SMS_ENABLED / EMAIL_ENABLED).
export const SMS_ENABLED = process.env.REACT_APP_SMS_ENABLED === 'true';
export const EMAIL_ENABLED = process.env.REACT_APP_EMAIL_ENABLED === 'true';
