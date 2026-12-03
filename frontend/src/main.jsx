import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity, AlertCircle, ArrowDownToLine, CircleAlert, Clock3, Eye,
  FileImage, Fingerprint, Image, LayoutDashboard, List, ScanFace, Shield,
  ShieldCheck, TextQuote, UploadCloud,
} from 'lucide-react';
import './styles.css';

const nav = [
  { path: 'overview', label: 'Overview', icon: LayoutDashboard },
  { path: 'images', label: 'Image moderation', icon: Image },
  { path: 'text', label: 'Text moderation', icon: TextQuote },
  { path: 'history', label: 'Job history', icon: List },
];
const formatNumber = new Intl.NumberFormat();
const formatDate = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const formatPercent = new Intl.NumberFormat(undefined, { style: 'percent', maximumFractionDigits: 1 });
const jobUrl = (id) => '/api/images/' + id;
const mediaUrl = (id, variant) => jobUrl(id) + '/media/' + variant;
const displayLabels = {
  toxic: 'Toxicity', severe_toxic: 'Severe toxicity', obscene: 'Obscenity',
  threat: 'Threat', insult: 'Insult', identity_hate: 'Identity hate',
};

async function request(path, options) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof data?.detail === 'string' ? data.detail : data?.detail?.[0]?.msg;
    throw new Error(detail || 'The service is unavailable. Try again shortly.');
  }
  return data;
}

function useResource(path, interval, isFinished) {
  const [snapshot, setSnapshot] = useState({ path: null, data: null, error: '' });
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    let timer;
    async function refresh() {
      let finished = false;
      try {
        const data = await request(path, { signal: controller.signal });
        finished = isFinished?.(data) ?? false;
        if (!controller.signal.aborted) setSnapshot({ path, data, error: '' });
      } catch (error) {
        if (!controller.signal.aborted) {
          setSnapshot((previous) => ({
            path, data: previous.path === path ? previous.data : null, error: error.message,
          }));
        }
      } finally {
        if (interval && !finished && !controller.signal.aborted) timer = setTimeout(refresh, interval);
      }
    }
    refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [path, interval, isFinished]);
  return {
    data: snapshot.path === path ? snapshot.data : null,
    error: snapshot.path === path ? snapshot.error : '',
  };
}

