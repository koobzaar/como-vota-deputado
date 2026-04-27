"use client";

type PaginationProps = {
  page: number;
  size: number;
  total: number;
  onPage: (page: number) => void;
};

export function Pagination({ page, size, total, onPage }: PaginationProps) {
  const pageCount = Math.max(1, Math.ceil(total / size));
  return (
    <div className="flex items-center gap-3 py-4" data-testid="pagination">
      <button
        className="rounded border border-slate-300 bg-white px-3 py-1 disabled:opacity-40"
        disabled={page <= 1}
        onClick={() => onPage(page - 1)}
        type="button"
      >
        Previous
      </button>
      <span>
        Page {page} of {pageCount} ({total} total)
      </span>
      <button
        className="rounded border border-slate-300 bg-white px-3 py-1 disabled:opacity-40"
        disabled={page >= pageCount}
        onClick={() => onPage(page + 1)}
        type="button"
      >
        Next
      </button>
    </div>
  );
}
