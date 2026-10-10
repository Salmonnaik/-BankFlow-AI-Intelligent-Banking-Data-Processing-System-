import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, BarChart3, BrainCircuit, CheckCircle2, ChevronDown, Database, FileCheck2, Files, LockKeyhole, Menu, ShieldCheck, Sparkles, Workflow, X, Zap } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import "./LandingPage.css";

const outcomes = [
  { day: "Mon", accepted: 820, rejected: 95 }, { day: "Tue", accepted: 1040, rejected: 130 },
  { day: "Wed", accepted: 970, rejected: 82 }, { day: "Thu", accepted: 1260, rejected: 105 },
  { day: "Fri", accepted: 1150, rejected: 74 }, { day: "Sat", accepted: 880, rejected: 61 },
  { day: "Sun", accepted: 990, rejected: 89 },
];
const durations = [{day:"Mon",seconds:42},{day:"Tue",seconds:35},{day:"Wed",seconds:39},{day:"Thu",seconds:28},{day:"Fri",seconds:31},{day:"Sat",seconds:24},{day:"Sun",seconds:27}];
const statuses = [{name:"Accepted",value:72,color:"#16a34a"},{name:"Needs review",value:18,color:"#f59e0b"},{name:"Rejected",value:10,color:"#ef4444"}];
const features = [
  {icon:Files,title:"Multi-file ingestion",text:"Submit up to five supported banking files in a batch and follow each file through processing."},
  {icon:FileCheck2,title:"Rule-based validation",text:"Check required fields, data types, account references, currencies, duplicates, and business rules."},
  {icon:BrainCircuit,title:"AI-assisted insights",text:"Surface unusual patterns and suggest corrections for human review when supporting data exists."},
  {icon:Zap,title:"Concurrent processing",text:"Queue independent jobs in the background while users continue working."},
  {icon:BarChart3,title:"Operational analytics",text:"Review record outcomes, processing durations, recurring errors, and anomaly trends."},
  {icon:ShieldCheck,title:"Traceable resolution",text:"Track rejected records, correction decisions, review states, and processing events."},
];
const steps = [["01","Upload","Submit CSV, JSON, XLS, or XLSX files."],["02","Validate","Apply schema and business-rule checks."],["03","Analyze","Flag anomalies and suggest possible corrections."],["04","Resolve","Review errors and decide what to correct."],["05","Monitor","Track processing results and audit history."]];
const faqs = [
  ["Which file formats are supported?","The intended workflow supports CSV, JSON, XLS, and XLSX. Actual availability depends on the upload and processing services configured in your backend."],
  ["Can I upload multiple files?","The planned batch workflow supports up to five files per batch. Both frontend and backend should enforce this limit."],
  ["Does an anomaly prove fraud?","No. An anomaly is a signal that a record may deserve review. It is not proof of fraud."],
  ["Are these charts live banking data?","No. The starter chart values are synthetic examples. Connect them to your API before presenting them as live results."],
];
function Heading({eyebrow,title,description}:{eyebrow:string;title:string;description:string}) {
  return <div className="bf-heading"><span className="bf-eyebrow">{eyebrow}</span><h2>{title}</h2><p>{description}</p></div>;
}
export default function LandingPage() {
  const [menuOpen,setMenuOpen]=useState(false);
  const [openFaq,setOpenFaq]=useState<number|null>(0);
  const close=()=>setMenuOpen(false);
  return <div className="bf-site">
    <div className="bf-demo-strip"><span/>DEMO ENVIRONMENT · Charts use illustrative synthetic data, not live banking records.</div>
    <header className="bf-header">
      <a className="bf-brand" href="#home" onClick={close}><span className="bf-brand-mark"><Database size={23}/></span><span><strong>BankFlow AI</strong><small>Process Faster. Monitor Smarter.</small></span></a>
      <button className="bf-mobile-menu" onClick={()=>setMenuOpen(!menuOpen)} aria-label="Toggle navigation">{menuOpen?<X/>:<Menu/>}</button>
      <nav className={menuOpen?"bf-nav bf-nav-open":"bf-nav"}>
        <a href="#platform" onClick={close}>Platform</a><a href="#features" onClick={close}>Features</a><a href="#analytics" onClick={close}>Analytics</a><a href="#about" onClick={close}>About</a><a href="#faq" onClick={close}>FAQ</a><Link to="/login" className="bf-nav-login" onClick={close}>Sign In</Link><Link className="bf-nav-cta" to="/overview" onClick={close}>Open Dashboard <ArrowRight size={16}/></Link>
      </nav>
    </header>
    <main>
      <section className="bf-hero" id="home">
        <div className="bf-hero-copy">
          <div className="bf-hero-pill"><Sparkles size={15}/> Intelligent banking data operations</div>
          <h1>Turn complex banking data into <span>clear decisions.</span></h1>
          <p className="bf-hero-description">A unified workflow concept for ingesting banking files, validating records, identifying unusual patterns, and tracking resolution from one place.</p>
          <div className="bf-hero-actions"><a className="bf-button bf-primary" href="/upload">Explore the platform <ArrowRight size={18}/></a><a className="bf-button bf-secondary" href="#platform">See how it works</a></div>
          <div className="bf-hero-note"><ShieldCheck size={17}/> Built with validation, traceability, and human review in mind.</div>
        </div>
        <div className="bf-hero-visual">
          <div className="bf-glow"/>
          <div className="bf-mini-dashboard">
            <div className="bf-mini-top"><div><span className="bf-mini-kicker">OPERATIONS OVERVIEW</span><h3>Processing snapshot</h3></div><span className="bf-live"><i/> Demo</span></div>
            <div className="bf-mini-kpis"><div><span>Files monitored</span><strong>128</strong><small>Illustrative</small></div><div><span>Accepted records</span><strong>94.2%</strong><small>Illustrative</small></div></div>
            <div className="bf-mini-chart"><div className="bf-mini-chart-title"><strong>Processing activity</strong><span>Sample week</span></div><div className="bf-mini-bars">{[42,68,52,85,63,75,56,90,70,82,61,74].map((v,i)=><i key={i} style={{height:`${v}%`}}/>)}</div><div className="bf-mini-labels"><span>Mon</span><span>Wed</span><span>Fri</span><span>Sun</span></div></div>
            <div className="bf-mini-status"><CheckCircle2 size={19}/><div><strong>Workflow visibility</strong><small>Track progress, errors, and review items</small></div><ArrowRight size={17}/></div>
          </div>
          <div className="bf-float bf-float-top"><FileCheck2/><span><strong>Validation</strong><small>Rule-based checks</small></span></div>
          <div className="bf-float bf-float-bottom"><BrainCircuit/><span><strong>AI insights</strong><small>Human-reviewed signals</small></span></div>
        </div>
      </section>
      <div className="bf-principles"><span><CheckCircle2/> Structured validation</span><span><CheckCircle2/> Background processing</span><span><CheckCircle2/> Traceable resolution</span><span><CheckCircle2/> Explainable review signals</span></div>
      <section className="bf-section" id="platform"><Heading eyebrow="THE PLATFORM" title="A clearer path from raw files to usable records." description="Bring core data operations into one workflow, helping teams see what was received, what passed validation, and what needs attention."/>
        <div className="bf-platform-grid"><article className="bf-platform-card bf-platform-featured"><span className="bf-large-icon"><Workflow/></span><h3>One connected workflow</h3><p>Move from upload to validation, anomaly review, corrections, and monitoring without losing processing context.</p><a href="#workflow">Explore the workflow <ArrowRight size={16}/></a><div className="bf-flow-preview"><span>Upload</span><i/><span>Validate</span><i/><span>Review</span></div></article>
          <article className="bf-platform-card"><span className="bf-large-icon bf-blue"><Database/></span><h3>Structured data handling</h3><p>Organize accounts, transactions, payments, and exchange-rate records using defined schemas and business rules.</p></article>
          <article className="bf-platform-card"><span className="bf-large-icon bf-purple"><LockKeyhole/></span><h3>Designed for oversight</h3><p>Keep validation failures distinct from advisory anomaly signals, with review states and correction history.</p></article></div>
      </section>
      <section className="bf-section bf-features" id="features"><Heading eyebrow="CAPABILITIES" title="The tools for every step of data operations." description="A modular foundation for handling files, enforcing data quality, reviewing signals, and understanding performance."/><div className="bf-feature-grid">{features.map(({icon:Icon,title,text})=><article className="bf-feature-card" key={title}><span className="bf-feature-icon"><Icon/></span><h3>{title}</h3><p>{text}</p><span className="bf-feature-arrow"><ArrowRight size={17}/></span></article>)}</div></section>
      <section className="bf-section" id="workflow"><Heading eyebrow="HOW IT WORKS" title="Five steps. One traceable process." description="Each stage has a clear purpose, from receiving a file to understanding the final processing result."/><div className="bf-steps">{steps.map(([n,t,d],i)=><article className="bf-step" key={n}><div className="bf-step-top"><span>{n}</span>{i<steps.length-1&&<i/>}</div><h3>{t}</h3><p>{d}</p></article>)}</div></section>
      <section className="bf-analytics-section" id="analytics"><div className="bf-analytics-intro"><span className="bf-eyebrow">OPERATIONAL VISIBILITY</span><h2>Make processing performance easier to understand.</h2><p>Explore record outcomes, processing time, and status distribution. These charts use synthetic demonstration values; connect them to your FastAPI endpoints for live metrics.</p><a className="bf-text-link" href="/overview">View dashboard <ArrowRight size={17}/></a></div>
        <div className="bf-charts-grid">
          <article className="bf-chart-card bf-chart-wide"><div className="bf-chart-title"><div><h3>Record processing outcomes</h3><p>Illustrative records by day</p></div><span>DEMO DATA</span></div><div className="bf-chart-area"><ResponsiveContainer width="100%" height="100%"><BarChart data={outcomes} margin={{top:8,right:8,left:-18,bottom:0}}><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e9edf3"/><XAxis dataKey="day" axisLine={false} tickLine={false}/><YAxis axisLine={false} tickLine={false}/><Tooltip/><Legend/><Bar dataKey="accepted" name="Accepted" fill="#16a34a" radius={[5,5,0,0]}/><Bar dataKey="rejected" name="Rejected" fill="#f59e0b" radius={[5,5,0,0]}/></BarChart></ResponsiveContainer></div></article>
          <article className="bf-chart-card"><div className="bf-chart-title"><div><h3>Processing duration</h3><p>Illustrative average seconds</p></div><span>DEMO</span></div><div className="bf-chart-area"><ResponsiveContainer width="100%" height="100%"><LineChart data={durations} margin={{top:12,right:8,left:-18,bottom:0}}><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e9edf3"/><XAxis dataKey="day" axisLine={false} tickLine={false}/><YAxis axisLine={false} tickLine={false}/><Tooltip/><Line type="monotone" dataKey="seconds" name="Seconds" stroke="#0d9488" strokeWidth={3} dot={{r:3}}/></LineChart></ResponsiveContainer></div></article>
          <article className="bf-chart-card"><div className="bf-chart-title"><div><h3>Record status mix</h3><p>Illustrative share of records</p></div><span>DEMO</span></div><div className="bf-donut-layout"><div className="bf-donut"><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={statuses} dataKey="value" nameKey="name" innerRadius={52} outerRadius={76} paddingAngle={4}>{statuses.map(s=><Cell key={s.name} fill={s.color}/>)}</Pie><Tooltip/></PieChart></ResponsiveContainer></div><div className="bf-donut-legend">{statuses.map(s=><div key={s.name}><i style={{background:s.color}}/><span>{s.name}</span><strong>{s.value}%</strong></div>)}</div></div></article>
        </div>
      </section>
      <section className="bf-section bf-about" id="about"><div className="bf-about-copy"><span className="bf-eyebrow">ABOUT BANKFLOW AI</span><h2>Built around data quality, clarity, and responsible review.</h2><p>BankFlow AI is a hackathon project concept focused on improving the visibility and manageability of banking-data ingestion. It combines conventional validation with analytics and carefully scoped AI-assisted signals.</p><p>The goal is to help operators understand what happened to each file and record, where issues occurred, and which items may need human attention.</p><a className="bf-button bf-primary" href="/upload">Explore upload workflow <ArrowRight size={17}/></a></div><div className="bf-about-points"><div><CheckCircle2/><span><strong>Clear validation outcomes</strong><small>Separate hard validation errors from advisory anomaly signals.</small></span></div><div><CheckCircle2/><span><strong>Human-in-the-loop AI</strong><small>Use suggestions as review aids, not proof of wrongdoing.</small></span></div><div><CheckCircle2/><span><strong>Observable processing</strong><small>Track file states, batch progress, errors, and completion.</small></span></div></div></section>
      <section className="bf-section"><Heading eyebrow="TECHNOLOGY FOUNDATION" title="A practical, modular stack." description="Separate the user interface, API, background jobs, and persistent data."/><div className="bf-tech-grid">{[["React + TypeScript","Responsive web interface"],["FastAPI","Backend API and validation"],["PostgreSQL","Structured persistent records"],["Redis + Celery","Background task queue and workers"],["Pandas + scikit-learn","Data processing and ML experiments"],["Recharts","Operational visualizations"]].map(([name,desc])=><div className="bf-tech-card" key={name}><CheckCircle2/><span><strong>{name}</strong><small>{desc}</small></span></div>)}</div></section>
      <section className="bf-section bf-faq" id="faq"><Heading eyebrow="FAQ" title="Questions, answered." description="A few practical details about the platform concept and demo."/><div className="bf-faq-list">{faqs.map(([q,a],i)=><article className="bf-faq-item" key={q}><button onClick={()=>setOpenFaq(openFaq===i?null:i)} aria-expanded={openFaq===i}>{q}<ChevronDown size={19}/></button>{openFaq===i&&<p>{a}</p>}</article>)}</div></section>
      <section className="bf-final-cta"><span className="bf-eyebrow">READY TO EXPLORE?</span><h2>Bring more clarity to every file.</h2><p>Explore the demo workflow and see how ingestion, validation, and review fit together.</p><a className="bf-button bf-light" href="/upload">Open the platform <ArrowRight size={18}/></a></section>
    </main>
    <footer className="bf-footer"><div className="bf-footer-main"><a className="bf-brand" href="#home"><span className="bf-brand-mark"><Database/></span><span><strong>BankFlow AI</strong><small>Process Faster. Monitor Smarter.</small></span></a><p>A hackathon project concept for banking-data ingestion, validation, and operational visibility.</p><div className="bf-footer-links"><a href="#platform">Platform</a><a href="#features">Features</a><a href="#analytics">Analytics</a><a href="#about">About</a><a href="#faq">FAQ</a></div></div><div className="bf-footer-bottom"><span>© {new Date().getFullYear()} BankFlow AI · Hackathon project</span><span>Demo charts use synthetic illustrative data.</span></div></footer>
  </div>;
}