function route() {
  const [page, id] = window.location.hash.replace(/^#\/?/, '').split('/');
  const validId = /^[0-9a-f-]{36}$/i.test(id || '') ? id : null;
  return { page: nav.some((item) => item.path === page) ? page : 'overview', id: validId };
}

function Alert({ children }) {
  return <div role="alert" className="notice notice-error"><CircleAlert size={18} />{children}</div>;
}

function PageHeading({ title, children }) {
  return <header className="page-heading"><h1>{title}</h1><p>{children}</p></header>;
}

function Status({ value }) {
  const label = {
    queued: 'Queued', processing: 'Processing', completed: 'Completed', failed: 'Failed',
    flagged: 'Flagged', clear: 'Below threshold',
  }[value];
  return <span className={'status status-' + value}><span aria-hidden="true" />{label}</span>;
}

function HistoryTable({ rows }) {
  if (rows.length === 0) {
    return <div className="table-empty">
      <span className="icon-tile"><Activity size={21} /></span>
      <strong>No moderation activity yet</strong>
      <p>Upload an image or analyze text to get started.</p>
    </div>;
  }
  return <div className="table-scroll">
    <table>
      <thead><tr><th>Submission</th><th>Status</th><th className="table-date">Submitted</th><th><span className="sr-only">Details</span></th></tr></thead>
      <tbody>{rows.map((item) => {
        const image = item.kind === 'image';
        const url = '#/' + (image ? 'images' : 'text') + '/' + item.id;
        const submitted = formatDate.format(new Date(item.created_at));
        return <tr key={item.id}>
          <td><a className="item-name" href={url}>
            <span className="row-icon" aria-hidden="true">{image ? <Image size={16} /> : <TextQuote size={16} />}</span>
            <span className="item-description">
              <strong>{item.name}</strong>
              <small>{image ? 'Image' : 'Text'}</small>
              <time className="compact-date" dateTime={item.created_at}>{submitted}</time>
            </span>
          </a></td>
          <td><Status value={image ? item.status : item.flagged ? 'flagged' : 'clear'} /></td>
          <td className="table-date"><time dateTime={item.created_at}>{submitted}</time></td>
          <td><a className="table-link" href={url} aria-label={'Open ' + item.name}><Eye size={17} /></a></td>
        </tr>;
      })}</tbody>
    </table>
  </div>;
}

function ImageQueue({ stats }) {
  const states = [
    { label: 'Completed', color: 'completed', count: stats?.completed },
    { label: 'Processing', color: 'processing', count: stats?.processing },
    { label: 'Queued', color: 'queued', count: stats?.queued },
    { label: 'Failed', color: 'failed', count: stats?.failed },
  ];
  return <section className="card queue-card">
    <div className="card-heading"><div><h2>Image pipeline</h2><p>Job status across all uploads</p></div></div>
    {stats?.images > 0 && <div className="queue-meter" aria-hidden="true">
      {states.filter(({ count }) => count > 0).map(({ label, color, count }) =>
        <span key={label} className={'queue-' + color} style={{ flexGrow: count }} />)}
    </div>}
    <dl className="queue-list">{states.map(({ label, color, count }) => <div key={label}>
      <dt><span aria-hidden="true" className={'queue-' + color} />{label}</dt>
      <dd>{count == null ? '—' : formatNumber.format(count)}</dd>
    </div>)}</dl>
  </section>;
}

function Overview() {
  const stats = useResource('/api/stats', 4000);
  const recent = useResource('/api/history?limit=5', 4000);
  const data = stats.data;
  const metrics = [
    ['Total submissions', data && data.images + data.texts, 'Images and text combined', Activity, 'green'],
    ['In progress', data && data.queued + data.processing, 'Queued and processing images', Clock3, 'blue'],
    ['Faces blurred', data?.faces, 'Faces detected in completed images', ScanFace, 'purple'],
    ['Flagged text', data?.flagged, 'Submissions above the toxicity threshold', AlertCircle, 'amber'],
  ];
  return <>
    <header className="overview-header">
      <div className="overview-intro">
        <h1>Moderation overview</h1>
        <p>Blur faces in images, screen text for toxicity, and review your results in one place.</p>
        <div className="overview-actions">
          <a className="button hero-primary" href="#/images"><UploadCloud size={18} /> Moderate an image</a>
          <a className="button hero-secondary" href="#/text"><TextQuote size={18} /> Analyze text</a>
        </div>
      </div>
      <ShieldCheck className="overview-mark" aria-hidden="true" size={174} strokeWidth={0.85} />
    </header>
    {stats.error && <Alert>{stats.error}</Alert>}
    <section className="metrics-grid" aria-label="Moderation statistics">
      {metrics.map(([label, value, note, Icon, tone]) => <article className="card metric" key={label}>
        <div className="metric-head"><span>{label}</span><span className={'icon-tile ' + tone}><Icon size={19} /></span></div>
        <strong>{value == null ? '—' : formatNumber.format(value)}</strong>
        <small>{note}</small>
      </article>)}
    </section>
    <div className="overview-details">
      <section className="card history-card">
        <div className="card-heading"><h2>Recent activity</h2><a href="#/history" className="text-link">View history</a></div>
        {recent.error && <Alert>{recent.error}</Alert>}
        {recent.data ? <HistoryTable rows={recent.data} /> : !recent.error && <p className="loading">Loading activity…</p>}
      </section>
      <ImageQueue stats={data} />
    </div>
  </>;
}

function ImageUpload() {
  const input = useRef(null);
  const [file, setFile] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  function select(next) {
    if (!next || busy) return;
    setError('');
    if (next.type && !['image/jpeg', 'image/png', 'image/webp'].includes(next.type)) {
      setFile(null);
      setError('Choose a JPEG, PNG, or WebP image.');
    } else if (next.size > 10 * 1024 * 1024) {
      setFile(null);
      setError('Choose an image no larger than 10 MiB.');
    } else {
      setFile(next);
    }
  }
  async function submit(event) {
    event.preventDefault();
    if (!file || busy) return;
    setBusy(true);
    setError('');
    try {
      const data = new FormData();
      data.append('file', file, file.name);
      const result = await request('/api/images', { method: 'POST', body: data });
      window.location.hash = '/images/' + result.id;
    } catch (problem) {
      setError(problem.message);
    } finally {
      setBusy(false);
    }
  }
  return <>
    <PageHeading title="Image moderation">Upload a photo to detect and automatically blur visible faces.</PageHeading>
    <form className="card form-card" onSubmit={submit}>
      <div className="form-heading"><h2>Upload an image</h2><p>JPEG, PNG, or WebP · Up to 10 MiB · 32–4096 px per side and at most 12 megapixels</p></div>
      <div className={'dropzone' + (dragging ? ' dragging' : '')}
        onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          if (event.dataTransfer.files.length > 1) setError('Choose one image at a time.');
          else select(event.dataTransfer.files[0]);
        }}>
        <span className="icon-tile green">{file ? <FileImage size={26} /> : <UploadCloud size={26} />}</span>
        <strong>{file ? file.name : 'Drag and drop your image here'}</strong>
        <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" hidden
          onChange={(event) => { select(event.target.files[0]); event.target.value = ''; }} />
        <button type="button" disabled={busy} className="button secondary" onClick={() => input.current.click()}>
          {file ? 'Change image' : 'Browse files'}
        </button>
      </div>
      {error && <Alert>{error}</Alert>}
      <div className="form-actions"><button className="button primary" disabled={busy || !file}>
        <ScanFace size={18} />{busy ? 'Submitting…' : 'Process image'}
      </button></div>
    </form>
  </>;
}

