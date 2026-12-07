export const COLORS = ['#6ea8fe', '#e0b04a', '#5fbf7f', '#c792ea', '#e06c6c', '#4fd1c5', '#f78c6c', '#a3be8c', '#82aaff', '#ffcb6b', '#c3e88d', '#f07178'];

export function ago(iso: string | null | undefined): string {
  if (!iso) return 'never';
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 90) return 'just now';
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 129600) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}

export function dur(ms: number): string {
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s`;
}

export const SCHEDULES: [string, string][] = [['weekly', 'Weekly'], ['monthly', 'Monthly'], ['quarterly', 'Quarterly']];
export const shortName = (label: string) => label.split(',')[0];
