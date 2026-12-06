'use client';

import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { ArrowLeft, ArrowUpRight, CalendarDays, Clock3, Copy, Eye, Globe2, ShieldCheck, Video } from 'lucide-react';
import { homeUrl } from '../../lib/site-paths';
import type { Account } from './appointment-portal';
import './consultations.css';

type Doctor = { id: string; name: string; focus: string; slots: string[] };
type Schedule = { doctors: Doctor[]; demo: boolean; minutes: number };
type Booking = { slot: string; reference: string; doctor: string };
type Room = { slot: string; doctor: string } & (
 { state: 'waiting'; opens: string } | { state: 'closed' } | { state: 'open'; url: string; demo: boolean }
);

const appointmentTime = new Intl.DateTimeFormat(undefined, {
 dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata',
});
const appointmentDay = new Intl.DateTimeFormat(undefined, {
 weekday: 'short', month: 'short', day: 'numeric', timeZone: 'Asia/Kolkata',
});
const slotTime = new Intl.DateTimeFormat(undefined, {
 hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata',
});
const scheduleUrl = '/api/consultations';

async function request<T>(path: string, body?: object): Promise<T> {
 const response = await fetch(scheduleUrl + path, {
  cache: 'no-store',
  ...(body && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
 });
 if (!response.ok) {
  const error: unknown = await response.json().catch(() => null);
  const detail = error && typeof error === 'object' && 'detail' in error ? error.detail : null;
  throw new Error(typeof detail === 'string' ? detail : 'Appointments are temporarily unavailable.');
 }
 return await response.json() as T;
}

export function appointmentReference() {
 return /^#consultation=([0-9a-f]{32})$/.exec(window.location.hash)?.[1] ?? '';
}

export default function Consultations({ onBack, onAppointments, account }: {
 onBack: () => void; onAppointments: () => void; account?: Account | null;
}) {
 const [schedule, setSchedule] = useState<Schedule>();
 const [slot, setSlot] = useState('');
 const [day, setDay] = useState('');
 const [doctorId, setDoctorId] = useState('');
 const [booking, setBooking] = useState<Booking>();
 const [reference, setReference] = useState('');
 const [room, setRoom] = useState<Room>();
 const [status, setStatus] = useState('');
 const [error, setError] = useState('');
 const [busy, setBusy] = useState(false);

 useEffect(() => {
  const code = appointmentReference();
  if (code) {
   setReference(code);
   void checkRoom(code);
  }
  let active = true;
  request<Schedule>('/slots').then(value => { if (active) setSchedule(value); })
   .catch(() => { if (active && !code) setError('Appointments are temporarily unavailable. Please reload to try again.'); });
  return () => { active = false; };
 }, []);

 async function checkRoom(code: string) {
  setBusy(true);
  setError('');
  try { setRoom(await request<Room>('/room', { reference: code })); }
  catch (failure) { setError(failure instanceof Error ? failure.message : 'Could not open the appointment.'); }
  finally { setBusy(false); }
 }

 async function reserve(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  if (account?.role !== 'patient') return;
  setBusy(true);
  setError('');
  try {
   const confirmation = await request<Booking>('/reserve', { slot, doctor_id: selectedDoctor?.id });
   setBooking(confirmation);
   setReference(confirmation.reference);
   window.history.replaceState(null, '', `#consultation=${confirmation.reference}`);
   await checkRoom(confirmation.reference);
  } catch (failure) {
   setError(failure instanceof Error ? failure.message : 'Could not book the appointment.');
   try { setSchedule(await request<Schedule>('/slots')); setSlot(''); } catch { /* Keep the booking error visible. */ }
  } finally { setBusy(false); }
 }

 async function copyLink() {
  try {
   await navigator.clipboard.writeText(window.location.href);
   setStatus('Appointment link copied.');
  } catch {
   setStatus('Copy the appointment link from your browser’s address bar.');
  }
 }

 const bookedTime = room?.slot ?? booking?.slot;
 const bookedDoctor = room?.doctor ?? booking?.doctor;
 const showBooking = Boolean(reference);
 const selectedDoctor = schedule?.doctors.find(doctor => doctor.id === doctorId) ?? schedule?.doctors[0];
 const days = new Map<string, string[]>();
 for (const time of selectedDoctor?.slots ?? []) {
  const label = appointmentDay.format(new Date(time));
  days.set(label, [...(days.get(label) ?? []), time]);
 }
 const selectedDay = days.has(day) ? day : (days.keys().next().value ?? '');
 const times = days.get(selectedDay) ?? [];
 const selectedTime = times.includes(slot) ? slot : '';
 const loginUrl = '/login/?return=' + encodeURIComponent(reference ? `#consultation=${reference}` : '#consultations');
 return (
  <div className="consult-page">
   <header className="consult-header">
    <a className="consult-brand" href={homeUrl}><span><Eye size={21} aria-hidden="true"/></span>RetinaReview</a>
    <nav className="portal-nav" aria-label="Appointments">
     {!account && <a className="consult-back" href={loginUrl}>Sign in</a>}
     <button type="button" className="consult-back" onClick={onBack}><ArrowLeft size={16} aria-hidden="true"/> Back to image check</button>
     {account && <button type="button" className="consult-back" onClick={onAppointments}>My appointments</button>}
    </nav>
   </header>
   <main className="consult-main">
    <div className="consult-intro">
    <h1>{showBooking ? 'Online eye consultation' : 'Book an eye consultation'}</h1>
    <p>{showBooking ? 'Share the appointment link directly with the person you’re meeting.' : 'Choose a time for a video visit with an eye care specialist.'}</p>
    </div>
    <div className="consult-layout">
    <aside className="consult-summary" aria-label="Visit summary">
     <img src={`${homeUrl}media/ophthalmic-equipment.jpg`} alt="Eye care specialist at an examination station"/>
     <div className="consult-summary-body">
      <h2>{showBooking ? bookedDoctor ?? 'Eye consultation' : 'Choose a doctor'}</h2>
      {!showBooking && schedule && <fieldset className="consult-doctors" disabled={busy}>
       <legend className="sr-only">Available doctors</legend>
       {schedule.doctors.map(doctor => (
        <label key={doctor.id}>
         <input type="radio" name="consultation-doctor" checked={selectedDoctor?.id === doctor.id} onChange={() => {
          setDoctorId(doctor.id);
          setSlot('');
          setDay('');
         }}/>
         <span><strong>{doctor.name}</strong><small>{doctor.focus}</small></span>
        </label>
       ))}
      </fieldset>}
      <ul>
       <li><Video size={17} aria-hidden="true"/> Online video visit</li>
       <li><Clock3 size={17} aria-hidden="true"/> {schedule?.minutes ?? 30} minutes</li>
       <li><Globe2 size={17} aria-hidden="true"/> India Standard Time</li>
      </ul>
      {schedule?.demo && !showBooking && <p className="consult-demo">These doctor profiles and schedules are fictional and available for demo bookings.</p>}
     </div>
    </aside>
    <section className="consult-card" aria-label={showBooking ? 'Your appointment' : 'Appointment booking'}>
     {showBooking ? (
      <>
       <span className="consult-icon"><Video size={22} aria-hidden="true"/></span>
       <h2>{bookedTime ? 'Your appointment' : 'Appointment details'}</h2>
       {bookedTime && <p className="consult-selection"><CalendarDays size={18} aria-hidden="true"/>{appointmentTime.format(new Date(bookedTime))} IST</p>}
       {room?.state === 'waiting' && <p>The video room opens at {appointmentTime.format(new Date(room.opens))} IST.</p>}
       {room?.state === 'closed' && <p>This appointment has ended.</p>}
       {room?.state === 'open' && room.demo && <p className="consult-demo">Demo call available now. A clinician has not been assigned.</p>}
       {bookedTime && <div className="consult-actions">
        <button type="button" className="secondary" onClick={() => void copyLink()}><Copy size={16} aria-hidden="true"/> Copy appointment link</button>
        {room?.state === 'open'
         ? <a className="primary" href={room.url} target="_blank" rel="noreferrer"><Video size={17} aria-hidden="true"/> Join video call <ArrowUpRight size={15} aria-hidden="true"/></a>
         : room?.state !== 'closed' && <button type="button" className="primary" disabled={busy} onClick={() => void checkRoom(reference)}>Check video room</button>}
       </div>}
       {status && <p role="status">{status}</p>}
       {error && !bookedTime && (account
        ? <button type="button" className="secondary" disabled={busy} onClick={() => void checkRoom(reference)}>Try again</button>
        : <a className="primary" href={loginUrl}>Patient sign in</a>)}
       <button type="button" className="consult-text-button" disabled={busy} onClick={() => {
        setBooking(undefined);
        setRoom(undefined);
        setReference('');
        setError('');
        setStatus('');
        setSlot('');
        setDay('');
        window.history.replaceState(null, '', window.location.pathname + window.location.search);
        void request<Schedule>('/slots').then(setSchedule).catch(() => setError('Appointments are temporarily unavailable.'));
       }}>Book another appointment</button>
      </>
     ) : (
      <>
       <span className="consult-icon"><CalendarDays size={22} aria-hidden="true"/></span>
       <h2>Choose a date and time</h2>
       {!schedule && !error && <p role="status">Loading available times…</p>}
       {selectedDoctor && (selectedDoctor.slots.length ? <form onSubmit={reserve}>
        <label htmlFor="appointment-day">Appointment date</label>
        <select id="appointment-day" value={selectedDay} disabled={busy} onChange={event => { setDay(event.target.value); setSlot(''); }}>
         {[...days.keys()].map(date => <option key={date} value={date}>{date}</option>)}
        </select>
        <fieldset className="consult-times" disabled={busy}>
         <legend>Available times <span>IST</span></legend>
         <div>{times.map(time => (
          <label className="consult-slot" key={time}>
           <input type="radio" name="appointment-time" value={time} checked={selectedTime === time} onChange={() => setSlot(time)}/>
           <span>{slotTime.format(new Date(time))}</span>
          </label>
         ))}</div>
        </fieldset>
        <div className="consult-confirm">
         <p>{selectedTime ? `${appointmentTime.format(new Date(selectedTime))} IST` : 'Select a time to continue.'}</p>
         {account?.role === 'patient'
          ? <button className="primary" disabled={busy || !selectedTime}>{busy ? 'Booking…' : 'Confirm appointment'}</button>
          : <a className="primary" href={loginUrl}>Sign in to book</a>}
        </div>
       </form> : <p>No appointments are available for this doctor right now.</p>)}
      </>
     )}
     {busy && showBooking && <p role="status">Checking your appointment…</p>}
     {error && <p role="alert" className="consult-error">{error}</p>}
    </section>
    </div>
    <p className="consult-footnote"><ShieldCheck size={17} aria-hidden="true"/> Your retinal images and grading results stay separate from your booking. Video opens in a separate service.</p>
   </main>
  </div>
 );
}
