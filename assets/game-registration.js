/* Studio registration is separate from AI execution and public release. */
const registrationDrafts = new Map();
const registrationBusy = new Set();
const registrationNotices = new Map();
const registrationFields = ['title', 'version', 'genre', 'kind', 'url', 'description', 'notes', 'aiUse'];
const registrationImageExtensions = { 'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp' };
const registrationUuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

function aiReviewsEnabled33() {
  return cfg.aiReviewsEnabled === true;
}

function registrationButton(label, onClick) {
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = label;
  button.onclick = onClick;
  return button;
}

function readRegistrationDraft(key) {
  if (registrationDrafts.has(key)) return registrationDrafts.get(key);
  try {
    const saved = JSON.parse(localStorage.getItem(key));
    if (saved && registrationUuid.test(saved.request) && registrationUuid.test(saved.game)) return saved;
  } catch { /* The draft may have been removed or local storage unavailable. */ }
  return null;
}

function writeRegistrationDraft(key, value) {
  registrationDrafts.set(key, value);
  try { localStorage.setItem(key, JSON.stringify(value)); return true; }
  catch { return false; }
}

function clearRegistrationDraft(key) {
  registrationDrafts.delete(key);
  try { localStorage.removeItem(key); } catch { /* The in-memory draft is cleared. */ }
}

async function registrationDigest(bytes) {
  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), value => value.toString(16).padStart(2, '0')).join('');
}

async function registrationAsset(file, slot, extension) {
  const hash = await registrationDigest(await file.arrayBuffer());
  return { file, hash, name: `${slot}-${hash}.${extension}` };
}

async function uploadRegistrationAsset(storage, prefix, asset) {
  const path = prefix + asset.name;
  const result = await storage.upload(path, asset.file, { contentType: asset.file.type, upsert: false });
  if (!result.error) return path;
  const status = Number(result.error.statusCode ?? result.error.status);
  if (status === 409 || result.error.error === 'Duplicate' || result.error.error === 'ResourceAlreadyExists') {
    const existing = await storage.download(path);
    if (!existing.error && existing.data && await registrationDigest(await existing.data.arrayBuffer()) === asset.hash) return path;
  }
  throw Error(t('Could not upload ', '업로드 실패: ') + asset.file.name);
}

