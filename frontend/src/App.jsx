import { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  BarChart3,
  Bot,
  Cable,
  CheckCircle2,
  ChevronRight,
  CircleDollarSign,
  Clock3,
  Gauge,
  LockKeyhole,
  Pause,
  Play,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Terminal,
  WalletCards,
  Wifi,
  XCircle,
} from "./icons.jsx";

const signals = [
  { symbol: "XAU/USD", side: "LONG", score: "7/8", entry: "2,031.42", stop: "2,024.85", target: "2,051.13", status: "Ready" },
  { symbol: "XAU/USD", side: "SHORT", score: "6/8", entry: "2,038.10", stop: "2,044.60", target: "2,018.60", status: "Watching" },
  { symbol: "EUR/USD", side: "LONG", score: "5/8", entry: "1.08420", stop: "1.08290", target: "1.08810", status: "Filtered" },
];

const events = [
  ["10:42:18", "Market data heartbeat received", "ok"],
  ["10:41:55", "XAU/USD signal scored 7/8", "signal"],
  ["10:40:12", "Spread check passed: 0.18", "ok"],
  ["10:38:07", "Daily risk state restored", "info"],
];
const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

function Stat({ label, value, detail, icon: Icon, tone = "blue" }) {
  return (
    <div className="stat-card">
      <div className={`stat-icon ${tone}`}><Icon size={18} /></div>
      <div><span>{label}</span><strong>{value}</strong><small>{detail}</small></div>
    </div>
  );
}

function StatusPill({ children, tone = "green" }) {
  return <span className={`pill ${tone}`}><i />{children}</span>;
}

