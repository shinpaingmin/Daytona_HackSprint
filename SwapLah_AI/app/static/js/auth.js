/**
 * Shared client-side auth helpers — US-01 (login/logout), US-21 (profile
 * update), US-24 (inactivity timeout + back-button cache guard).
 *
 * SwapLah has two parallel server-side auth mechanisms (see
 * app/auth/routes.py): a session cookie (protects page routes such as
 * /dashboard and /account) and a JWT (required by PUT /api/users/profile).
 * The login page below establishes both in one submit so the rest of the
 * frontend only has to reason about "logged in" / "logged out".
 */
(function () {
  'use strict';

  const TOKEN_KEY = 'swaplah_access_token';
  const ACTIVITY_KEY = 'swaplah_last_activity';
  const INACTIVITY_LIMIT_MS = 30 * 60 * 1000; // matches INACTIVITY_TIMEOUT_SECONDS server-side
  const IDLE_CHECK_INTERVAL_MS = 15 * 1000;

  function getToken() {
    return sessionStorage.getItem(TOKEN_KEY);
  }

  function setToken(token) {
    sessionStorage.setItem(TOKEN_KEY, token);
    recordActivity();
  }

  function clearAuth() {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(ACTIVITY_KEY);
  }

  function recordActivity() {
    sessionStorage.setItem(ACTIVITY_KEY, String(Date.now()));
  }

  function idleForTooLong() {
    const last = Number(sessionStorage.getItem(ACTIVITY_KEY));
    return Boolean(last) && (Date.now() - last) > INACTIVITY_LIMIT_MS;
  }

  /** Ends both the session cookie and the JWT, then sends the user to /login. */
  async function performLogout(redirectMessage) {
    const token = getToken();
    try {
      await fetch('/api/logout', { method: 'POST' });
    } catch (err) {
      /* best-effort — the frontend still clears local state below */
    }
    if (token) {
      try {
        await fetch('/api/auth/logout', {
          method: 'POST',
          headers: { Authorization: `Bearer ${token}` },
        });
      } catch (err) {
        /* best-effort */
      }
    }
    clearAuth();
    const suffix = redirectMessage ? `?message=${encodeURIComponent(redirectMessage)}` : '';
    window.location.href = `/login${suffix}`;
  }

  /** US-24: auto-logout after 30 idle minutes, tracked purely on the client
   * so the UI enforces the same limit the server applies to the JWT. */
  function watchInactivity() {
    recordActivity();
    ['mousemove', 'keydown', 'click', 'scroll', 'touchstart'].forEach((evt) => {
      document.addEventListener(evt, recordActivity, { passive: true });
    });
    setInterval(() => {
      if (idleForTooLong()) {
        performLogout('You have been logged out after 30 minutes of inactivity.');
      }
    }, IDLE_CHECK_INTERVAL_MS);
  }

  /** US-24 AC5: if the browser restores a protected page from the
   * back-forward cache after logout, re-validate with the server instead of
   * trusting the cached (still-authenticated-looking) DOM. */
  function guardBackForwardCache() {
    window.addEventListener('pageshow', (event) => {
      if (!event.persisted) return;
      fetch('/profile', { cache: 'no-store' })
        .then((res) => {
          if (res.status === 401) {
            window.location.replace('/login');
          }
        })
        .catch(() => {
          /* network hiccup — leave the page as-is rather than locking the user out */
        });
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    const logoutButton = document.getElementById('logout-button');
    if (logoutButton) {
      logoutButton.addEventListener('click', () => performLogout());
    }

    if (document.body.dataset.protected === 'true') {
      watchInactivity();
      guardBackForwardCache();
    }
  });

  window.SwapLahAuth = { getToken, setToken, clearAuth, performLogout };
})();
