'use client';
import { useEffect, useRef, useState } from 'react';
import { Activity, LoaderCircle } from 'lucide-react';
import { apiBase } from '../../lib/diabetes-api';
import { parseRetiZero } from '../../lib/retizero';
import type { RetiZeroResult } from '../../lib/retizero';
declare const __API_URL__:string;
const drLabels = ['No diabetic retinopathy', 'Mild diabetic retinopathy', 'Moderate diabetic retinopathy', 'Severe diabetic retinopathy', 'Proliferative diabetic retinopathy'];

export default function RetiZeroPanel({image,hash,savedResult,onResult,onError,simple=false,savedGrade,onGrade}:{image?:string;hash?:string;savedResult?:RetiZeroResult;onResult?:(result:RetiZeroResult)=>void;onError?:(message:string)=>void;simple?:boolean;savedGrade?:number;onGrade?:(grade:number)=>void}) {
 const [url,setUrl]=useState(''),[busy,setBusy]=useState(false),[message,setMessage]=useState(savedResult?'Image processed.':'Open an image to start Model_Retina analysis.'),[result,setResult]=useState<RetiZeroResult|null>(savedResult??null);
 const [grade, setGrade] = useState<number | null>(savedGrade ?? null);
 const [gradeFailed, setGradeFailed] = useState(false);
 const request=useRef<AbortController|null>(null);
 const lastAutoImage=useRef<string|null>(savedGrade !== undefined || savedResult?.imageSha256 === hash ? hash ?? null : null);
 useEffect(()=>{setUrl(location.port==='3000'&&['localhost','127.0.0.1'].includes(location.hostname)?'http://127.0.0.1:8000':typeof __API_URL__==='string'&&__API_URL__?__API_URL__:'/api');return()=>request.current?.abort();},[]);
 async function run(predict:boolean){
  request.current?.abort();const controller=new AbortController();request.current=controller;setBusy(true);setResult(null);
  if (simple) { setGradeFailed(false); setGrade(null); }
  try{
   const base=apiBase(url);const signal=AbortSignal.any([controller.signal,AbortSignal.timeout(predict?120000:15000)]);
   const body=predict&&image?await(await fetch(image,{signal})).blob():undefined;
   const endpoint = simple ? '/predict/dr' : predict ? '/predict/image' : '/retizero/health';
   const response=await fetch(base+endpoint,{method:predict?'POST':'GET',...(body?{body,headers:{'Content-Type':body.type}}:{}),signal,credentials:'same-origin',cache:'no-store'});
   if(!response.ok)throw Error(response.status===503?'Model_Retina is unavailable. Install the official checkpoint and runtime on the backend.':response.status===422?'The API rejected this image. Use a valid JPEG or PNG.':response.status===413?'Image exceeds 10 MB.':`API request failed (HTTP ${response.status}).`);
   const data=await response.json();if(controller.signal.aborted)return;
   if (simple) {
    const nextGrade = data && typeof data === 'object' && 'grade' in data ? data.grade : null;
    if (typeof nextGrade !== 'number' || !Number.isInteger(nextGrade) || nextGrade < 0 || nextGrade >= drLabels.length) throw Error('Invalid diabetic retinopathy grade.');
    setGrade(nextGrade);
    onGrade?.(nextGrade);
   }
   else if(predict){const parsed=parseRetiZero(data,hash??'');setResult(parsed);onResult?.(parsed);setMessage('Image processed.');}
   else{if(!data||typeof data!=='object'||!('status' in data)||data.status!=='ok'||!('model_ready' in data)||typeof data.model_ready!=='boolean')throw Error('Unexpected Model_Retina health response.');setMessage(data.model_ready?'Model_Retina ready.':'API connected; Model_Retina weights/runtime are not loaded.');}
  }catch(error){if(!controller.signal.aborted){const detail=error instanceof Error?error.message:'Unable to reach the API. Check HTTPS and CORS.';setMessage(detail);if(simple)setGradeFailed(true);else if(predict)onError?.(detail);}}
  finally{if(!controller.signal.aborted)setBusy(false);}
 }
 useEffect(()=>{if(image&&hash&&url&&lastAutoImage.current!==hash){lastAutoImage.current=hash;void run(true);}},[image,hash,url]);
 const topDisease=result?.scores.reduce((top,score)=>!top||score.score>top.score?score:top,null as RetiZeroResult['scores'][number]|null)?.label;
 if (simple) {
  return (
   <section className="simple-card simple-result" aria-labelledby="image-result">
    <header className="simple-card-header">
     <span className="consult-icon"><Activity size={21} aria-hidden="true"/></span>
     <h2 id="image-result">Diabetic retinopathy estimate</h2>
    </header>
    <div className={grade !== null ? 'simple-result-body has-grade' : 'simple-result-body'} role="status">
     {grade !== null ? (
      <>
       <p className="simple-grade-label">Estimated grade {grade} of 4</p>
       <strong>{drLabels[grade]}</strong>
       <div className="simple-grade-scale" aria-hidden="true">
        {drLabels.map((label, index) => <span key={label} data-selected={index === grade}>{index}</span>)}
       </div>
       <p>{grade === 0 ? 'This result cannot rule out diabetic retinopathy or other eye conditions.' : 'An eye care professional can confirm the grade.'}</p>
      </>
     ) : image && !gradeFailed ? <p className="simple-result-status"><LoaderCircle size={19} aria-hidden="true"/> Analyzing your image…</p>
      : <p>{gradeFailed ? 'We couldn’t grade this image. Try again or choose another image.' : 'The estimated grade will appear here after you upload an image.'}</p>}
    </div>
    {gradeFailed && <button type="button" className="secondary" onClick={() => void run(true)}>Try again</button>}
   </section>
  );
 }
 return <section className="panel feature-panel"><span className="eyebrow">MODEL_RETINA · IMAGE PREDICTION</span><h2>Retinal disease prediction</h2><p className="feature-description">Opening an image automatically sends it to Model_Retina.</p><label className="field">Backend URL<input type="url" placeholder="https://your-api.example.com" value={url} onChange={e=>{request.current?.abort();setBusy(false);setResult(null);setUrl(e.target.value);setMessage('Check the new API connection, then run the image again.');}}/></label><button className="secondary" disabled={busy||!url.trim()} onClick={()=>void run(false)}>Check Model_Retina connection</button><p role="status">{busy?'Analyzing image…':message}</p><p className="sample-note">The selected image is sent to {url||'the configured backend'} when opened. The API processes it in memory. Only open images you are permitted to share.</p><button className="primary" disabled={busy||!image||!hash||!url.trim()} onClick={()=>void run(true)}>Run image again</button>{!image&&<p>Open a JPEG or PNG in the workspace first.</p>}{topDisease&&<div className="prediction-result"><p>{topDisease}</p></div>}</section>;
}
