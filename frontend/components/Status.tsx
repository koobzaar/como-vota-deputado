export function LoadingMessage({ label = "Loading..." }: { label?: string }) {
  return (
    <div className="rounded border border-slate-300 bg-white p-4" data-testid="loading">
      {label}
    </div>
  );
}

export function ErrorMessage({ message }: { message: string }) {
  return (
    <div className="rounded border border-red-300 bg-red-50 p-4 text-red-800" data-testid="error">
      {message}
    </div>
  );
}

export function EmptyState({ message }: { message: string }) {
  return (
    <div className="rounded border border-slate-300 bg-white p-4 text-slate-600" data-testid="empty">
      {message}
    </div>
  );
}
