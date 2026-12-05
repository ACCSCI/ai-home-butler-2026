/**
 * better-auth instance for the relay: email one-time-code sign-in backed by D1,
 * with Cloudflare Email Sending as the transport (no external mail service).
 */
import { betterAuth } from 'better-auth';
import { emailOTP } from 'better-auth/plugins';
import { drizzleAdapter } from 'better-auth/adapters/drizzle';
import { drizzle } from 'drizzle-orm/d1';
import * as schema from './dbschema.js';

export const RELAY_ORIGIN = 'https://relay.accsci.top';

export function createAuth(env) {
  if (!env.AUTH_DB) return null;
  const db = drizzle(env.AUTH_DB, { schema });

  return betterAuth({
    database: drizzleAdapter(db, { provider: 'sqlite', schema }),
    baseURL: RELAY_ORIGIN,
    secret: env.BETTER_AUTH_SECRET,
    trustedOrigins: [RELAY_ORIGIN],
    emailAndPassword: { enabled: false },
    session: {
      expiresIn: 60 * 60 * 24 * 30,
      updateAge: 60 * 60 * 24,
    },
    plugins: [
      emailOTP({
        expiresIn: 10 * 60,
        allowedAttempts: 3,
        sendVerificationOTP: async ({ email, otp, type }) => {
          const subject = type === 'forget-password'
            ? 'Nano relay 重置验证码'
            : 'Nano relay 登录验证码';
          await env.EMAIL.send({
            to: email,
            from: 'nano@accsci.top',
            subject: `${subject}：${otp}`,
            text: [
              `你的验证码是：${otp}`,
              '',
              '10 分钟内有效，只可使用一次。',
              '如果这不是你本人的操作，忽略此邮件即可。',
            ].join('\n'),
          });
        },
      }),
    ],
  });
}

/** Returns { email, setCookies } from better-auth, forwarding any rolling cookie refresh. */
export async function sessionInfo(env, request) {
  if (!env.AUTH_DB) return { email: null, setCookies: [] };
  try {
    const auth = createAuth(env);
    const res = await auth.api.getSession({ headers: request.headers, returnHeaders: true });
    const session = res && res.response ? res.response : res;
    const email = session && session.user ? session.user.email : null;
    const hdrs = res && res.headers;
    let setCookies = [];
    if (hdrs) {
      if (typeof hdrs.getSetCookie === 'function') {
        setCookies = hdrs.getSetCookie();
      } else {
        const sc = hdrs.get('set-cookie');
        if (sc) setCookies = [sc];
      }
    }
    return { email, setCookies };
  } catch {
    return { email: null, setCookies: [] };
  }
}

/** Returns the signed-in email, or null. */
export async function sessionEmail(env, request) {
  const info = await sessionInfo(env, request);
  return info.email;
}
