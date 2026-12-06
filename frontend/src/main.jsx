import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity, AlertCircle, ArrowDownToLine, CircleAlert, Clock3, Eye,
  FileImage, Fingerprint, Image, LayoutDashboard, List, ScanFace, Shield,
  ShieldCheck, TextQuote, UploadCloud,
  KeyRound, Moon, PanelLeftClose, PanelLeftOpen, Search, Sun,
} from 'lucide-react';
import '@fontsource-variable/geist';
import './styles.css';
import './theme.css';
import Landing from './landing';
import { Comparison } from './widgets';
import { cloud, demo, examples, request, runDemoImage, sampleMedia, setAccessKey } from './transport';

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
const displayLabels = {
  toxic: 'Toxicity', severe_toxic: 'Severe toxicity', obscene: 'Obscenity',
  threat: 'Threat', insult: 'Insult', identity_hate: 'Identity hate',
};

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
  return { page: nav.some((item) => item.path === page) ? page : 'landing', id: validId };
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

function HistoryPreview({ item }) {
  const completed = item.kind === 'image' && item.status === 'completed';
  const path = completed && !demo ? `${jobUrl(item.id)}/media/processed` : null;
  const [image, setImage] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    let url;
    request(path, { signal: controller.signal, binary: true }).then((blob) => {
      if (!controller.signal.aborted) {
        url = URL.createObjectURL(blob);
        setImage(url);
      }
    }).catch(() => {
      if (!controller.signal.aborted) setError('Preview unavailable.');
    });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [path]);
  if (item.kind === 'text') {
    const top = Object.entries(item.scores).sort((a, b) => b[1] - a[1])[0];
    return <p>Highest score · {displayLabels[top[0]]} · {formatPercent.format(top[1])}</p>;
  }
  if (!completed) return <p>{item.status === 'failed' ? 'Processing failed.' : 'The preview appears after processing.'}</p>;
  const src = demo ? sampleMedia('processed') : image;
  return <>{src ? <img className="history-thumbnail" src={src} alt="Processed preview with detected faces blurred" /> :
    <p role="status">{error || 'Loading preview…'}</p>}
    <p>{formatNumber.format(item.faces)} {item.faces === 1 ? 'face' : 'faces'} blurred</p></>;
}

function HistoryTable({ rows, previews = false }) {
  const [expanded, setExpanded] = useState(null);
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
        return <React.Fragment key={item.id}><tr>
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
          <td>{previews ? <button type="button" className="table-link" aria-label={'Preview ' + item.name} aria-expanded={expanded === item.id}
            onClick={() => setExpanded(expanded === item.id ? null : item.id)}><Eye size={17} /></button> :
            <a className="table-link" href={url} aria-label={'Open ' + item.name}><Eye size={17} /></a>}</td>
        </tr>{previews && expanded === item.id && <tr><td colSpan={4}><div className="history-preview">
          <HistoryPreview item={item} /><a className="text-link" href={url}>Open details</a>
        </div></td></tr>}</React.Fragment>;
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
      <div className="overview-side"><ImageQueue stats={data} /><ActivityChart /></div>
    </div>
  </>;
}

function ActivityChart() {
  const { data, error } = useResource('/api/history?limit=100', 15000);
  const label = new Intl.DateTimeFormat(undefined, { weekday: 'short' });
  const today = new Date();
  const days = Array.from({ length: 7 }, (_, index) => {
    const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() - (6 - index));
    const end = new Date(date.getFullYear(), date.getMonth(), date.getDate() + 1);
    const count = data?.filter((row) => +new Date(row.created_at) >= +date && +new Date(row.created_at) < +end).length;
    return { date, count };
  });
  const max = Math.max(1, ...days.map(({ count }) => count ?? 0));
  return <section className="card activity-card">
    <div className="card-heading"><div><h2>Activity by day</h2><p>Seven days · up to 100 recent jobs</p></div></div>
    {error ? <p className="loading">Activity unavailable</p> : !data ? <Skeleton /> :
      <ul className="activity-bars">{days.map(({ date, count }) => <li key={date.toISOString()} aria-label={label.format(date) + ', ' + count + ' jobs'}>
        <span>{count}</span><i aria-hidden="true" style={{ height: (count / max) * 100 + '%' }} /><small>{label.format(date)}</small>
      </li>)}</ul>}
  </section>;
}

function Skeleton() {
  return <div className="skeleton" role="status" aria-label="Loading"><span /><span /><span /></div>;
}

