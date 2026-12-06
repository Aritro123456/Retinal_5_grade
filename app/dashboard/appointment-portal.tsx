'use client';

import { useEffect, useState } from 'react';
import { ArrowLeft, CalendarDays, Clock3, Eye, Video } from 'lucide-react';
import { homeUrl } from '../../lib/site-paths';
import './consultations.css';

export type Account = { email: string; role: 'patient' | 'doctor' };
type Appointment = {
 reference: string; doctor: string; patient?: string; slot: string; opens: string;
 state: 'waiting' | 'open' | 'closed'; url?: string; demo?: boolean;
};

const time = new Intl.DateTimeFormat(undefined, {
 dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata',
});

export default function AppointmentPortal({ account, doctorPortal, onBack }: {
 account?: Account | null; doctorPortal: boolean; onBack: () => void;
}) {
 const [items, setItems] = useState<Appointment[]>();
 const [error, setError] = useState('');
 const authorized = account?.role === (doctorPortal ? 'doctor' : 'patient');

 useEffect(() => {
  if (!authorized) return;
  const controller = new AbortController();
  async function load() {
   try {
    const response = await fetch('/api/consultations/appointments', { cache: 'no-store', signal: controller.signal });
    if (!response.ok) throw Error(response.status === 401 ? 'Your session has expired. Sign in again.' : 'Appointments are temporarily unavailable.');
    setItems(await response.json() as Appointment[]);
    setError('');
   } catch (failure) {
    if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : 'Appointments are temporarily unavailable.');
   }
  }
  void load();
  const refresh = window.setInterval(() => void load(), 15000);
  return () => { controller.abort(); window.clearInterval(refresh); };
 }, [authorized]);

 async function signOut() {
  try {
   const response = await fetch('/auth/logout', {method: 'POST'});
   if (!response.ok) throw Error();
   window.location.assign('/login/');
  } catch { setError('Could not sign out. Please try again.'); }
 }

 return (
  <div className="consult-page">
   <header className="consult-header">
    <a className="consult-brand" href={homeUrl}><span><Eye size={21} aria-hidden="true"/></span>RetinaReview</a>
    {authorized && <button type="button" className="consult-back" onClick={() => void signOut()}>Sign out</button>}
   </header>
   <main className="consult-main">
    <div className="consult-intro">
     <h1>{doctorPortal ? 'Doctor portal' : 'Patient portal'}</h1>
     <p>{doctorPortal ? 'View your patient appointments and join each consultation.' : 'View your booked consultations and join your video appointments.'}</p>
    </div>
    <section className="consult-card portal-appointments" aria-label={doctorPortal ? 'Patient appointments' : 'My appointments'}>
     <span className="consult-icon"><CalendarDays size={22} aria-hidden="true"/></span>
     <h2>{doctorPortal ? 'Patient appointments' : 'My appointments'}</h2>
     {account === undefined && <p role="status">Checking your session…</p>}
     {account !== undefined && !authorized && <a className="primary" href="/login/">Sign in</a>}
     {authorized && !items && !error && <p role="status">Loading appointments…</p>}
     {authorized && items?.length === 0 && <p>{doctorPortal ? 'No patients have booked with you yet.' : 'You have no booked consultations yet.'}</p>}
     {authorized && items?.map(item => (
      <article className="portal-appointment" key={item.reference}>
       <div><h3>{doctorPortal ? item.patient : item.doctor}</h3>
        <p><CalendarDays size={16} aria-hidden="true"/> Appointment · {time.format(new Date(item.slot))} IST</p>
        <p><Clock3 size={16} aria-hidden="true"/> {item.demo ? 'Demo room available now' : `Join from ${time.format(new Date(item.opens))} IST`}</p>
       </div>
       <div className="portal-appointment-actions">
        {item.state === 'open' && item.url && <a className="primary" href={item.url} target="_blank" rel="noreferrer"><Video size={16} aria-hidden="true"/> Join video call</a>}
        {item.state !== 'open' && <span>{item.state === 'closed' ? 'Ended' : 'Scheduled'}</span>}
       </div>
      </article>
     ))}
     {error && <p role="alert" className="consult-error">{error}</p>}
     {!doctorPortal && <div className="portal-nav">
      <button type="button" className="consult-back" onClick={onBack}><ArrowLeft size={16} aria-hidden="true"/> Back to booking</button>
      <a className="consult-back" href="/dashboard/">Check a retinal image</a>
     </div>}
    </section>
   </main>
  </div>
 );
}
