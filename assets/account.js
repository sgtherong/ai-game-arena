/* Account UI for the classic script in index.html. */
const accountReturnUrl = new URL(location.href);
accountReturnUrl.search = '';
accountReturnUrl.hash = '';
const recoveryReturnUrl = new URL(accountReturnUrl);
recoveryReturnUrl.searchParams.set('auth', 'recovery');
const accountLoginUrl = new URL(accountReturnUrl);
accountLoginUrl.searchParams.set('auth', 'login');
const isRecoveryReturn = new URLSearchParams(location.search).get('auth') === 'recovery';
const isAccountLogin = new URLSearchParams(location.search).get('auth') === 'login';
let accountMode = 'login';
let accountProfile = null;
let accountNotice = '';
let openOwnCreatorSettings;
let recoveryAuth;

function accountButton(label, action) {
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = label;
  button.onclick = action;
  return button;
}

function accountStatus(message) {
  const status = document.createElement('p');
  status.id = 'authmsg';
  status.className = 'muted';
  status.setAttribute('role', 'status');
  status.textContent = message;
  return status;
}

function resetAuth() {
  if (recoveryAuth) return recoveryAuth;
  const storageKey = 'agn-recovery-' + new URL(cfg.url).hostname;
  const verifierKey = storageKey + '-code-verifier';
  const session = new Map();
  // Keep only the PKCE verifier across tabs. Recovery tokens stay in this tab's memory.
  const storage = {
    getItem: key => key === verifierKey ? localStorage.getItem(key) : session.get(key) ?? null,
    setItem: (key, value) => key === verifierKey ? localStorage.setItem(key, value) : session.set(key, value),
    removeItem: key => key === verifierKey ? localStorage.removeItem(key) : session.delete(key),
  };
  recoveryAuth = window.supabase.createClient(cfg.url, cfg.anonKey, { auth: {
    flowType: 'pkce', storageKey, storage, detectSessionInUrl: false, autoRefreshToken: false,
  } }).auth;
  return recoveryAuth;
}

function authPanel() {
  const panel = document.createElement('section');
  panel.className = 'panel';
  const status = accountStatus(accountNotice);
  accountNotice = '';

  if (account) {
    const labels = { player: t('Member', '일반 회원'), developer: t('Developer', '개발자'), admin: t('Administrator', '관리자') };
    panel.innerHTML = `<h2>${t('My account', '내 계정')}</h2>
      <dl><dt>${t('Email', '이메일')}</dt><dd>${esc(account.email || '—')}</dd>
      <dt>${t('Email verification', '이메일 인증')}</dt><dd>${account.email_confirmed_at ? t('Verified', '인증 완료') : t('Not verified', '미인증')}</dd>
      <dt>${t('Account role', '계정 역할')}</dt><dd>${labels[accountProfile?.role] || '—'}</dd></dl>
      <button id="logout">${t('Sign out', '로그아웃')}</button>`;
    panel.querySelector('#logout').onclick = async () => {
      try { unwrap(await db.auth.signOut()); location.reload(); }
      catch { status.textContent = t('Could not sign out. Please try again.', '로그아웃하지 못했습니다. 다시 시도해 주세요.'); }
    };
    if (accountProfile?.suspended) {
      const notice = document.createElement('p');
      notice.className = 'notice';
      notice.textContent = t('This account is suspended.', '정지된 계정입니다.');
      panel.append(notice);
    } else if (role === 'player') {
      const description = document.createElement('p');
      description.textContent = t('Register as a developer to submit games and manage a creator profile. You choose whether the profile is public.', '개발자로 등록하면 게임을 제출하고 개발자 프로필을 관리할 수 있습니다. 프로필 공개 여부는 직접 선택합니다.');
      const become = document.createElement('button');
      become.id = 'become';
      become.textContent = t('Register as developer', '개발자 등록');
      become.onclick = async () => {
        become.disabled = true;
        try {
          await rpc('become_developer');
          accountNotice = t('Developer registration complete.', '개발자 등록을 완료했습니다.');
          await refresh();
        } catch {
          accountNotice = '';
          status.textContent = t('Could not register. Check your account status and try again.', '등록하지 못했습니다. 계정 상태를 확인하고 다시 시도해 주세요.');
        } finally { become.disabled = false; }
      };
      panel.append(description, become);
    } else if (role === 'developer' || role === 'admin') {
      panel.append(accountButton(t('Creator profile settings', '개발자 프로필 설정'), () => openOwnCreatorSettings()));
    }
  } else {
    const reset = accountMode === 'request';
    const signup = accountMode === 'signup';
    const headings = { login: t('Sign in', '로그인'), signup: t('Create an account', '회원가입'), request: t('Reset your password', '비밀번호 재설정') };
    panel.innerHTML = `<h2>${headings[accountMode]}</h2><form id="authform" class="formgrid">
      <label>${t('Email','이메일')}<input name="email" type="email" autocomplete="username" required></label>
      ${reset ? '' : `<label>${t('Password','비밀번호')}<input name="password" type="password" autocomplete="${signup ? 'new-password' : 'current-password'}" ${signup ? 'minlength="8"' : ''} required></label>`}
      <button id="${signup ? 'signup' : 'authsubmit'}" class="primary" type="submit">${reset ? t('Send reset email', '재설정 메일 보내기') : headings[accountMode]}</button></form>
      <div class="row" id="authactions"></div>`;
    const form = panel.querySelector('form');
    const emailField = form.elements.email;
    const actions = panel.querySelector('#authactions');
    for (const [mode, label] of [['login', headings.login], ['signup', headings.signup], ['request', t('Forgot password?', '비밀번호를 잊으셨나요?')]]) {
      if (mode === accountMode) continue;
      actions.append(accountButton(label, () => {
        const email = emailField.value;
        accountMode = mode;
        authPanel();
        const field = $('authform').elements.email;
        field.value = email;
        field.focus();
      }));
    }
    form.onsubmit = async event => {
      event.preventDefault();
      const submit = form.querySelector('[type="submit"]');
      if (submit.disabled) return;
      submit.disabled = true;
      const email = emailField.value.trim();
      try {
        if (reset) {
          if (!crypto.subtle) throw Error('Secure browser required');
          await resetAuth().resetPasswordForEmail(email, { redirectTo: recoveryReturnUrl.href });
          status.textContent = t('If the email is registered, check your inbox and open the link in this browser.', '등록된 이메일이라면 받은편지함을 확인하고 이 브라우저에서 링크를 여세요.');
          return;
        }
        const args = { email, password: form.elements.password.value };
        const result = await (signup ? db.auth.signUp({ ...args, options: { emailRedirectTo: accountReturnUrl.href } }) : db.auth.signInWithPassword(args));
        if (result.error?.code === 'email_not_confirmed') {
          status.textContent = t('Confirm your email before signing in.', '이메일 인증을 완료한 뒤 로그인해 주세요.');
        } else if (result.error) {
          status.textContent = signup ? t('Could not create the account. Check the details and try again.', '가입하지 못했습니다. 입력 내용을 확인하고 다시 시도해 주세요.') : t('Could not sign in. Check your email and password.', '로그인하지 못했습니다. 이메일과 비밀번호를 확인해 주세요.');
        } else if (result.data?.session) {
          accountMode = 'login';
          await refresh();
        } else {
          status.textContent = t('Check your email to confirm your account.', '이메일 인증을 확인하세요.');
        }
      } catch {
        status.textContent = t('Could not complete the request. Please try again.', '요청을 완료하지 못했습니다. 다시 시도해 주세요.');
      } finally { submit.disabled = false; }
    };
  }
  panel.append(status);
  $('app').replaceChildren(panel);
}

