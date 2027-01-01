import React, { useEffect, useState } from 'react';
import { EMAIL_ENABLED } from '../utils/features';
import axios from 'axios';
import { useTranslation } from 'react-i18next';
import { useAuth } from '../contexts/AuthContext';
import { useTheme } from '../contexts/ThemeContext';
import { Sun, Moon, Eye, EyeOff, XCircle, CheckCircle, Languages } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { toast } from 'sonner';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../components/ui/dialog';

const LANG_KEY = 'CLEAR2WORK_LANG';
const API = `${process.env.REACT_APP_BACKEND_URL || 'http://' + window.location.hostname + ':8000'}/api`;

const Login = () => {
  const { t, i18n } = useTranslation();
  const { login, previewLogin } = useAuth();
  const { theme, toggleTheme } = useTheme();

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [forgotPasswordOpen, setForgotPasswordOpen] = useState(false);

  useEffect(() => {
    const savedLang = localStorage.getItem(LANG_KEY);
    if (savedLang && savedLang !== i18n.language) {
      i18n.changeLanguage(savedLang);
    }
  }, [i18n]);

  const toggleLanguage = () => {
    const newLang = i18n.language?.startsWith('tr') ? 'en' : 'tr';
    i18n.changeLanguage(newLang);
    localStorage.setItem(LANG_KEY, newLang);
  };

  const toastSuccess = (title, description) => {
    toast(title, {
      description,
      icon: <CheckCircle className="w-5 h-5 text-slate-600" />,
      className: 'border-l-4 border-slate-500 bg-slate-50 text-slate-900 shadow-lg dark:bg-slate-950/30 dark:text-slate-100',
    });
  };

  const toastError = (title, description) => {
    toast(title, {
      description,
      icon: <XCircle className="w-5 h-5 text-red-600" />,
      className: 'border-l-4 border-red-500 bg-red-50 text-red-900 shadow-lg dark:bg-red-950/30 dark:text-red-100',
    });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (loading) return;

    if (!username.trim() || !password.trim()) {
      setError(t('fillAllFields'));
      return;
    }

    setError('');
    setLoading(true);

    try {
      await login(username, password);
      toastSuccess(t('loginSuccess'), t('redirecting'));
      // Sayfa baştan yüklenir: çıkıştan sonraki girişte sayfa içi yönlendirme geçiş animasyonunda takılıyor
      window.location.assign('/app');
    } catch (err) {
      setError(t('invalidCredentials'));
      toastError(t('loginDenied'), t('invalidCredentials'));
    } finally {
      setLoading(false);
    }
  };

  const handlePreviewLogin = (role) => {
    previewLogin(role);
  };

  const isLocalPreview = ['localhost', '127.0.0.1'].includes(window.location.hostname);

  const iconButton = 'flex h-10 items-center justify-center rounded-lg border border-[#d9e4ee] bg-white text-[#35516d] hover:bg-[#f2f7fb] dark:border-white/10 dark:bg-white/5 dark:text-slate-200 dark:hover:bg-white/10';
  const fieldClass = 'h-12 rounded-lg border-[#c9d7e4] bg-white px-4 text-base text-[#10233b] dark:border-white/15 dark:bg-white/5 dark:text-white';

  return (
    <div className="min-h-screen bg-[#f4f8fc] text-[#10233b] dark:bg-[#07111d] dark:text-white lg:grid lg:grid-cols-2">
      {/* Fotoğraf yalnızca geniş ekranda; telefonda doğrudan giriş kutusu görünür */}
      <aside className="relative hidden overflow-hidden bg-[#0b2a42] lg:block">
        <img src="/assets/landing/port.png" alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover" />
        <div className="absolute inset-0 bg-gradient-to-t from-[#071b2b]/95 via-[#071b2b]/35 to-transparent" />
        <div className="absolute inset-x-0 bottom-0 p-10 text-white xl:p-14">
          <h1 className="max-w-lg text-4xl font-bold leading-tight tracking-tight xl:text-5xl">{t('loginHeadline')}</h1>
          <p className="mt-4 max-w-md text-lg leading-7 text-slate-200">{t('loginTagline')}</p>
        </div>
      </aside>

      <main className="flex min-h-screen flex-col px-5 py-5 sm:px-10">
        <div className="flex justify-end gap-2">
          <button type="button" onClick={toggleLanguage} aria-label={t('language')} className={`${iconButton} gap-1.5 px-3 text-sm font-semibold`}>
            <Languages className="h-4 w-4" />
            {i18n.language?.startsWith('tr') ? 'TR' : 'EN'}
          </button>
          <button type="button" onClick={toggleTheme} aria-label={theme === 'dark' ? t('lightTheme') : t('darkTheme')} className={`${iconButton} w-10`}>
            {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </div>

        <div className="mx-auto flex w-full max-w-[400px] flex-1 flex-col justify-center py-8">
          <div className="mb-8 flex items-center gap-3">
            <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-xl border border-[#cbddeb] bg-[#edf6fc]">
              <img src="/logo.png" alt="" className="h-10 w-10 object-contain" />
            </span>
            <span>
              <span className="block text-2xl font-bold leading-tight tracking-tight">Clear2Work</span>
              <span className="block text-sm text-[#50677f] dark:text-slate-300">{t('entryControlSystem')}</span>
            </span>
          </div>

          <form onSubmit={handleSubmit} className="space-y-5">
            <div className="space-y-2">
              <Label htmlFor="login-username" className="text-sm font-semibold">{t('username')}</Label>
              <Input
                id="login-username"
                value={username}
                onChange={(e) => setUsername(e.target.value.trim())}
                placeholder={t('usernamePlaceholder')}
                autoCapitalize="none"
                autoCorrect="off"
                autoComplete="username"
                spellCheck="false"
                aria-invalid={Boolean(error)}
                className={fieldClass}
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="login-password" className="text-sm font-semibold">{t('password')}</Label>
              <div className="relative">
                <Input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={t('passwordPlaceholder')}
                  autoCapitalize="none"
                  autoCorrect="off"
                  autoComplete="current-password"
                  spellCheck="false"
                  aria-invalid={Boolean(error)}
                  className={`${fieldClass} pr-12`}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  aria-label={showPassword ? t('hidePassword') : t('showPassword')}
                  className="absolute inset-y-0 right-0 flex w-12 items-center justify-center text-[#50677f] hover:text-[#10233b] dark:text-slate-300 dark:hover:text-white"
                >
                  {showPassword ? <EyeOff className="h-5 w-5" /> : <Eye className="h-5 w-5" />}
                </button>
              </div>
            </div>

            {error && <p role="alert" className="text-sm font-medium text-red-700 dark:text-red-300">{error}</p>}

            <Button type="submit" disabled={loading} className="h-12 w-full rounded-lg bg-[#0b4b79] text-base font-semibold text-white hover:bg-[#083c63] dark:bg-sky-700 dark:hover:bg-sky-600">
              {loading ? t('loginLoading') : t('login')}
            </Button>
          </form>

          {EMAIL_ENABLED ? (
            <button type="button" onClick={() => setForgotPasswordOpen(true)} className="mt-5 text-sm font-medium text-[#0b5f93] hover:underline dark:text-sky-300">
              {t('forgotPasswordBtn')}
            </button>
          ) : (
            <p className="mt-5 text-sm text-[#50677f] dark:text-slate-300">{t('loginHelp')}</p>
          )}

          {isLocalPreview && (
            <div className="mt-5 border-t border-slate-200 pt-5 dark:border-white/10">
              <p className="mb-3 text-center text-[10px] font-bold uppercase tracking-wider text-slate-400">
                Yalnızca Yerel Önizleme
              </p>
              <div className="grid grid-cols-2 gap-2">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => handlePreviewLogin('admin')}
                  className="h-11 rounded-xl border-slate-200 text-xs font-bold dark:border-white/10"
                >
                  Admin Panelini Gör
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => handlePreviewLogin('security')}
                  className="h-11 rounded-xl border-slate-200 text-xs font-bold dark:border-white/10"
                >
                  Güvenlik Panelini Gör
                </Button>
              </div>
            </div>
          )}
        </div>

        <p className="text-center text-xs text-[#50677f] dark:text-slate-400">© {new Date().getFullYear()} Clear2Work</p>
      </main>

      {EMAIL_ENABLED && (
      <Dialog open={forgotPasswordOpen} onOpenChange={setForgotPasswordOpen}>
        <DialogContent className="sm:max-w-md bg-white dark:bg-[#0A0A0A] border-slate-100 dark:border-white/10 rounded-[2rem]">
          <DialogHeader className="pt-4">
            <DialogTitle className="text-xl font-black text-center dark:text-white">{t('resetPassword')}</DialogTitle>
            <DialogDescription className="text-center text-xs font-bold text-slate-500 dark:text-slate-400">
              {t('resetPasswordDesc')}
            </DialogDescription>
          </DialogHeader>
          <div className="p-4 space-y-3">
            <Input placeholder="ornek@email.com" className="h-11 rounded-xl bg-white dark:bg-black/40 dark:text-white" />
            <Button className="w-full h-11 rounded-xl bg-slate-900 dark:bg-white dark:text-slate-950 font-bold text-white shadow-xl">{t('send')}</Button>
          </div>
        </DialogContent>
      </Dialog>
      )}

    </div>
  );
};

export default Login;