function ImageUpload() {
  const input = useRef(null);
  const [file, setFile] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState('');
  useEffect(() => {
    if (!file) { setPreview(''); return; }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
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
    {demo ? <section className="card form-card demo-image">
      <img src={sampleMedia('original')} alt="Astronaut sample for face blurring" />
      <div><h2>Try the astronaut sample</h2><p>This demo replays a predefined processing result.</p>
        <button className="button primary" onClick={() => { window.location.hash = '/images/' + runDemoImage(); }}><ScanFace size={18} /> Run sample</button></div>
    </section> :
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
        {preview ? <img className="upload-preview" src={preview} alt="Selected image preview" /> :
          <span className="icon-tile green"><UploadCloud size={26} /></span>}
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
    </form>}
  </>;
}

const isJobFinished = (job) => ['completed', 'failed'].includes(job.status);
const getMedia = (id, variant) => jobUrl(id) + '/media/' + variant;

function ImageJob({ id }) {
  const { data: job, error } = useResource(jobUrl(id), 1000, isJobFinished);
  const complete = job?.status === 'completed';
  const [media, setMedia] = useState(null);
  const [mediaError, setMediaError] = useState('');
  useEffect(() => {
    if (!complete || demo) return;
    const ctrl = new AbortController();
    const urls = [];
    Promise.all(['original', 'processed'].map((kind) => request(getMedia(id, kind), { signal: ctrl.signal, binary: true })))
      .then((blobs) => {
        if (ctrl.signal.aborted) return;
        urls.push(...blobs.map((blob) => URL.createObjectURL(blob)));
        setMedia(urls);
      })
      .catch((problem) => { if (!ctrl.signal.aborted) setMediaError(problem.message); });
    return () => { ctrl.abort(); urls.forEach(URL.revokeObjectURL); };
  }, [id, complete]);
  const comparison = demo ? [sampleMedia('original'), sampleMedia('processed')] : media;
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
      <section className="card comparison" aria-busy={job.status === 'queued' || job.status === 'processing'}>
        <div className="card-heading"><div><h2>Before and after</h2>{complete && <p>{job.faces} {job.faces === 1 ? 'face' : 'faces'} blurred{demo ? ' in the sample' : ''}</p>}</div>
          {complete && comparison && <a className="button primary" href={comparison[1]} download={demo ? 'astronaut-sample.jpg' : 'contentshield-' + id + '.png'}><ArrowDownToLine size={18} />{demo ? 'Download sample' : 'Download PNG'}</a>}
        </div>
        {mediaError && <div className="comparison-body"><Alert>{mediaError}</Alert></div>}
        {complete && comparison ? <div className="comparison-body"><Comparison before={comparison[0]} after={comparison[1]} /></div> :
          !mediaError && <div className="image-wait" role="status"><Clock3 size={24} />
            {job.status === 'failed' ? 'No processed output' : complete ? 'Loading images…' : demo ? 'Replaying sample processing…' : 'Waiting for the worker…'}
          </div>}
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
      <div className="form-heading"><h2><label htmlFor="content">Text to analyze</label></h2><p>{demo ? 'Choose a predefined example to see its sample scores.' : 'History stores scores and timestamps.'}</p></div>
      <div className="example-actions">
        {['Constructive feedback', 'Personal insult'].map((label, index) =>
          <button key={label} type="button" className="button secondary" onClick={() => { setText(examples[index]); setError(''); }}>{label}</button>)}
      </div>
      <textarea id="content" rows={7} value={text} readOnly={demo} maxLength={4000} placeholder={demo ? 'Choose an example above…' : 'Paste or type text here…'} onChange={(event) => setText(event.target.value)} />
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
  const [query, setQuery] = useState('');
  const [kind, setKind] = useState('');
  const [status, setStatus] = useState('');
  const perPage = 50;
  const { data, error } = useResource('/api/history?limit=51&offset=' + page * perPage, 8000);
  const filtered = data?.slice(0, perPage).filter((row) =>
    (!kind || row.kind === kind) &&
    (!status || (row.kind === 'image' ? row.status : row.flagged ? 'flagged' : 'clear') === status) &&
    (row.name.toLowerCase().includes(query.trim().toLowerCase()) || row.id.startsWith(query.trim().toLowerCase())),
  );
  return <>
    <PageHeading title="Job history">Review image jobs and stored text analyses.</PageHeading>
    <section className="card history-card">
      <div className="card-heading"><h2>Moderation activity</h2></div>
      <div className="history-filters">
        <label><Search size={17} aria-hidden="true" /><input aria-label="Search this page of jobs" placeholder="Search this page" value={query} onChange={(e) => setQuery(e.target.value)} /></label>
        <select aria-label="Job type" value={kind} onChange={(e) => setKind(e.target.value)}><option value="">All types</option><option value="image">Image</option><option value="text">Text</option></select>
        <select aria-label="Job status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All statuses</option>
          {['queued', 'processing', 'completed', 'failed', 'flagged', 'clear'].map((value) =>
            <option value={value} key={value}>{value === 'clear' ? 'Below threshold' : value[0].toUpperCase() + value.slice(1)}</option>)}
        </select>
      </div>
      {error && <Alert>{error}</Alert>}
      {filtered ? filtered.length === 0 && (query || kind || status) ? <p className="loading">No jobs match these filters on this page.</p> :
        <HistoryTable rows={filtered} previews /> : !error && <Skeleton />}
      <div className="pagination"><button className="button secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
        <span>Page {page + 1}</span><button className="button secondary" disabled={!data || data.length <= perPage} onClick={() => setPage(page + 1)}>Next</button></div>
    </section>
  </>;
}

function AccessGate({ onUnlock }) {
  const [value, setValue] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    setAccessKey(value.trim());
    try {
      await request('/api/health/ready');
      onUnlock();
    } catch (problem) {
      setAccessKey('');
      setError(problem.message);
    } finally {
      setBusy(false);
    }
  }
  return <main className="access-gate card form-card"><h1>Unlock your workspace</h1>
    <form onSubmit={submit}><label htmlFor="workspace-key">Invitation key</label>
      <input id="workspace-key" type="password" autoComplete="off" required maxLength={256} value={value} onChange={(e) => setValue(e.target.value)} />
      {error && <Alert>{error}</Alert>}<button className="button primary" disabled={busy}><KeyRound size={17} />{busy ? 'Checking…' : 'Unlock'}</button>
      <a className="text-link" href="#">Back to home</a>
    </form></main>;
}

function Workspace({ page, id, themeControl, onLock }) {
  const [compact, setCompact] = useState(false);
  const { data: health, error } = useResource(demo ? null : '/api/health/ready', 12000);
  const ready = !error && health?.status === 'ready';
  const healthLabel = demo ? 'Sample data' : error || health?.status === 'degraded' ? 'Service degraded' : ready ? 'System ready' : 'Checking services';
  return <div className={'app-shell' + (compact ? ' sidebar-compact' : '')}>
    <aside className="sidebar">
      <a href="#" className="brand" aria-label="ContentShield AI home"><span className="brand-icon"><ShieldCheck size={23} /></span><span>ContentShield <b>AI</b><small>Moderation workspace</small></span></a>
      <nav aria-label="Workspace navigation">
        {nav.map(({ path, icon: Icon, label }) => <a key={path} title={label} aria-label={label} href={'#/' + path} aria-current={page === path ? 'page' : undefined}><Icon size={19} /><span>{label}</span></a>)}
      </nav>
      <div className="sidebar-note"><Fingerprint size={17} /><span>{demo ? 'Browser demo' : cloud ? 'Invite only' : 'Local processing'}</span></div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="topbar-group"><button type="button" className="button secondary sidebar-toggle" aria-label={compact ? 'Expand sidebar' : 'Collapse sidebar'} aria-expanded={!compact} onClick={() => setCompact(!compact)}>{compact ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}</button><span>{nav.find((item) => item.path === page).label}</span></div>
        <div className="topbar-group">
          <div className={'health ' + (ready ? 'healthy' : '')}><span aria-hidden="true" /><span className="health-copy" role="status">{healthLabel}</span></div>
          {themeControl}{cloud && <button onClick={onLock} className="button secondary icon-button" aria-label="Lock workspace" title="Lock workspace"><KeyRound size={17} /></button>}
        </div>
      </header>
      <main id="main-content" className="main-content">
        {demo && <div className="demo-notice"><strong>Interactive demo</strong><span>Predefined samples and simulated progress. No live inference.</span></div>}
        {!demo && page === 'overview' && health?.checks && <dl className="service-strip" aria-label="Service availability">
          {Object.entries(health.checks).map(([name, up]) => <div key={name}><dt>{name}</dt><dd data-up={up}>{up ? 'Available' : 'Unavailable'}</dd></div>)}
        </dl>}
        {page === 'overview' && <Overview />}
        {page === 'images' && (id ? <ImageJob key={id} id={id} /> : <ImageUpload />)}
        {page === 'text' && <TextModeration id={id} />}
        {page === 'history' && <History />}
      </main>
    </div>
  </div>;
}

function App() {
  const [location, setLocation] = useState(route);
  const [unlocked, setUnlocked] = useState(!cloud);
  const [theme, setTheme] = useState(() => localStorage.getItem('cs-theme') ||
    (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('cs-theme', theme);
  }, [theme]);
  useEffect(() => {
    function update() {
      setLocation(route());
      window.scrollTo(0, 0);
    }
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);
  const themeControl = <button className="button secondary icon-button" title="Switch appearance" aria-label={theme === 'dark' ? 'Use light theme' : 'Use dark theme'} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}</button>;
  if (location.page === 'landing') return <Landing themeControl={themeControl} />;
  if (!unlocked) return <AccessGate onUnlock={() => setUnlocked(true)} />;
  return <Workspace {...location} themeControl={themeControl} onLock={() => { setAccessKey(''); setUnlocked(false); }} />;
}

createRoot(document.getElementById('root')).render(<App />);
