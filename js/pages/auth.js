/* Authentication pages: login, register, forgot & reset password (connected to the API in Phase 2) */
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('[data-brand]').forEach(el => { el.innerHTML = LMS.ui.brand(); });

  // Register page: the chosen role is sent with the sign-up. Login page (U129): Student/Teacher never affects
  // signing in (the server opens the account's own dashboard); it only points "Sign up" at the right form.
  const role = (form) => form.querySelector('input[name="role"]:checked')?.value || 'student';
  const errorToast = (err, title) => LMS.ui.toast(LMS.esc(err.message), err.status === 429 ? 'warning' : 'error', title);

  // Email hand-off between "forgot password" and "reset password" (same browser tab session).
  const resetEmail = {
    key: 'el-reset-email',
    get() { try { return sessionStorage.getItem(this.key) || ''; } catch { return ''; } },
    set(v) { try { sessionStorage.setItem(this.key, v); } catch { /* private mode */ } },
    clear() { try { sessionStorage.removeItem(this.key); } catch { /* ignore */ } }
  };

  // Register page: real number of published courses instead of the prototype's "220+" (U37).
  const courseCount = document.getElementById('courseCountClaim');
  if (courseCount) LMS.api.getPublicStats().then(s => {
    if (s.courses > 0) courseCount.textContent = `${LMS.fmt(s.courses)} course${s.courses === 1 ? '' : 's'}`;
  }).catch(() => { /* keep the neutral text */ });

  // Pre-select role from ?role=instructor (student and instructor only: there is no admin choice)
  const r = LMS.qs('role');
  if (r === 'student' || r === 'instructor') { const el = document.querySelector(`input[name="role"][value="${r}"]`); if (el) el.checked = true; }
  const signupLink = document.getElementById('signupLink');
  const loginForm = document.getElementById('loginForm');
  if (signupLink && loginForm) {
    const syncSignup = () => { signupLink.href = role(loginForm) === 'instructor' ? 'register.html?role=instructor' : 'register.html'; };
    loginForm.querySelectorAll('input[name="role"]').forEach(el => el.addEventListener('change', syncSignup));
    syncSignup();
  }

  // Email confirmation link (Phase 14, D8 page verify-email.html). The token leaves the address bar at once.
  // U127: separate outcomes (confirmed / already used / expired / not valid) and a "new link" form that works
  // without signing in. Opened without a link (e.g. from the login page) it shows only that form.
  if (document.body.dataset.page === 'verify-email') {
    const token = new URLSearchParams(location.search).get('token') || '';
    history.replaceState(null, '', location.pathname);
    const $ = (id) => document.getElementById(id);
    const show = (id) => ['confirmWorking', 'confirmDone', 'confirmFailed'].forEach(x => $(x).classList.toggle('d-none', x !== id));
    const showResend = () => $('confirmResend').classList.remove('d-none');
    if (!token) {
      $('confirmFailedTitle').textContent = 'Confirm your email address';
      $('confirmFailedText').textContent = 'Use the link in the email we sent you when you signed up. If it has expired or never arrived, ask for a new one here.';
      $('confirmFailed').querySelector('.icon-box').className = 'icon-box lg tone-primary mb-3';
      $('confirmFailed').querySelector('.icon-box i').className = 'bi bi-envelope';
      $('confirmFailedLogin').classList.add('d-none');
      show('confirmFailed');
      showResend();
    } else {
      LMS.ready.then(() => LMS.api.confirmEmail(token)).then(res => {
        if (res.result === 'already_confirmed') $('confirmDone').querySelector('h1').textContent = 'Link already used';
        $('confirmDoneText').textContent = res.detail;
        if (LMS.session.authenticated && LMS.session.user) {
          const next = $('confirmNext');
          next.textContent = 'Go to your dashboard';
          next.href = LMS.safePath(LMS.session.user.dashboardUrl);
        }
        show('confirmDone');
      }).catch(err => {
        const code = err.data?.code;
        $('confirmFailedTitle').textContent = code === 'link_expired' ? 'This link has expired'
          : code === 'link_used' ? 'Link already used' : "This link can't be used";
        $('confirmFailedText').textContent = err.message;
        show('confirmFailed');
        if (['link_expired', 'invalid_link', 'link_used'].includes(code)) showResend();
      });
    }
    const resendForm = $('resendForm');
    resendForm.onValid = async (form) => {
      const btn = form.querySelector('[type="submit"]');
      LMS.ui.loading(btn, true, 'Sending...');
      try {
        const res = await LMS.api.resendVerification(form.resendEmail.value.trim());  // same answer for every address
        $('resendDone').textContent = res.detail;
        $('resendDone').classList.remove('d-none');
        form.classList.add('d-none');
      } catch (err) {
        LMS.ui.loading(btn, false);
        errorToast(err, err.status === 429 ? 'Please wait' : 'Could not send');
      }
    };
  }

  // Login
  const login = document.getElementById('loginForm');
  if (login) login.onValid = async (form) => {
    const btn = form.querySelector('[type="submit"]');
    LMS.ui.loading(btn, true, 'Signing in...');
    try {
      const res = await LMS.api.login({
        email: form.email.value.trim(), password: form.password.value,
        remember: form.remember.checked, next: LMS.qs('next') || ''
      });
      LMS.ui.toast('Login successful. Redirecting to your dashboard…', 'success', 'Welcome back!');
      setTimeout(() => { location.href = LMS.safePath(res.redirectTo); }, 900);
    } catch (err) {
      LMS.ui.loading(btn, false);
      errorToast(err, err.status === 403 ? 'Cannot sign in' : 'Login failed');
    }
  };

  // Register
  const reg = document.getElementById('registerForm');
  if (reg) reg.onValid = async (form) => {
    const btn = form.querySelector('[type="submit"]');
    LMS.ui.loading(btn, true, 'Creating account...');
    try {
      const res = await LMS.api.register({
        firstName: form.firstName.value.trim(), lastName: form.lastName.value.trim(),
        email: form.regEmail.value.trim(), phone: form.phone.value.trim(),
        password: form.regPassword.value, passwordConfirm: form.regConfirm.value,
        role: role(form), acceptTerms: form.terms.checked
      });
      if (res.user) LMS.ui.toast('Your account has been created.', 'success', 'Account created');
      else LMS.ui.toast(LMS.esc(res.detail), 'info', res.verificationSent ? 'Confirm your email' : 'Application submitted');  // pending approval or email confirmation
      setTimeout(() => { location.href = LMS.safePath(res.redirectTo); }, res.user ? 900 : 3000);
    } catch (err) {
      LMS.ui.loading(btn, false);
      const shown = LMS.forms.showErrors(form, err, {
        firstName: '#firstName', lastName: '#lastName', email: '#regEmail', phone: '#phone',
        password: '#regPassword', passwordConfirm: '#regConfirm', acceptTerms: '#terms'
      });
      errorToast(err, shown ? 'Check your form' : 'Sign-up failed');
    }
  };

  // Forgot password
  const forgot = document.getElementById('forgotForm');
  if (forgot) {
    // An admin's invitation email links here with ?email=… (Phase 11): fill it in, the user only confirms.
    const invited = new URLSearchParams(location.search).get('email');
    if (invited && invited.length <= 254) forgot.fpEmail.value = invited;
    forgot.onValid = async (form) => {
      const btn = form.querySelector('[type="submit"]');
      const email = form.fpEmail.value.trim();
      LMS.ui.loading(btn, true, 'Sending...');
      try {
        await LMS.api.forgotPassword(email);  // same answer whether or not the account exists
        resetEmail.set(email);
        document.getElementById('sentTo').textContent = email;
        document.getElementById('requestStep').classList.add('d-none');
        document.getElementById('sentStep').classList.remove('d-none');
      } catch (err) {
        LMS.ui.loading(btn, false);
        errorToast(err, 'Could not send code');
      }
    };
    document.getElementById('resend').addEventListener('click', async (e) => {
      e.preventDefault();
      try {
        await LMS.api.forgotPassword(resetEmail.get() || forgot.fpEmail.value.trim());
        LMS.ui.toast('A new code has been sent.', 'info', 'Code resent');
      } catch (err) { errorToast(err, 'Please wait'); }
    });
  }

  // Reset password: OTP inputs auto-advance & paste support
  const otp = document.getElementById('otp');
  if (otp) {
    // The emailed link carries ?email=…; otherwise use the address typed on the "forgot" page.
    if (LMS.qs('email')) resetEmail.set(LMS.qs('email'));
    const inputs = [...otp.querySelectorAll('input')];
    inputs.forEach((input, i) => {
      input.addEventListener('input', () => {
        input.value = input.value.replace(/\D/g, '').slice(0, 1);
        if (input.value && inputs[i + 1]) inputs[i + 1].focus();
      });
      input.addEventListener('keydown', (e) => { if (e.key === 'Backspace' && !input.value && inputs[i - 1]) inputs[i - 1].focus(); });
      input.addEventListener('paste', (e) => {
        const digits = (e.clipboardData.getData('text').match(/\d/g) || []).slice(0, 6);
        if (!digits.length) return;
        e.preventDefault();
        digits.forEach((d, j) => { if (inputs[j]) inputs[j].value = d; });
        inputs[Math.min(digits.length, 5)].focus();
      });
    });
    document.getElementById('resetForm').onValid = async (form) => {
      const email = resetEmail.get();
      if (!email) {
        LMS.ui.toast('Please request a reset code first.', 'warning', 'Reset code needed');
        setTimeout(() => { location.href = 'forgot-password.html'; }, 1400);
        return;
      }
      const btn = form.querySelector('[type="submit"]');
      LMS.ui.loading(btn, true, 'Updating...');
      try {
        const res = await LMS.api.resetPassword({
          email, code: inputs.map(i => i.value).join(''),
          newPassword: form.newPassword.value, newPasswordConfirm: form.confirmPassword.value
        });
        resetEmail.clear();
        LMS.ui.toast('Your password has been reset. Please log in.', 'success', 'Password updated');
        setTimeout(() => { location.href = LMS.safePath(res.redirectTo, 'login.html'); }, 1100);
      } catch (err) {
        LMS.ui.loading(btn, false);
        const shown = LMS.forms.showErrors(form, err, { newPassword: '#newPassword', newPasswordConfirm: '#confirmPassword' });
        errorToast(err, shown ? 'Check your password' : 'Reset failed');
      }
    };
  }
});
