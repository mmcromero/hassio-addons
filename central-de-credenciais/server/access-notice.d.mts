export const accessNoticeCss: string;
export function accessNoticeMarkup(mode: "startup" | "http" | "denied", heading?: "h1" | "h2"): string;
export function withStartupAccessNotice(html: string): string;
