import { useState, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Sun, Moon, GitBranch, Zap, Shield, Search, Brain, Bug, Terminal, CheckCircle, AlertTriangle, GitPullRequest, ArrowRight, Github, ExternalLink } from 'lucide-react';
import { useDataModeContext } from '@/contexts/DataModeContext';
import { cn } from '@/utils/cn';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Card';

const PHASES = [
  { id: 1, name: 'Webhook Ingress', icon: Zap, desc: 'GitHub PR events received via secure webhook', detail: 'HMAC-verified payload, idempotency keys' },
  { id: 2, name: 'Clone & Prepare', icon: GitBranch, desc: 'Shallow clone PR head & base in isolated workspace', detail: 'Git LFS support, submodule init, .gitignore aware' },
  { id: 3, name: 'Rootless Sandbox', icon: Terminal, desc: 'Rootless Podman container (--network=none, --read-only)', detail: 'User namespace mapping, seccomp profile, no host access' },
  { id: 4, name: 'Static Analysis', icon: Search, desc: 'Semgrep, CodeQL, ESLint, TypeScript, Bandit', detail: '120+ rule packs, custom policy DSL, SARIF output' },
  { id: 5, name: 'Mutation Testing', icon: Bug, desc: 'Stryker/μJava: kill mutants, measure test quality', detail: 'Statement, branch, function mutation operators' },
  { id: 6, name: 'LLM Triage', icon: Brain, desc: 'GPT-4o / Claude 3.5: CWE mapping, exploitability, fix suggestions', detail: 'Structured JSON output, confidence intervals, sandbox replay' },
  { id: 7, name: 'Trust Scoring', icon: Shield, desc: 'Weighted dimensions → 0-100 score + confidence interval', detail: 'Exploitability 30%, Mutation 25%, Static 20%, Coverage 15%, Dynamic 10%' },
  { id: 8, name: 'Gate & Annotate', icon: GitPullRequest, desc: 'GitHub Check Run + PR annotations + merge gate decision', detail: 'POINT (advisory) or LOWER_BOUND (blocking) enforcement' },
];

const FINDING_EXAMPLE = {
  cwe: 'CWE-89',
  title: 'SQL Injection in Payment Webhook Handler',
  severity: 'CRITICAL',
  file: 'src/webhooks/payment.ts',
  line: 42,
  snippet: 'const query = `SELECT * FROM orders WHERE id = ${payload.id}`;',
  verdict: 'EXPLOITABLE',
  confidence: 94,
};