const isJobFinished = (job) => ['completed', 'failed'].includes(job.status);

function ImageJob({ id }) {
  const { data: job, error } = useResource(jobUrl(id), 1800, isJobFinished);
  return <>
    <PageHeading title="Image moderation">Track processing and review the anonymized output.</PageHeading>
    {error && <Alert>{error}</Alert>}
    {!job && !error && <p role="status" className="card loading">Loading job…</p>}
    {job && <>
      <section className="card job-summary">
        <div className="job-identity"><span className="icon-tile green"><FileImage size={22} /></span><div><h2>{job.name}</h2><p>{job.width} × {job.height} px · {formatDate.format(new Date(job.created_at))}</p></div></div>
        <div className="job-actions"><div role="status"><Status value={job.status} /></div><a href="#/images" className="button secondary">New image</a></div>
      </section>
      {job.error && <Alert>{job.error}</Alert>}
      <section className="card comparison">
        <div className="card-heading"><div><h2>Before and after</h2>{job.status === 'completed' && <p>{job.faces} {job.faces === 1 ? 'face' : 'faces'} blurred</p>}</div>
          {job.status === 'completed' && <a className="button primary" href={mediaUrl(id, 'processed') + '?download=true'}><ArrowDownToLine size={18} />Download PNG</a>}
        </div>
        <div className="comparison-grid">
          <figure><figcaption>Original</figcaption><div className="image-frame"><img src={mediaUrl(id, 'original')} alt="Original upload" /></div></figure>
          <figure><figcaption>Processed</figcaption><div className="image-frame">
            {job.status === 'completed' ? <img src={mediaUrl(id, 'processed')} alt="Processed image with detected faces blurred" /> : <div className="image-wait"><Clock3 size={25} /><span>{job.status === 'failed' ? 'No processed image' : 'Waiting for processed image'}</span></div>}
          </div></figure>
        </div>
      </section>
      {job.status === 'completed' && <p className="comparison-note"><Shield size={16} />Review the output before sharing. Some faces may be missed.</p>}
    </>}
  </>;
}

function Scores({ result }) {
  const entries = Object.entries(result.scores);
  return <section className="card scores">
    <div className="card-heading"><div><h2>Analysis result</h2><p>{result.model} · {formatPercent.format(result.threshold)} review threshold</p></div>
      <Status value={result.flagged ? 'flagged' : 'clear'} />
    </div>
    {result.truncated && <p className="scores-note">The model analyzed the first 512 tokens.</p>}
    <div className="score-list">
      {entries.map(([label, value]) => <div className="score" key={label}>
        <div><span>{displayLabels[label] || label}</span><strong>{formatPercent.format(value)}</strong></div>
        <progress max={1} value={value} aria-label={displayLabels[label] || label} data-flagged={value >= result.threshold} />
      </div>)}
    </div>
    <p className="scores-note">Model confidence is a signal for review. Context and wording can affect scores.</p>
  </section>;
}

