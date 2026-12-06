import React, { useState } from 'react';
import { Activity, Code2, Database, Layers3, ScanFace, ShieldCheck, TextQuote } from 'lucide-react';
import { cloud, demo, sampleMedia } from './transport';
import { Comparison } from './widgets';

const repo = 'https://github.com/vanyacr/contentshield-ai';
const features = [
  [ScanFace, 'Image anonymization', 'Upload an image, follow its processing status, and compare the blurred result before downloading.'],
  [TextQuote, 'Text toxicity screening', 'Review six category scores with context on what the model can miss.'],
  [Activity, 'Traceable moderation', 'Inspect recent jobs and see how work moves through the queue.'],
];
export default function Landing({ themeControl }) {
  const [panel, setPanel] = useState('image');
  return <div className="landing">
    <header className="landing-nav bounded">
      <a href="#" className="brand"><span className="brand-icon"><ShieldCheck size={22} /></span><span>ContentShield <b>AI</b></span></a>
      <nav aria-label="Landing navigation">
        {themeControl}
        <a href={repo} aria-label="GitHub" className="button secondary"><Code2 size={17} /><span className="github-label">GitHub</span></a>
      </nav>
    </header>
    <main className="bounded">
      <section className="landing-hero">
        <div className="hero-copy">
          <p className="mode-label"><span />{demo ? 'Interactive portfolio demo' : cloud ? 'Controlled live workspace' : 'Local moderation workspace'}</p>
          <h1>Moderate content with evidence you can review.</h1>
          <p>Blur faces in images and screen English text for toxicity from one workspace. Review what the system found before you act.</p>
          <a className="button primary launch" href="#/overview"><Layers3 size={19} /> Launch dashboard</a>
          {demo && <small>Predefined examples run in your browser.</small>}
        </div>
        <section className="card product-preview" aria-label="Interactive sample preview">
          <div className="preview-heading"><span>Product preview</span><span className="mode-label">Sample</span></div>
          <div className="preview-tabs" aria-label="Preview type">
            <button className="button secondary" aria-pressed={panel === 'image'} onClick={() => setPanel('image')}><ScanFace size={16} /> Image</button>
            <button className="button secondary" aria-pressed={panel === 'text'} onClick={() => setPanel('text')}><TextQuote size={16} /> Text</button>
          </div>
          {panel === 'image' ? <Comparison before={sampleMedia('original')} after={sampleMedia('processed')} /> :
            <div className="preview-scores"><p>Sample toxicity analysis</p>{[['Toxicity', .96], ['Insult', .91], ['Threat', .002]].map(([label, value]) =>
              <div className="score" key={label}><div><span>{label}</span><strong>{(value * 100).toFixed(1)}%</strong></div><progress max={1} value={value} aria-label={label} data-flagged={value >= .5} /></div>)}
            </div>}
        </section>
      </section>
      <section className="landing-features" aria-label="Core features">
        {features.map(([Icon, title, description]) => <article className="card feature" key={title}>
          <span className="icon-tile purple"><Icon size={20} /></span><h2>{title}</h2><p>{description}</p>
        </article>)}
      </section>
      <section className="card architecture">
        <div><Database size={23} /><h2>From upload to review</h2><p>FastAPI accepts work. A Redis outbox dispatches image jobs to RabbitMQ, OpenCV processes them, and private S3-compatible storage holds originals and results. ONNX Runtime scores text locally.</p></div>
        <ul aria-label="Technology stack">{['React', 'FastAPI', 'Redis', 'RabbitMQ', 'OpenCV', 'ONNX Runtime', 'S3'].map((name) => <li key={name}>{name}</li>)}</ul>
      </section>
    </main>
  </div>;
}
