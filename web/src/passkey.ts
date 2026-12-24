// Signing in with a fingerprint, a face or the phone's PIN. The phone keeps the private half and never shows it to us.
import { api } from './api'
import { m } from './words'

const bytes = (s: string) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0))
const text = (b: ArrayBuffer) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
type Described = { id: string; type: 'public-key' }

/** A passkey works at one address only, so a copy of the site somewhere else can't offer it. */
export const works = (place?: string | null) => !!place && place === location.hostname && typeof PublicKeyCredential === 'function' && !!navigator.credentials

/** They closed the phone's own box, or it ran out of time. Nothing is wrong. */
const UNFINISHED = m('That didn\'t finish. Please try again.')
async function phone<T>(ask: () => Promise<T | null>): Promise<T> {
  const answer = await ask().catch(() => null)
  if (!answer) throw new Error(UNFINISHED)
  return answer
}

const wrap = (c: PublicKeyCredential, response: Record<string, ArrayBuffer | null>) => ({ credential: {
  id: c.id, rawId: text(c.rawId), type: c.type, response: Object.fromEntries(Object.entries(response).filter(([, v]) => v).map(([k, v]) => [k, text(v!)])) } })

/** Adds a passkey to the account this page is open as. */
export async function turnOn(): Promise<void> {
  const o = await api('passkey/ask')
  const c = await phone(() => navigator.credentials.create({ publicKey: { ...o, challenge: bytes(o.challenge), user: { ...o.user, id: bytes(o.user.id) },
    excludeCredentials: (o.excludeCredentials ?? []).map((x: Described) => ({ id: bytes(x.id), type: x.type })) } })) as PublicKeyCredential
  const r = c.response as AuthenticatorAttestationResponse
  await api('passkey', wrap(c, { clientDataJSON: r.clientDataJSON, attestationObject: r.attestationObject }))
}

/** A key for this phone, for whichever account they pick in the phone's own box. */
export async function signIn(): Promise<string> {
  const o = await api('signin/ask')
  const c = await phone(() => navigator.credentials.get({ publicKey: { ...o, challenge: bytes(o.challenge), allowCredentials: [] } })) as PublicKeyCredential
  const r = c.response as AuthenticatorAssertionResponse
  return (await api('signin', wrap(c, { clientDataJSON: r.clientDataJSON, authenticatorData: r.authenticatorData, signature: r.signature, userHandle: r.userHandle }))).key
}
