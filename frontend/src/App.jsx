import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowDownToLine,
  ArrowRight,
  AudioLines,
  Check,
  ChevronDown,
  CircleHelp,
  Clock3,
  Code2,
  Copy,
  Database,
  FileQuestion,
  KeyRound,
  LockKeyhole,
  Menu,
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
    eyebrow: 'CUSTOMERS',
    title: 'Who spends the most?',
    description: 'Find the top customers by lifetime invoice total.',
    question: 'Who are the top 5 customers by total spending?',
    icon: AudioLines,
    tone: 'sage',
  },
  {
    eyebrow: 'MUSIC LIBRARY',
    title: 'Explore tracks by genre',
    description: 'Compare how many tracks belong to each genre.',
    question: 'How many tracks are there in each genre?',
    icon: Music2,
    tone: 'peach',
  },
  {
    eyebrow: 'CUSTOMERS',
    title: 'Count customers by country',
    description: 'Start with a quick look at customers in Brazil.',
    question: 'How many customers are from Brazil?',
    icon: Database,
    tone: 'blue',
  },
];

function App() {
  const [question, setQuestion] = useState('');
  const [pendingQuestion, setPendingQuestion] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [keyDraft, setKeyDraft] = useState('');
  const [keyDialogOpen, setKeyDialogOpen] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState(null);
  const [history, setHistory] = useState([]);
  const [activeTab, setActiveTab] = useState('answer');
  const [copied, setCopied] = useState(false);
  const [serviceStatus, setServiceStatus] = useState('checking');
  const [tableSort, setTableSort] = useState({ column: '', direction: 'asc' });
  const textareaRef = useRef(null);
  const shortcutModifier = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘' : 'Ctrl';

  useEffect(() => {
    if (!keyDialogOpen) return undefined;
    const onKeyDown = (event) => {
      if (event.key === 'Escape') {
        setPendingQuestion('');
        setKeyDialogOpen(false);
      }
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
    const intervalId = window.setInterval(checkHealth, 30000);
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, []);

  useEffect(() => {
    function onShortcut(event) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        startFresh();
      }
    }
    window.addEventListener('keydown', onShortcut);
    return () => window.removeEventListener('keydown', onShortcut);
  }, []);

  useEffect(() => {
    if (!apiKey || !pendingQuestion) return;
    const queuedQuestion = pendingQuestion;
    setPendingQuestion('');
    ask(queuedQuestion);
  }, [apiKey, pendingQuestion]);

  const displayedColumns = useMemo(() => {
    if (!result?.rows?.length) return [];
    return Object.keys(result.rows[0]);
  }, [result]);

  const sortedRows = useMemo(() => {
    if (!result?.rows || !tableSort.column) return result?.rows || [];
    const direction = tableSort.direction === 'asc' ? 1 : -1;
    return [...result.rows].sort((left, right) => {
      const a = left[tableSort.column];
      const b = right[tableSort.column];
      if (a == null || b == null) return (a == null ? 1 : -1) * direction;
      if (typeof a === 'number' && typeof b === 'number') return (a - b) * direction;
      return String(a).localeCompare(String(b), undefined, { numeric: true }) * direction;
    });
  }, [result, tableSort]);

  async function ask(nextQuestion = question) {
    const cleanQuestion = nextQuestion.trim();
    if (!cleanQuestion || busy) return;
    setQuestion(cleanQuestion);
    if (!apiKey) {
      setPendingQuestion(cleanQuestion);
      setKeyDialogOpen(true);
      return;
    }

    setError('');
    setResult(null);
    setActiveTab('answer');
    setBusy(true);
    try {
      const response = await fetch('/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-API-Key': apiKey },
        body: JSON.stringify({ question: cleanQuestion }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        if (response.status === 401) {
          setApiKey('');
          setKeyDraft('');
          setPendingQuestion(cleanQuestion);
          setKeyDialogOpen(true);
          throw new Error('That workspace key was not accepted. Check it and reconnect.');
        }
        throw new Error(payload.detail || 'The request could not be completed. Please try again.');
      }
      setResult(payload);
      setHistory((items) => [
        { id: `${Date.now()}-${cleanQuestion}`, question: cleanQuestion, result: payload },
        ...items.filter((item) => item.question !== cleanQuestion).slice(0, 5),
      ]);
      setTableSort({ column: '', direction: 'asc' });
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
    setPendingQuestion('');
    setResult(null);
    setError('');
    setActiveTab('answer');
    setSidebarOpen(false);
    window.setTimeout(() => textareaRef.current?.focus(), 0);
  }

  function useHistory(item) {
    setQuestion(item.question);
    setResult(item.result);
    setError('');
    setActiveTab('answer');
    setSidebarOpen(false);
  }

  async function copyText(value, message) {
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value);
      setCopied(message);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setError('Clipboard access was blocked by the browser. Select and copy the text instead.');
    }
  }

  function downloadCsv() {
    if (!displayedColumns.length || !result?.rows?.length) return;
    const escapeCell = (value) => {
      let cell = String(value ?? '');
      if (typeof value === 'string' && /^[\t\r\n ]*[=+\-@]/.test(cell)) cell = `'${cell}`;
      return `"${cell.replaceAll('"', '""')}"`;
    };
    const csv = [displayedColumns, ...sortedRows.map((row) => displayedColumns.map((key) => row[key]))]
      .map((line) => line.map(escapeCell).join(','))
      .join('\r\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'chinook-query-results.csv';
    anchor.click();
    URL.revokeObjectURL(url);
  }

  function sortBy(column) {
    setTableSort((current) => ({
      column,
      direction: current.column === column && current.direction === 'asc' ? 'desc' : 'asc',
    }));
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar ${sidebarOpen ? 'sidebar-open' : ''}`}>
        <a className="brand" href="#home" onClick={(event) => { event.preventDefault(); startFresh(); }} aria-label="Chinook Query Studio home">
          <span className="brand-mark"><Music2 size={21} strokeWidth={2.2} /></span>
          <span className="brand-copy"><strong>chinook</strong><small>QUERY STUDIO</small></span>
        </a>

        <button className="new-query-button" onClick={startFresh}>
          <Plus size={17} /><span>New question</span><kbd>{shortcutModifier} K</kbd>
        </button>

        <div className="sidebar-section">
          <div className="side-section-label">YOUR WORKSPACE</div>
          <div className="side-current"><span className="side-current-icon"><Database size={17} /></span><span><strong>Chinook database</strong><small>SQLite · read only</small></span><i className={`connected-dot status-${serviceStatus}`} /></div>
        </div>

        <div className="history-heading"><span className="side-section-label">RECENT QUESTIONS</span><Clock3 size={15} /></div>
        <div className="history-list">
          {history.length ? history.map((item) => (
            <button className={`history-item ${item.question === question && result ? 'history-active' : ''}`} key={item.id} onClick={() => useHistory(item)} title={item.question}>
              <span className="history-bullet" /><span>{item.question}</span>
            </button>
          )) : <p className="empty-history">Your questions will appear here after your first query.</p>}
        </div>

        <div className="sidebar-spacer" />
        <div className="sidebar-database-card">
          <div className="database-card-top"><span className="mini-database-icon"><ShieldCheck size={15} /></span><span className="live-pill"><i /> SAFE MODE</span></div>
          <strong>Read-only by design</strong>
          <span>Queries are checked before they run.</span>
        </div>
        <button className="sidebar-footer" onClick={() => { setKeyDraft(''); setKeyDialogOpen(true); }}>
          <span className="avatar"><KeyRound size={14} /></span><span><strong>{apiKey ? 'Workspace connected' : 'Connect workspace'}</strong><small>{apiKey ? 'App key held in memory' : 'Add your app API key'}</small></span><ChevronDown size={15} />
        </button>
      </aside>

      {sidebarOpen && <button className="sidebar-scrim" onClick={() => setSidebarOpen(false)} aria-label="Close navigation" />}

      <main className="main-area" id="home">
        <header className="topbar">
          <div className="topbar-left"><button className="mobile-menu" onClick={() => setSidebarOpen(true)} aria-label="Open navigation"><Menu size={20} /></button><div className="breadcrumb"><span>Workspace</span><span className="breadcrumb-slash">/</span><strong>{result ? 'Query result' : 'Ask your data'}</strong></div></div>
          <div className="topbar-actions">
            <div className="service-status"><i className={`status-${serviceStatus}`} /><span>API {serviceStatus}</span></div>
            <button className={`key-button ${apiKey ? 'key-button-ready' : ''}`} onClick={() => { setKeyDraft(''); setKeyDialogOpen(true); }}>
              {apiKey ? <Check size={15} /> : <KeyRound size={15} />}<span>{apiKey ? 'Connected' : 'Connect'}</span><ChevronDown size={14} />
            </button>
          </div>
        </header>

        <div className="content-wrap">
          <section className="hero">
            <div className="hero-copy"><div className="eyebrow"><span className="eyebrow-mark"><Sparkles size={14} /></span> A FRIENDLIER WAY TO EXPLORE YOUR DATA</div><h1>Questions in.<br /><span>Clarity out.</span></h1><p>Ask about the Chinook music store in plain English. We’ll find the data and show you exactly how.</p></div>
            <div className="hero-art" aria-hidden="true"><div className="hero-orbit orbit-one" /><div className="hero-orbit orbit-two" /><span className="hero-art-disc"><Music2 size={36} /></span><span className="hero-art-chip chip-top"><Database size={15} /> YOUR DATA</span><span className="hero-art-chip chip-bottom"><Code2 size={15} /> SAFE SQL</span><span className="hero-art-spark spark-a">✳</span><span className="hero-art-spark spark-b">✦</span></div>
            <div className="hero-side-note"><span className="hero-side-line" /><span>Made for<br />good questions.</span></div>
          </section>

          <div className="workspace-grid">
            <section className="primary-column">
              <form className="ask-card" onSubmit={(event) => { event.preventDefault(); ask(); }}>
                <div className="ask-card-top"><div className="ask-card-label"><span className="ask-label-icon"><Sparkles size={15} /></span><span>WHAT WOULD YOU LIKE TO KNOW?</span></div><span className="question-limit">{question.length}<span> / 1000</span></span></div>
                <textarea ref={textareaRef} value={question} onChange={(event) => setQuestion(event.target.value)} onKeyDown={(event) => { if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') { event.preventDefault(); ask(); } }} placeholder="For example, which country has the most customers?" rows={3} maxLength={1000} aria-label="Ask a question about the Chinook database" />
                <div className="ask-card-bottom"><div className="input-hint"><kbd>{shortcutModifier}</kbd><kbd>↵</kbd><span>to ask</span></div><button className="ask-button" type="submit" disabled={busy || !question.trim()}>{busy ? <span className="button-spinner" /> : <Send size={16} />}<span>{busy ? 'Working on it…' : 'Ask Chinook'}</span><ArrowRight size={16} className="ask-arrow" /></button></div>
              </form>

              {error && <div className="error-banner" role="alert"><span className="error-icon">!</span><span>{error}</span><button onClick={() => setError('')} aria-label="Dismiss error"><X size={16} /></button></div>}

              {!result && !busy && <section className="examples-section"><div className="section-heading"><div><span className="section-kicker">NOT SURE WHERE TO START?</span><h2>Try one of these</h2></div><span className="section-caption">A few ideas for your data</span></div><div className="example-grid">{examples.map((example) => { const Icon = example.icon; return <button className="example-card" key={example.title} onClick={() => ask(example.question)}><span className={`example-icon ${example.tone}`}><Icon size={18} /></span><span className="example-card-copy"><span className="example-eyebrow">{example.eyebrow}</span><strong>{example.title}</strong><small>{example.description}</small><span className="example-question">“{example.question}”</span></span><ArrowRight size={17} className="example-arrow" /></button>; })}</div><div className="examples-note"><span className="examples-note-icon"><FileQuestion size={16} /></span><span><strong>Your question can be specific or simple.</strong> Try customers, invoices, artists, albums, tracks, or genres.</span></div></section>}

              {busy && <section className="loading-card" aria-live="polite"><div className="loading-orbit"><span /><span /><span /></div><div className="loading-copy"><span className="section-kicker">GIVE US A MOMENT</span><strong>Finding a clear answer</strong><p>Checking the database structure, preparing safe SQL, and looking up the results.</p></div><span className="loading-status"><i /> IN PROGRESS</span></section>}

              {result && !busy && <section className="result-card" aria-live="polite">
                <div className="result-head"><div className="result-title"><span className="result-check"><Check size={17} /></span><div><span className="result-kicker">YOUR ANSWER</span><h2>Here’s what I found</h2></div></div><button className="new-inline-button" onClick={startFresh}><Plus size={15} /> Ask another</button></div>
                <div className="result-question"><span className="question-mark">Q</span><span>{question}</span></div>
                <div className="result-tabs" role="tablist" aria-label="Query result views"><button className={activeTab === 'answer' ? 'active' : ''} role="tab" aria-selected={activeTab === 'answer'} onClick={() => setActiveTab('answer')}><Sparkles size={15} /> Answer</button><button className={activeTab === 'sql' ? 'active' : ''} role="tab" aria-selected={activeTab === 'sql'} onClick={() => setActiveTab('sql')}><Code2 size={15} /> SQL query</button><button className={activeTab === 'rows' ? 'active' : ''} role="tab" aria-selected={activeTab === 'rows'} onClick={() => setActiveTab('rows')}><Table2 size={15} /> Result rows <span className="tab-count">{result.rows?.length || 0}</span></button></div>
                {activeTab === 'answer' && <div className="answer-panel"><div className="answer-icon"><Sparkles size={17} /></div><div className="answer-copy"><span className="answer-label">IN PLAIN ENGLISH</span><p>{result.answer}</p></div></div>}
                {activeTab === 'sql' && <div className="code-panel"><div className="code-panel-top"><span><i className="code-dot" /> SQLITE</span><button onClick={() => copyText(result.sql, 'sql')}>{copied === 'sql' ? <Check size={15} /> : <Copy size={15} />}{copied === 'sql' ? 'Copied' : 'Copy query'}</button></div><pre><code>{result.sql || 'No SQL was returned.'}</code></pre></div>}
                {activeTab === 'rows' && <div className="rows-panel">{result.rows?.length ? <><div className="rows-toolbar"><span>{result.rows.length} {result.rows.length === 1 ? 'row' : 'rows'} returned</span><div><button onClick={downloadCsv} title="Download these rows as CSV"><ArrowDownToLine size={15} /> Export CSV</button><button onClick={() => copyText(JSON.stringify(sortedRows, null, 2), 'rows')} title="Copy rows as JSON">{copied === 'rows' ? <Check size={15} /> : <Copy size={15} />}{copied === 'rows' ? 'Copied' : 'Copy JSON'}</button></div></div><div className="table-wrap"><table><thead><tr>{displayedColumns.map((column) => <th key={column}><button onClick={() => sortBy(column)}>{column.replaceAll('_', ' ')}<span>{tableSort.column === column ? (tableSort.direction === 'asc' ? '↑' : '↓') : '↕'}</span></button></th>)}</tr></thead><tbody>{sortedRows.map((row, rowIndex) => <tr key={rowIndex}>{displayedColumns.map((column) => <td key={column}>{row[column] === null ? <span className="null-value">null</span> : String(row[column])}</td>)}</tr>)}</tbody></table></div></> : <div className="no-rows"><Table2 size={20} /><span>The query returned no rows.</span></div>}</div>}
                <div className="result-foot"><span><Zap size={14} /> Groq</span><span><Clock3 size={14} /> {Number(result.latency_ms || 0).toLocaleString()} ms</span><span><FileQuestion size={14} /> {result.attempts || 0} {result.attempts === 1 ? 'attempt' : 'attempts'}</span></div>
              </section>}
            </section>

            <aside className="right-rail"><section className="rail-card database-rail-card"><div className="rail-card-heading"><span className="rail-icon database-rail-icon"><Database size={17} /></span><span>CONNECTED SOURCE</span></div><h3>Chinook Music Store</h3><p className="rail-desc">A sample music store database</p><div className="db-preview"><div className="db-preview-top"><span className="db-file-icon"><Database size={16} /></span><div><strong>chinook.sqlite</strong><small>SQLite database</small></div><span className="readonly-badge">READ ONLY</span></div><div className="db-preview-stats"><div><strong>Local file</strong><small>Where data lives</small></div><div><strong>Protected</strong><small>Query access</small></div></div></div><div className="rail-secure"><span><LockKeyhole size={15} /></span><p><strong>Safe by default</strong><small>Only validated read-only SQL reaches the database.</small></p></div></section>
              <section className="rail-card flow-card"><div className="rail-card-heading"><span className="rail-icon flow-rail-icon"><Zap size={16} /></span><span>THE SHORT VERSION</span></div><h3>From your words to useful data</h3><div className="flow-steps"><div className="flow-step"><span className="flow-step-icon step-one"><Sparkles size={15} /></span><div><strong>Understand</strong><small>Your question meets the database schema.</small></div></div><span className="flow-connector" /><div className="flow-step"><span className="flow-step-icon step-two"><Code2 size={15} /></span><div><strong>Write & check</strong><small>SQL is generated, then safety checked.</small></div></div><span className="flow-connector" /><div className="flow-step"><span className="flow-step-icon step-three"><Table2 size={15} /></span><div><strong>Find & explain</strong><small>Database results become a clear answer.</small></div></div></div></section>
              <div className="privacy-note"><ShieldCheck size={17} /><span><strong>Clear about your data</strong><small>SQL runs read-only on your local database. Prompts and result rows go to Groq, and to Langfuse when tracing is configured.</small></span></div>
            </aside>
          </div>

          <footer className="page-footer"><span>Chinook Query Studio</span><span className="footer-separator">·</span><span>Ask curious questions</span><span className="footer-spacer" /><span className="footer-status"><i className={`status-${serviceStatus}`} /> API {serviceStatus.toUpperCase()}</span><button className="help-button" onClick={() => setKeyDialogOpen(true)}><CircleHelp size={15} /> Help</button></footer>
        </div>
      </main>

      {keyDialogOpen && <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) { setPendingQuestion(''); setKeyDialogOpen(false); } }}><section className="key-dialog" role="dialog" aria-modal="true" aria-labelledby="key-dialog-title"><button className="dialog-close" onClick={() => { setPendingQuestion(''); setKeyDialogOpen(false); }} aria-label="Close"><X size={18} /></button><div className="dialog-key-icon"><KeyRound size={21} /></div><span className="dialog-eyebrow">LOCAL WORKSPACE</span><h2 id="key-dialog-title">Connect to your data</h2><p>Enter the app API key from your local <code>.env</code> file. This is different from your Groq or Langfuse keys.</p><form onSubmit={saveKey}><label htmlFor="app-api-key">Workspace API key</label><div className="key-input-wrap"><input id="app-api-key" autoFocus type={showKey ? 'text' : 'password'} value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} placeholder="Paste your app API key" autoComplete="off" /><button type="button" onClick={() => setShowKey((value) => !value)}>{showKey ? 'Hide' : 'Show'}</button></div><div className="key-privacy"><LockKeyhole size={14} /><span>Kept in this page’s memory. It clears when you refresh or close the page.</span></div><button className="dialog-submit" type="submit" disabled={!keyDraft.trim()}>Connect workspace <ArrowRight size={16} /></button></form></section></div>}
    </div>
  );
}

export default App;
