/**
 * Login page served at /login: email one-time code (better-auth) with the
 * access-key form kept as a fallback so a mail outage cannot lock the owner out.
 */
export function loginPage(message = '', step = 'email') {
  const body = `
<div class="card">
  <h1>Nano relay</h1>
  <form id="otp-form">
    <label for="email">邮箱</label>
    <input id="email" name="email" type="email" autocomplete="email" placeholder="you@example.com" required>
    <button type="submit" id="send">发送验证码</button>
  </form>
  <form id="code-form" class="hidden">
    <label for="otp">验证码</label>
    <input id="otp" name="otp" inputmode="numeric" autocomplete="one-time-code" placeholder="6 位数字" required>
    <button type="submit">登录</button>
    <button type="button" class="link" id="resend">重新发送</button>
  </form>
  <p id="msg" class="err"></p>
  <p class="hint"><a href="#" id="use-key">使用访问码登录</a></p>
  <form id="key-form" class="hidden" method="post" action="/login">
    <label for="key">访问码</label>
    <input id="key" name="key" type="password" autocomplete="current-password">
    <button type="submit">进入</button>
  </form>
</div>
<script>
const $ = (id) => document.getElementById(id);
const msg = $('msg');
let email = '';
function say(t, ok) { msg.textContent = t || ''; msg.className = ok ? 'ok' : 'err'; }

const ERR = {
  email_not_allowed: '该邮箱未获授权，请联系设备主人。',
  INVALID_OTP: '验证码不正确或已过期，请重新获取。',
  OTP_EXPIRED: '验证码已过期，请重新获取。',
  TOO_MANY_ATTEMPTS: '尝试次数过多，请重新获取验证码。',
  rate_limited: '操作过于频繁，请稍后再试。',
};

async function post(url, data) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(data),
  });
  let body = null;
  try { body = await res.json(); } catch {}
  if (!res.ok) {
    const code = (body && (body.code || body.error)) || '';
    throw new Error(ERR[code] || (body && body.message) || ('请求失败 HTTP ' + res.status));
  }
  return body;
}

$('otp-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  email = $('email').value.trim();
  if (!email) return;
  say('发送中…', true);
  try {
    await post('/api/auth/email-otp/send-verification-otp', { email, type: 'sign-in' });
    step2();
    say('验证码已发送，检查收件箱和垃圾邮件文件夹。', true);
  } catch (e) { say(e.message, false); }
});

$('code-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  say('校验中…', true);
  try {
    await post('/api/auth/sign-in/email-otp', { email, otp: $('otp').value.trim() });
    location.href = '/';
  } catch (e) { say(e.message, false); }
});

$('resend').addEventListener('click', async () => {
  try {
    await post('/api/auth/email-otp/send-verification-otp', { email, type: 'sign-in' });
    say('已重新发送。', true);
  } catch (e) { say(e.message, false); }
});

$('use-key').addEventListener('click', (ev) => {
  ev.preventDefault();
  $('otp-form').classList.add('hidden');
  $('code-form').classList.add('hidden');
  $('key-form').classList.remove('hidden');
  $('key').focus();
});

function step2() {
  $('otp-form').classList.add('hidden');
  $('code-form').classList.remove('hidden');
  $('otp').focus();
}
if (${step === 'code' ? 'true' : 'false'}) step2();
</script>`;

  const html = `<!doctype html>
<html lang="zh"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Nano relay</title>
<style>
body{font:16px system-ui;margin:0;display:grid;place-items:center;min-height:100vh;background:#0f1115;color:#e8eaed}
.card{background:#171a21;padding:28px 32px;border-radius:14px;width:320px;box-shadow:0 8px 30px #0008}
h1{font-size:18px;margin:0 0 18px}
label{display:block;font-size:12px;color:#9aa0a6;margin:12px 0 6px}
input{width:100%;box-sizing:border-box;padding:10px 12px;border-radius:8px;border:1px solid #2c313c;background:#0f1115;color:#e8eaed;font-size:15px}
button{margin-top:14px;width:100%;padding:10px;border:0;border-radius:8px;background:#2f6df6;color:#fff;font-size:15px;cursor:pointer}
button.link{background:transparent;color:#8ab4f8;padding:6px 0}
.err{color:#f08c8c;margin:12px 0 0;font-size:13px;min-height:18px}
.ok{color:#7bd88f;margin:12px 0 0;font-size:13px;min-height:18px}
.hint{margin:14px 0 0;font-size:13px;text-align:center}
.hint a{color:#8ab4f8;text-decoration:none}
.hidden{display:none}
</style></head>
<body>${body.replace('class="err"', 'class="err"').replace('<p id="msg" class="err"></p>', `<p id="msg" class="err">${message ? message.replace(/</g, '&lt;') : ''}</p>`)}
</body></html>`;

  return new Response(html, {
    status: message ? 401 : 200,
    headers: { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' },
  });
}