function studioRegistrationForm(form, previousGame) {
  const owner = account.id;
  form.dataset.registrationOwner = owner;
  const key = `agn.registration.v1:${owner}:${previousGame || 'new'}`;
  const saved = readRegistrationDraft(key);
  const draft = saved && (!previousGame || saved.game === previousGame) ? saved : null;
  const status = $('devfeedback');
  const submit = form.querySelector('[type=submit]');
  let activeDraft = draft;
  let pickedNames = draft?.files || [];

  const extra = document.createElement('fieldset');
  extra.className = 'wide';
  extra.innerHTML = `<legend>${t('Review materials', '심사 자료')}</legend>
    <label>${t('Screenshots (up to 5, 1 MB each)', '스크린샷 (최대 5장, 각 1MB)')}
      <input name="screenshots" type="file" multiple accept="image/png,image/jpeg,image/webp">
    </label>
    <label>${t('AI tools and scope used', 'AI 제작 도구 및 활용 범위')}
      <textarea name="aiUse" maxlength="1000" rows="3" placeholder="${t('Tools used and what they helped create', '사용한 도구와 제작에 활용한 부분')}"></textarea>
    </label>`;
  const hint = document.createElement('p');
  hint.className = 'muted';
  hint.textContent = t('Registration images and AI information are private review materials until you choose to publish eligible screenshots.', '등록 이미지와 AI 제작 정보는 비공개 심사 자료입니다. 공개 가능한 스크린샷은 공개 설정에서 따로 선택할 수 있습니다.');
  extra.append(hint);
  const rights = form.elements.rights.closest('label');
  rights.before(extra);
  const selection = document.createElement('p');
  selection.className = 'wide muted';
  rights.before(selection);
  const files = () => [form.elements.kind.value === 'zip' ? form.elements.zip.files[0] : null,
    form.elements.thumb.files[0], ...form.elements.screenshots.files].filter(Boolean);
  const noteSelection = () => {
    const current = files().map(file => file.name);
    selection.textContent = current.length ? current.join(' · ') : pickedNames.length
      ? t('Select your files again: ', '파일을 다시 선택하세요: ') + pickedNames.join(' · ') : '';
  };

  for (const name of registrationFields) if (typeof draft?.fields?.[name] === 'string') form.elements[name].value = draft.fields[name];
  const updateKind = () => {
    const zip = form.elements.kind.value === 'zip';
    for (const [id, input, enabled] of [['zipfield', form.elements.zip, zip], ['urlfield', form.elements.url, !zip]]) {
      const field = $(id);
      field.hidden = !enabled;
      field.style.display = enabled ? '' : 'none';
      input.disabled = !enabled;
      input.required = enabled;
    }
    hint.textContent = zip ? t('Registration images and AI information are private review materials until you choose to publish eligible screenshots.', '등록 이미지와 AI 제작 정보는 비공개 심사 자료입니다. 공개 가능한 스크린샷은 공개 설정에서 따로 선택할 수 있습니다.')
      : t('HTTPS URLs can be registered. The current automatic source review and publication gate require a ZIP.', 'HTTPS URL은 등록할 수 있습니다. 현재 자동 소스 심사와 게시 승인에는 ZIP이 필요합니다.');
  };
  form.elements.kind.onchange = () => { updateKind(); noteSelection(); };
  updateKind();
  for (const name of ['zip', 'thumb', 'screenshots']) form.elements[name].addEventListener('change', noteSelection);
  noteSelection();
  const currentFields = () => Object.fromEntries(registrationFields.map(name => [name, form.elements[name].value.trim()]));
  const remember = (fields, fingerprint = activeDraft?.fingerprint || '') => {
    const selected = files().map(file => file.name);
    if (selected.length) pickedNames = selected;
    const sameAttempt = activeDraft && (!fingerprint || !activeDraft.fingerprint || activeDraft.fingerprint === fingerprint);
    activeDraft = { fields, fingerprint, files: pickedNames, game: previousGame || activeDraft?.game || crypto.randomUUID(),
      request: sameAttempt ? activeDraft.request : crypto.randomUUID() };
    return writeRegistrationDraft(key, activeDraft);
  };

  const save = registrationButton(t('Save draft on this device', '이 기기에 임시 저장'), () => {
    const savedLocally = remember(currentFields());
    status.textContent = savedLocally ? t('Text draft saved. Select files again when you return.', '입력 내용을 저장했습니다. 다시 열 때 파일을 선택해 주세요.')
      : t('Could not save the draft on this device.', '이 기기에 임시 저장하지 못했습니다.');
  });
  const discard = registrationButton(t('Discard local draft', '임시 저장 지우기'), () => {
    clearRegistrationDraft(key);
    activeDraft = null;
    pickedNames = [];
    for (const input of form.querySelectorAll('input,textarea,select')) {
      if (input.type === 'checkbox') input.checked = input.defaultChecked;
      else if (input.tagName === 'SELECT') input.selectedIndex = Math.max(0, [...input.options].findIndex(option => option.defaultSelected));
      else input.value = input.defaultValue || '';
    }
    if (!form.elements.kind.value) form.elements.kind.value = 'zip';
    updateKind();
    noteSelection();
    status.textContent = t('Local draft cleared.', '임시 저장을 지웠습니다.');
  });
  const actions = document.createElement('div');
  actions.className = 'wide row';
  submit.before(actions);
  actions.append(submit, save, discard);
  submit.textContent = t('Submit for review', '심사 대기 제출');
  if (registrationNotices.has(key)) {
    status.textContent = registrationNotices.get(key);
    registrationNotices.delete(key);
  }
  submit.disabled = registrationBusy.has(owner);
  form.onsubmit = async event => {
    event.preventDefault();
    if (registrationBusy.has(owner) || !form.reportValidity()) return;
    registrationBusy.add(owner);
    for (const input of form.elements) if (!input.disabled) input.dataset.registrationEnabled = 'true';
    const controls = [...form.elements].filter(input => input.dataset.registrationEnabled);
    for (const input of controls) input.disabled = true;
    let committed = false;
    try {
      const fields = currentFields();
      if (!fields.title || !fields.version || !fields.description || !form.elements.rights.checked)
        throw Error(t('Fill in the required information and confirm distribution rights.', '필수 정보를 입력하고 배포 권한을 확인하세요.'));
      if (previousGame && !store.drafts.some(game => game.id === previousGame && game.owner === owner))
        throw Error(t('You can register versions only for your own game.', '본인 게임에만 버전을 등록할 수 있습니다.'));
      if (previousGame && store.drafts.find(game => game.id === previousGame)?.versions.some(version => version.label === fields.version))
        throw Error(t('This version label is already in use.', '이미 등록된 버전입니다. 다른 버전을 입력하세요.'));
      let url = null;
      let gameAsset = null;
      let cover = null;
      const screens = [];
      const screenshots = [...form.elements.screenshots.files];
      if (screenshots.length > 5) throw Error(t('Choose up to five screenshots.', '스크린샷은 최대 5장까지 선택하세요.'));
      status.textContent = t('Checking files…', '파일을 확인하는 중…');
      if (fields.kind === 'zip') {
        const zip = form.elements.zip.files[0];
        await packageGame(zip);
        gameAsset = await registrationAsset(new File([zip], zip.name, { type: 'application/zip' }), 'game', 'zip');
      } else {
        const parsed = new URL(fields.url);
        if (parsed.protocol !== 'https:' || parsed.username || parsed.password || parsed.href.length > 2048)
          throw Error(t('Enter a valid HTTPS URL without credentials.', '인증 정보를 포함하지 않는 HTTPS 주소를 입력하세요.'));
        url = parsed.href;
      }
      if (form.elements.thumb.files.length) {
        const image = await cqsImage103(form.elements.thumb.files[0]);
        cover = await registrationAsset(image, 'cover', registrationImageExtensions[image.type]);
      }
      for (const [index, file] of screenshots.entries()) {
        const image = await cqsImage103(file);
        screens.push(await registrationAsset(image, 'screen-'+(index+1), registrationImageExtensions[image.type]));
      }
      const assets = [gameAsset, cover, ...screens].filter(Boolean);
      remember(fields, await registrationDigest(new TextEncoder().encode(JSON.stringify([fields, assets.map(asset => asset.name)]))));
      const storage = db.storage.from('arena-private');
      const prefix = `${owner}/submissions/${activeDraft.request}/`;
      const assetPaths = new Map();
      for (const [index, asset] of assets.entries()) {
        if (account?.id !== owner || !['developer', 'admin'].includes(role)) throw Error(t('Your Studio access changed.', '스튜디오 접근 권한이 변경됐습니다.'));
        status.textContent = t('Uploading ', '업로드 중 ') + (index+1) + '/' + assets.length;
        assetPaths.set(asset, await uploadRegistrationAsset(storage, prefix, asset));
      }
      if (account?.id !== owner || !['developer', 'admin'].includes(role)) throw Error(t('Your Studio access changed.', '스튜디오 접근 권한이 변경됐습니다.'));
      status.textContent = t('Saving registration…', '등록을 저장하는 중…');
      await rpc('register_game33', {
        p_request: activeDraft.request, p_game: activeDraft.game, p_label: fields.version, p_name: fields.title,
        p_genre: fields.genre, p_desc: fields.description, p_notes: fields.notes, p_kind: fields.kind,
        p_url: url, p_path: assetPaths.get(gameAsset) || null, p_thumb: assetPaths.get(cover) || null,
        p_screenshots: screens.map(asset => assetPaths.get(asset)), p_ai_use: fields.aiUse,
      });
      committed = true;
      clearRegistrationDraft(key);
      studioEdit = null;
      const complete = t('Version submitted. Waiting for screening.', '버전을 제출했습니다. 심사 대기 중입니다.');
      status.textContent = complete;
      registrationBusy.delete(owner);
      registrationNotices.set(`agn.registration.v1:${owner}:new`, complete);
      await refresh();
    } catch (error) {
      status.textContent = committed ? t('Version submitted. Refresh to see its status.', '버전을 제출했습니다. 새로고침해 상태를 확인하세요.') : error.message;
    } finally {
      registrationBusy.delete(owner);
      for (const input of controls) { input.disabled = false; delete input.dataset.registrationEnabled; }
      updateKind();
      const current = $('devform');
      if (current !== form && current?.dataset.registrationOwner === owner) current.querySelector('[type=submit]').disabled = false;
    }
  };
}

