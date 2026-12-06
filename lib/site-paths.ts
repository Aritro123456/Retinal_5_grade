declare const __PAGES_BASE__: string;
const base = typeof __PAGES_BASE__ === 'string' ? __PAGES_BASE__ : '';
export const isPagesPreview = base !== '';
export const localSetupUrl = 'https://github.com/Aritro123456/Retinal_5_grade/blob/main/docs/LOCAL-SETUP.md';
export const homeUrl = `${base}/`;
export const dashboardUrl = `${base}/dashboard/`;