export default function App() {
  const [broker, setBroker] = useState("OANDA");
  const [environment, setEnvironment] = useState("Practice");
  const [paperMode, setPaperMode] = useState(true);
  const [connected, setConnected] = useState(false);
  const [backendOnline, setBackendOnline] = useState(false);
  const [account, setAccount] = useState(null);
  const [statusMessage, setStatusMessage] = useState("");
  const [connecting, setConnecting] = useState(false);
  const [activeNav, setActiveNav] = useState("Overview");
  const [risk, setRisk] = useState({ risk: "2.0", daily: "3.0", trades: "3" });

  const refreshStatus = async () => {
    try {
      const response = await fetch(`${API_BASE}/api/status`);
      if (!response.ok) throw new Error("Backend status request failed");
      const data = await response.json();
      setBackendOnline(true);
      setConnected(Boolean(data.broker?.connected));
      setPaperMode(Boolean(data.paper_trading));
      setAccount(data.account);
      setStatusMessage("");
    } catch {
      setBackendOnline(false);
      setStatusMessage("Start the Python API to enable broker controls.");
    }
  };

  useEffect(() => {
    refreshStatus();
    const timer = window.setInterval(refreshStatus, 30000);
    return () => window.clearInterval(timer);
  }, []);

  const connectBroker = async () => {
    setConnecting(true);
    setStatusMessage("");
    try {
      const response = await fetch(`${API_BASE}/api/broker/connect`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          broker: broker === "OANDA" ? "oanda" : "mt5",
          environment: environment.toLowerCase(),
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Broker connection failed");
      setConnected(true);
      setBackendOnline(true);
      setAccount(data.account);
    } catch (error) {
      setConnected(false);
      setStatusMessage(error.message);
    } finally {
      setConnecting(false);
    }
  };

  const togglePaperMode = async () => {
    const enabled = !paperMode;
    const confirmation = enabled ? undefined : window.prompt('Type "I UNDERSTAND LIVE TRADING" to continue');
    try {
      const response = await fetch(`${API_BASE}/api/bot/paper-mode`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled, confirmation }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Could not change paper mode");
      setPaperMode(data.paper_trading);
    } catch (error) {
      setStatusMessage(error.message);
    }
  };

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><div className="brand-mark"><Bot size={19} /></div><div><b>The Cube</b><span>Trading control</span></div></div>
        <div className="workspace-label">WORKSPACE</div>
        <nav>
          {["Overview", "Signals", "Risk controls", "Execution log"].map((item) => (
            <button key={item} className={activeNav === item ? "nav-item active" : "nav-item"} onClick={() => setActiveNav(item)}>
              {item === "Overview" && <Gauge size={17} />}
              {item === "Signals" && <BarChart3 size={17} />}
              {item === "Risk controls" && <ShieldCheck size={17} />}
              {item === "Execution log" && <Terminal size={17} />}
              {item}<ChevronRight size={15} className="nav-arrow" />
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="mini-health"><span className="pulse" />System healthy<small>Heartbeat 12s ago</small></div>
          <button className="user-card"><div className="avatar">KB</div><div><b>Keilah Bot</b><small>Local workspace</small></div><SlidersHorizontal size={15} /></button>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div><span className="eyebrow">{activeNav.toUpperCase()}</span><h1>Good morning, Keilah <span>✦</span></h1><p>Monitor your strategy and keep every trade within its risk limits.</p></div>
          <div className="top-actions"><StatusPill tone={connected ? "green" : backendOnline ? "blue" : "gray"}>{connected ? "Broker connected" : backendOnline ? "API online" : "API offline"}</StatusPill><button className="icon-button" title="Refresh status" onClick={refreshStatus}><RefreshCw size={17} /></button><div className="avatar large">KB</div></div>
        </header>

        <section className="mode-banner">
          <div className="mode-icon"><ShieldCheck size={20} /></div>
          <div><strong>{paperMode ? "Paper-only protection is ON" : "Live execution is enabled"}</strong><p>{paperMode ? "Signals are analyzed and logged, but no broker order will be submitted." : "Orders may be submitted to the selected broker. Verify every setting before continuing."}</p></div>
          <button className={paperMode ? "mode-toggle on" : "mode-toggle off"} onClick={togglePaperMode}><span />{paperMode ? "Paper mode" : "Live mode"}</button>
        </section>
        {statusMessage && <div className="notice"><AlertTriangle size={15} />{statusMessage}</div>}

        <section className="stats-grid">
          <Stat label="Account balance" value={account?.balance ? `$${Number(account.balance).toLocaleString(undefined, { minimumFractionDigits: 2 })}` : "$10,000.00"} detail={connected ? "Connected account" : "Demo preview"} icon={WalletCards} />
          <Stat label="Today’s P&L" value="+$184.20" detail="+1.84% today" icon={CircleDollarSign} tone="green" />
          <Stat label="Risk used today" value="0.00%" detail="3.00% daily limit" icon={ShieldCheck} tone="purple" />
          <Stat label="Open positions" value="0 / 1" detail="Maximum concurrent" icon={Activity} tone="orange" />
        </section>

        <section className="dashboard-grid">
          <div className="panel broker-panel">
            <div className="panel-heading"><div><span className="section-kicker">BROKER CONNECTION</span><h2>Connect your execution account</h2></div><Cable size={20} className="muted" /></div>
            <div className="form-grid">
              <label>Broker<select value={broker} onChange={(e) => setBroker(e.target.value)}><option>OANDA</option><option>MetaTrader 5</option></select></label>
              <label>Environment<select value={environment} onChange={(e) => setEnvironment(e.target.value)}><option>Practice</option><option>Demo</option><option>Live</option></select></label>
              <label className="wide">Backend account credentials<input disabled placeholder={broker === "OANDA" ? "Set OANDA_ACCOUNT_ID in the backend environment" : "Set MT5_LOGIN in the backend environment"} /></label>
              <label className="wide">Credential status<input disabled placeholder="Secrets are never sent through the browser" /></label>
            </div>
            <div className="connection-footer"><span><Wifi size={15} /> {connected ? `Connected to ${broker} ${environment}` : "Credentials stay on this machine"}</span><button className="primary-button" onClick={connectBroker} disabled={connecting}>{connecting ? "Connecting…" : connected ? "Reconnect broker" : "Connect broker"}<ChevronRight size={16} /></button></div>
          </div>

          <div className="panel risk-panel">
            <div className="panel-heading"><div><span className="section-kicker">RISK MANAGEMENT</span><h2>Guardrails</h2></div><LockKeyhole size={19} className="muted" /></div>
            <div className="risk-list">
              <label><span>Risk per trade</span><div className="input-suffix"><input value={risk.risk} onChange={(e) => setRisk({ ...risk, risk: e.target.value })} /><b>%</b></div></label>
              <label><span>Daily loss limit</span><div className="input-suffix"><input value={risk.daily} onChange={(e) => setRisk({ ...risk, daily: e.target.value })} /><b>%</b></div></label>
              <label><span>Max trades per day</span><div className="input-suffix"><input value={risk.trades} onChange={(e) => setRisk({ ...risk, trades: e.target.value })} /><b>trades</b></div></label>
            </div>
            <div className="approved"><CheckCircle2 size={16} /> All configured limits are within safe ranges</div>
          </div>
        </section>

        <section className="panel signals-panel">
          <div className="panel-heading"><div><span className="section-kicker">STRATEGY SIGNALS</span><h2>Latest opportunities</h2></div><button className="secondary-button">View all signals <ChevronRight size={15} /></button></div>
          <div className="table-wrap"><table><thead><tr><th>Instrument</th><th>Direction</th><th>Score</th><th>Entry</th><th>Stop loss</th><th>Target</th><th>Status</th></tr></thead><tbody>{signals.map((signal) => <tr key={`${signal.symbol}-${signal.side}`}><td><b>{signal.symbol}</b><small>1H · XAU strategy</small></td><td><span className={signal.side === "LONG" ? "direction long" : "direction short"}>{signal.side === "LONG" ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}{signal.side}</span></td><td><b className="score">{signal.score}</b></td><td>{signal.entry}</td><td>{signal.stop}</td><td>{signal.target}</td><td><StatusPill tone={signal.status === "Ready" ? "green" : signal.status === "Watching" ? "blue" : "gray"}>{signal.status}</StatusPill></td></tr>)}</tbody></table></div>
        </section>

        <section className="bottom-grid">
          <div className="panel activity-panel"><div className="panel-heading"><div><span className="section-kicker">ACTIVITY</span><h2>Bot timeline</h2></div><Activity size={19} className="muted" /></div><div className="timeline">{events.map(([time, text, tone]) => <div className="timeline-row" key={time}><span className={`timeline-dot ${tone}`} /><time>{time}</time><span>{text}</span><CheckCircle2 size={15} className="event-check" /></div>)}</div></div>
          <div className="panel quick-panel"><div className="panel-heading"><div><span className="section-kicker">BOT CONTROL</span><h2>Execution status</h2></div><Bot size={19} className="muted" /></div><div className="control-status"><div className="big-status"><span className="pulse" /><strong>{paperMode ? "Analyzing markets" : "Ready to execute"}</strong><small>Last scan 12 seconds ago</small></div><div className="control-buttons"><button className="secondary-button"><Pause size={15} /> Pause bot</button><button className="danger-button"><AlertTriangle size={15} /> Kill switch</button></div></div></div>
        </section>

        <footer><span>The Cube control center · Frontend prototype</span><span><Clock3 size={14} /> Data refresh every 60 seconds · <a href="/">Backend API not connected</a></span></footer>
      </main>
    </div>
  );
}
