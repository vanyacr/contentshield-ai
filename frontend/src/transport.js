const configuredBase = import.meta.env.VITE_API_BASE_URL?.trim();
export const mode = __CS_MODE__;
export const demo = mode === 'demo';
export const cloud = mode === 'cloud';
const base = cloud ? new URL(configuredBase).origin : '';
let key = '';
export const setAccessKey = (value) => { key = value; };
export const examples = [
  'Thank you for the constructive feedback.',
  'You are a useless idiot and nobody likes you.',
];

const labels = ['toxic', 'severe_toxic', 'obscene', 'threat', 'insult', 'identity_hate'];
const now = new Date().toISOString();
const image = {
  id: '00000000-0000-4000-8000-000000000001', kind: 'image', name: 'astronaut.jpg',
  status: 'completed', width: 512, height: 512, attempts: 1, faces: 1, created_at: now, updated_at: now,
};
const textResult = (text, id) => {
  const flagged = text === examples[1];
  const values = flagged ? [.96, .018, .044, .002, .91, .004] : [.002, .001, .001, 0, .001, 0];
  return { id, kind: 'text', name: 'Text example', created_at: new Date().toISOString(),
    model: 'Example scores', threshold: .5, flagged, truncated: false,
    scores: Object.fromEntries(labels.map((label, n) => [label, values[n]])) };
};
let records = [image, textResult(examples[1], '00000000-0000-4000-8000-000000000002')];
export function runDemoImage() {
  const id = crypto.randomUUID();
  const createdAt = Date.now();
  records = [{ ...image, id, created_at: new Date(createdAt).toISOString(), demoStarted: createdAt }, ...records];
  return id;
}
function snapshot(record) {
  if (!record?.demoStarted) return record;
  const age = Date.now() - record.demoStarted;
  if (age >= 2200) return record;
  return { ...record, status: age < 700 ? 'queued' : 'processing', faces: null, attempts: age < 700 ? 0 : 1 };
}
async function demoRequest(path, options) {
  const [route, query] = path.split('?');
  const params = new URLSearchParams(query);
  const current = records.map(snapshot);
  if (route === '/api/stats') {
    const images = current.filter((row) => row.kind === 'image');
    const texts = current.filter((row) => row.kind === 'text');
    return { images: images.length, texts: texts.length, faces: images.reduce((n, row) => n + (row.faces || 0), 0),
      flagged: texts.filter((row) => row.flagged).length, ...Object.fromEntries(
        ['queued', 'processing', 'completed', 'failed'].map((status) => [status, images.filter((row) => row.status === status).length]),
      ) };
  }
  if (route === '/api/history') {
    const offset = Number(params.get('offset') || 0);
    return current.slice(offset, offset + Number(params.get('limit') || 20));
  }
  if (route === '/api/text' && options?.method === 'POST') {
    const text = JSON.parse(options.body).text.trim();
    if (!examples.includes(text)) throw Error('Choose a sample to view its predefined scores.');
    const result = textResult(text, crypto.randomUUID());
    records.unshift(result);
    return result;
  }
  const id = route.split('/')[3];
  const result = current.find((item) => item.id === id);
  if (result) return result;
  throw Error('This sample is unavailable in the current demo session.');
}
export async function request(path, options = {}) {
  if (demo) return demoRequest(path, options);
  const headers = new Headers(options.headers);
  if (cloud && key) headers.set('Authorization', 'Bearer ' + key);
  const response = await fetch(base + path, { ...options, headers, cache: 'no-store' });
  if (options.binary && response.ok) return response.blob();
  const data = await response.json().catch(() => null);
  if (response.ok || (path === '/api/health/ready' && data?.checks)) return data;
  const message = typeof data?.detail === 'string' ? data.detail : data?.detail?.[0]?.msg;
  throw Error(message || 'The service is unavailable. Try again shortly.');
}
export const sampleMedia = (variant) => '/demo/astronaut-' + variant + '.jpg';