function Navbar() {
  const { setMode } = useDataModeContext();
  const [isDark, setIsDark] = useState(false);

  useEffect(() => {
    const stored = localStorage.getItem('theme');
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
    const dark = stored === 'dark' || (!stored && prefersDark);
    setIsDark(dark);
    document.documentElement.classList.toggle('dark', dark);
    document.documentElement.classList.toggle('light', !dark);
  }, []);

  const toggleTheme = () => {
    const newDark = !isDark;
    setIsDark(newDark);
    document.documentElement.classList.toggle('dark', newDark);
    document.documentElement.classList.toggle('light', !newDark);
    localStorage.setItem('theme', newDark ? 'dark' : 'light');
  };

  return (
    <header className="fixed top-0 left-0 right-0 z-50 h-14 bg-bg-secondary/80 backdrop-blur-sm border-b border-border-primary flex items-center justify-between px-4 md:px-8">
      <div className="flex items-center gap-8">
        <Link to="/" className="flex items-center gap-2" aria-label="CodeTrust Home">
          <div className="w-8 h-8 rounded-lg bg-primary flex items-center justify-center">
            <GitPullRequest className="w-5 h-5 text-white" />
          </div>
          <span className="font-semibold text-lg text-text-primary hidden sm:block">CodeTrust</span>
        </Link>
        <nav className="hidden md:flex items-center gap-6">
          <a href="#how-it-works" className="text-sm text-text-secondary hover:text-text-primary transition-colors">How It Works</a>
          <a href="#pipeline" className="text-sm text-text-secondary hover:text-text-primary transition-colors">8-Phase Pipeline</a>
          <a href="#trust-score" className="text-sm text-text-secondary hover:text-text-primary transition-colors">Trust Score</a>
        </nav>
      </div>
      <div className="flex items-center gap-3">
        <Button variant="ghost" size="sm" onClick={toggleTheme} aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'} className="h-8 w-8 p-0">
          {isDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
        </Button>
        <Button variant="ghost" size="sm" onClick={() => { setMode('demo'); window.location.href = '/overview'; }} className="h-8">
          Explore Demo
        </Button>
        <Button variant="primary" size="sm" onClick={() => { setMode('live'); window.location.href = '/overview'; }} className="h-8 flex items-center gap-2">
          <Github className="w-4 h-4" />
          Sign in with GitHub
        </Button>
      </div>
    </header>
  );
}

function Hero() {
  const { setMode } = useDataModeContext();
  const navigate = useNavigate();
  const [trustScore] = useState(87);
  const [animateRing, setAnimateRing] = useState(false);

  useEffect(() => {
    const interval = setInterval(() => {
      setAnimateRing(true);
      setTimeout(() => setAnimateRing(false), 2000);
    }, 4000);
    return () => clearInterval(interval);
  }, []);

  const handleDemoClick = () => {
    setMode('demo');
    navigate('/overview');
  };

  const handleLiveClick = () => {
    setMode('live');
    navigate('/overview');
  };

  const circumference = 2 * Math.PI * 48;
  const offset = circumference - (trustScore / 100) * circumference;

  return (
    <section className="relative pt-20 pb-16 px-4 md:px-8 lg:px-16 overflow-hidden">
      <div className="max-w-7xl mx-auto">
        <div className="grid lg:grid-cols-[1.2fr_0.8fr] gap-12 lg:gap-16 items-start">
          <div className="max-w-2xl">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-primary-muted text-primary text-xs font-medium border border-primary/30 mb-6">
              <Zap className="w-3 h-3" />
              Zero-Trust PR Verification
            </div>
            <h1 className="text-4xl md:text-5xl lg:text-6xl font-bold text-text-primary leading-[1.1] tracking-tight mb-6">
              AI Security Reviews{' '}
              <span className="text-primary">for Every Pull Request</span>
            </h1>
            <p className="text-lg md:text-xl text-text-secondary max-w-xl mb-8 leading-relaxed">
              Autonomous sandboxed verification pipeline: static analysis, mutation testing, and LLM triage
              produce a cryptographically-signed Trust Score. Merge with confidence—block risk before it ships.
            </p>
            <div className="flex flex-wrap items-center gap-4 mb-12">
              <Button size="lg" onClick={handleLiveClick} className="h-11 px-6 flex items-center gap-2">
                <Github className="w-5 h-5" />
                Sign in with GitHub
              </Button>
              <Button variant="secondary" size="lg" onClick={handleDemoClick} className="h-11 px-6 flex items-center gap-2">
                View Live Dashboard
                <ArrowRight className="w-4 h-4" />
              </Button>
            </div>
            <div className="flex flex-wrap items-center gap-6 text-sm text-text-muted">
              <div className="flex items-center gap-1.5">
                <CheckCircle className="w-4 h-4 text-success" />
                SOC 2 Type II
              </div>
              <div className="flex items-center gap-1.5">
                <CheckCircle className="w-4 h-4 text-success" />
                GDPR Compliant
              </div>
              <div className="flex items-center gap-1.5">
                <CheckCircle className="w-4 h-4 text-success" />
                Zero Data Retention
              </div>
            </div>
          </div>

          <div className="relative">
            <div className="bg-bg-card border border-border-primary rounded-xl overflow-hidden shadow-lg">
              <div className="flex items-center gap-2 px-4 py-3 bg-bg-tertiary border-b border-border-primary">
                <div className="flex gap-1.5">
                  <div className="w-3 h-3 rounded-full bg-error" />
                  <div className="w-3 h-3 rounded-full bg-warning" />
                  <div className="w-3 h-3 rounded-full bg-success" />
                </div>
                <div className="flex-1 text-center">
                  <span className="font-mono text-xs text-text-muted">github.com/CodeTrust/payments</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="badge badge-info text-[10px]">PR #142</span>
                  <span className="badge badge-success text-[10px]">feat/payment-webhook</span>
                </div>
              </div>

              <div className="p-6 space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="font-medium text-text-primary">Trust Score</h3>
                    <p className="text-xs text-text-muted">Rolling 30-day avg: 84.2</p>
                  </div>
                  <div className="relative" style={{ width: '112px', height: '112px' }}>
                    <svg className="w-full h-full transform -rotate-90">
                      <circle
                        cx="56"
                        cy="56"
                        r="48"
                        fill="none"
                        stroke="var(--color-border-primary)"
                        strokeWidth="8"
                      />
                      <circle
                        cx="56"
                        cy="56"
                        r="48"
                        fill="none"
                        stroke="var(--color-primary)"
                        strokeWidth="8"
                        strokeLinecap="round"
                        strokeDasharray={circumference}
                        strokeDashoffset={offset}
                        className={cn('transition-all duration-1000 ease-out', animateRing && 'animate-pulse')}
                        style={{ filter: 'drop-shadow(0 0 8px var(--color-primary))' }}
                      />
                    </svg>
                    <div className="absolute inset-0 flex flex-col items-center justify-center">
                      <span className="text-3xl font-bold text-text-primary tabular-nums">{trustScore}</span>
                      <span className="text-xs text-text-muted">/ 100</span>
                    </div>
                  </div>
                </div>

                <div className="border-t border-border-primary pt-4">
                  <div className="flex items-center gap-2 mb-3">
                    <AlertTriangle className="w-4 h-4 text-error" />
                    <span className="font-mono text-xs text-text-primary">{FINDING_EXAMPLE.file}:{FINDING_EXAMPLE.line}</span>
                    <span className={cn('badge badge-error', 'text-[10px]')}>{FINDING_EXAMPLE.severity}</span>
                    <span className={cn('badge badge-warning', 'text-[10px]')}>{FINDING_EXAMPLE.cwe}</span>
                    <span className={cn('badge', 'bg-primary/10 text-primary border-primary/20', 'text-[10px]')}>{FINDING_EXAMPLE.verdict}</span>
                    <span className="ml-auto font-mono text-xs text-text-muted">{FINDING_EXAMPLE.confidence}% confidence</span>
                  </div>
                  <div className="bg-bg-tertiary border border-border-primary rounded-md p-3 font-mono text-[11px] text-text-primary overflow-x-auto">
                    {FINDING_EXAMPLE.snippet}
                  </div>
                </div>

                <div className="flex items-center gap-3">
                  <div className="flex-1 p-3 bg-success-muted border border-success/30 rounded-lg">
                    <div className="text-xs text-success font-medium">Gate: PASS</div>
                    <div className="text-[11px] text-text-muted mt-0.5">Threshold: 70 · Score: 87 · Mode: LOWER_BOUND</div>
                  </div>
                  <div className="flex-1 p-3 bg-primary-muted border border-primary/30 rounded-lg">
                    <div className="text-xs text-primary font-medium">Check Run</div>
                    <div className="text-[11px] text-text-muted mt-0.5">Posted to PR #142 · 23 annotations</div>
                  </div>
                </div>
              </div>
            </div>

            <div className="absolute -bottom-6 -right-6 md:-right-12 w-64 h-64 bg-primary/5 rounded-full blur-3xl" />
            <div className="absolute -top-12 -left-12 w-48 h-48 bg-success/5 rounded-full blur-3xl" />
          </div>
        </div>
      </div>
    </section>
  );
}

function PipelineStrip() {
  const [activePhase, setActivePhase] = useState(0);

  return (
    <section id="pipeline" className="py-16 px-4 md:px-8 lg:px-16 bg-bg-tertiary/30 border-y border-border-primary">
      <div className="max-w-7xl mx-auto">
        <div className="text-center mb-12">
          <h2 id="pipeline-heading" className="text-3xl md:text-4xl font-bold text-text-primary mb-3">8-Phase Verification Pipeline</h2>
          <p className="text-lg text-text-secondary max-w-2xl mx-auto">
            Every PR flows through our autonomous sandbox—no host access, no network, no secrets leakage.
            Click any phase to explore the details.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
          {PHASES.map((phase, index) => (
            <button
              key={phase.id}
              onClick={() => setActivePhase(index)}
              className={cn(
                'card p-4 text-left transition-all duration-[var(--duration-normal)] relative overflow-hidden',
                activePhase === index && 'border-primary bg-primary/5 ring-1 ring-primary'
              )}
              aria-pressed={activePhase === index}
            >
              <div className="flex items-start gap-3">
                <div className={cn(
                  'w-10 h-10 rounded-lg flex items-center justify-center flex-shrink-0 transition-colors',
                  activePhase === index ? 'bg-primary text-white' : 'bg-bg-tertiary text-primary'
                )}>
                  <phase.icon className="w-5 h-5" />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="font-mono text-xs text-text-muted">#{phase.id}</span>
                    <h3 className="font-semibold text-text-primary text-sm">{phase.name}</h3>
                  </div>
                  <p className="text-xs text-text-secondary line-clamp-2">{phase.desc}</p>
                </div>
              </div>
              {activePhase === index && (
                <div className="absolute bottom-0 left-0 right-0 h-0.5 bg-primary" />
              )}
            </button>
          ))}
        </div>

        <div className="card p-6 md:p-8 animate-in">
          {(() => {
            const phase = PHASES[activePhase];
            return (
              <>
                <div className="flex items-center gap-3 mb-4">
                  <div className="w-12 h-12 rounded-lg bg-primary/15 flex items-center justify-center">
                    <phase.icon className="w-6 h-6 text-primary" />
                  </div>
                  <div>
                    <h3 className="text-xl font-semibold text-text-primary">{phase.name}</h3>
                    <p className="text-text-secondary text-sm mt-0.5">{phase.desc}</p>
                  </div>
                </div>
                <div className="bg-bg-tertiary border border-border-primary rounded-lg p-4">
                  <p className="text-sm text-text-secondary">{phase.detail}</p>
                </div>
                {activePhase > 0 && (
                  <div className="mt-4 flex items-center gap-2 text-sm text-text-muted">
                    <span>← Previous: </span>
                    <button
                      onClick={() => setActivePhase(activePhase - 1)}
                      className="text-primary hover:underline font-medium"
                    >
                      {PHASES[activePhase - 1].name}
                    </button>
                  </div>
                )}
                {activePhase < PHASES.length - 1 && (
                  <div className="mt-4 flex items-center gap-2 text-sm text-text-muted">
                    <span>Next: </span>
                    <button
                      onClick={() => setActivePhase(activePhase + 1)}
                      className="text-primary hover:underline font-medium"
                    >
                      {PHASES[activePhase + 1].name}
                    </button>
                    <span> →</span>
                  </div>
                )}
              </>
            );
          })()}
        </div>
      </div>
    </section>
  );
}

function TrustScoreSection() {
  const dimensions = [
    { name: 'Exploitability', weight: 30, score: 92, desc: 'LLM-assessed real-world exploit likelihood', color: 'error' },
    { name: 'Mutation Survival', weight: 25, score: 78, desc: 'Tests killing injected mutants', color: 'warning' },
    { name: 'Static Findings', weight: 20, score: 85, desc: 'SAST rule coverage & severity density', color: 'info' },
    { name: 'Test Coverage', weight: 15, score: 91, desc: 'Line/branch/function coverage in sandbox', color: 'success' },
    { name: 'Dynamic Behavior', weight: 10, score: 88, desc: 'Sandbox execution traces & anomalies', color: 'primary' },
  ];

  return (
    <section id="trust-score" className="py-16 px-4 md:px-8 lg:px-16">
      <div className="max-w-7xl mx-auto">
        <div className="text-center mb-12">
          <h2 id="trust-score-heading" className="text-3xl md:text-4xl font-bold text-text-primary mb-3">How the Trust Score Works</h2>
          <p className="text-lg text-text-secondary max-w-2xl mx-auto">
            A weighted composite of five security dimensions. Each run produces a 0–100 score with a
            bootstrap confidence interval—transparent, auditable, and actionable.
          </p>
        </div>

        <div className="grid lg:grid-cols-[1.2fr_0.8fr] gap-8">
          <div className="space-y-4">
            {dimensions.map((dim) => (
              <div key={dim.name} className="card p-4 hover:border-border-strong transition-colors">
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-3">
                    <div className={cn(
                      'w-8 h-8 rounded-lg flex items-center justify-center text-white',
                      `bg-${dim.color}`
                    )}>
                      <Shield className="w-4 h-4" />
                    </div>
                    <div>
                      <div className="font-medium text-text-primary">{dim.name}</div>
                      <div className="text-xs text-text-muted">{dim.desc}</div>
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="font-mono text-lg font-semibold text-text-primary">{dim.score}</div>
                    <div className="text-xs text-text-muted">{dim.weight}% weight</div>
                  </div>
                </div>
                <div className="progress-bar">
                  <div
                    className="progress-fill"
                    style={{
                      width: `${dim.score}%`,
                      background: `var(--color-${dim.color})`
                    }}
                  />
                </div>
              </div>
            ))}
          </div>

          <div className="space-y-4">
            <Card className="p-6">
              <h3 className="font-semibold text-text-primary mb-4">Score Composition</h3>
              <div className="space-y-3 text-sm">
                <div className="flex justify-between text-text-secondary">
                  <span>Weighted Sum</span>
                  <span className="font-mono font-semibold text-text-primary">87.3</span>
                </div>
                <div className="flex justify-between text-text-secondary">
                  <span>Confidence Interval (95%)</span>
                  <span className="font-mono font-semibold text-text-primary">±3.2</span>
                </div>
                <div className="flex justify-between text-text-secondary">
                  <span>Final Score</span>
                  <span className="font-mono font-semibold text-text-primary">87</span>
                </div>
                <div className="pt-3 border-t border-border-primary flex justify-between">
                  <span className="font-medium text-text-primary">Gate Threshold</span>
                  <span className="font-mono font-semibold text-success">70</span>
                </div>
                <div className="pt-2 flex justify-between">
                  <span className="font-medium text-text-primary">Gate Verdict</span>
                  <span className="badge badge-success">PASS</span>
                </div>
              </div>
            </Card>

            <Card className="p-6 bg-primary/5 border-primary/20">
              <h3 className="font-semibold text-text-primary mb-3 flex items-center gap-2">
                <Zap className="w-4 h-4 text-primary" />
                Cryptographic Attestation
              </h3>
              <ul className="text-sm text-text-secondary space-y-2">
                <li className="flex items-start gap-2"><CheckCircle className="w-4 h-4 text-success flex-shrink-0 mt-0.5" /> Score signed with Ed25519 key</li>
                <li className="flex items-start gap-2"><CheckCircle className="w-4 h-4 text-success flex-shrink-0 mt-0.5" /> Verifiable via GitHub Check API</li>
                <li className="flex items-start gap-2"><CheckCircle className="w-4 h-4 text-success flex-shrink-0 mt-0.5" /> Immutable audit log in Rekor</li>
                <li className="flex items-start gap-2"><CheckCircle className="w-4 h-4 text-success flex-shrink-0 mt-0.5" /> SBOM + provenance bundled</li>
              </ul>
            </Card>
          </div>
        </div>
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer className="border-t border-border-primary bg-bg-secondary/50 px-4 md:px-8 lg:px-16 py-12">
      <div className="max-w-7xl mx-auto">
        <div className="grid md:grid-cols-4 gap-8 mb-8">
          <div>
            <Link to="/" className="flex items-center gap-2 mb-4">
              <div className="w-8 h-8 rounded-lg bg-primary flex items-center justify-center">
                <GitPullRequest className="w-5 h-5 text-white" />
              </div>
              <span className="font-semibold text-lg text-text-primary">CodeTrust</span>
            </Link>
            <p className="text-sm text-text-secondary max-w-xs">
              Zero-trust PR verification platform. Autonomous sandboxed pipeline delivering
              cryptographically-signed Trust Scores for every merge.
            </p>
          </div>
          <div>
            <h4 className="font-semibold text-text-primary mb-3">Product</h4>
            <ul className="space-y-2 text-sm text-text-secondary">
              <li><a href="#pipeline" className="hover:text-text-primary transition-colors">8-Phase Pipeline</a></li>
              <li><a href="#trust-score" className="hover:text-text-primary transition-colors">Trust Score</a></li>
              <li><a href="/overview" className="hover:text-text-primary transition-colors">Live Dashboard</a></li>
              <li><a href="/repositories" className="hover:text-text-primary transition-colors">Repositories</a></li>
            </ul>
          </div>
          <div>
            <h4 className="font-semibold text-text-primary mb-3">Security</h4>
            <ul className="space-y-2 text-sm text-text-secondary">
              <li><a href="#" className="hover:text-text-primary transition-colors">Threat Model</a></li>
              <li><a href="#" className="hover:text-text-primary transition-colors">Compliance (SOC 2, GDPR)</a></li>
              <li><a href="#" className="hover:text-text-primary transition-colors">Vulnerability Disclosure</a></li>
              <li><a href="#" className="hover:text-text-primary transition-colors">Penetration Reports</a></li>
            </ul>
          </div>
          <div>
            <h4 className="font-semibold text-text-primary mb-3">Resources</h4>
            <ul className="space-y-2 text-sm text-text-secondary">
              <li><a href="#" className="hover:text-text-primary transition-colors">Documentation</a></li>
              <li><a href="#" className="hover:text-text-primary transition-colors">API Reference</a></li>
              <li><a href="#" className="hover:text-text-primary transition-colors">Changelog</a></li>
              <li><a href="#" className="hover:text-text-primary transition-colors">Status Page</a></li>
            </ul>
          </div>
        </div>
        <div className="pt-8 border-t border-border-primary flex flex-col md:flex-row items-center justify-between gap-4">
          <p className="text-sm text-text-muted">© 2025 CodeTrust. All rights reserved.</p>
          <div className="flex items-center gap-6">
            <a href="#" className="text-sm text-text-secondary hover:text-text-primary transition-colors flex items-center gap-1">
              <Github className="w-4 h-4" />
              GitHub
            </a>
            <a href="#" className="text-sm text-text-secondary hover:text-text-primary transition-colors flex items-center gap-1">
              <ExternalLink className="w-4 h-4" />
              Discord
            </a>
            <a href="#" className="text-sm text-text-secondary hover:text-text-primary transition-colors">Privacy</a>
            <a href="#" className="text-sm text-text-secondary hover:text-text-primary transition-colors">Terms</a>
          </div>
        </div>
      </div>
    </footer>
  );
}

export function Landing() {
  return (
    <div className="min-h-screen bg-bg-primary text-text-primary font-sans">
      <Navbar />
      <main>
        <Hero />
        <PipelineStrip />
        <TrustScoreSection />
      </main>
      <Footer />
    </div>
  );
}