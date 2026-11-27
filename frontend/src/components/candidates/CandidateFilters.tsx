import type { ReactNode } from 'react';
import { Search, SlidersHorizontal, X } from 'lucide-react';
import { Select } from '../ui';
import { cn } from '../../lib/utils';
import { stageLabel } from '../../lib/stages';
import type { PipelineStage } from '../../types';

interface CandidateFiltersProps {
  searchQuery: string;
  onSearchChange: (value: string) => void;
  stageFilter: PipelineStage | '';
  onStageChange: (value: PipelineStage | '') => void;
  stages: PipelineStage[];
  action?: ReactNode;
}

export function CandidateFilters({
  searchQuery,
  onSearchChange,
  stageFilter,
  onStageChange,
  stages,
  action,
}: CandidateFiltersProps) {
  return (
    <div className="flex flex-col items-center justify-center gap-2.5 px-1 pt-1 sm:flex-row">
      <div className="group flex w-full max-w-3xl flex-col gap-1.5 rounded-2xl border border-red-300/80 bg-white p-1.5 shadow-sm transition-colors duration-200 hover:border-red-400 focus-within:border-red-500 sm:flex-row sm:items-center sm:gap-1">
        <div className="relative flex min-w-0 flex-1 items-center">
          <label htmlFor="candidate-search" className="sr-only">
            Search candidates
          </label>
          <Search
            className="pointer-events-none absolute left-3 h-4 w-4 text-red-400 transition-colors group-focus-within:text-red-600"
            aria-hidden="true"
          />
          <input
            id="candidate-search"
            type="text"
            inputMode="search"
            value={searchQuery}
            onChange={(event) => onSearchChange(event.target.value)}
            placeholder="Search by name, candidate ID, phone, email, or position..."
            aria-describedby="candidate-search-help"
            className="h-10 w-full rounded-xl bg-transparent pl-9 pr-8 text-sm font-semibold text-slate-900 placeholder:font-medium placeholder:text-slate-400 focus:outline-none focus-visible:outline-none"
          />
          <span id="candidate-search-help" className="sr-only">
            Search by name, candidate ID, phone, email, or position
          </span>
          {searchQuery && (
            <button
              type="button"
              aria-label="Clear candidate search"
              onClick={() => onSearchChange('')}
              className="absolute right-2 rounded-full p-1 text-slate-400 transition-colors hover:bg-red-50 hover:text-red-600 focus:outline-none cursor-pointer"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
        </div>

        <div className="hidden h-6 w-px shrink-0 bg-red-100 sm:block mx-0.5" aria-hidden="true" />

        <div className="relative w-full shrink-0 sm:w-52">
          <label htmlFor="candidate-stage-filter" className="sr-only">
            Pipeline stage
          </label>
          <SlidersHorizontal
            className={cn(
              'pointer-events-none absolute left-3 top-1/2 z-10 h-3.5 w-3.5 -translate-y-1/2 transition-colors',
              stageFilter ? 'text-red-700' : 'text-red-500'
            )}
            aria-hidden="true"
          />
          <Select
            id="candidate-stage-filter"
            aria-label="Pipeline stage"
            value={stageFilter}
            onChange={(event) => onStageChange(event.target.value as PipelineStage | '')}
            className={cn(
              'min-h-10 h-10 rounded-xl border pl-8 pr-3 text-xs sm:text-sm font-medium transition-colors focus:ring-0 focus-visible:outline-none',
              stageFilter
                ? 'border-red-300 bg-red-100/90 text-red-800 font-semibold hover:bg-red-100'
                : 'border-red-200/70 bg-red-50/80 text-red-700 hover:bg-red-100/70'
            )}
          >
            <option value="">All stages</option>
            {stages.map((stage) => (
              <option key={stage} value={stage}>
                {stageLabel(stage)}
              </option>
            ))}
          </Select>
        </div>
      </div>
      {action}
    </div>
  );
}