function showSubmissionDetails33(host, versionId, admin = false) {
  const details = document.createElement('details');
  const summary = document.createElement('summary');
  summary.textContent = t('Registration materials', '등록 자료');
  const content = document.createElement('div');
  details.append(summary, content);
  host.append(details);
  details.ontoggle = async () => {
    if (!details.open || content.childNodes.length) return;
    const status = document.createElement('p');
    status.textContent = t('Loading…', '불러오는 중…');
    content.append(status);
    try {
      const data = await rpc('submission_details33', { p_version: versionId, p_admin: admin });
      if (!details.isConnected) return;
      status.textContent = data?.ai_use || t('No AI production information provided.', '입력한 AI 제작 정보가 없습니다.');
      for (const [index, path] of (data?.screenshot_paths || []).entries()) {
        const { data: signed } = await db.storage.from('arena-private').createSignedUrl(path, 120);
        if (!details.isConnected || !signed?.signedUrl) continue;
        const image = document.createElement('img');
        image.className = 'thumb';
        image.alt = t('Screenshot ', '스크린샷 ') + (index + 1);
        image.src = signed.signedUrl;
        content.append(image);
      }
    } catch {
      status.textContent = t('Registration materials unavailable.', '등록 자료를 불러오지 못했습니다.');
      details.addEventListener('toggle', () => { if (!details.open) content.replaceChildren(); }, { once: true });
    }
  };
}