async function openPasswordRecovery() {
  const url = new URL(location.href);
  const code = url.searchParams.get('code');
  history.replaceState(history.state, '', recoveryReturnUrl.href);
  const panel = document.createElement('section');
  panel.className = 'panel';
  panel.innerHTML = `<h2>${t('Set a new password', '새 비밀번호 설정')}</h2>`;
  const status = accountStatus(t('Checking the recovery link…', '재설정 링크를 확인하는 중입니다.'));
  const back = accountButton(t('Return to account', '계정으로 돌아가기'), () => location.replace(accountLoginUrl.href));
  panel.append(status, back);
  $('app').replaceChildren(panel);
  let auth;
  let recovery;
  try {
    if (code && !url.searchParams.has('error')) {
      auth = resetAuth();
      const result = await auth.exchangeCodeForSession(code);
      if (!result.error && result.data?.redirectType === 'PASSWORD_RECOVERY') recovery = result.data.session;
      if (result.data?.session && !recovery) await auth.signOut({ scope: 'local' });
    }
  } catch { /* The same recovery instructions apply to invalid links and unavailable Auth. */ }
  if (!recovery) {
    status.textContent = t('This link could not be verified. Request a fresh link and open it in the browser that requested it.', '링크를 확인할 수 없습니다. 새 링크를 발급받고 요청한 브라우저에서 열어 주세요.');
    return;
  }
  const form = document.createElement('form');
  form.className = 'formgrid';
  form.id = 'recovery-form';
  form.innerHTML = `<label>${t('New password', '새 비밀번호')}<input name="password" type="password" autocomplete="new-password" minlength="8" required></label>
    <label>${t('Confirm new password', '새 비밀번호 확인')}<input name="confirmation" type="password" autocomplete="new-password" minlength="8" required></label>
    <button type="submit" class="primary">${t('Save new password', '새 비밀번호 저장')}</button>`;
  status.textContent = '';
  panel.insertBefore(form, status);
  form.onsubmit = async event => {
    event.preventDefault();
    const submit = form.querySelector('[type="submit"]');
    if (submit.disabled) return;
    const password = form.elements.password.value;
    if (password !== form.elements.confirmation.value) {
      status.textContent = t('The passwords do not match.', '비밀번호가 일치하지 않습니다.');
      return;
    }
    submit.disabled = true;
    try {
      const user = unwrap(await auth.getUser()).user;
      if (!user || user.id !== recovery.user.id) throw Error('Recovery session changed');
      unwrap(await auth.updateUser({ password }));
    } catch {
      status.textContent = t('Could not update the password. Check the password or request a new link.', '비밀번호를 저장하지 못했습니다. 비밀번호를 확인하거나 새 링크를 요청하세요.');
      submit.disabled = false;
      return;
    }
    form.remove();
    try {
      unwrap(await auth.signOut({ scope: 'global' }));
      status.textContent = t('Password updated. Sign in with your new password.', '비밀번호를 변경했습니다. 새 비밀번호로 로그인하세요.');
    } catch {
      status.textContent = t('Password updated. Could not end other sessions. Sign in again to review your account.', '비밀번호는 변경됐습니다. 다른 세션 종료를 확인하지 못했습니다. 다시 로그인해 계정을 확인하세요.');
    }
  };
}
