export const accessNoticeCss: string;
export function accessNoticeMarkup(mode: "startup" | "http" | "denied", heading?: "h1" | "h2", url?: string): string;
export function httpsPanelUrl(value: unknown): string;
export function withHttpsAction(html: string, url: string): string;
export function withStartupAccessNotice(html: string): string;
