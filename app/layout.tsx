import type { Metadata } from 'next';
import './globals.css';
export const metadata: Metadata = { title: 'RetinaReview — Retinal Imaging and Diabetic Retinopathy', description: 'Review fundus photographs and explore diabetic retinopathy grading for research.' };
export default function RootLayout({children}: Readonly<{children: React.ReactNode}>) {return <html lang="en"><body>{children}</body></html>;}

