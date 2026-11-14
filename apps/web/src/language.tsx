import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { azerbaijani } from './translations-az';

type Language = 'en' | 'az';
const preferenceKey = 'corebase.interface-language';
const languageCookie = 'corebase_language';
const LanguageContext = createContext<{
  language: Language;
  setLanguage: (value: Language) => void;
}>({ language: 'en', setLanguage: () => {} });

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>(() => {
    if (
      location.pathname === '/app/reset-password' &&
      new URLSearchParams(location.hash.slice(1)).get('lang') === 'az'
    )
      return 'az';
    try {
      const cookie = document.cookie
        .split('; ')
        .find((value) => value.startsWith(languageCookie + '='));
      if (cookie === languageCookie + '=az') return 'az';
      if (cookie === languageCookie + '=en') return 'en';
      return localStorage.getItem(preferenceKey) === 'az' ? 'az' : 'en';
    } catch {
      return 'en';
    }
  });
  useEffect(() => {
    document.documentElement.lang = language;
    document.cookie = `${languageCookie}=${language}; Path=/; Max-Age=31536000; SameSite=Lax${location.protocol === 'https:' ? '; Secure' : ''}`;
    try {
      localStorage.setItem(preferenceKey, language);
    } catch {
      // The active language still works when browser storage is unavailable.
    }
  }, [language]);
  return (
    <LanguageContext.Provider value={{ language, setLanguage }}>
      {children}
    </LanguageContext.Provider>
  );
}

export function useLanguage() {
  const { language, setLanguage } = useContext(LanguageContext);
  const t = useCallback(
    (text: string, ...values: (string | number)[]) => {
      const translated =
        language === 'az' && Object.hasOwn(azerbaijani, text) ? azerbaijani[text] : text;
      return values.length
        ? translated.replace(/\{(\d+)\}/g, (match, index) => String(values[Number(index)] ?? match))
        : translated;
    },
    [language],
  );
  return {
    language,
    setLanguage,
    t,
  };
}

export function LanguageSelect() {
  const { language, setLanguage, t } = useLanguage();
  return (
    <label>
      {t('Interface language')}
      <select
        aria-label={t('Interface language')}
        value={language}
        onChange={(event) => setLanguage(event.target.value === 'az' ? 'az' : 'en')}
      >
        <option value="en" lang="en">
          English
        </option>
        <option value="az" lang="az">
          Azərbaycanca
        </option>
      </select>
    </label>
  );
}

export function Localized({ text }: { text: string }) {
  return useLanguage().t(text);
}
