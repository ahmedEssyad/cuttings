"""Cookie banners: rejected by default, accepted when asked."""

import re
import time


# Common cookie-consent tools (OneTrust, Didomi, Quantcast, Cookiebot, TrustArc, Usercentrics, Google's own,
# Sourcepoint): their "reject all" buttons, and their "accept" buttons for when accepting is asked for
COOKIE_REJECT_SELECTORS = [
    '#onetrust-reject-all-handler', '#didomi-notice-disagree-button', '.qc-cmp2-summary-buttons button[mode="secondary"]',
    '#CybotCookiebotDialogBodyButtonDecline', '#truste-consent-required', '[data-testid="uc-deny-all-button"]',
    'button[aria-label="Reject all"]', '#W0wltc', '.sp_choice_type_13', 'button.fc-cta-do-not-consent',
]
COOKIE_BUTTON_SELECTORS = [
    '#onetrust-accept-btn-handler', '#didomi-notice-agree-button', '.qc-cmp2-summary-buttons button[mode="primary"]',
    '#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll', '#CybotCookiebotDialogBodyButtonAccept',
    '#truste-consent-button', '[data-testid="uc-accept-all-button"]', 'button[aria-label="Accept all"]',
    '#L2AGLb', 'button.fc-cta-consent', '#accept-choices', '.sp_choice_type_11',
]
REJECT_WORDS = (r"^(reject( all)?( cookies)?|decline( all)?( cookies)?|deny( all)?|refuse( all)?|necessary (cookies )?only|"
                r"only (strictly )?necessary( cookies)?|use (only )?necessary cookies( only)?|continue without (accepting|agreeing)|"
                r"tout refuser|refuser( tout| et fermer)?|continuer sans accepter|alle ablehnen|ablehnen|rechazar( todo| todas)?|"
                r"rifiuta( tutto| tutti)?|recusar( tudo)?)$")
ACCEPT_WORDS = (r"^(accept( all)?( cookies)?|allow( all)?( cookies)?|agree|i agree|agree (and|&) (close|continue)|got it|ok|"
                r"okay|tout accepter|accepter( et fermer)?|j'accepte|alle akzeptieren|akzeptieren|aceptar( todo| todas)?|"
                r"accetta( tutto| tutti)?|aceitar( tudo)?|consent|yes, i agree)$")
# Clicks a consent button: first the known tools, then a button whose whole text matches the wanted
# choice inside an element that is clearly a cookie/consent banner.
ACCEPT_COOKIES_JS = r"""
const selectors = arguments[0], wordsPattern = arguments[1];
const visible = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
for (const selector of selectors) {
  const el = document.querySelector(selector);
  if (el && visible(el)) { el.click(); return selector; }
}
const words = new RegExp(wordsPattern, 'i');
const banners = document.querySelectorAll('[id*="cookie" i], [class*="cookie" i], [id*="consent" i], [class*="consent" i], [id*="cmp" i], [class*="cmp" i], [id*="gdpr" i], [class*="gdpr" i], [aria-label*="cookie" i], [aria-label*="consent" i]');
for (const banner of banners) {
  for (const button of banner.querySelectorAll('button, a[role="button"], [role="button"], input[type="button"], input[type="submit"]')) {
    const text = (button.innerText || button.value || '').trim().replace(/\s+/g, ' ');
    if (words.test(text) && visible(button)) { button.click(); return text; }
  }
}
return null;
"""


def accept_cookie_banner(browser):
    """Click the 'accept' button of a cookie/consent banner (--accept_cookies of the command-line tools)."""
    return handle_cookie_banner(browser, 'accept')


def handle_cookie_banner(browser, choice='reject'):
    """Answer a cookie/consent banner, also inside consent iframes: 'reject' (the default: no tracking) or
    'accept'. Returns what was clicked, or None (no banner, or no button for that choice)."""
    if choice not in ('reject', 'accept'):
        return None
    selectors = COOKIE_REJECT_SELECTORS if choice == 'reject' else COOKIE_BUTTON_SELECTORS
    words = REJECT_WORDS if choice == 'reject' else ACCEPT_WORDS
    try:
        clicked = browser.execute_script(ACCEPT_COOKIES_JS, selectors, words)
        if clicked:
            time.sleep(1)
            return clicked
        from selenium.webdriver.common.by import By
        for frame in browser.find_elements(By.TAG_NAME, 'iframe'):
            name = ' '.join(filter(None, [frame.get_attribute('id'), frame.get_attribute('src'),
                                          frame.get_attribute('title')])).lower()
            if not re.search(r'consent|cookie|cmp|gdpr|sp_message|privacy', name):
                continue
            try:
                browser.switch_to.frame(frame)
                clicked = browser.execute_script(ACCEPT_COOKIES_JS, selectors, words)
            finally:
                browser.switch_to.default_content()
            if clicked:
                time.sleep(1)
                return clicked
    except Exception:
        pass
    return None
