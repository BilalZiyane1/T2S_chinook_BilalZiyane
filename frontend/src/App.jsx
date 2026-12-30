import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowRight,
  BarChart3,
  Check,
  ChevronDown,
  CircleHelp,
  Clock3,
  Code2,
  Copy,
  Database,
  FileText,
  KeyRound,
  LockKeyhole,
  Music2,
  Plus,
  Send,
  ShieldCheck,
  Sparkles,
  Table2,
  X,
  Zap,
} from 'lucide-react';

const examples = [
  {
    icon: BarChart3,
    title: 'Top customers by spending',
    question: 'Who are the top 5 customers by total spending?',
    tone: 'violet',
  },
  {
    icon: Music2,
    title: 'Tracks in each genre',
    question: 'How many tracks are there in each genre?',
    tone: 'orange',
  },
  {
    icon: Database,
    title: 'Customers in Brazil',
    question: 'How many customers are from Brazil?',
    tone: 'green',
  },
];

function App() {
  const [question, setQuestion] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [keyDraft, setKeyDraft] = useState('');
  const [keyDialogOpen, setKeyDialogOpen] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState(null);
  const [history, setHistory] = useState([]);
  const [activeTab, setActiveTab] = useState('answer');
  const [copied, setCopied] = useState(false);
  const [serviceStatus, setServiceStatus] = useState('checking');
  const textareaRef = useRef(null);

  useEffect(() => {
    if (!keyDialogOpen) return undefined;
    const onKeyDown = (event) => {
      if (event.key === 'Escape') setKeyDialogOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [keyDialogOpen]);

  useEffect(() => {
    let active = true;
    async function checkHealth() {
      try {
        const response = await fetch('/health');
        const payload = await response.json();
        if (active) setServiceStatus(response.ok && payload.status === 'ok' ? 'online' : 'offline');
      } catch {
        if (active) setServiceStatus('offline');
      }
    }
    checkHealth();
    const intervalId = window.setInterval(checkHealth, 15000);
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, []);

  const displayedColumns = useMemo(() => {
    if (!result?.rows?.length) return [];
    return Object.keys(result.rows[0]);
  }, [result]);

  async function ask(nextQuestion = question) {
    const cleanQuestion = nextQuestion.trim();
    if (!cleanQuestion || busy) return;
    if (!apiKey) {
      setKeyDialogOpen(true);
      return;
    }

    setQuestion(cleanQuestion);
    setError('');
    setResult(null);
    setActiveTab('answer');
    setBusy(true);
    try {
      const response = await fetch('/ask', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-API-Key': apiKey,
        },
        body: JSON.stringify({ question: cleanQuestion }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        if (response.status === 401) {
          setApiKey('');
          setKeyDraft('');
          setKeyDialogOpen(true);
          throw new Error('That app API key was not accepted. Check it and try again.');
        }
        throw new Error(payload.detail || 'The request could not be completed. Please try again.');
      }
      setResult(payload);
      setHistory((items) => [
        { id: Date.now(), question: cleanQuestion, result: payload },
        ...items.slice(0, 5),
      ]);
    } catch (requestError) {
      setError(requestError.message || 'Something went wrong. Please try again.');
    } finally {
      setBusy(false);
    }
  }

  function saveKey(event) {
    event.preventDefault();
    const value = keyDraft.trim();
    if (!value) return;
    setApiKey(value);
    setKeyDraft('');
    setKeyDialogOpen(false);
    setError('');
  }

  function startFresh() {
    setQuestion('');
    setResult(null);
    setError('');
    setActiveTab('answer');
    textareaRef.current?.focus();
  }

  async function copySql() {
    if (!result?.sql) return;
    try {
      await navigator.clipboard.writeText(result.sql);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      setError('Clipboard access was blocked by the browser. You can select and copy the SQL.');
    }
  }

  function useHistory(item) {
    setQuestion(item.question);
    setResult(item.result);
    setError('');
    setActiveTab('answer');
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#home" onClick={startFresh} aria-label="Chinook Query Studio home">
          <span className="brand-mark"><Music2 size={20} strokeWidth={2.5} /></span>
          <span className="brand-copy"><strong>chinook</strong><small>QUERY STUDIO</small></span>
        </a>

        <button className="new-query-button" onClick={startFresh}>
          <Plus size={17} /> <span>New question</span>
          <span className="shortcut">⌘ K</span>
        </button>

        <div className="side-section-label">WORKSPACE</div>
          <div className="side-current"><span className="side-current-icon"><Database size={16} /></span><span>Chinook database</span><span className={'connected-dot status-' + serviceStatus} title={'API ' + serviceStatus} /></div>

        <div className="history-heading"><span className="side-section-label">RECENT QUESTIONS</span><Clock3 size={14} /></div>
        <div className="history-list">
          {history.length ? history.map((item) => (
            <button className="history-item" key={item.id} onClick={() => useHistory(item)} title={item.question}>
              <span className="history-bullet" />
              <span>{item.question}</span>
            </button>
          )) : <p className="empty-history">Your questions will show up here.</p>}
        </div>

        <div className="sidebar-spacer" />
        <div className="sidebar-database-card">
          <div className="database-card-top"><span className="mini-database-icon"><Database size={15} /></span><span className="live-pill">READ-ONLY</span></div>
          <strong>Music store data</strong>
          <span>SQLite · read-only access</span>
          <div className="database-card-rule" />
          <div className="database-card-foot"><ShieldCheck size={14} /> Queries are safety checked</div>
        </div>
        <div className="sidebar-footer"><span className="avatar">Q</span><div><strong>Local workspace</strong><small>Private session</small></div><CircleHelp size={16} /></div>
      </aside>

      <main className="main-area" id="home">
        <header className="topbar">
          <div className="breadcrumb"><span>Workspace</span><span className="breadcrumb-slash">/</span><strong>Ask your data</strong></div>
          <div className="topbar-actions">
            <div className="secure-label"><span className={'secure-icon status-' + serviceStatus}><ShieldCheck size={14} /></span><span>API {serviceStatus}</span></div>
            <button className={'key-button ' + (apiKey ? 'key-button-ready' : '')} onClick={() => { setKeyDraft(''); setKeyDialogOpen(true); }}>
              {apiKey ? <Check size={15} /> : <KeyRound size={15} />}
              <span>{apiKey ? 'API key added' : 'Add API key'}</span>
              <ChevronDown size={14} />
            </button>
          </div>
        </header>

        <div className="content-wrap">
          <div className="page-heading-row">
            <div>
              <div className="eyebrow"><span className="eyebrow-line" /> YOUR DATA, IN PLAIN ENGLISH</div>
              <h1>Ask anything<span className="heading-period">.</span></h1>
              <p className="page-subtitle">Explore your music store database with a simple question.</p>
            </div>
            <div className="powered-by"><span className="powered-spark"><Sparkles size={14} /></span><span>Powered by <strong>Groq</strong></span></div>
          </div>

          <div className="workspace-grid">
            <section className="primary-column">
              <div className="ask-card">
                <div className="ask-card-label"><span className="ask-label-icon"><Sparkles size={15} /></span><span>YOUR QUESTION</span><span className="beta-label">NATURAL LANGUAGE</span></div>
                <textarea
                  ref={textareaRef}
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' && !event.shiftKey) {
                      event.preventDefault();
                      ask();
                    }
                  }}
                  placeholder="Try asking: Which artist has the most tracks?"
                  rows={2}
                  maxLength={1000}
                  aria-label="Ask a question about the Chinook database"
                />
                <div className="ask-card-bottom">
                  <div className="input-hint"><span className="enter-key">↵</span> Enter to ask <span className="hint-dot">·</span> Shift + Enter for a new line</div>
                  <div className="ask-actions"><span className="char-count">{question.length}/1000</span><button className="ask-button" onClick={() => ask()} disabled={busy || !question.trim()}>
                    {busy ? <span className="button-spinner" /> : <Send size={15} />}
                    <span>{busy ? 'Thinking…' : 'Ask question'}</span><ArrowRight size={15} className="ask-arrow" />
                  </button></div>
                </div>
              </div>

              {error && <div className="error-banner" role="alert"><span className="error-icon">!</span><span>{error}</span><button onClick={() => setError('')} aria-label="Dismiss error"><X size={15} /></button></div>}

              {!result && !busy && (
                <div className="examples-section">
                  <div className="section-heading"><div><span className="section-kicker">A LITTLE INSPIRATION</span><h2>Start with a question</h2></div><span className="examples-count">3 EXAMPLES</span></div>
                  <div className="example-grid">
                    {examples.map((example) => {
                      const Icon = example.icon;
                      return <button className="example-card" key={example.title} onClick={() => { setQuestion(example.question); ask(example.question); }}>
                        <span className={'example-icon ' + example.tone}><Icon size={17} /></span>
                        <span className="example-card-copy"><strong>{example.title}</strong><small>{example.question}</small></span>
                        <ArrowRight size={16} className="example-arrow" />
                      </button>;
                    })}
                  </div>
                  <div className="examples-note"><Sparkles size={14} /><span>Ask about customers, invoices, artists, albums, tracks, and more.</span></div>
                </div>
              )}

              {busy && <div className="loading-card"><div className="loading-orbit"><span /><span /><span /></div><div><strong>Finding the answer</strong><p>Reading the database schema and preparing a safe query…</p></div><span className="loading-status"><i /> WORKING</span></div>}

              {result && !busy && (
                <section className="result-card" aria-live="polite">
                  <div className="result-head"><div className="result-title"><span className="result-check"><Check size={16} /></span><div><span className="result-kicker">QUERY COMPLETE</span><h2>Here’s what I found</h2></div></div><button className="new-inline-button" onClick={startFresh}><Plus size={15} /> New question</button></div>
                  <div className="result-question"><span className="question-mark">Q</span><span>{question}</span></div>
                  <div className="result-tabs" role="tablist" aria-label="Query result views">
                    <button className={activeTab === 'answer' ? 'active' : ''} role="tab" aria-selected={activeTab === 'answer'} onClick={() => setActiveTab('answer')}><Sparkles size={14} /> Answer</button>
                    <button className={activeTab === 'sql' ? 'active' : ''} role="tab" aria-selected={activeTab === 'sql'} onClick={() => setActiveTab('sql')}><Code2 size={14} /> SQL query</button>
                    <button className={activeTab === 'rows' ? 'active' : ''} role="tab" aria-selected={activeTab === 'rows'} onClick={() => setActiveTab('rows')}><Table2 size={14} /> Data rows <span className="tab-count">{result.rows?.length || 0}</span></button>
                  </div>
                  {activeTab === 'answer' && <div className="answer-panel"><div className="answer-icon"><Sparkles size={16} /></div><div className="answer-copy"><span className="answer-label">ANSWER</span><p>{result.answer}</p></div></div>}
                  {activeTab === 'sql' && <div className="code-panel"><div className="code-panel-top"><span><i className="code-dot" /> SQLITE</span><button onClick={copySql}>{copied ? <Check size={14} /> : <Copy size={14} />}{copied ? 'Copied' : 'Copy SQL'}</button></div><pre><code>{result.sql || 'No SQL was returned.'}</code></pre></div>}
                  {activeTab === 'rows' && <div className="table-wrap">{result.rows?.length ? <table><thead><tr>{displayedColumns.map((column) => <th key={column}>{column.replaceAll('_', ' ')}</th>)}</tr></thead><tbody>{result.rows.map((row, rowIndex) => <tr key={rowIndex}>{displayedColumns.map((column) => <td key={column}>{row[column] === null ? <span className="null-value">null</span> : String(row[column])}</td>)}</tr>)}</tbody></table> : <div className="no-rows"><Table2 size={18} /><span>The query returned no rows.</span></div>}</div>}
                  <div className="result-foot"><span><Zap size={13} /> Generated with Groq</span><span><Clock3 size={13} /> {Number(result.latency_ms || 0).toLocaleString()} ms</span><span><FileText size={13} /> {result.attempts || 0} {result.attempts === 1 ? 'attempt' : 'attempts'}</span></div>
                </section>
              )}
            </section>

            <aside className="right-rail">
              <div className="rail-card database-rail-card"><div className="rail-card-heading"><span className="rail-icon database-rail-icon"><Database size={16} /></span><span>DATABASE TARGET</span><span className="rail-menu-dot">···</span></div><h3>Chinook Music Store</h3><p className="rail-desc">The database used by this project</p><div className="db-preview"><div className="db-preview-top"><span className="db-file-icon"><Database size={15} /></span><div><strong>chinook.sqlite</strong><small>SQLite database</small></div><span className="readonly-badge">RO</span></div><div className="db-preview-stats"><div><strong>Read-only</strong><small>Access mode</small></div><div><strong>Local file</strong><small>Data location</small></div></div></div><div className="rail-secure"><span><LockKeyhole size={14} /></span><p><strong>Read-only database access</strong><small>The query runner opens SQLite in read-only mode. Result rows are sent to Groq to write the answer.</small></p></div></div>

              <div className="rail-card flow-card"><div className="rail-card-heading"><span className="rail-icon flow-rail-icon"><Zap size={15} /></span><span>HOW IT WORKS</span></div><h3>From question to answer</h3><div className="flow-steps"><div className="flow-step"><span className="flow-step-icon step-one"><Sparkles size={14} /></span><div><strong>Understand</strong><small>Your question is paired with the database schema.</small></div></div><span className="flow-connector" /><div className="flow-step"><span className="flow-step-icon step-two"><Code2 size={14} /></span><div><strong>Generate & check</strong><small>SQL is generated, then safety validated.</small></div></div><span className="flow-connector" /><div className="flow-step"><span className="flow-step-icon step-three"><Table2 size={14} /></span><div><strong>Query & explain</strong><small>Read-only results become a clear answer.</small></div></div></div></div>

              <div className="privacy-note"><ShieldCheck size={15} /><span><strong>Built with safety in mind</strong><small>Only validated, read-only queries run on the database.</small></span></div>
            </aside>
          </div>
          <footer className="page-footer"><span>Made for curious questions</span><span className="footer-separator">·</span><span>Chinook Query Studio</span><span className="footer-spacer" /><span className="footer-status"><i className={'status-' + serviceStatus} /> API {serviceStatus.toUpperCase()}</span></footer>
        </div>
      </main>

      {keyDialogOpen && <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setKeyDialogOpen(false); }}>
        <section className="key-dialog" role="dialog" aria-modal="true" aria-labelledby="key-dialog-title">
          <button className="dialog-close" onClick={() => setKeyDialogOpen(false)} aria-label="Close"><X size={17} /></button>
          <div className="dialog-key-icon"><KeyRound size={20} /></div>
          <span className="dialog-eyebrow">LOCAL CONNECTION</span>
          <h2 id="key-dialog-title">Connect to your workspace</h2>
          <p>Enter the app API key from your local <code>.env</code> file. This is not your Groq key.</p>
          <form onSubmit={saveKey}>
            <label htmlFor="app-api-key">App API key</label>
            <div className="key-input-wrap"><input id="app-api-key" autoFocus type={showKey ? 'text' : 'password'} value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} placeholder="Paste your local API key" autoComplete="off" /><button type="button" onClick={() => setShowKey((value) => !value)}>{showKey ? 'Hide' : 'Show'}</button></div>
            <div className="key-privacy"><LockKeyhole size={13} /><span>Kept in this page’s memory and cleared when you close or refresh it.</span></div>
            <button className="dialog-submit" type="submit" disabled={!keyDraft.trim()}>Connect securely <ArrowRight size={15} /></button>
          </form>
        </section>
      </div>}
    </div>
  );
}

export default App;
