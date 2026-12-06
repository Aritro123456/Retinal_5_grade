'use client';

import { useEffect, useRef, useState } from 'react';
import { ArrowDown, ArrowRight, ArrowUpRight, Eye, Menu, Pause, Play, ShieldCheck, X } from 'lucide-react';
import './landing.css';
import { homeUrl, dashboardUrl, isPagesPreview, localSetupUrl } from '../lib/site-paths';

const media = {
 hero: 'ophthalmology-exam',
 feature: 'clinical-eye-exam',
 vision: 'vision-assessment',
 research: 'ophthalmic-equipment',
 review: 'optometry-visit',
};

export default function Landing() {
 const root = useRef<HTMLDivElement>(null);
 const [menu, setMenu] = useState(false);
 const [motion, setMotion] = useState(false);
 useEffect(() => {
  const preference = window.matchMedia('(prefers-reduced-motion: reduce)');
  const sync = () => setMotion(!preference.matches);
  sync(); preference.addEventListener('change', sync);
  return () => preference.removeEventListener('change', sync);
 }, []);
 useEffect(() => {
  const videos = root.current?.querySelectorAll('video');
  if (!motion) { videos?.forEach(video => video.pause()); return; }
  const observer = new IntersectionObserver(entries => entries.forEach(entry => {
   const target = entry.target as HTMLVideoElement;
   if (entry.isIntersecting) void target.play().catch(() => {});
   else target.pause();
  }), {threshold: 0.01});
  videos?.forEach(video => observer.observe(video));
  return () => { observer.disconnect(); videos?.forEach(video => video.pause()); };
 }, [motion]);
 useEffect(() => {
  const close = (e: KeyboardEvent) => { if (e.key === 'Escape') setMenu(false); };
  window.addEventListener('keydown',close);
  return () => window.removeEventListener('keydown',close);
 }, []);
 function video(clip: string, hero = false) {
  const path = `${homeUrl}media/${clip}`;
  return <video className={hero ? 'landing-video hero-video' : 'landing-video'} src={`${path}.mp4`} poster={`${path}.jpg`} muted loop playsInline preload={hero && motion ? 'auto' : 'none'} aria-hidden="true"/>;
 }
 return <div ref={root} className="landing">
  <a className="skip" href="#landing-content">Skip to content</a>
  <section className="landing-hero">
   {video(media.hero, true)}<div className="hero-shade"/>
   <header className="landing-header liquid-glass">
    <a className="landing-brand" href={homeUrl} aria-label="RetinaReview home"><Eye size={25} strokeWidth={1.4}/><span>retina<span>review</span></span></a>
    <nav className="landing-nav" aria-label="Landing page"><a href="#approach">Retinal imaging</a><a href="#workflow">Image grading</a><a href="#research">Research</a></nav>
    <a href={dashboardUrl} className="nav-launch liquid-glass">Open workspace <ArrowUpRight size={15}/></a>
    <button className="mobile-menu-button" aria-label={menu ? 'Close navigation' : 'Open navigation'} aria-expanded={menu} aria-controls="mobile-navigation" onClick={() => setMenu(!menu)}>{menu ? <X/> : <Menu/>}</button>
   </header>
   {menu && <nav id="mobile-navigation" className="mobile-navigation liquid-glass" aria-label="Mobile navigation">{[['Retinal imaging','#approach'],['Image grading','#workflow'],['Research','#research'],['Open workspace',dashboardUrl]].map(([label,url]) => <a key={url} href={url} onClick={() => setMenu(false)}>{label}<ArrowUpRight size={16}/></a>)}</nav>}
   <div id="landing-content" className="hero-copy">
    <span className="hero-label"><span/> RETINAL IMAGING · EYE CARE RESEARCH</span>
    <h1>A closer look<br/>at the <em>retina.</em></h1>
    <p>Upload a fundus photograph for an estimated<br className="hero-copy-break"/> diabetic retinopathy grade from 0 to 4.</p>
    <a className="hero-cta liquid-glass" href={dashboardUrl}><span>Review a retinal image</span><span className="cta-disc"><ArrowRight size={22}/></span></a>
    <span className="hero-disclaimer"><ShieldCheck size={14}/> For research use. Results require professional review.</span>
   </div>
   <div className="hero-bottom"><span>EYE EXAMINATION</span><a className="scroll-cue liquid-glass" href="#approach" aria-label="Explore retinal imaging"><ArrowDown size={19}/></a><button className="motion-control liquid-glass" onClick={() => setMotion(!motion)} aria-label={motion ? 'Pause ambient videos' : 'Play ambient videos'}>{motion ? <Pause size={14}/> : <Play size={14}/>}<span>{motion ? 'Pause motion' : 'Play motion'}</span></button></div>
  </section>
  <section id="approach" className="landing-section about-section">
   <span className="section-label">01 / RETINAL IMAGING</span>
   <h2>What a fundus photograph <em>shows.</em></h2>
   <p className="section-intro">A fundus photograph captures the retina, optic disc, and blood vessels at the back of the eye. Clinicians use these images to document retinal changes and compare findings over time.</p>
  </section>
  <section className="landing-section featured-section" aria-label="Eye care and retinal imaging">
   <div className="featured-film">{video(media.feature)}<div className="film-shade"/><div className="film-content"><div className="film-card liquid-glass"><span className="section-label">EYE EXAMINATIONS</span><p>Retinal photography documents the back of the eye.<br/>An eye examination gives those images clinical context.</p></div><a href={dashboardUrl} className="glass-link liquid-glass">Explore the workspace <ArrowUpRight size={18}/></a></div></div>
  </section>
  <section id="workflow" className="landing-section vision-section"><div className="section-heading"><h2>Diabetic retinopathy <em>grading.</em></h2><span className="section-label">02 / IMAGE GRADING</span></div><div className="vision-grid"><div className="vision-film">{video(media.vision)}<div className="film-shade"/><span className="film-caption">SLIT-LAMP EXAMINATION</span></div><div className="vision-copy"><article><span className="section-label">01 — UPLOAD A FUNDUS PHOTO</span><h3>See the estimated grade.</h3><p>Choose a JPEG or PNG fundus photograph. The APTOS-trained model estimates a grade from 0 (no diabetic retinopathy) to 4 (proliferative diabetic retinopathy).</p></article><article><span className="section-label">02 — REVIEW AND DOCUMENT</span><h3>Review the original image.</h3><p>Review the estimate with an eye care professional. {isPagesPreview ? 'Run RetinaReview locally to try image grading and booking.' : 'Use the dashboard to book a video consultation.'}</p></article><a className="text-link" href={dashboardUrl}>Open image grading <ArrowRight size={17}/></a></div></div></section>
  <section id="research" className="landing-section capabilities-section"><div className="section-heading"><h2>Retinal imaging <em>research.</em></h2><span className="section-label">03 / MODELS AND EVALUATION</span></div><div className="capability-grid"><article className="capability-card liquid-glass"><div className="card-film">{video(media.research)}</div><div className="capability-body"><span className="section-label">MODEL EVALUATION</span><h3>Compare model performance.</h3><p>Import labeled predictions to compare model performance and inspect grading errors on retinal imaging datasets such as APTOS and IDRiD.</p><a className="text-link" href="https://github.com/Aritro123456/Retinal_5_grade" target="_blank" rel="noreferrer">View project on GitHub <ArrowUpRight size={17}/></a></div></article><article className="capability-card liquid-glass"><div className="card-film">{video(media.review)}</div><div className="capability-body"><span className="section-label">ONLINE CONSULTATION</span><h3>Speak with an eye specialist.</h3><p>Choose an available appointment and share a private link for the video visit.</p><a className="text-link" href={isPagesPreview ? localSetupUrl : `${dashboardUrl}#consultations`}>{isPagesPreview ? 'View local setup' : 'Book a consultation'} <ArrowUpRight size={17}/></a></div></article></div></section>
  <section className="landing-section closing-section"><span className="section-label">RETINAL IMAGE REVIEW</span><h2>Ready to review <em>a fundus image?</em></h2><a className="hero-cta liquid-glass" href={dashboardUrl}><span>Open RetinaReview</span><span className="cta-disc"><ArrowRight size={22}/></span></a><p>Research prototype. An eye care professional should interpret the results.</p></section>
  <footer className="landing-footer"><a className="landing-brand" href={homeUrl}><Eye size={24}/><span>retina<span>review</span></span></a><a href="https://www.pexels.com/video/a-doctor-checking-the-eyes-of-her-patient-5995554/" target="_blank" rel="noreferrer">Eye exam footage by Pavel Danilyuk <ArrowUpRight size={14}/></a><a href={dashboardUrl}>Workspace <ArrowUpRight size={14}/></a></footer>
 </div>;
}



