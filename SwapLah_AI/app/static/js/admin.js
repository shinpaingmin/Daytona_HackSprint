/**
 * Admin screens — in-place enhancement for US-45 (reports) and US-48 (users).
 *
 * Progressive enhancement: the rows are already rendered server-side and every
 * action has a plain <form> fallback inside <noscript>. This script upgrades
 * the JS-on experience to update a row in place instead of reloading, while
 * preserving two hard rules:
 *
 *   1. ONE shared confirmation gate. Every destructive action routes through
 *      confirmAction(); declining returns early so NO request is dispatched.
 *   2. The view is NEVER updated before a successful response. On any failure
 *      the error is shown and the row is left exactly as it was — the screen
 *      never claims an action succeeded when it did not.
 *
 * The enhanced buttons are type="button" (not submit) and call the existing
 * JSON endpoints in app/admin/routes.py; the server stays the source of truth.
 */
(function () {
  'use strict';

  /** The single confirmation gate shared by every destructive action. */
  function confirmAction(message) {
    return window.confirm(message);
  }

  function errorBox() {
    return document.getElementById('admin-error');
  }

  function showError(message) {
    const box = errorBox();
    if (box) {
      box.textContent = message;
      box.classList.remove('d-none');
    }
  }

  function clearError() {
    const box = errorBox();
    if (box) {
      box.classList.add('d-none');
    }
  }

  /** POST to an admin JSON endpoint; resolves to {ok, status, body}. */
  async function dispatch(url) {
    const resp = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    });
    let body = {};
    try {
      body = await resp.json();
    } catch (err) {
      body = {};
    }
    return { ok: resp.ok, status: resp.status, body: body };
  }

  /** US-45 AC2/AC3: mark a report row RESOLVED and drop its action controls.
   *  Only ever writes controlled text (no user-supplied content). */
  function applyReportSuccess(row) {
    const statusCell = row.querySelector('.report-status');
    if (statusCell) {
      statusCell.textContent = 'RESOLVED';
      statusCell.dataset.status = 'RESOLVED';
    }
    const actions = row.querySelector('.report-actions');
    if (actions) {
      // Resolved reports show no action controls (US-45 AC4).
      actions.textContent = '';
    }
  }

  /** US-48 AC3/AC4: flip a user row's status indicator and swap its control
   *  to the opposite action. Only controlled text is written. */
  function applyUserSuccess(row, action) {
    const nowSuspended = action === 'suspend';
    const statusCell = row.querySelector('.user-status');
    if (statusCell) {
      statusCell.textContent = nowSuspended ? 'Suspended' : 'Active';
      statusCell.dataset.status = nowSuspended ? 'suspended' : 'active';
    }

    const btn = row.querySelector('.js-admin-action');
    const uid = row.dataset.userId;
    if (!btn) {
      return;
    }
    if (nowSuspended) {
      btn.textContent = 'Reinstate';
      btn.dataset.action = 'reinstate';
      btn.dataset.url = '/api/admin/users/' + uid + '/reinstate';
      delete btn.dataset.destructive;
      delete btn.dataset.confirm;
      btn.classList.remove('btn-danger');
      btn.classList.add('btn-success');
    } else {
      btn.textContent = 'Suspend';
      btn.dataset.action = 'suspend';
      btn.dataset.url = '/api/admin/users/' + uid + '/suspend';
      btn.dataset.destructive = 'true';
      btn.dataset.confirm = 'Suspend this user? They will be unable to log in.';
      btn.classList.remove('btn-success');
      btn.classList.add('btn-danger');
    }
  }

  async function handleAction(btn) {
    clearError();

    // Rule 1: destructive actions must clear the shared confirmation gate.
    // Declining returns BEFORE any request is dispatched.
    if (btn.dataset.destructive === 'true') {
      const message = btn.dataset.confirm || 'Are you sure?';
      if (!confirmAction(message)) {
        return;
      }
    }

    const url = btn.dataset.url;
    const action = btn.dataset.action;
    btn.disabled = true;

    try {
      const result = await dispatch(url);
      if (!result.ok) {
        // Rule 2: failure -> show the error, leave the row untouched.
        showError((result.body && result.body.error) ||
                  'The action could not be completed. Please try again.');
        btn.disabled = false;
        return;
      }

      // Success path ONLY: now it is safe to update the view.
      const reportRow = btn.closest('[data-report-row]');
      const userRow = btn.closest('[data-user-row]');
      if (reportRow) {
        applyReportSuccess(reportRow);
      } else if (userRow) {
        applyUserSuccess(userRow, action);
        btn.disabled = false;
      }
    } catch (err) {
      // Network/other failure -> show the error, leave the row untouched.
      showError('Could not reach the server. Please try again.');
      btn.disabled = false;
    }
  }

  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('.js-admin-action').forEach(function (btn) {
      btn.addEventListener('click', function () {
        handleAction(btn);
      });
    });
  });

  // Exposed for manual/console debugging and to document the single gate.
  window.SwapLahAdmin = { confirmAction: confirmAction };
})();