function TextModeration({ id }) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [latest, setLatest] = useState(null);
  const previous = useResource(id && latest?.id !== id ? '/api/text/' + id : null);
  const result = id ? (latest?.id === id ? latest : previous.data) : null;
  async function submit(event) {
    event.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    setError('');
    try {
      const data = await request('/api/text', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }),
      });
      setLatest(data);
      window.location.hash = '/text/' + data.id;
    } catch (problem) {
      setError(problem.message);
    } finally {
      setBusy(false);
    }
  }
  return <>
    <PageHeading title="Text moderation">Score English-language text for six toxicity categories.</PageHeading>
    <form className="card form-card" onSubmit={submit}>
      <div className="form-heading"><h2><label htmlFor="content">Text to analyze</label></h2><p>Submitted text is scored locally. History stores scores and timestamps.</p></div>
      <textarea id="content" rows={7} value={text} maxLength={4000} placeholder="Paste or type text here…" onChange={(event) => setText(event.target.value)} />
      <div className="text-meta">{text.length.toLocaleString()} / 4,000 characters</div>
      {error && <Alert>{error}</Alert>}
      <div className="form-actions"><button className="button primary" disabled={busy || !text.trim()}><ShieldCheck size={18} />{busy ? 'Analyzing…' : 'Analyze text'}</button></div>
    </form>
    {previous.error && <Alert>{previous.error}</Alert>}
    {id && !result && !previous.error && <p className="card loading" role="status">Loading analysis…</p>}
    {result && <Scores result={result} />}
  </>;
}

function History() {
  const [page, setPage] = useState(0);
  const perPage = 15;
  const { data, error } = useResource('/api/history?limit=16&offset=' + page * perPage, 4000);
  return <>
    <PageHeading title="Job history">Review image jobs and stored text analyses.</PageHeading>
    <section className="card history-card">
      <div className="card-heading"><h2>Moderation activity</h2></div>
      {error && <Alert>{error}</Alert>}
      {data ? <HistoryTable rows={data.slice(0, perPage)} /> : !error && <p className="loading">Loading activity…</p>}
      <div className="pagination"><button className="button secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
        <span>Page {page + 1}</span><button className="button secondary" disabled={!data || data.length <= perPage} onClick={() => setPage(page + 1)}>Next</button></div>
    </section>
  </>;
}

function App() {
  const [location, setLocation] = useState(route);
  const { data: health, error } = useResource('/api/health/ready', 8000);
  useEffect(() => {
    function update() {
      setLocation(route());
      window.scrollTo(0, 0);
    }
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);
  const { page, id } = location;
  return <div className="app-shell">
    <aside className="sidebar">
      <a href="#/overview" className="brand"><span className="brand-icon"><ShieldCheck size={23} /></span><span>ContentShield <b>AI</b><small>Moderation workspace</small></span></a>
      <nav aria-label="Workspace navigation">
        {nav.map(({ path, icon: Icon, label }) => <a key={path} href={'#/' + path} aria-current={page === path ? 'page' : undefined}><Icon size={19} /><span>{label}</span></a>)}
      </nav>
      <div className="sidebar-note"><Fingerprint size={17} />Local processing</div>
    </aside>
    <div className="workspace">
      <div className="topbar"><span>{nav.find((item) => item.path === page).label}</span><div role="status" className={'health ' + (health && !error ? 'healthy' : '')}><span aria-hidden="true" />{error ? 'Service degraded' : health ? 'System ready' : 'Checking services'}</div></div>
      <main id="main-content" className="main-content">
        {page === 'overview' && <Overview />}
        {page === 'images' && (id ? <ImageJob key={id} id={id} /> : <ImageUpload />)}
        {page === 'text' && <TextModeration id={id} />}
        {page === 'history' && <History />}
      </main>
    </div>
  </div>;
}

createRoot(document.getElementById('root')).render(<App />);
